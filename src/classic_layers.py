"""Non-destructive classical segmentation on an original, native 2D grid."""
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np
from scipy import ndimage as ndi
from skimage import filters
from skimage.morphology import disk
from skimage.restoration import rolling_ball

from src.app_settings import PipelineCancelled
from src.classic_settings import CHOICES, CLASSIC_VERSION, DEFAULTS, LIMITS, MAX_PARTICLES, MAX_PIXELS


LOGIC = MappingProxyType(dict(intersection=np.logical_and, union=np.logical_or, xor=np.logical_xor,
                              difference=lambda a, b: a & ~b))


@dataclass(frozen=True)
class ClassicResult:
    """Each dense output uses the full input grid. IDs of retained objects start at 1."""
    params: dict
    summary: dict
    background: np.ndarray
    filtered: np.ndarray
    threshold: np.ndarray
    mask: np.ndarray
    labels: np.ndarray
    components: np.ndarray


def validate_params(params):
    """Accept partial parameter sets but reject unknown keys and coercion."""
    if not isinstance(params, Mapping) or set(params) - DEFAULTS.keys():
        raise ValueError('classic_parameters')
    p = {**DEFAULTS, **params}
    for key, value in p.items():
        if type(value) is not type(DEFAULTS[key]):
            raise ValueError('classic_parameters')
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError('classic_parameters')
        if key in LIMITS and not LIMITS[key][0] <= value <= LIMITS[key][1]:
            raise ValueError('classic_parameters')
    if p['low'] > p['high'] or 0 < p['max_area'] < p['min_area']:
        raise ValueError('classic_range')
    return p


def _check(cancelled):
    if cancelled and cancelled():
        raise PipelineCancelled()


def plan_region(params, shape, bbox=None):
    """Return half-open XY bounds with sufficient native context for local filters."""
    p = validate_params(params)
    h, w = shape
    x0, y0, x1, y1 = (0, 0, w, h) if bbox is None else bbox
    if (any(type(v) is not int for v in (x0, y0, x1, y1, w, h))
            or not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h)):
        raise ValueError('classic_region')
    # A one-pixel margin distinguishes a cropped ROI from the edge of the image.
    r = p['radius']
    bg = p['background']
    halo = {'none': 0, 'opening': 2*r, 'rolling_ball': r, 'paraboloid': r}[bg]
    if p['filter'] != 'none':
        halo += (4 if p['filter'] == 'gaussian' else 1) * p['filter_radius']
    halo = max(1, halo)
    left, top, right, bottom = max(0, x0-halo), max(0, y0-halo), min(w, x1+halo), min(h, y1+halo)
    size = (bottom-top) * (right-left)
    if (size > MAX_PIXELS or (bg in ('rolling_ball', 'opening') and size * (2*r+1)**2 > 200_000_000)
            or (bg == 'paraboloid' and size * (2*r+1) * 2 > 400_000_000)):
        raise ValueError('classic_limit')
    return left, top, right, bottom


def _condition(image, valid, region, p, cancelled):
    """Filter before restricting to the ROI. Never use zeroed padding as observed signal."""
    h, w = image.shape
    rows, cols = np.flatnonzero(region.any(axis=1)), np.flatnonzero(region.any(axis=0))
    bounds = (int(cols[0]), int(rows[0]), int(cols[-1]+1), int(rows[-1]+1))
    x, y, right, bottom = plan_region(p, (h, w), bounds)
    window = np.s_[y:bottom, x:right]
    data = image[window]
    if (p['background'] != 'none' or p['filter'] != 'none') and not valid.all():
        # Resolve nearest valid samples on the entire tile to avoid ROI-dependent seams.
        indices = ndi.distance_transform_edt(~valid, return_distances=False, return_indices=True)
        data = image[indices[0][window], indices[1][window]]
        del indices
    values = data.astype(np.float32)
    radius = p['radius']
    bg = np.zeros_like(values)
    if p['background'] == 'rolling_ball':
        bg = rolling_ball(values, radius=radius)
    elif p['background'] == 'paraboloid':
        # Finite separable lower envelope. Both offsets use the same intensity/px scale.
        structure = -np.arange(-radius, radius+1, dtype=float)**2 / (2 * radius)
        bg = ndi.grey_erosion(values, structure=structure[None, :], mode='reflect')
        bg = ndi.grey_erosion(bg, structure=structure[:, None], mode='reflect')
    elif p['background'] == 'opening':
        bg = ndi.grey_opening(values, footprint=disk(radius), mode='reflect')
    _check(cancelled)
    values -= bg
    r = p['filter_radius']
    if p['filter'] == 'gaussian':
        values = ndi.gaussian_filter(values, sigma=r, truncate=4, mode='reflect')
    elif p['filter'] != 'none':
        median = ndi.median_filter(values, size=2*r+1, mode='reflect')
        values = median if p['filter'] == 'median' else np.where(
            np.abs(values - median) > p['outlier_delta'], median, values)
    # Quantization is explicit and reproducible. Native counts preserve uint16 low bits.
    filtered = np.zeros_like(image)
    filtered[window] = np.rint(np.clip(values, 0, np.iinfo(image.dtype).max)).astype(image.dtype)
    background = np.zeros(image.shape, np.float32)
    background[window] = bg
    filtered[~region] = 0
    background[~region] = np.nan
    return filtered, background


