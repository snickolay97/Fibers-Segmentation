"""Measure a reviewed open axis in a native 2D mask without editing its pixels.

Integer XY coordinates denote pixel centres. A cell extends half a pixel on
each side. Width is the intersection of a normal with these cells, whereas
twice the distance transform measures proximity to background pixel centres.
"""
import math
from numbers import Integral, Real

import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates

from .app_settings import PipelineCancelled
from .default_settings import FIBER_DEFAULTS
from .roi_geometry import _cross, _pair


MAX_AXIS_VERTICES = FIBER_DEFAULTS['max_vertices']
MAX_SECTIONS = FIBER_DEFAULTS['max_sections']
MAX_PIXELS = FIBER_DEFAULTS['max_crop_pixels']
MAX_RADIUS = FIBER_DEFAULTS['max_radius']
MAX_STEP = FIBER_DEFAULTS['max_step']
_MAX_EDGE_WORK = 4_000_000
_EPS = 1e-10  # In source pixels. Coalesce grid crossings at the same corner.


def _check(cancelled):
    if cancelled is not None and cancelled():
        raise PipelineCancelled()


def _validate_mask(mask):
    if not isinstance(mask, np.ndarray) or mask.dtype != np.bool_ or mask.ndim != 2:
        raise ValueError('invalid_input')
    if mask.size > MAX_PIXELS:
        raise ValueError('section_limit')
    if not mask.any():
        raise ValueError('invalid_input')


def _validate(mask, image, manual, clipped, step, radius, calibration):
    _validate_mask(mask)
    if (not isinstance(image, np.ndarray) or image.shape != mask.shape
            or image.dtype.kind != 'u' or image.dtype.itemsize not in (1, 2)
            or not isinstance(radius, Integral) or isinstance(radius, bool) or not 1 <= radius <= MAX_RADIUS
            or not isinstance(step, Real) or isinstance(step, bool) or not 1 <= step <= MAX_STEP):
        raise ValueError('invalid_input')
    for layer in (manual, clipped):
        if layer is not None and (not isinstance(layer, np.ndarray) or layer.dtype != np.bool_
                                  or layer.shape != mask.shape or np.any(layer & ~mask)):
            raise ValueError('invalid_input')
    if calibration is None:
        return None
    try:
        sx, sy = calibration
        # EDT squares the physical distances before adding the axes.
        lo = math.sqrt(np.finfo(float).tiny)
        hi = math.sqrt(np.finfo(float).max) / (2 * MAX_PIXELS)
        if any(not isinstance(s, Real) or isinstance(s, bool) or not lo <= s <= hi for s in (sx, sy)):
            raise ValueError()
        return float(sx), float(sy)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError('invalid_scale') from error


def _side(a, b, c):
    cross = _cross(a, b, c)
    tolerance = _EPS * max(abs(b[0] - a[0]), abs(b[1] - a[1]))
    return 0 if abs(cross) <= tolerance else cross


def _check_simple(points, cancelled):
    """Sweep the longer coordinate to bound work for nearly vertical axes."""
    if np.ptp(points[:, 1]) > np.ptp(points[:, 0]):
        points = points[:, ::-1]
    vertices = points.tolist()
    edges = []
    for i, (a, b) in enumerate(zip(vertices, vertices[1:])):
        if i:
            c = vertices[i - 1]
            if (_side(c, a, b) == 0
                    and (b[0]-a[0]) * (c[0]-a[0]) + (b[1]-a[1]) * (c[1]-a[1]) > 0):
                raise ValueError('self_intersection')
        edges.append((min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), i, a, b))
    active, work = [], 0
    for left, right, low, high, i, a, b in sorted(edges):
        if i % 128 == 0:
            _check(cancelled)
        active = [edge for edge in active if edge[0] >= left]
        work += len(active)
        if work > _MAX_EDGE_WORK:
            raise ValueError('section_limit')
        for _, y0, y1, j, c, d in active:
            if y1 < low or high < y0 or abs(i-j) == 1:
                continue
            if (_side(a, b, c) * _side(a, b, d) <= 0 and
                    _side(c, d, a) * _side(c, d, b) <= 0):
                raise ValueError('self_intersection')
        active.append((right, low, high, i, a, b))


def _cells(x, y, dx, dy, start, stop):
    """Yield positive-length cell intersections with (x,y) + t*(dx,dy).

    At an exact diagonal crossing both cell indices change simultaneously.
    The two cells touched only at their common corner do not count.
    """
    i, j = math.floor(x + dx*start + .5), math.floor(y + dy*start + .5)
    sx, sy = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    tx = (i + .5*sx - x) / dx if dx else math.inf
    ty = (j + .5*sy - y) / dy if dy else math.inf
    while start < stop:
        end = min(stop, tx, ty)
        if end > start + _EPS:
            yield start, end, i, j
        if end == stop:
            break
        if tx <= end + _EPS:
            i += sx
            tx = (i + .5*sx - x) / dx
        if ty <= end + _EPS:
            j += sy
            ty = (j + .5*sy - y) / dy
        start = end


