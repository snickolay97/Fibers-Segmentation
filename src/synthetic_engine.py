"""Render synthetic instances in native XY pixel-centre coordinates.

The original crop is sampled directly for every pose. Positive angles are
counterclockwise as viewed on screen. Separate instance masks retain shared
pixels. The visibility projection gives priority to later layers independently
of the image blending model. No result is an experimental measurement.
"""
import math
from numbers import Real

import cv2
import numpy as np
from scipy import ndimage

from .default_settings import SYNTHETIC_DEFAULTS
from .desktop.i18n import register_translations, tr
from .fiber_axis import MAX_MASK_PIXELS, fiber_graph
from .fiber_sections import validate_axis


MAX_LAYERS = SYNTHETIC_DEFAULTS['max_layers']
MAX_LAYER_PIXELS = SYNTHETIC_DEFAULTS['max_layer_pixels']
MAX_SIDE = SYNTHETIC_DEFAULTS['max_side']
MODES = ('add', 'max', 'replace', 'alpha')
_SUB = 4
_MAX_CROSSINGS = 4096
_BAD = 'Invalid synthetic layer, image or placement parameters.'
_CLIPPED = 'The fiber leaves the tile or intersects excluded pixels. Change its position or angle.'
_LIMIT = 'The synthetic scene is too large. Reduce tile size or layer count.'
_AXIS = 'Controlled crossing requires two open, unbranched fiber axes.'
_DAMAGE = 'The rotated mask would lose its topology. Change the position or angle.'
_FILL = 'Background restoration requires valid, unprotected background pixels.'
register_translations({
    _BAD: 'Некорректный слой, изображение или параметры размещения.',
    _CLIPPED: 'Волокно выходит за тайл или попадает на исключённые пиксели. Измените положение или угол.',
    _LIMIT: 'Слишком большая синтетическая сцена. Уменьшите тайл или число слоёв.',
    _AXIS: 'Для управляемого пересечения нужны две открытые оси волокон без развилок.',
    _DAMAGE: 'При повороте нарушится топология маски. Измените положение или угол.',
    _FILL: 'Для восстановления фона нужны допустимые незащищённые пиксели фона.',
}, hebrew={
    _BAD: 'שכבה, תמונה או הגדרות מיקום לא תקינות.',
    _CLIPPED: 'הסיב חורג מהאריח או חופף לפיקסלים מוחרגים. יש לשנות את המיקום או הזווית.',
    _LIMIT: 'הסצנה הסינתטית גדולה מדי. יש להקטין את האריח או את מספר השכבות.',
    _AXIS: 'להצלבה מבוקרת נדרשים שני צירי סיבים פתוחים ללא הסתעפויות.',
    _DAMAGE: 'הסיבוב יפגע בטופולוגיית המסכה. יש לשנות את המיקום או הזווית.',
    _FILL: 'לשחזור הרקע נדרשים פיקסלי רקע תקינים שאינם מוגנים.',
})


def _number(value, lower, upper):
    if isinstance(value, bool) or not isinstance(value, Real) or not lower <= value <= upper:
        raise ValueError(tr(_BAD))
    return float(value)


def _image(image, *, crop=False):
    if (not isinstance(image, np.ndarray) or image.ndim != 2 or not image.size
            or image.dtype not in (np.dtype('uint8'), np.dtype('uint16'))):
        raise ValueError(tr(_BAD))
    if max(image.shape) > MAX_SIDE or (crop and image.size > MAX_MASK_PIXELS):
        raise ValueError(tr(_LIMIT))


def _check_bitmap(mask, shape):
    if not isinstance(mask, np.ndarray) or mask.shape != shape or mask.dtype != np.bool_:
        raise ValueError(tr(_BAD))


def _geometry(layer):
    if not isinstance(layer, dict):
        raise ValueError(tr(_BAD))
    mask = layer.get('mask')
    _image(layer.get('image'), crop=True)
    _check_bitmap(mask, layer['image'].shape)
    if not mask.any():
        raise ValueError(tr(_BAD))
    centre = (np.asarray(mask.shape[::-1]) - 1) / 2
    point = np.array([_number(layer.get(key), -MAX_SIDE, MAX_SIDE * 2) for key in ('x', 'y')])
    angle = _number(layer.get('angle', 0.), -360_000., 360_000.)
    rotation = _rotation(angle)
    return mask, centre, point, rotation


