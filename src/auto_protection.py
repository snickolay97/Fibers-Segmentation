"""Refine only the routing mask where a dim group spans initial tile owners."""

from collections import defaultdict

import cv2
import numpy as np

from src.block1_preprocessor import GlobalPreprocessor
from src.default_settings import AUTO_PROTECTION
from src.partition_geometry import connected_components_striped


def _level_image(filtered, settings):
    # Flat morphology commutes with strict thresholding. Compute the grayscale
    # response once so each trial only needs to threshold a local rectangle.
    response = filtered
    if settings.enable_closing:
        size = settings.bridge_kernel_size
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        response = cv2.morphologyEx(response, cv2.MORPH_CLOSE, kernel)
    if settings.enable_dilation:
        size = settings.buffer_kernel_size
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        response = cv2.dilate(response, kernel)
    return response


def _highest_connected(response, region, seeds, low, high, checkpoint):
    """Find the highest threshold retaining a path between all seed pixels."""
    best = None
    while low < high:
        checkpoint()
        level = (low + high) // 2
        binary = region & (response > level)
        _, labels = cv2.connectedComponents(binary, connectivity=8)
        ids = labels[seeds]
        if ids[0] and np.all(ids == ids[0]):
            best = level, labels == ids[0]
            low = level + 1
        else:
            high = level
    return best


def refine_protection(filtered, mask, settings, owners, labels, stats, checkpoint):
    """Use the initial ownership and reuse its disposable label workspace.

    Each large enough component already belongs to a single owner. One pixel
    on its top row identifies the whole component at any lower threshold.
    """
    policy = AUTO_PROTECTION
    otsu = int(GlobalPreprocessor._compute_fast_otsu(filtered))
    high = max(10, int(otsu * policy['high_factor']))
    low = max(10, int(otsu * policy['low_factor']))
    report = dict(policy=dict(policy), otsu=otsu, high=high, low=low,
                  candidates=0, regions=[])
    if high <= low:
        return mask, report
    anchors = []
    for i, (x, y, end, _, area) in enumerate(stats[1:], 1):
        if area >= policy['anchor_area']:
            checkpoint()
            x = int(x + np.argmax(labels[y, x:end] == i))
            anchors.append((x, int(y), int(owners[y, x])))
    if len({owner for _, _, owner in anchors}) < 2:
        return mask, report

    response = _level_image(filtered, settings)
    for y in range(0, len(mask), 256):
        checkpoint()
        if not np.array_equal(response[y:y+256] > high, mask[y:y+256] > 0):
            raise ValueError('Automatic protection requires the matching initial protective mask.')
    weak = connected_components_striped(cv2.compare(response, low, cv2.CMP_GT), labels)
    groups = defaultdict(list)
    for x, y, owner in anchors:
        groups[labels[y, x]].append((x, y, owner))

    result = mask
    for label, group in groups.items():
        checkpoint()
        if len({owner for _, _, owner in group}) < 2:
            continue
        report['candidates'] += 1
        x, y, end_x, end_y, _ = map(int, weak[label])
        if max(end_x - x, end_y - y) > settings.target_size:
            continue
        box = np.s_[y:end_y, x:end_x]
        region = (labels[box] == label).astype(np.uint8)
        sides = cv2.minAreaRect(cv2.findNonZero(region))[1]
        if max(sides) < policy['aspect'] * max(1., min(sides)):
            continue
        seeds = ([ay-y for _, ay, _ in group], [ax-x for ax, _, _ in group])
        best = _highest_connected(response[box], region, seeds, low, high, checkpoint)
        if best is None:
            continue
        if result is mask:
            result = mask.copy()
        level, connected = best
        result[box][connected] = 255
        report['regions'].append(dict(bounds_xyxy=[x, y, end_x, end_y], threshold=level,
                                      anchors=len(group), initial_tiles=sorted({a[2] for a in group})))
    return result, report