def _axis(mask, points, step, radius, cancelled):
    if (not isinstance(points, (list, tuple, np.ndarray))
            or (isinstance(points, np.ndarray) and points.ndim != 2) or len(points) < 2):
        raise ValueError('invalid_axis')
    if len(points) > MAX_AXIS_VERTICES:
        raise ValueError('section_limit')
    try:
        pts = np.asarray([_pair(p) for p in points])
    except ValueError as error:
        raise ValueError('invalid_axis') from error
    if np.array_equal(pts[0], pts[-1]):
        raise ValueError('invalid_axis')
    h, w = mask.shape
    if np.any(pts < 0) or np.any(pts > (w-1, h-1)):
        raise ValueError('axis_outside')
    delta = np.diff(pts, axis=0)
    lengths = np.hypot(*delta.T)
    arc = np.r_[0., lengths.cumsum()]
    if np.any(np.diff(arc) <= _EPS):
        raise ValueError('invalid_axis')
    count = math.ceil(arc[-1] / step) + 1
    if count > MAX_SECTIONS or (2 * radius + 1) * count > FIBER_DEFAULTS['max_strip_pixels']:
        raise ValueError('section_limit')
    _check_simple(pts, cancelled)
    # Validate the continuous path, independently of the sampling interval.
    for (x, y), (dx, dy), length in zip(pts.tolist(), (delta / lengths[:, None]).tolist(), lengths.tolist()):
        for k, (_, _, i, j) in enumerate(_cells(x, y, dx, dy, 0., length)):
            if k % 4096 == 0:
                _check(cancelled)
            if not mask[j, i]:
                raise ValueError('axis_outside')
    return pts, delta, arc, np.linspace(0., arc[-1], count)


def validate_axis(mask, points, *, cancelled=None):
    """Check an open axis under the default strip settings without measuring."""
    _check(cancelled)
    _validate_mask(mask)
    _axis(mask, points, FIBER_DEFAULTS['step'], FIBER_DEFAULTS['radius'], cancelled)


def _frames(pts, delta, arc, distances, scale):
    segment = np.searchsorted(arc, distances, side='right').clip(1, len(delta)) - 1
    fraction = (distances - arc[segment]) / np.diff(arc)[segment]
    xy = pts[segment] + fraction[:, None] * delta[segment]
    xy[-1] = pts[-1]
    # Construct normals in physical space. Map them back to pixel coordinates
    # and normalize so one step in the output strip is one source pixel.
    units = np.asarray(scale if scale is not None else (1., 1.))
    with np.errstate(over='ignore', divide='ignore', invalid='ignore'):
        physical = delta * units
        lengths = np.hypot(*physical.T)
        calibrated = np.r_[0., lengths.cumsum()]
        directions = physical / lengths[:, None]
        tangent = directions[segment]
        # At a vertex use the bisector of the incoming and outgoing directions.
        for offset in (0, 1):
            index = segment + offset
            joint = (index > 0) & (index < len(delta)) & (abs(distances-arc[index]) < _EPS)
            tangent[joint] = directions[index[joint]-1] + directions[index[joint]]
        normal = np.column_stack((-tangent[:, 1], tangent[:, 0])) / units
        normal /= np.hypot(*normal.T)[:, None]
        physical_distance = calibrated[segment] + fraction * lengths[segment]
        physical_distance[-1] = calibrated[-1]
    if not np.isfinite(normal).all() or not np.isfinite(calibrated[-1]) or np.any(np.diff(calibrated) <= 0):
        raise ValueError('invalid_scale')
    return xy, normal, physical_distance


def _section(mask, manual, clipped, x, y, nx, ny, radius):
    h, w = mask.shape
    left = right = None
    in_run = hit = added = cut = edge = False
    for a, b, i, j in _cells(x, y, nx, ny, -radius, radius):
        if not (0 <= i < w and 0 <= j < h and mask[j, i]):
            in_run = False
            continue
        if not in_run:
            if left is not None:
                return 'multiple_intervals', None, None
            left = a
            in_run = True
        right = b
        hit |= a <= _EPS and b >= -_EPS
        added |= manual is not None and manual[j, i]
        cut |= clipped is not None and clipped[j, i]
        edge |= i == 0 or j == 0 or i == w-1 or j == h-1
    if not hit:
        reason = 'outside_mask'
    elif added:
        reason = 'manual_added'
    elif edge:
        reason = 'image_edge'
    elif cut:
        reason = 'clipped'
    elif left <= -radius + _EPS or right >= radius - _EPS:
        reason = 'strip_edge'
    else:
        return '', left, right
    return reason, None, None


