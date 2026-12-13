"""Native 2D ROI geometry, independent of display resolution and file formats.

Points and lines use integer pixel centres. Area vertices describe pixel edges:
the centre of array element [y, x] is at (x + 0.5, y + 0.5) in that space.
All origins returned by this module are zero-based array indices in XY order.
"""
import math
from numbers import Integral, Real

import numpy as np
from scipy.ndimage import map_coordinates


MAX_VERTICES = 10_000
MAX_RASTER_PIXELS = 32_000_000
MAX_PROFILE_SAMPLES = 250_000
_MAX_EDGE_WORK = 2_000_000


def _pair(values, *, integer=False):
    if not isinstance(values, (list, tuple, np.ndarray)):
        raise ValueError('Expected a coordinate pair')
    try:
        x, y = values
        if any(isinstance(v, bool) or not isinstance(v, Integral if integer else Real)
               or not math.isfinite(v) for v in (x, y)):
            raise ValueError('Invalid coordinate')
        return (int(x), int(y)) if integer else (float(x), float(y))
    except (TypeError, OverflowError) as error:
        raise ValueError('Invalid coordinate pair') from error


def _shape(shape):
    height, width = _pair(shape, integer=True)
    if min(height, width) <= 0 or max(height, width) > 2**31 - 1:
        raise ValueError('Invalid image dimensions')
    return height, width


def _budget(h, w):
    if min(h, w) < 1 or h * w > MAX_RASTER_PIXELS or max(h, w) > 1_000_000:
        raise ValueError('Empty or oversized ROI bounding box')


def _vertices(points):
    if not isinstance(points, (tuple, list, np.ndarray)) or (
            isinstance(points, np.ndarray) and points.ndim != 2) or not 1 <= len(points) <= MAX_VERTICES:
        raise ValueError('Invalid vertex list')
    return [_pair(p) for p in points]


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def is_simple_polygon(points):
    """Reject repeated vertices, crossings, backtracking and excessive work.

    The closing edge is implicit. The active list only compares segments with
    overlapping X spans. Bound the worst case for externally supplied files.
    """
    try:
        points = _vertices(points)
    except ValueError:
        return False
    n = len(points)
    if n < 3 or len(set(points)) != n:
        return False
    edges = []
    for i, a in enumerate(points):
        b, c = points[(i + 1) % n], points[(i + 2) % n]
        if _cross(a, b, c) == 0 and ((a[0]-b[0]) * (c[0]-b[0]) + (a[1]-b[1]) * (c[1]-b[1])) > 0:
            return False
        edges.append((min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), i, a, b))
    active, work = [], 0
    for left, right, top, bottom, i, a, b in sorted(edges):
        active = [edge for edge in active if edge[0] >= left]
        work += len(active)
        if work > _MAX_EDGE_WORK:
            return False
        for _, low, high, j, c, d in active:
            if high < top or low > bottom or abs(i - j) in (1, n - 1):
                continue
            if (_cross(a, b, c) * _cross(a, b, d) <= 0 and
                    _cross(c, d, a) * _cross(c, d, b) <= 0):
                return False
        active.append((right, top, bottom, i, a, b))
    return True


def _points(roi, shape):
    h, w = _shape(shape)
    if not isinstance(roi, dict) or not isinstance(roi.get('kind'), str):
        raise ValueError('Invalid ROI')
    kind = roi['kind']
    p = _vertices(roi.get('points'))
    if kind in ('point', 'line', 'polyline'):
        w -= 1
        h -= 1
    if any(not (0 <= x <= w and 0 <= y <= h) for x, y in p):
        raise ValueError('ROI outside image')
    if kind == 'point' and len(p) == 1:
        return p
    if (kind == 'line' and len(p) == 2) or (kind == 'polyline' and len(p) >= 2):
        if all(a != b for a, b in zip(p, p[1:])):
            return p
    if kind in ('rectangle', 'oval') and len(p) == 2 and p[0][0] < p[1][0] and p[0][1] < p[1][1]:
        return p
    if kind == 'polygon' and is_simple_polygon(p):
        return p
    raise ValueError('Invalid ROI geometry')


def _tight(x, y, mask):
    rows, cols = mask.any(axis=1), mask.any(axis=0)
    if not rows.any():
        raise ValueError('ROI contains no pixels')
    top, left = int(rows.argmax()), int(cols.argmax())
    bottom, right = len(rows) - rows[::-1].argmax(), len(cols) - cols[::-1].argmax()
    return x + left, y + top, mask[top:bottom, left:right]


