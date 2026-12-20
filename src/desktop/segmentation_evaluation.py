"""Paired interactive mask evaluation on known native pixels."""
from collections import defaultdict

import numpy as np
from scipy import ndimage as ndi

from src.default_settings import SEGMENTATION_TRAINING_DEFAULTS


def _mask(value, shape):
    value = np.asarray(value)
    if value.ndim != 2 or value.shape != shape or value.dtype != np.bool_:
        raise ValueError('Expected a native boolean mask with matching dimensions.')
    return value


def _hole_count(mask):
    holes = ndi.binary_fill_holes(mask) & ~mask
    return ndi.label(holes)[1]


def score_mask(target, prediction, known, *, boundary_tolerance_px=2, sibling=None):
    """Score a single prompted instance. Unknown pixels and boundaries near them have no vote."""
    known = _mask(known, np.shape(target))
    y = _mask(target, known.shape) & known
    p = _mask(prediction, known.shape) & known
    tol = boundary_tolerance_px
    if type(tol) is not int or not 0 <= tol <= 32 or not known.any():
        raise ValueError('Evaluation requires known pixels and a 0–32 native-pixel boundary tolerance.')
    tp, fp, fn = (int(np.count_nonzero(mask)) for mask in (p & y, p & ~y, y & ~p))
    scores = dict(dice=2*tp/(2*tp+fp+fn) if tp+fp+fn else 1.0,
                  iou=tp/(tp+fp+fn) if tp+fp+fn else 1.0,
                  known_pixels=int(known.sum()), target_pixels=tp+fn, predicted_pixels=tp+fp,
                  false_positive_pixels=fp, false_negative_pixels=fn, boundary_f1=None,
                  component_count_error=None, hole_count_error=None, sibling_spill=None,
                  missed_prompted_target=(tp == 0) if tp + fn else None,
                  false_positive_on_empty=(fp > 0) if tp + fn == 0 else None,
                  single_target_fragmented=None, connected_to_reviewed_sibling=None)
    # Exclude the image edge and unknown neighbours even when only one mask touches them.
    core = ndi.binary_erosion(known, structure=np.ones((3, 3), bool), iterations=tol+1)
    def boundary(mask):
        return core & mask & ~ndi.binary_erosion(mask, structure=np.ones((3, 3), bool))
    actual, found = boundary(y), boundary(p)
    if actual.any() and found.any():
        precision = float(np.mean(ndi.distance_transform_edt(~actual)[found] <= tol))
        recall = float(np.mean(ndi.distance_transform_edt(~found)[actual] <= tol))
        scores['boundary_f1'] = 2*precision*recall/(precision+recall) if precision+recall else 0.0
    elif actual.any() or found.any():
        scores['boundary_f1'] = 0.0
    if sibling is not None:
        sibling = _mask(sibling, known.shape) & known
    has_sibling = sibling is not None and sibling.any()
    full = known.all()
    if full or has_sibling:
        eight = np.ones((3, 3), bool)
        labels, predicted_components = ndi.label(p, structure=eight)
        target_labels = np.unique(labels[p & y])
        if full:
            target_components = ndi.label(y, structure=eight)[1]
            scores.update(component_count_error=abs(predicted_components-target_components),
                          hole_count_error=abs(_hole_count(p)-_hole_count(y)))
            if target_components == 1:
                scores['single_target_fragmented'] = bool(len(target_labels) > 1)
        if has_sibling:
            scores['sibling_spill'] = float(p[sibling].mean())
            scores['connected_to_reviewed_sibling'] = bool(np.intersect1d(target_labels,labels[p & sibling]).size)
    return scores


SCORES = ('dice', 'iou', 'boundary_f1', 'component_count_error', 'hole_count_error', 'sibling_spill')
EVENTS = ('missed_prompted_target', 'false_positive_on_empty', 'single_target_fragmented',
          'connected_to_reviewed_sibling')


def _group_metrics(rows, group_key, seed, intervals):
    buckets = defaultdict(list)
    for row in rows:
        buckets[row[group_key]].append(row)
    groups = {}
    for group, samples in sorted(buckets.items()):
        metrics = {}
        for key in SCORES:
            pairs = [(s['baseline'][key], s['candidate'][key]) for s in samples
                     if s['baseline'].get(key) is not None and s['candidate'].get(key) is not None]
            if pairs:
                a, b = np.mean(pairs, axis=0).tolist()
                metrics[key] = dict(baseline=a, candidate=b, delta=b-a, pairs=len(pairs))
        groups[group] = dict(samples=len(samples), metrics=metrics)
    macro = {}
    rng = np.random.default_rng(seed)
    for key in SCORES:
        scores = [g['metrics'][key] for g in groups.values() if key in g['metrics']]
        if scores:
            macro[key] = {col: float(np.mean([s[col] for s in scores])) for col in ('baseline','candidate','delta')}
            macro[key]['groups'] = len(scores)
            if intervals and len(scores)>=5:
                changes=np.asarray([s['delta'] for s in scores])
                means=np.concatenate([rng.choice(changes,(100,len(changes)),replace=True).mean(axis=1)
                                      for _ in range(20)])
                macro[key]['delta_ci95']=np.percentile(means,[2.5,97.5]).tolist()
    return groups, macro