def _threshold(filtered, region, p):
    samples = filtered[region]
    constant = bool(samples.min() == samples.max())
    if p['method'] == 'manual':
        selection = (filtered >= p['low']) & (filtered <= p['high'])
        cut = None
    elif constant:
        return np.zeros_like(region), None, True
    else:
        fn = {'otsu': filters.threshold_otsu, 'li': filters.threshold_li,
              'triangle': filters.threshold_triangle, 'yen': filters.threshold_yen}[p['method']]
        cut = float(fn(samples))
        if not np.isfinite(cut):
            raise ValueError('classic_threshold')
        selection = filtered > cut
    if p['polarity'] == 'dark':
        selection = ~selection
    return selection & region, cut, constant


def _morph(mask, region, p):
    method = p['morphology']
    if method == 'none':
        return mask
    if method == 'fill':
        # Both exterior pixels and unobserved islands can reach a cavity.
        outside = ndi.binary_propagation(~region, mask=~mask, border_value=1)
        return region & ~outside
    kernel = disk(p['morph_radius'])
    for step in {'erode': 'e', 'dilate': 'd', 'open': 'ed', 'close': 'de'}[method]:
        operation = ndi.binary_erosion if step == 'e' else ndi.binary_dilation
        mask = operation(mask, structure=kernel) & region
    return mask


def _edges(valid, roi, source_shape, origin):
    """Source frame, user ROI boundary and technical seam are independent flags."""
    h, w = valid.shape
    height, width = source_shape
    x, y = origin
    source = np.zeros_like(valid)
    seam = ndi.binary_dilation(~valid, structure=np.ones((3, 3)))
    for line, at_edge in ((0, y == 0), (-1, y+h == height)):
        (source if at_edge else seam)[line] = True
    for col, at_edge in ((0, x == 0), (-1, x+w == width)):
        (source if at_edge else seam)[:, col] = True
    return source, ndi.binary_dilation(~roi, structure=np.ones((3, 3))), seam


def _components(image, mask, valid, roi, shape, origin, p):
    labels, count = ndi.label(mask, structure=np.ones((3, 3)))
    if count > MAX_PARTICLES:
        raise ValueError('classic_particles')
    data = np.zeros(count + 1, dtype=[
        ('candidate_id', 'i4'), ('instance_id', 'i4'), ('area_px', 'i4'), ('perimeter_px', 'i4'),
        ('circularity', 'f8'), ('sum_raw', 'i8'), ('mean_raw', 'f8'), ('source_edge', '?'),
        ('roi_edge', '?'), ('seam', '?'), ('reject_area', '?'), ('reject_circularity', '?'),
        ('reject_edge', '?'),
    ])
    data['candidate_id'] = np.arange(count + 1)
    area = data['area_px']
    area[:] = np.bincount(labels.ravel(), minlength=count+1)
    data['sum_raw'] = np.bincount(labels.ravel(), weights=image.ravel(), minlength=count+1)
    data['mean_raw'][1:] = data['sum_raw'][1:] / area[1:]
    # Four exposed pixel sides per isolated pixel. Adjacent foreground pairs remove two.
    perimeter = data['perimeter_px']
    perimeter[:] = 4*area
    for first, second in ((labels[:-1], labels[1:]), (labels[:, :-1], labels[:, 1:])):
        shared = first[(first != 0) & (first == second)]
        perimeter[:] -= 2*np.bincount(shared, minlength=count+1)
    data['circularity'][1:] = 4*np.pi*area[1:] / (perimeter[1:].astype(float)**2)
    for key, edge in zip(('source_edge', 'roi_edge', 'seam'), _edges(valid, roi, shape, origin)):
        data[key][labels[edge]] = True
    data['reject_area'] = (area < p['min_area']) | (area > (p['max_area'] or MAX_PIXELS))
    data['reject_circularity'] = data['circularity'] < p['min_circularity']/100
    data['reject_edge'] = (data['source_edge'] & p['exclude_source']) | (data['roi_edge'] & p['exclude_roi'])
    keep = ~(data['reject_area'] | data['reject_circularity'] | data['reject_edge'])
    keep[0] = False
    data['instance_id'][keep] = np.arange(1, 1 + np.count_nonzero(keep))
    return data['instance_id'][labels], data[1:]