def _polygon_spans(points, left, top, w, h):
    """Yield local runs at pixel centres using ImageJ PolygonFiller's convention.

    Scan-line pairs exclude centres on their left and include those on their
    right. Integer polygon coordinates therefore need no extra border pixels.
    """
    starts, work = {}, 0
    for a, b in zip(points, points[1:] + points[:1]):
        (x1, y1), (x2, y2) = sorted((a, b), key=lambda p: p[1])
        lo, hi = math.floor(y1 + .5), math.floor(y2 + .5)
        if hi == lo:
            continue
        work += hi - lo
        if work > _MAX_EDGE_WORK:
            raise ValueError('Excessive polygon scan complexity')
        starts.setdefault(lo, []).append((hi, x1 - left, y1, (x2 - x1) / (y2 - y1)))
    active = []
    for y in range(top, top + h):
        active = [edge for edge in active if edge[0] > y]
        active.extend(starts.get(y, ()))
        cuts = sorted(math.floor(x + (y + .5 - y0) * slope + .5 + 1e-8)
                      for _, x, y0, slope in active)
        for start, end in zip(cuts[::2], cuts[1::2]):
            if end > start:
                yield y - top, max(0, start), min(w, end)


def _resolve(roi, shape, *, check_only):
    """Validation of vector sets must not allocate one full raster per ROI."""
    h, w = _shape(shape)
    if isinstance(roi, dict) and isinstance(roi.get('kind'), str) and roi['kind'] == 'mask':
        mask = roi.get('mask')
        if not isinstance(mask, np.ndarray) or mask.ndim != 2 or mask.dtype != np.bool_:
            raise ValueError('Expected a 2D boolean mask')
        _budget(*mask.shape)
        x, y = _pair(roi.get('origin'), integer=True)
        x, y, mask = _tight(x, y, mask)
        if x < 0 or y < 0 or x + mask.shape[1] > w or y + mask.shape[0] > h:
            raise ValueError('Mask outside image')
        if check_only:
            return
        return x, y, mask.copy()
    points = _points(roi, shape)
    kind = roi['kind']
    if check_only and kind in ('point', 'line', 'polyline'):
        return
    if kind == 'point':
        x, y = points[0]
        return math.floor(x + .5), math.floor(y + .5), np.ones((1, 1), bool)
    if kind in ('line', 'polyline'):
        raise ValueError('Lines require a profile')
    xs, ys = zip(*points)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if kind == 'rectangle':
        left, right, top, bottom = (math.ceil(v - .5) for v in (x0, x1, y0, y1))
        _budget(bottom - top, right - left)
        if check_only:
            return
        return left, top, np.ones((bottom - top, right - left), bool)
    left, top = math.floor(x0), math.floor(y0)
    width, height = math.ceil(x1) - left, math.ceil(y1) - top
    _budget(height, width)
    if kind == 'polygon':
        spans = _polygon_spans(points, left, top, width, height)
        if check_only:
            if next(spans, None) is None:
                raise ValueError('ROI contains no pixels')
            return
        mask = np.zeros((height, width), bool)
        for row, start, end in spans:
            mask[row, start:end] = True
    else:
        # The analytic oval is not approximated by an editable polygon.
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        # A nonempty oval contains the closest pixel centre to its centre.
        x = np.array([math.floor(cx)]) if check_only else np.arange(left, left + width)
        y = np.array([math.floor(cy)]) if check_only else np.arange(top, top + height)
        with np.errstate(over='ignore', divide='ignore', invalid='ignore'):
            x2 = (2 * (x + .5 - cx) / (x1 - x0)) ** 2
            y2 = (2 * (y + .5 - cy) / (y1 - y0)) ** 2
        mask = x2[None, :] <= (1 - y2[:, None])
    x, y, tight = _tight(left, top, mask)
    if not check_only:
        return x, y, tight.copy() if tight.shape != mask.shape else mask


def raster(roi, shape):
    """Return (x, y, independent tight boolean mask) for a point or area.

    Bounds are (height, width). Empty padding on a stored mask may extend
    outside the image. Occupied cells are never silently clipped.
    """
    return _resolve(roi, shape, check_only=False)


def validate_roi(roi, shape):
    """Raise ValueError for invalid geometry in the given source shape."""
    _resolve(roi, shape, check_only=True)