def _rotation(angle):
    a = math.radians(angle % 360.)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]]).round(14)  # XY row vectors with screen Y down.


def _axis(layer, mask):
    metadata = layer.get('metadata', {})
    if not isinstance(metadata, dict):
        raise ValueError(tr(_BAD))
    if 'axis_xy' in metadata:
        points = metadata['axis_xy']
        if not isinstance(points, (list, tuple)):
            raise ValueError(tr(_BAD))
        if points:
            try:
                validate_axis(mask, points)
            except ValueError as error:
                raise ValueError(tr(_AXIS)) from error
    else:
        try:
            points = fiber_graph(mask)['axis']
        except ValueError:
            points = []  # An axis is optional for ordinary mask placement.
    return np.asarray(points, dtype=float).reshape(-1, 2)


def _arc(axis):
    return np.r_[0., np.cumsum(np.linalg.norm(np.diff(axis, axis=0), axis=1))]


def _position(axis, fraction):
    """Position and screen-CCW orientation over a centred five-pixel chord."""
    if len(axis) < 2:
        raise ValueError(tr(_AXIS))
    arc = _arc(axis)
    d = _number(fraction, 0., 1.) * arc[-1]
    steps = (d, d-2.5, d+2.5)
    point, before, after = np.column_stack([np.interp(steps, arc, values) for values in axis.T])
    dx, dy = after - before
    if math.hypot(dx, dy) < 1e-10:
        raise ValueError(tr(_AXIS))
    return point, math.degrees(math.atan2(-dy, dx))


def place_crossing(anchor, other, angle, *, first_fraction=SYNTHETIC_DEFAULTS['axis_fraction'],
                   second_fraction=SYNTHETIC_DEFAULTS['axis_fraction']):
    """Return a new pose aligning arc-length fractions at a directed tangent angle.

    A 90 degree angle makes perpendicular local tangents. Fractions of zero
    and one select endpoints. Call render to check tile bounds and the actual
    raster overlap, especially for very narrow fibers and tip contacts.
    """
    offset = _number(angle, -180., 180.)
    mask, centre, point, rotation = _geometry(anchor)
    world = (_axis(anchor, mask) - centre) @ rotation + point
    hit, first = _position(world, first_fraction)
    mask, centre, _, _ = _geometry(other)
    local, second = _position(_axis(other, mask), second_fraction)
    theta = (first + offset - second + 180.) % 360. - 180.
    x, y = hit - (local - centre) @ _rotation(theta)
    return dict(other, x=float(x), y=float(y), angle=theta)


def _bounds(mask, centre, point, rotation, shape):
    """Tight XYXY bounds of rotated occupied cells, excluding donor padding."""
    rows = np.flatnonzero(mask.any(axis=1))
    left = mask.argmax(axis=1)[rows]
    right = mask.shape[1] - 1 - mask[:, ::-1].argmax(axis=1)[rows]
    ends = np.column_stack((np.r_[left, right], np.tile(rows, 2)))
    centres = (ends - centre) @ rotation + point
    radius = .5 * np.abs(rotation).sum(axis=0)
    low = np.floor(centres.min(axis=0) + .5 - radius + 1e-9).astype(int)
    high = np.ceil(centres.max(axis=0) + .5 + radius - 1e-9).astype(int)
    if (low < 0).any() or (high > shape[::-1]).any():
        raise ValueError(tr(_CLIPPED))
    return (*map(int, low), *map(int, high))


def _threshold(coverage, count, path):
    """Retain thin axes, then the highest-coverage cells, dispersing ties."""
    if len(path):
        # Along a one-pixel strand many neighbours have equal occupancy.
        # Keep a connected spine rather than choosing opposite sides at ties.
        spine = np.zeros(coverage.shape, np.uint8)
        cv2.polylines(spine, [np.floor(path + .5).astype(np.int32)], False, 1)
        inside = (spine > 0) & (coverage > 0)
        if inside.sum() <= count:
            coverage[inside] = _SUB**2 + 1
    hist = np.bincount(coverage.ravel(), minlength=_SUB**2+2)
    threshold = int(np.searchsorted(np.cumsum(hist[::-1]), count))
    cutoff = max(1, _SUB**2 + 1 - threshold)
    mask = coverage > cutoff
    need = count - int(mask.sum())
    tied = np.flatnonzero(coverage == cutoff)
    if 0 < need < len(tied):
        # No PRNG state or platform-dependent ordering for equal scores.
        priority = (tied.astype(np.uint64) * 2654435761) & 0xffffffff
        tied = tied[np.argpartition(priority, need)[:need]]
    if need > 0:
        mask.flat[tied] = True
    return mask


