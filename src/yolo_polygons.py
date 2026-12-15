"""Read and rasterize YOLO polygons with an explicit coordinate convention."""

import io

import cv2
import numpy as np

from src.contour_messages import message
from src.object_classes import OBJECT_CLASS_CATALOG
from src.polygon_geometry import check_cancelled, edge_mask, polygon_key, validate_polygon


_CLASS_IDS = {entry['id'] for entry in OBJECT_CLASS_CATALOG}
_PROFILES = ('pixel_edges', 'pixel_indices', 'legacy')


def _check_profile(profile):
    if profile not in _PROFILES:
        raise ValueError(message('Select pixel edges or pixel indices before importing non-empty contours.'))


def _parse(fields):
    if len(fields) < 7 or (len(fields) - 1) % 2:
        raise ValueError(message('Expected YOLO segmentation polygon (at least 3 points).'))
    try:
        class_id = int(fields[0])
        coords = np.array(fields[1:], dtype=float).reshape(-1, 2)
    except ValueError as error:
        raise ValueError(message('Invalid YOLO numeric values.')) from error
    if class_id not in _CLASS_IDS:
        raise ValueError(message('Unknown annotation class.'))
    _check_range(coords)
    return class_id, coords


def _check_range(coords):
    if not np.isfinite(coords).all() or np.any(coords < 0) or np.any(coords > 1):
        raise ValueError(message('YOLO coordinates must be finite and normalized to 0..1.'))


def iter_polygons(path, profile, *, data=None):
    """Parse an optional verified buffer without reopening its source path."""
    _check_profile(profile)
    seen = {}
    with (open(path, encoding='utf-8-sig') if data is None else
          io.TextIOWrapper(io.BytesIO(data), encoding='utf-8-sig')) as source:
        for line, text in enumerate(source, 1):
            fields = text.split()
            if not fields:
                continue
            try:
                class_id, coords = _parse(fields)
                if profile != 'legacy':
                    coords = validate_polygon(coords)
            except ValueError as error:
                raise ValueError(message('{path}, line {line}. {reason}', path=path, line=line,
                                         reason=str(error))) from error
            if profile != 'legacy':
                key = polygon_key(coords)
                if key in seen:
                    previous, label = seen[key]
                    raise ValueError(message(
                        '{path}, lines {first} and {second}. Duplicate polygon with classes {a} and {b}. Check both rows.',
                        path=path, first=previous, second=line, a=label, b=class_id))
                seen[key] = line, class_id
            yield line, class_id, coords


def read_yolo_polygons(path):
    """Keep the historical syntax-only reader for existing callers."""
    return [(label, pts) for _, label, pts in iter_polygons(path, 'legacy')]


def validate_indices(points, output_shape):
    """Recover i/W,j/H rounded to six or more decimals on the generator grid."""
    xy = np.asarray(points, dtype=float)
    _check_range(xy)
    dimensions = np.array(output_shape[::-1], dtype=np.int64)
    scaled = xy * dimensions
    rounded = np.rint(scaled)
    # Half a unit of the last decimal plus a guard for binary64 arithmetic.
    tolerance = (0.5e-6 + 2*np.finfo(float).eps) * dimensions
    if (np.any(tolerance >= 0.5) or np.any(rounded >= dimensions)
            or np.any(np.abs(scaled-rounded) > tolerance)):
        raise ValueError(message(
            'Expected pixel indices divided by the model width and height, rounded to at least six decimal places.'))
    # A closing vertex is optional only when it explicitly repeats the first.
    if len(rounded) and np.array_equal(rounded[0], rounded[-1]) and not np.array_equal(xy[0], xy[-1]):
        raise ValueError(message('Repeated polygon vertex. Remove duplicates before importing.'))
    return validate_polygon(rounded).astype(np.int32)


def _indexed_crop(points, native_shape, output_shape, padded_shape, cancelled):
    """Fill on the generator grid, then sample that support at native centres."""
    vertices = validate_indices(points, output_shape)
    x, y, w, h = cv2.boundingRect(vertices)
    model = np.zeros((h, w), np.uint8)
    cv2.drawContours(model, [vertices], -1, 1, -1, offset=(-x, -y))

    def axis(start, stop, source, padded, output):
        # Solve start <= (i + 0.5)*output/padded < stop without float rounding.
        def boundary(k):
            return min(source, (2*k*padded + output - 1) // (2*output))
        lo, hi = boundary(start), boundary(stop)
        i = np.arange(lo, hi, dtype=np.int64)
        return lo, (2*i + 1)*output // (2*padded) - start

    x0, xx = axis(x, x+w, native_shape[1], padded_shape[1], output_shape[1])
    y0, yy = axis(y, y+h, native_shape[0], padded_shape[0], output_shape[0])
    mask = np.empty((len(yy), len(xx)), dtype=bool)
    for i in range(0, len(yy), 128):
        check_cancelled(cancelled)
        mask[i:i+128] = model[yy[i:i+128, None], xx]
    return x0, y0, mask


def rasterize_polygon(points, profile, native_shape, output_shape, *, cancelled=None):
    """Return (x, y, bool crop) in source pixels, prior to validity and Otsu.

    Inputs are the normalized vertices from iter_polygons. Both shapes are HW.
    Padded v3 tiles are anchored at top left. Plain images may be rectangular.
    """
    _check_profile(profile)
    check_cancelled(cancelled)
    pts = np.asarray(points, dtype=float)
    _check_range(pts)
    height, width = native_shape
    side = max(*native_shape, *output_shape)
    padded = (height, width) if tuple(native_shape) == tuple(output_shape) else (side, side)
    if profile == 'pixel_indices':
        return _indexed_crop(pts, native_shape, output_shape, padded, cancelled)
    xy = pts * padded[::-1]
    if profile == 'legacy':
        contour = xy.astype(np.int32)
        x, y, w, h = cv2.boundingRect(contour)
        x0, y0 = min(x, width), min(y, height)
        crop = np.zeros((min(y+h, height)-y0, min(x+w, width)-x0), np.uint8)
        if crop.size:
            cv2.drawContours(crop, [contour], -1, 1, -1, offset=(-x0, -y0))
        return x0, y0, crop.astype(bool)

    # Restore a half-grid tie only when it maps back to the exact input value.
    half = np.rint(xy*2) * 0.5
    xy = np.where(pts == half / padded[::-1], half, xy)
    x0, y0 = map(int, np.minimum(np.floor(xy.min(axis=0)), (width, height)))
    x1, y1 = map(int, np.minimum(np.ceil(xy.max(axis=0)), (width, height)))
    return x0, y0, edge_mask(xy, (y1-y0, x1-x0), origin=(x0, y0), cancelled=cancelled)