def combine(rois, shape, operation):
    """Create one exact union or intersection in the shared source grid."""
    if (not isinstance(operation, str) or operation not in ('union', 'intersection')
            or not isinstance(rois, (list, tuple)) or not 2 <= len(rois) <= MAX_VERTICES):
        raise ValueError('Expected a boolean operation on at least two ROIs')
    union = operation == 'union'
    crops, size = [], 0
    for roi in rois:
        x, y, m = raster(roi, shape)
        size += m.size
        if size > 2 * MAX_RASTER_PIXELS:
            raise ValueError('Combined inputs exceed the raster budget')
        crops.append((x, y, x + m.shape[1], y + m.shape[0], m))
    lo, hi = (min, max) if union else (max, min)
    x0, y0 = lo(c[0] for c in crops), lo(c[1] for c in crops)
    x1, y1 = hi(c[2] for c in crops), hi(c[3] for c in crops)
    _budget(y1 - y0, x1 - x0)
    out = np.full((y1 - y0, x1 - x0), not union, bool)
    for x, y, right, bottom, mask in crops:
        if union:
            out[y-y0:bottom-y0, x-x0:right-x0] |= mask
        else:
            out &= mask[y0-y:y1-y, x0-x:x1-x]
    x, y, tight = _tight(x0, y0, out)
    return dict(kind='mask', points=[], origin=[x, y], mask=tight.copy() if tight.shape != out.shape else out)


def line_profile(roi, image, *, width=1, interpolation='bilinear', pixel_size_xy_um=None):
    """Sample a polyline at even arc-length intervals no longer than one pixel.

    The strip is perpendicular in the pixel grid. At a joint, the outgoing
    segment sets the normal. Outside points are excluded before averaging.
    Physical length, when supplied, accumulates along the original segments.
    """
    if (not isinstance(image, np.ndarray) or image.ndim != 2 or image.dtype.kind not in 'uif'
            or image.dtype.kind == 'f' and image.dtype.itemsize not in (4, 8)):
        raise ValueError('Expected a numeric grayscale plane')
    if (not isinstance(width, Integral) or isinstance(width, bool) or not 1 <= width <= 101
            or int(width) % 2 == 0 or not isinstance(interpolation, str)
            or interpolation not in ('nearest', 'bilinear')):
        raise ValueError('Invalid strip or interpolation')
    points = np.asarray(_points(roi, image.shape))
    if roi['kind'] not in ('line', 'polyline'):
        raise ValueError('Expected a line or polyline')
    delta = np.diff(points, axis=0)
    lengths = np.hypot(*delta.T)
    arc = np.r_[0., lengths.cumsum()]
    n = math.ceil(arc[-1]) + 1
    if n > MAX_PROFILE_SAMPLES or np.any(np.diff(arc) <= 0):
        raise ValueError('Excessive or degenerate profile')
    distance = np.linspace(0., arc[-1], n)
    segment = np.minimum(np.searchsorted(arc, distance, side='right') - 1, len(lengths) - 1)
    fraction = np.clip((distance - arc[segment]) / lengths[segment], 0., 1.)
    xy = points[segment] + fraction[:, None] * delta[segment]
    xy[-1] = points[-1]
    normal = np.column_stack((-delta[:, 1], delta[:, 0])) / lengths[:, None]
    physical = [None] * n
    if pixel_size_xy_um is not None:
        scale = _pair(pixel_size_xy_um)
        if min(scale) <= 0:
            raise ValueError('Expected positive pixel sizes')
        with np.errstate(over='ignore', invalid='ignore'):
            um = np.hypot(*(delta * scale).T)
            path = np.r_[0., um.cumsum()]
            if not np.isfinite(path[-1]) or np.any(np.diff(path) <= 0):
                raise ValueError('Physical length out of range')
            physical = (path[segment] + fraction * um[segment]).tolist()
            physical[-1] = float(path[-1])
    radius = int(width) // 2
    offsets = np.arange(-radius, radius + 1)
    order = int(interpolation == 'bilinear')
    h, w = image.shape
    values, counts = [], []
    # Bound temporary strip arrays independently of the full path length.
    batch = 262_144 // int(width)
    for start in range(0, n, batch):
        s = slice(start, start + batch)
        x, y = xy[s].T
        dx, dy = normal[segment[s]].T
        col = x[:, None] + dx[:, None] * offsets
        row = y[:, None] + dy[:, None] * offsets
        valid = (col >= 0) & (col <= w - 1) & (row >= 0) & (row <= h - 1)
        count = valid.sum(axis=1)
        sampled = map_coordinates(image, (row, col), order=order, output=np.float64,
                                  mode='constant', cval=0., prefilter=False)
        if not np.all(count):
            raise ValueError('Profile outside image')
        means = sampled.sum(axis=1) / count
        if not np.isfinite(means).all():
            raise ValueError('Non-finite profile intensity')
        values.extend(means.tolist())
        counts.extend(count.tolist())
    return dict(distance_px=distance.tolist(), distance_um=physical, x=xy[:, 0].tolist(),
                y=xy[:, 1].tolist(), intensity=values, count=counts)