def _grid_shift(centre, point, rotation):
    """Quantize a cardinal pose as a whole to avoid dithered half-cell boundaries."""
    if np.array_equal(rotation, rotation.round()):
        translation = point - centre @ rotation
        return np.floor(translation + .5) - translation
    return np.zeros(2)


def _raster(layer, mask, centre, point, rotation, bounds, path):
    """Sample exact pixel cells on a 4x4 grid. Never mix donor background into signal."""
    x0, y0, x1, y1 = bounds
    w, h = x1 - x0, y1 - y0
    offset = point - (x0, y0) - centre @ rotation
    matrix = np.column_stack((rotation.T, offset))
    if np.array_equal(matrix, matrix.round()):
        exact = cv2.warpAffine(mask.astype(np.uint8), matrix, (w, h), flags=cv2.INTER_NEAREST)
        values = cv2.warpAffine(layer['image'], matrix, (w, h), flags=cv2.INTER_NEAREST)
        return exact.astype(bool), values.astype(np.float32), float(exact.sum())
    # Limit temporary high-resolution allocations for long diagonal crops.
    source = np.stack((mask, np.where(mask, layer['image'], 0)), axis=-1).astype(np.float32)
    coverage = np.empty((h, w), np.uint8)
    texture = np.empty((h, w), np.float32)
    step = max(1, 128_000 // w)
    for y in range(0, h, step):
        n = min(step, h-y)
        affine = matrix * _SUB
        affine[:, 2] += (.5 * (_SUB-1), .5 * (_SUB-1) - _SUB*y)
        samples = cv2.warpAffine(source, affine, (w*_SUB, n*_SUB), flags=cv2.INTER_NEAREST)
        reduced = cv2.resize(samples, (w, n), interpolation=cv2.INTER_AREA)
        coverage[y:y+n] = np.rint(reduced[:, :, 0] * _SUB**2)
        texture[y:y+n] = reduced[:, :, 1] / np.maximum(reduced[:, :, 0], 1 / _SUB**2)
    sampled_area = float(coverage.sum()) / _SUB**2
    result = _threshold(coverage, int(mask.sum()), path - (x0, y0))
    return result, texture, sampled_area


def _topology(mask):
    count = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)[0] - 1
    holes = cv2.connectedComponents(np.pad(~mask, 1, constant_values=True).astype(np.uint8),
                                    connectivity=4)[0] - 2
    return count, holes


def _tangent(axis, point):
    if len(axis) < 2:
        return None
    edges = np.diff(axis, axis=0)
    t = (((point - axis[:-1]) * edges).sum(axis=1) / np.square(edges).sum(axis=1)).clip(0., 1.)
    distances = np.linalg.norm(axis[:-1] + edges*t[:, None] - point, axis=1)
    i = int(distances.argmin())
    arc = _arc(axis)
    fraction = (arc[i] + (arc[i+1] - arc[i])*t[i]) / arc[-1]
    return _position(axis, float(np.clip(fraction, 0., 1.)))[1]


def _crossings(layers, masks, bounds, axes):
    """One record per 8-connected overlap patch. No implied physical depth order."""
    records = []
    for j, (left, top, right, bottom) in enumerate(bounds):
        for i in range(j):
            x, y, u, v = bounds[i]
            x, y, u, v = max(left, x), max(top, y), min(right, u), min(bottom, v)
            if u <= x or v <= y:
                continue
            common = masks[i][y:v, x:u] & masks[j][y:v, x:u]
            if not common.any():
                continue
            labels, count = ndimage.label(common, structure=np.ones((3, 3), bool))
            if len(records) + count > _MAX_CROSSINGS:
                raise ValueError(tr(_LIMIT))
            for k, region in enumerate(ndimage.find_objects(labels), start=1):
                rows, cols = np.nonzero(labels[region] == k)
                point = np.array([x + region[1].start + cols.mean(), y + region[0].start + rows.mean()])
                a, b = _tangent(axes[i], point), _tangent(axes[j], point)
                angle = None if a is None or b is None else abs((a - b + 90.) % 180. - 90.)
                records.append(dict(first=i, second=j, first_id=layers[i]['id'], second_id=layers[j]['id'],
                                    x=float(point[0]), y=float(point[1]), area_px=len(rows), angle_deg=angle))
    return records