def run_classic(image, params, *, roi=None, valid=None, source_shape=None, origin=(0, 0),
                binary=None, reference=None, operation=None, cancelled=None):
    """Create draft layers without changing measured masks, labels or source pixels.

    A binary input replaces thresholding. Logical operations use A (reference) as
    the left operand and B (the new draft) as the right operand before morphology.
    """
    p = validate_params(params)
    _check(cancelled)
    if (not isinstance(image, np.ndarray) or image.ndim != 2 or not image.size
            or image.dtype not in (np.uint8, np.uint16)):
        raise ValueError('classic_image')
    if image.size > MAX_PIXELS:
        raise ValueError('classic_limit')
    h, w = image.shape
    shape = image.shape if source_shape is None else source_shape
    x, y = origin
    if (len(shape) != 2 or any(type(v) is not int for v in (*shape, x, y))
            or not (0 <= x <= shape[1]-w and 0 <= y <= shape[0]-h)):
        raise ValueError('classic_region')
    for layer in (roi, valid, binary, reference):
        if layer is not None and (not isinstance(layer, np.ndarray) or layer.shape != image.shape
                                  or layer.dtype != bool):
            raise ValueError('classic_image')
    if (operation is None) != (reference is None) or (operation is not None and operation not in LOGIC):
        raise ValueError('classic_parameters')
    valid = np.ones_like(image, bool) if valid is None else valid
    roi = np.ones_like(valid) if roi is None else roi
    region = roi & valid
    if not region.any():
        raise ValueError('classic_region')
    if binary is None:
        filtered, background = _condition(image, valid, region, p, cancelled)
        threshold, cut, constant = _threshold(filtered, region, p)
    else:
        filtered = np.where(region, image, 0)
        background = np.where(region, np.float32(0), np.float32(np.nan))
        threshold, cut, constant = binary & region, None, False
    _check(cancelled)
    draft = threshold if reference is None else LOGIC[operation](reference, threshold) & region
    edited = _morph(draft, region, p)
    _check(cancelled)
    labels, components = _components(image, edited, valid, roi, shape, origin, p)
    _check(cancelled)
    mask = labels != 0
    area = int(mask.sum())
    n = int(region.sum())
    summary = dict(
        version=CLASSIC_VERSION, dtype=image.dtype.name, source_shape=list(shape), origin=list(origin),
        shape=[h, w], cutoff=cut, constant=constant, binary_input=binary is not None, operation=operation,
        valid_roi_px=n, threshold_px=int(threshold.sum()), before_morph_px=int(draft.sum()),
        after_morph_px=int(edited.sum()), area_px=area, coverage=area/n, candidates=len(components),
        kept=int(labels.max()), excluded_edge=int(components['reject_edge'].sum()),
        source_edge=int(components['source_edge'].sum()), roi_edge=int(components['roi_edge'].sum()),
        seam=int(components['seam'].sum()), connectivity=8, holes_connectivity=4,
        histogram='native_integer_counts_including_zero', quantization='nearest_even',
        local_boundary='nearest_valid_then_reflect_except_rolling_ball_truncated',
        binary_boundary='outside_region_false', perimeter='exposed_cell_sides_including_holes',
    )
    return ClassicResult(p, summary, background, filtered, threshold, mask, labels, components)
