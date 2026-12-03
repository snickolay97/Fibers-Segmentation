"""Source-pixel checks used by the wall review and the standalone pilot."""

import cv2
import numpy as np

KEEP_AREA = 'keep'
NOISE_AREA = 'noise'


def assess_tile(raw, box, valid, outline, guard, *, protected=False, mode=KEEP_AREA):
    """Propose exclusion on the selected side only when the entire tile looks safe to exclude."""
    if mode not in (KEEP_AREA, NOISE_AREA):
        raise ValueError('Invalid area review mode')
    x1, y1, x2, y2 = box
    pixels = raw[y1:y2, x1:x2]
    owned = int(np.count_nonzero(valid))
    if pixels.shape != valid.shape or not owned:
        raise ValueError('Invalid active tile ownership')
    local = outline - np.array([x1, y1], dtype=np.int32)
    inside = np.zeros(valid.shape, dtype=np.uint8)
    cv2.fillPoly(inside, [local], 1)
    count = int(np.count_nonzero(valid & inside))
    if mode == NOISE_AREA and count == 0:
        return 'outside', count
    if protected:
        return 'protected', count
    if np.count_nonzero((pixels >= (250 if raw.dtype == np.uint8 else 64000)) & valid) > .01 * owned:
        return 'glare', count
    if mode == KEEP_AREA and count == owned:
        return 'inside', count
    if 0 < count < owned:
        return 'boundary', count
    if guard:
        inside.fill(0)
        cv2.polylines(inside, [local], True, 1, thickness=2 * guard)
        if np.any(valid & inside):
            return 'boundary', count
    possible = (signal_in_raw(raw, box, valid, protect_faint=True)[0]
                if raw.dtype == np.uint8 else np.any(pixels[valid]))
    return ('signal' if possible else 'candidate'), count


def signal_in_raw(raw, box, valid, *, protect_faint=False):
    """Flag coherent departures from local background as possible objects."""
    x1, y1, x2, y2 = box
    halo = 32
    left, top = max(0, x1 - halo), max(0, y1 - halo)
    patch = np.asarray(raw[top:min(raw.shape[0], y2 + halo), left:min(raw.shape[1], x2 + halo)])
    pixels = raw[y1:y2, x1:x2]
    local = cv2.blur(patch.astype('float32'), (31, 31))
    local = local[y1 - top:y2 - top, x1 - left:x2 - left]
    difference = pixels.astype('float32') - local
    exposed = valid & (pixels > 0)
    if not np.any(exposed):
        return False, 0, 0.0
    low, high = np.quantile(difference[exposed], [0.16, 0.84])
    threshold = max(4.0 if protect_faint else 7.0, 4.5 * float((high - low) / 2))
    strongest_count = 0
    for polarity in (1, -1):
        contrast = polarity * difference
        domain = valid if protect_faint and polarity < 0 else exposed
        mask = np.uint8(domain & (contrast >= threshold))
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        strong_labels = np.unique(labels[contrast >= max(15.0, 1.8 * threshold)])
        for index, (_, _, width, height, area) in enumerate(stats[1:], start=1):
            if area >= 8 or (area >= 4 and max(width, height) >= 4) or (area >= 3 and index in strong_labels):
                strongest_count += 1
    return strongest_count > 0, strongest_count, threshold
