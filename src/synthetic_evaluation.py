"""Evaluate independent full fiber masks on a shared native YX pixel grid.

One trial is an isolated X crossing of a pair of open fibers. This deliberately
does not infer hidden material from a visible-only instance ID map. All distances
use pixel centres. Length and area/length use *proposed* axes for diagnostics.
"""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import math

import numpy as np
from scipy import ndimage as ndi
from scipy.optimize import linear_sum_assignment

from .fiber_axis import fiber_graph


# These constants define the versioned scoring protocol. Keep the same protocol
# for every candidate compared on a given validation set.
PROTOCOL = 'solodata-crossing-pairs-v1'
MIN_IOU = 0.5
ENDPOINT_TOLERANCE_PX = 3
MIN_ARM_RECALL = 0.5
_EIGHT = np.ones((3, 3), bool)


def binary_mask(value, shape=None):
    """Require one binary plane, rejecting label images and confidence maps."""
    a = np.asarray(value)
    if (a.ndim != 2 or not a.size or a.dtype.kind not in 'bui'
            or (shape is not None and a.shape != shape)):
        raise ValueError('Expected equally sized two-dimensional binary masks.')
    if a.dtype == np.bool_:
        return a
    if a.min() < 0 or a.max() not in (0, 1, 255) or ((a != 0) & (a != a.max())).any():
        raise ValueError('Provide one binary plane per fiber (0/1 or 0/255).')
    return a != 0


def _instances(values, known):
    """Sort by pixel content to make equal-score assignments reproducible."""
    result = []
    complete = known.all()
    for index, item in enumerate(values, 1):
        mask = binary_mask(item, known.shape)
        if not complete:
            mask = mask & known
        if mask.any():
            result.append((index, mask))
    return sorted(result, key=lambda item: sha256(np.packbits(item[1])).digest())


def _assign(refs, preds, ownership):
    """Maximize eligible pair count first, then summed IoU, without ID reuse."""
    n, m = len(refs), len(preds)
    iou = np.zeros((n, m))
    core_recall = np.zeros_like(iou)
    areas = [int(p.sum()) for _, p in preds]
    for i, (_, y) in enumerate(refs):
        pixels = np.flatnonzero(y)
        unique = pixels[ownership.flat[pixels] == 1]
        for j, (_, p) in enumerate(preds):
            overlap = np.count_nonzero(p.flat[pixels])
            if overlap:
                iou[i, j] = overlap / (len(pixels) + areas[j] - overlap)
                if len(unique):
                    core_recall[i, j] = np.count_nonzero(p.flat[unique]) / len(unique)
    accepted = iou >= MIN_IOU
    reward = np.where(accepted, iou + min(n, m) + 1, 0.)
    rows, cols = linear_sum_assignment(reward, maximize=True)
    matches = {int(i): int(j) for i, j in zip(rows, cols) if accepted[i, j]}
    return matches, iou, core_recall


def _trace(mask):
    """Find a single continuous open axis, keeping ambiguous graphs explicit."""
    roi = ndi.find_objects(mask, max_label=1)[0]
    try:
        graph = fiber_graph(mask[roi].copy())
    except ValueError:
        return None, 'axis_unavailable'
    if not graph['axis']:
        return None, graph['reason']
    xy = np.asarray(graph['axis'], float)
    tips = xy[[0, -1]] + [roi[1].start, roi[0].start]
    length = float(np.linalg.norm(np.diff(xy, axis=0), axis=1).sum())
    return (tips, length, int(mask.sum()) / length), None


def _tip_error(a, b):
    return min(float(np.linalg.norm(a - ordered, axis=1).max()) for ordered in (b, b[::-1]))