def _is_original(layer, gain, point):
    """Only the original extraction pose can reuse the observed intensities."""
    original = layer.get('original_pose')
    if original is None:
        return False
    if not isinstance(original, (list, tuple)) or len(original) != 2:
        raise ValueError(tr(_BAD))
    xy = [_number(v, 0., MAX_SIDE-1) for v in original]
    return gain == 1. and layer.get('angle', 0.) % 360. == 0. and np.array_equal(point, xy)


def _axis_quality(pixels, path, origin):
    """Keep the continuous donor geometry separate from a raster-compatible proposal."""
    quality = dict(axis_kind='transformed' if len(path) else None, raster_axis_valid=False,
                   axis_length_px=float(_arc(path)[-1]) if len(path) else None, raster_axis_xy=[])
    if not len(path):
        return quality
    local = path - origin
    try:
        validate_axis(pixels, local)
        quality['raster_axis_valid'] = True
        return quality
    except ValueError:
        # A real-valued chord can leave a one-pixel digital strand at a
        # corner. The graph only proposes a path on an unambiguous open chain.
        pass
    try:
        alternate = fiber_graph(pixels)['axis']
    except ValueError:
        return quality
    if alternate:
        axis = np.asarray(alternate, dtype=float)
        tips = local[[0, -1]]
        if np.linalg.norm(axis[[0, -1]] - tips) > np.linalg.norm(axis[[-1, 0]] - tips):
            axis = axis[::-1]
        quality['raster_axis_xy'] = (axis + origin).tolist()
    return quality


def _blend(target, background, occupied, pixels, signal, mode, original, base, gain, alpha):
    src = signal[pixels]
    if mode in ('add', 'max'):
        # At an unchanged extraction site, undo the local background estimate
        # exactly. Additive transfers above or below it remain additive.
        local = background[pixels]
        delta = src - local if original else (src - base) * gain
        if mode == 'add':
            target[pixels] += delta
        else:
            maximum = np.maximum(target[pixels], local + delta)
            target[pixels] = np.where(occupied[pixels], maximum, src) if original else maximum
    else:
        adjusted = src if gain == 1. else base + (src - base) * gain
        if mode == 'replace':
            target[pixels] = adjusted
        else:
            weight = np.where(occupied[pixels], alpha, 1.) if original else alpha
            target[pixels] += weight * (adjusted - target[pixels])


