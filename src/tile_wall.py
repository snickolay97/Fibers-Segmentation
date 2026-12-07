"""Source-pixel checks used by the wall review and the standalone pilot."""

from contextlib import ExitStack, contextmanager
import tempfile

import cv2
import numpy as np

KEEP_AREA = 'keep'
NOISE_AREA = 'noise'
_OUTLINE_EDGE = 2


@contextmanager
def rasterized_outline(outline):
    """Rasterize the fill and one-pixel edge together on the native source grid."""
    x, y, width, height = cv2.boundingRect(outline)
    local = outline - np.array([x, y], dtype=np.int32)
    with ExitStack() as resources:
        shape = (height, width)
        if width * height > 64 * 1024**2:
            scratch = resources.enter_context(tempfile.TemporaryFile())
            mask = np.memmap(scratch, dtype=np.uint8, mode='w+', shape=shape)
            resources.callback(mask._mmap.close)
        else:
            mask = np.zeros(shape, dtype=np.uint8)
        cv2.fillPoly(mask, [local], 1)
        cv2.polylines(mask, [local], True, _OUTLINE_EDGE, thickness=1)
        yield x, y, mask


def _owned_region(valid, box, raster):
    x1, y1, x2, y2 = box
    x, y, mask = raster
    height, width = mask.shape
    left, top = max(x1, x), max(y1, y)
    right, bottom = min(x2, x + width), min(y2, y + height)
    if left >= right or top >= bottom:
        return valid[:0, :0], mask[:0, :0]
    owned = valid[top - y1:bottom - y1, left - x1:right - x1]
    inside = mask[top - y:bottom - y, left - x:right - x]
    return owned, inside


def _count_inside(valid, box, raster):
    owned, region = _owned_region(valid, box, raster)
    return int(np.count_nonzero(owned & (region != 0)))


def touches_outline(valid, box, raster):
    """Check whether the native tile owns any pixel of the drawn outline."""
    owned, region = _owned_region(valid, box, raster)
    return bool(np.any(owned & (region == _OUTLINE_EDGE)))


def assess_tile(raw, box, valid, outline, guard, *, protected=False, mode=KEEP_AREA, raster=None):
    """Propose exclusion on the selected side only when the entire tile looks safe to exclude."""
    if mode not in (KEEP_AREA, NOISE_AREA):
        raise ValueError('Invalid area review mode')
    x1, y1, x2, y2 = box
    pixels = raw[y1:y2, x1:x2]
    owned = int(np.count_nonzero(valid))
    if pixels.shape != valid.shape or not owned:
        raise ValueError('Invalid active tile ownership')
    if raster is None:
        with rasterized_outline(outline) as region:
            count = _count_inside(valid, box, region)
    else:
        count = _count_inside(valid, box, raster)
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
        local = outline - np.array([x1, y1], dtype=np.int32)
        boundary = np.zeros(valid.shape, dtype=np.uint8)
        cv2.polylines(boundary, [local], True, 1, thickness=2 * guard)
        if np.any(valid & boundary):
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