def _sample_strip(image, xy, normal, radius, cancelled):
    offsets = np.arange(-radius, radius + 1)[:, None]
    strip = np.empty((len(offsets), len(xy)), dtype=np.float64)
    batch = 262_144 // len(offsets)
    for start in range(0, len(xy), batch):
        _check(cancelled)
        batch_slice = slice(start, start + batch)
        cols = xy[batch_slice, 0] + offsets * normal[batch_slice, 0]
        rows = xy[batch_slice, 1] + offsets * normal[batch_slice, 1]
        strip[:, batch_slice] = map_coordinates(image, (rows, cols), output=np.float64, order=1,
                                                mode='constant', cval=np.nan, prefilter=False)
    return strip


def _edt(mask, centres, scale):
    # Sampling is in YX order. Interpolate the distance field itself, not
    # the thresholded array, so a subpixel centre remains a subpixel query.
    distance = distance_transform_edt(mask, sampling=scale[::-1] if scale else None)
    result = 2 * map_coordinates(distance, centres[:, ::-1].T, order=1, prefilter=False)
    if not np.isfinite(result).all():
        raise ValueError('invalid_scale')
    return result.tolist()


def _summarize(sections, length, chord, unit):
    widths = [s['width_' + unit] for s in sections if s['width_' + unit] is not None]
    values = dict(length=length, chord=chord, tortuosity=None, q1=None, median=None, q3=None, iqr=None)
    if length is not None:
        if not chord or not math.isfinite(length / chord):
            raise ValueError('invalid_axis')
        values['tortuosity'] = length / chord
    if widths:
        q1, median, q3 = np.percentile(widths, [25, 50, 75]).tolist()
        values.update(q1=q1, median=median, q3=q3, iqr=q3-q1)
    return {name + '_' + unit: value for name, value in values.items()}


def area_metrics(mask, summary, scale):
    """Use total foreground area and the same projected path in each coordinate system."""
    area = int(np.count_nonzero(mask))
    result = {}
    for unit, value in (('px', area), ('um', area * scale[0] * scale[1] if scale else None)):
        length = summary['length_' + unit]
        width = value / length if value and length else None
        result['mask_area_' + unit + '2'] = value
        result['mean_width_' + unit] = width
        result['fiber_ar_' + unit] = length / width if width else None
    return result


def analyze_axis(mask, points, *, image, pixel_size_xy_um=None, manual_added=None, clipped=None,
                 step=FIBER_DEFAULTS['step'], radius=FIBER_DEFAULTS['radius'], cancelled=None,
                 geometry_only=False):
    """Return JSON-ready statistics and sections, plus a floating-point intensity strip.

    Axis validation requires a simple open polyline entirely inside the mask.
    Section positions are equally spaced in pixel arc length including both
    endpoints. Each rejected section keeps its location and reason. The caller
    supplies the original intensities and checks whether the axis is eligible.
    Geometry-only previews skip the secondary EDT curves and intensity strip.
    """
    _check(cancelled)
    scale = _validate(mask, image, manual_added, clipped, step, radius, pixel_size_xy_um)
    radius = int(radius)
    pts, delta, arc, distances = _axis(mask, points, float(step), radius, cancelled)
    centres, normals, calibrated = _frames(pts, delta, arc, distances, scale)
    sections, accepted = [], []
    for k, ((x, y), (nx, ny)) in enumerate(zip(centres.tolist(), normals.tolist())):
        if k % 64 == 0:
            _check(cancelled)
        reason, left, right = _section(mask, manual_added, clipped, x, y, nx, ny, radius)
        row = dict(distance_px=float(distances[k]), distance_um=float(calibrated[k]) if scale else None,
                   x=x, y=y, nx=nx, ny=ny, reason=reason, start=None, end=None,
                   width_px=None, width_um=None, edt_px=None, edt_um=None)
        if not reason:
            row.update(start=[x + left*nx, y + left*ny], end=[x + right*nx, y + right*ny],
                       width_px=right-left)
            if scale:
                row['width_um'] = (right-left) * math.hypot(nx*scale[0], ny*scale[1])
            accepted.append(k)
        sections.append(row)
    if accepted and not geometry_only:
        _check(cancelled)
        edt = _edt(mask, centres[accepted], None)
        for k, value in zip(accepted, edt):
            sections[k]['edt_px'] = value
        if scale:
            _check(cancelled)
            metric = ([v * scale[0] for v in edt] if scale[0] == scale[1]
                      else _edt(mask, centres[accepted], scale))
            for k, value in zip(accepted, metric):
                sections[k]['edt_um'] = value
    summary = dict(accepted=len(accepted), total=len(sections))
    summary.update(_summarize(sections, float(arc[-1]), math.dist(*pts[[0, -1]]), 'px'))
    summary.update(_summarize(sections, float(calibrated[-1]) if scale else None,
                              math.hypot(*((pts[-1] - pts[0]) * scale)) if scale else None, 'um'))
    summary.update(area_metrics(mask, summary, scale))
    strip = None if geometry_only else _sample_strip(image, centres, normals, radius, cancelled)
    _check(cancelled)
    return summary, sections, strip