def render(background, layers, *, mode=SYNTHETIC_DEFAULTS['mode'], valid=None):
    """Render native uint8/uint16 pixels from immutable, same-depth layer crops.

    Add and max transfer gain-adjusted contrast against the original background.
    Replace and alpha composite the donor intensity with gain relative to its
    background. Saturation and rounding happen once after the last layer.
    """
    _image(background)
    if valid is not None:
        _check_bitmap(valid, background.shape)
    if not isinstance(layers, (list, tuple)) or mode not in MODES:
        raise ValueError(tr(_BAD))
    if len(layers) > MAX_LAYERS or len(layers) * background.size > MAX_LAYER_PIXELS:
        raise ValueError(tr(_LIMIT))
    masks, boxes, axes, quality = [], [], [], []
    image = background.astype(np.float32)
    overlaps = np.zeros(background.shape, np.uint16)
    maximum = np.iinfo(background.dtype).max
    for layer in layers:
        mask, centre, point, rotation = _geometry(layer)
        if (not isinstance(layer.get('id'), str) or not layer['id']
                or layer['image'].dtype != background.dtype):
            raise ValueError(tr(_BAD))
        base = _number(layer.get('background'), 0., maximum)
        gain = _number(layer.get('gain', SYNTHETIC_DEFAULTS['gain']),
                       SYNTHETIC_DEFAULTS['min_gain'], SYNTHETIC_DEFAULTS['max_gain'])
        alpha = _number(layer.get('alpha', SYNTHETIC_DEFAULTS['alpha']), 0., 1.)
        bounds = _bounds(mask, centre, point, rotation, background.shape)
        x, y, u, v = bounds
        grid_shift = _grid_shift(centre, point, rotation)
        pose = point + grid_shift
        path = (_axis(layer, mask) - centre) @ rotation + pose
        pixels, signal, sampled_area = _raster(layer, mask, centre, pose, rotation, bounds, path)
        if valid is not None and (pixels & ~valid[y:v, x:u]).any():
            raise ValueError(tr(_CLIPPED))
        components, holes = _topology(pixels)
        source_area, area = int(mask.sum()), int(pixels.sum())
        if not area or (components, holes) != _topology(mask) or area != source_area:
            raise ValueError(tr(_DAMAGE))
        _blend(image[y:v, x:u], background[y:v, x:u], overlaps[y:v, x:u], pixels, signal,
               mode, _is_original(layer, gain, point), base, gain, alpha)
        full = np.zeros(background.shape, bool)
        full[y:v, x:u] = pixels
        masks.append(full)
        boxes.append(bounds)
        overlaps[y:v, x:u] += pixels
        axes.append(path)
        quality.append(dict(area_px=area, source_area_px=source_area, area_ratio=area/source_area,
                            sampled_area_px=sampled_area, components=components, holes=holes,
                            grid_shift_xy=grid_shift.tolist(), **_axis_quality(pixels, path, (x, y))))
    foreground = np.zeros(background.shape, bool)
    visible = [None] * len(layers)
    for j in reversed(range(len(layers))):
        x, y, u, v = boxes[j]
        out = np.zeros(background.shape, bool)
        out[y:v, x:u] = masks[j][y:v, x:u] & ~foreground[y:v, x:u]
        quality[j]['visible_px'] = int(out[y:v, x:u].sum())
        foreground[y:v, x:u] |= masks[j][y:v, x:u]
        visible[j] = out
    np.clip(image, 0., maximum, out=image)
    np.rint(image, out=image)
    return dict(image=image.astype(background.dtype), masks=masks, visible=visible, overlaps=overlaps,
                foreground=foreground, crossings=_crossings(layers, masks, boxes, axes),
                axes=[axis.tolist() for axis in axes], quality=quality)


def _interpolate(values, weights):
    """Normalized pyramid interpolation with no signal from excluded cells."""
    width, height = values.shape[::-1]
    size = (max(1, (width+1)//2), max(1, (height+1)//2))
    coarse = cv2.pyrDown(values, dstsize=size)
    support = cv2.pyrDown(weights, dstsize=size)
    if not support.any():
        raise ValueError(tr(_FILL))
    missing = support == 0
    if missing.any():
        estimate = _interpolate(coarse, support)
    coarse /= np.where(missing, 1., support)
    if missing.any():
        coarse[missing] = estimate[missing]
    return cv2.resize(coarse, (width, height), interpolation=cv2.INTER_LINEAR)


def restore_background(image, masks, *, valid=None, protected=None):
    """Erase selected objects on a copy, estimating background from other valid pixels."""
    _image(image)
    if not isinstance(masks, (tuple, list)):
        raise ValueError(tr(_BAD))
    removed = np.zeros(image.shape, bool)
    for mask in masks:
        _check_bitmap(mask, image.shape)
        removed |= mask
    allowed = np.ones(image.shape, bool)
    if valid is not None:
        _check_bitmap(valid, image.shape)
        allowed &= valid
    if protected is not None:
        _check_bitmap(protected, image.shape)
        allowed &= ~protected
    if (removed & ~allowed).any():
        raise ValueError(tr(_FILL))
    output = image.copy()
    if removed.any():
        known = allowed & ~removed
        if not known.any():
            raise ValueError(tr(_FILL))
        estimate = _interpolate(np.where(known, image, 0).astype(np.float32), known.astype(np.float32))
        output[removed] = np.rint(estimate[removed]).clip(0., np.iinfo(image.dtype).max)
    return output