def _arms(reference, shared, tips):
    """Ensure each reference terminates on opposite exclusive components."""
    roi = ndi.find_objects(reference, max_label=1)[0]
    labels, count = ndi.label(reference[roi] & ~shared[roi], _EIGHT)
    if count != 2:
        return None
    # fiber_axis._tip may return a shared corner of several foreground cells.
    # Check all closed pixel squares at that point, even when rounding would
    # select the neighbouring background pixel. Never extend into a joint.
    radius = .5 + 1e-10
    endpoints = set()
    for x, y in tips:
        touching = set()
        for v in range(max(roi[0].start, math.ceil(y-radius)), min(roi[0].stop, math.floor(y+radius)+1)):
            for u in range(max(roi[1].start, math.ceil(x-radius)), min(roi[1].stop, math.floor(x+radius)+1)):
                if shared[v, u]:
                    return None
                label = labels[v - roi[0].start, u - roi[1].start]
                if label:
                    touching.add(label)
        if len(touching) != 1:
            return None
        endpoints.update(touching)
    return (roi, labels) if endpoints == {1, 2} else None


def _score_pair(i, j, refs, preds, matches, ownership, geometry, shared, rows):
    """The denominator depends on the references and coverage alone."""
    if (ownership[shared] > 2).any():
        return None, 'multiple_fibers'
    if ndi.label(shared, _EIGHT)[1] != 1:
        return None, 'multiple_contacts'
    arms = {}
    for k in (i, j):
        if geometry[k] is None:
            return None, rows[k]['reference_issue']
        arms[k] = _arms(refs[k][1], shared, geometry[k][0])
        if arms[k] is None:
            return None, 'ambiguous_arms'
    if i not in matches or j not in matches:
        return False, 'missing_match'
    for k in (i, j):
        if rows[k]['prediction_issue']:
            return False, rows[k]['prediction_issue']
        if rows[k]['endpoint_error_px'] > ENDPOINT_TOLERANCE_PX:
            return False, 'wrong_endpoints'
        roi, labels = arms[k]
        found = preds[matches[k]][1][roi]
        if any(found[labels == a].mean() < MIN_ARM_RECALL for a in (1, 2)):
            return False, 'missed_arm'
    if not (shared & preds[matches[i]][1] & preds[matches[j]][1]).any():
        return False, 'missed_overlap'
    return True, None


def evaluate_crossings(reference, predictions, *, known=None):
    """Return JSON-ready metrics. Mask ordinals are one-based input indices.

    Sequences or NYX arrays contain binary planes. Supply known = valid &
    ~unknown for a partial reference. With no known mask the caller certifies
    the entire tile. Partial fibers contribute known-pixel overlap only.
    """
    if known is None:
        if not len(reference):
            raise ValueError('Specify coverage for an empty reference.')
        known = np.ones(binary_mask(reference[0]).shape, bool)
    known = binary_mask(known)
    if not known.any():
        raise ValueError('No known pixels for evaluation.')
    raw = [binary_mask(y, known.shape) for y in reference]
    refs = _instances(raw, known)
    preds = _instances(predictions, known)
    ownership = np.zeros(known.shape, np.int32)
    predicted = np.zeros(known.shape, bool)
    for _, y in refs:
        ownership += y
    for _, p in preds:
        predicted |= p
    foreground = ownership > 0
    common = int((predicted & foreground).sum())
    total = int(predicted.sum() + foreground.sum())
    matches, iou, core_recall = _assign(refs, preds, ownership)
    interior = ndi.binary_erosion(known, _EIGHT)
    geometry, rows = [], []
    for i, (ordinal, y) in enumerate(refs):
        target, issue = _trace(y) if interior[y].all() else (None, 'partial_reference')
        geometry.append(target)
        j = matches.get(i)
        score = float(iou[i, j]) if j is not None else 0.
        row = dict(reference=ordinal, prediction=preds[j][0] if j is not None else None,
                   iou=score, dice=2 * score / (1 + score), reference_issue=issue,
                   endpoint_error_px=None, prediction_issue=None, length_error_px=None,
                   mean_width_error_px=None)
        if target is not None and j is not None:
            curve, row['prediction_issue'] = _trace(preds[j][1])
            if curve is not None:
                row.update(endpoint_error_px=_tip_error(target[0], curve[0]),
                           length_error_px=curve[1] - target[1],
                           mean_width_error_px=curve[2] - target[2])
        rows.append(row)
    # A significant relation covers at least half of a reference's exclusive
    # pixels. A duplicate prediction can also create a one-to-many relation.
    links = core_recall >= MIN_ARM_RECALL
    # Determine the inventory of contacts from the full reference. Contacts
    # inside ignored pixels stay visible as exclusions in the audit trail.
    pairs, indices = [], {number: i for i, (number, _) in enumerate(refs)}
    for a, b in combinations(range(len(raw)), 2):
        shared = raw[a] & raw[b]
        if not shared.any():
            continue
        if not known[shared].all():
            correct, reason = None, 'unknown_contact'
        else:
            i, j = indices[a + 1], indices[b + 1]
            correct, reason = _score_pair(i, j, refs, preds, matches, ownership, geometry, shared, rows)
        pairs.append(dict(references=[a + 1, b + 1], shared_px=int(shared.sum()),
                          correct=correct, reason=reason))
    eligible = sum(p['correct'] is not None for p in pairs)
    successes = sum(p['correct'] is True for p in pairs)
    n, m = len(refs), len(preds)
    return dict(
        protocol=PROTOCOL, min_iou=MIN_IOU, endpoint_tolerance_px=ENDPOINT_TOLERANCE_PX,
        min_arm_recall=MIN_ARM_RECALL, known_pixels=int(known.sum()),
        ignored_references=len(reference) - n, ignored_predictions=len(predictions) - m,
        foreground_dice=2 * common / total if total else 1.,
        foreground_iou=common / (total - common) if total else 1.,
        references=n, predictions=m, matched=len(matches), missed=n-len(matches),
        false_positives=m-len(matches),
        mean_reference_iou=sum(r['iou'] for r in rows) / n if n else None,
        mean_reference_dice=sum(r['dice'] for r in rows) / n if n else None,
        fragmented_matches=sum(r['prediction_issue'] == 'disconnected' for r in rows),
        one_to_many=int((links.sum(axis=1) > 1).sum()),
        merged_predictions=int((links.sum(axis=0) > 1).sum()),
        eligible_pairs=eligible, excluded_pairs=len(pairs)-eligible, correct_pairs=successes,
        crossing_recall=successes / eligible if eligible else None,
        objects=sorted(rows, key=lambda r: r['reference']), pairs=pairs)