def summarize_pairs(rows, *, seed=SEGMENTATION_TRAINING_DEFAULTS['seed'], independent=True):
    """Report image-source and class strata alongside equal-weight independent-group means."""
    rows = list(rows)
    groups, macro = _group_metrics(rows,'group',seed,independent)
    strata = defaultdict(list)
    for row in rows:
        label = str(row['class_id']) if row.get('class_reviewed') and row.get('class_id') is not None else 'unconfirmed'
        strata[label].append(row)
    classes = {}
    for key, members in sorted(strata.items()):
        per_group, scores = _group_metrics(members,'group',seed,independent)
        classes[key] = dict(paired_samples=len(members),groups=len(per_group),macro=scores)
    source_rows = [r for r in rows if r.get('source_id')]
    by_source, _ = _group_metrics(source_rows,'source_id',seed,False)
    prompted_events = {}
    for model in ('baseline', 'candidate'):
        events = {}
        for key in EVENTS:
            eligible = [r[model][key] for r in rows if r[model].get(key) is not None]
            events[key] = dict(count=sum(eligible), eligible=len(eligible))
        prompted_events[model] = events
    human = dict(marked_missed_objects=sum(bool(r.get('marked_missed_object')) for r in rows),
                 explicit_false_positives=sum(r.get('disposition') == 'false_positive' for r in rows))
    for kind in ('split', 'merge'):
        human[kind + '_events'] = len({r['recorded_replacement']['event_id'] for r in rows
                                      if (r.get('recorded_replacement') or {}).get('kind') == kind})
    return dict(groups=groups, macro=macro, by_source=by_source, by_class=classes,
                prompted_events=prompted_events, recorded_review_events=human,
                paired_samples=len(rows), independent_groups=len(groups) if independent else 0,
                empty_targets=sum(s['baseline']['target_pixels'] == 0 for s in rows),
                uncertainty=dict(method='Paired percentile bootstrap of equally weighted independent group mean deltas',
                                 seed=seed,resamples=2000,minimum_groups=5,
                                 note='Exploratory intervals. Fewer than five groups have no interval; '
                                      'source rows within one experiment are not independent.'))


def evaluate_snapshot(directory, baseline_predict, candidate_predict, *, split='test', boundary_tolerance_px=2):
    """Replay identical stored simulated prompts with the model's deployed single-output selection."""
    from .segmentation_snapshot import load_sample, load_snapshot
    manifest = load_snapshot(directory)
    if split not in ('validation', 'test') or (split == 'test' and manifest['split_mode'] != 'source_holdout'):
        raise ValueError('Independent testing requires a source-held-out test group.')
    rows = []
    for record in manifest['samples']:
        if record['split'] != split:
            continue
        sample = load_sample(directory, record)
        row = {k:record.get(k) for k in ('id','group','source_id','experiment_id','class_id','class_reviewed',
                                         'pixel_variant','disposition','recorded_edit_effort','recorded_replacement',
                                         'marked_missed_object')}
        for name, predict in [('baseline', baseline_predict), ('candidate', candidate_predict)]:
            # Neither callback receives the target, known mask, or mask file reference.
            meta = {k:record[k] for k in ('id','group','pixel_variant','split')}
            prediction = predict(meta, sample['image'].copy(), [p.copy() for p in record['points']])
            row[name] = score_mask(sample['target'], prediction, sample['known'],
                                   boundary_tolerance_px=boundary_tolerance_px, sibling=sample.get('sibling'))
        rows.append(row)
    if not rows:
        raise ValueError('The selected split contains no eligible examples.')
    return dict(schema_version=1, dataset_sha256=manifest['dataset_sha256'], split=split,
                split_mode=manifest['split_mode'], test_lockbox=manifest['test_lockbox'],
                prompt_policy=manifest['prompt_policy'], boundary_tolerance_native_px=boundary_tolerance_px,
                limits='Simulated interactive prompts use reviewed masks. Historical editing counts and timed '
                       'pointer-down intervals describe annotation only. They do not measure model-specific user '
                       'time or automatic detection. Repeated images from a source are dependent.',
                event_definitions=dict(
                    missed_prompted_target='Nonempty target with zero predicted overlap on known pixels.',
                    false_positive_on_empty='Any predicted positive on the verified negative scope of an empty target.',
                    single_target_fragmented='Multiple 8-connected prediction components intersect a single-component '
                                             'target on a fully known grid.',
                    connected_to_reviewed_sibling='An 8-connected prediction component on known pixels touches '
                                                  'both the target and a reviewed split sibling.'),
                metric_direction='Higher Dice, IoU and boundary F1 are better. Lower topology count errors '
                                 'and sibling spill are better. Delta equals candidate minus baseline.',
                rows=rows, **summarize_pairs(rows, seed=manifest['seed'],
                    independent=manifest['split_mode'] in ('source_holdout','source_validation_only')))