class CrossingSummary:
    """Descriptive totals over scenes. Donors and experiments may be repeated."""

    counts = ('known_pixels', 'ignored_references', 'ignored_predictions', 'references',
              'predictions', 'matched', 'missed', 'false_positives', 'fragmented_matches',
              'one_to_many', 'merged_predictions', 'eligible_pairs', 'excluded_pairs', 'correct_pairs')
    errors = ('endpoint_error_px', 'length_error_px', 'mean_width_error_px')

    def __init__(self):
        self.total = Counter()
        self.excluded = Counter()
        self.failures = Counter()

    def add(self, result):
        if result['protocol'] != PROTOCOL:
            raise ValueError('Use the same scoring protocol for all tiles.')
        self.total['tiles'] += 1
        for key in (*self.counts, 'foreground_dice', 'foreground_iou'):
            self.total[key] += result[key]
        for pair in result['pairs']:
            if pair['correct'] is None:
                self.excluded[pair['reason']] += 1
            elif not pair['correct']:
                self.failures[pair['reason']] += 1
        for obj in result['objects']:
            for key in ('dice', 'iou'):
                self.total[key] += obj[key]
            for key in self.errors:
                if obj[key] is not None:
                    self.total[key] += abs(obj[key])
                    self.total[key + '_count'] += 1

    def report(self):
        def ratio(num, denom):
            return self.total[num] / self.total[denom] if self.total[denom] else None

        result = {key: self.total[key] for key in ('tiles', *self.counts)}
        result.update(crossing_recall=ratio('correct_pairs', 'eligible_pairs'),
                      exclusions=dict(self.excluded), crossing_failures=dict(self.failures))
        for metric in ('dice', 'iou'):
            result['mean_reference_' + metric] = ratio(metric, 'references')
            result['mean_tile_foreground_' + metric] = ratio('foreground_' + metric, 'tiles')
        for key in self.errors:
            result[key + '_count'] = self.total[key + '_count']
            result['mean_absolute_' + key] = ratio(key, key + '_count')
        return result
