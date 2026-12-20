"""Read-only measurements of an exact 2D mask in the original source grid.

Perimeter follows whole cell edges. For digitized disks it approaches 8R,
so circularity approaches pi²/16. Its value depends on grid orientation.
"""
import math
from numbers import Integral, Real

import cv2
import numpy as np
from scipy import ndimage


# Stable machine-readable definitions for exported manifests. Cell corners
# lie half a pixel from integer pixel centres in each direction.
_METHODS = {
    'area_px2': ('px²', 'foreground_pixel_count'),
    'area_um2': ('µm²', 'area_px2 * sx * sy'),
    'perimeter_px': ('px', 'exposed_cell_sides_including_holes'),
    'perimeter_um': ('µm', 'exposed_horizontal_sides * sx + exposed_vertical_sides * sy'),
    'centroid_x': ('px', 'mean_source_x_zero_based_integer_pixel_centres'),
    'centroid_y': ('px', 'mean_source_y_zero_based_integer_pixel_centres'),
    'bbox_x': ('px', 'first_occupied_source_column_zero_based'),
    'bbox_y': ('px', 'first_occupied_source_row_zero_based'),
    'bbox_width': ('px', 'last_occupied_column - first_occupied_column + 1'),
    'bbox_height': ('px', 'last_occupied_row - first_occupied_row + 1'),
    'feret_max_px': ('px', 'diameter_of_cell_corner_convex_hull'),
    'feret_min_px': ('px', 'minimum_support_width_of_cell_corner_convex_hull'),
    'feret_angle_deg': ('deg', 'max_feret_angle_y_up_mod_180_null_if_tied_rtol_1e-12'),
    'feret_max_um': ('µm', 'diameter_of_xy_scaled_cell_corner_convex_hull'),
    'feret_min_um': ('µm', 'minimum_support_width_of_xy_scaled_cell_corner_convex_hull'),
    'feret_angle_um_deg': ('deg', 'xy_scaled_max_feret_angle_y_up_mod_180_null_if_tied_rtol_1e-12'),
    'circularity': ('1', 'min(1, 4 * pi * area_px2 / perimeter_px^2)'),
    'components': ('count', 'foreground_components_8_connected'),
    'holes': ('count', 'enclosed_background_components_4_connected'),
    'touches_source_edge': ('bool', 'foreground_on_first_or_last_source_row_or_column'),
    'manual_added_px': ('px', 'count_manual_foreground_additions'),
    'intensity_count': ('count', 'source_foreground_sample_count_including_zeros'),
    'intensity_min': ('DN', 'minimum_source_sample'),
    'intensity_max': ('DN', 'maximum_source_sample'),
    'intensity_mean': ('DN', 'arithmetic_mean_of_source_samples'),
    'intensity_median': ('DN', 'median_of_source_samples'),
    'intensity_std': ('DN', 'sample_standard_deviation_ddof_1_null_for_single_sample'),
    'intensity_sum': ('DN', 'sum_of_source_samples'),
    'manual_added_fraction': ('1', 'manual_added_px / area_px2_null_if_manual_layer_unknown'),
    'ellipse_major_px': ('px', 'equal_area_ellipse_major_diameter_from_whole_cell_covariance_ratio'),
    'ellipse_minor_px': ('px', 'equal_area_ellipse_minor_diameter_from_whole_cell_covariance_ratio'),
    'ellipse_angle_deg': ('deg', 'major_axis_angle_y_up_mod_180_null_if_isotropic_rtol_1e-12'),
    'roundness': ('1', '4 * area_px2 / (pi * ellipse_major_px^2)'),
    'ellipse_major_um': ('µm', 'equal_area_ellipse_major_diameter_from_xy_scaled_whole_cell_covariance_ratio'),
    'ellipse_minor_um': ('µm', 'equal_area_ellipse_minor_diameter_from_xy_scaled_whole_cell_covariance_ratio'),
    'ellipse_angle_um_deg': ('deg', 'xy_scaled_major_axis_angle_y_up_mod_180_null_if_isotropic_rtol_1e-12'),
    'intensity_center_x': ('px', 'source_x_pixel_centres_weighted_by_raw_DN_null_if_sum_zero'),
    'intensity_center_y': ('px', 'source_y_pixel_centres_weighted_by_raw_DN_null_if_sum_zero'),
    'intensity_mode': ('DN', 'smallest_raw_DN_at_maximum_frequency'),
    'intensity_skewness': ('1', 'population_central_moment_3 / moment_2^1.5_null_if_constant'),
    'intensity_excess': ('1', 'population_central_moment_4 / moment_2^2 - 3_null_if_constant'),
}
METHODS = {key: dict(unit=unit, method=method) for key, (unit, method) in _METHODS.items()}
METRIC_FIELDS = tuple(METHODS)
INTENSITY_FIELDS = tuple(key for key in METRIC_FIELDS if key.startswith('intensity_'))


def _pair(values, kind, name):
    if not isinstance(values, (tuple, list, np.ndarray)):
        raise ValueError(name)
    try:
        a, b = values
    except (ValueError, TypeError) as error:
        raise ValueError(name) from error
    if any(isinstance(v, bool) or not isinstance(v, kind) for v in (a, b)):
        raise ValueError(name)
    return a, b


def _cell_hull(mask):
    """Only the outermost cells of each occupied row can contribute vertices."""
    # Work across the shorter axis to bound the number of candidate corners.
    transpose = mask.shape[0] > mask.shape[1]
    rows = mask.T if transpose else mask
    y = np.flatnonzero(rows.any(axis=1))
    left = rows.argmax(axis=1)[y]
    right = rows.shape[1] - rows[:, ::-1].argmax(axis=1)[y]
    # Translating every cell by (+0.5, +0.5) makes all corners integral
    # without changing distances, supporting widths or angles.
    points = np.column_stack((np.r_[left, right, left, right], np.r_[y, y, y + 1, y + 1]))
    if transpose:
        points = points[:, ::-1]
    hull = cv2.convexHull(np.ascontiguousarray(points, dtype=np.int32), clockwise=False)
    return hull.reshape(-1, 2).tolist()


def _feret(hull, sx, sy, overlay=None):
    """Rotate calipers once around a counterclockwise convex polygon.

    Positive X/Y scaling multiplies every signed triangle area by sx*sy.
    Compare areas as exact grid integers and scale distances independently.
    A parallel opposite edge contributes both of its endpoints.
    """
    n = len(hull)
    points = hull + hull
    j = 1
    narrowest = math.inf
    diameters = {}
    for i in range(n):
        ax, ay = points[i]
        dx, dy = points[i + 1][0] - ax, points[i + 1][1] - ay

        def cross(k, ax=ax, ay=ay, dx=dx, dy=dy):
            x, y = points[k]
            return dx * (y - ay) - dy * (x - ax)

        j = max(j, i + 1)
        while j + 1 < i + n and cross(j + 1) > cross(j):
            j += 1
        width = cross(j) * (sx * sy / math.hypot(dx * sx, dy * sy))
        if width < narrowest:
            narrowest = width
            if overlay is not None:
                # The overlay lives on the unscaled, tight cell-corner grid.
                # Its two parallel supports bound the entire convex hull.
                support = (ax, ay), (dx, dy), points[j]
        opposite = (j, j + 1) if cross(j + 1) == cross(j) else (j,)
        for a in (i, i + 1):
            for b in opposite:
                u, v = sorted((a % n, b % n))
                x, y = hull[u]
                xx, yy = hull[v]
                diameters[u, v] = math.hypot((xx - x) * sx, (yy - y) * sy)
    longest = max(diameters.values())
    ties = [pair for pair, d in diameters.items() if math.isclose(d, longest, rel_tol=1e-12)]
    angle = None
    if len(ties) == 1:
        u, v = ties[0]
        x, y = hull[u]
        xx, yy = hull[v]
        angle = math.degrees(math.atan2((y - yy) * sy, (xx - x) * sx)) % 180
    if overlay is not None:
        (ax, ay), (dx, dy), tip = support
        norm = math.hypot(dx, dy)
        ux, uy = dx / norm, dy / norm
        along = [(x - ax) * ux + (y - ay) * uy for x, y in hull]
        base = [[ax + t * ux, ay + t * uy] for t in (min(along), max(along))]
        shift = -uy * narrowest, ux * narrowest
        far = [[x + shift[0], y + shift[1]] for x, y in base]
        foot = [tip[0] - shift[0], tip[1] - shift[1]]
        overlay.update(maximum=[hull[k] for k in ties[0]], minimum=[foot, tip],
                       supports=[base, far], tied=len(ties) != 1)
    return longest, narrowest, angle


def _cell_covariance(cells, area):
    """Each uniformly filled unit cell adds 1/12 variance on each axis."""
    moment = cv2.moments(cells.view(np.uint8), binaryImage=True)
    # Raw grid moments are integral. Cancelling before division keeps a
    # symmetric horizontal object at zero even if 1/area is inexact.
    mixed = int(moment['m11']) * area - int(moment['m10']) * int(moment['m01'])
    return (moment['mu20'] / area + 1 / 12, moment['mu02'] / area + 1 / 12,
            mixed / area**2)


def _ellipse(covariance, area, sx=1., sy=1.):
    """Match area and principal moment ratio without changing classifier axes."""
    xx, yy, xy = covariance
    scale = max(sx, sy)
    dx, dy = sx / scale, sy / scale
    a, b, c = xx * dx**2, yy * dy**2, xy * dx * dy
    separation = math.hypot(a - b, 2 * c)
    largest = (a + b + separation) / 2
    # Use the determinant for nearly collinear masks, avoiding cancellation.
    ratio = math.sqrt(xx * yy - xy**2) * dx * dy / largest
    if ratio <= 0:
        raise ValueError('pixel_size_xy_um')
    angle = None
    if separation > 1e-12 * largest:
        angle = math.degrees(math.atan2(-2 * c, a - b)) / 2 % 180
        if angle == 180:  # A negative sub-ulp angle can round up during modulo.
            angle = 0.
    else:
        ratio = 1.
    diameter = 2 * math.sqrt(area / math.pi)
    return diameter / math.sqrt(ratio), diameter * math.sqrt(ratio), angle, ratio


def _signal_moments(values, mean):
    """Bound temporary allocations by accumulating the exact integer histogram."""
    if values.size <= 2048 and values.itemsize == 2:
        # Sparse high-bit-depth crops often use only a handful of the 65,536 bins.
        occupied, counts = np.unique(values, return_counts=True)
    else:
        block = 1 << 20
        histogram = np.bincount(values[:block], minlength=int(values.max()) + 1)
        for start in range(block, values.size, block):
            bins = np.bincount(values[start:start + block])
            histogram[:len(bins)] += bins
        occupied = np.flatnonzero(histogram)
        counts = histogram[occupied]
    mode = int(occupied[counts.argmax()])
    if len(occupied) == 1:
        return mode, None, None
    weights = counts / values.size
    delta = occupied - mean
    z = delta / math.sqrt(float(np.sum(weights * delta**2)))
    squared = z * z
    weighted = weights * squared
    return mode, float(np.sum(weighted * z)), float(np.sum(weighted * squared)) - 3


def mask_metrics(mask, *, origin_xy=(0, 0), source_shape=None, pixel_size_xy_um=None,
                 image=None, manual_added=None, feret_overlay=None) -> dict:
    """Measure native cells and optional unprocessed intensities without mutation.

    The caller verifies ownership and source identity before supplying the
    aligned arrays. Background padding may fall outside the source bounds.
    Unknown evidence stays null. A supplied all-false manual layer means that
    no mask additions were recorded. Both legacy predictors and labels are
    independent of these measurements. Pass an empty dict as feret_overlay to
    capture the calipers at measurement time for a later read-only preview.
    """
    if not isinstance(mask, np.ndarray) or mask.ndim != 2 or mask.dtype != np.bool_ or not mask.any():
        raise ValueError('mask')
    if image is not None and (not isinstance(image, np.ndarray) or image.shape != mask.shape
                              or image.dtype.kind != 'u' or image.dtype.itemsize not in (1, 2)):
        raise ValueError('image')
    if manual_added is not None and (not isinstance(manual_added, np.ndarray)
                                     or manual_added.shape != mask.shape or manual_added.dtype != np.bool_
                                     or np.any(manual_added & ~mask)):
        raise ValueError('manual_added')

    ox, oy = map(int, _pair(origin_xy, Integral, 'origin_xy'))
    columns = np.count_nonzero(mask, axis=0)
    rows = np.count_nonzero(mask, axis=1)
    xs, ys = np.flatnonzero(columns), np.flatnonzero(rows)
    left, right = ox + int(xs[0]), ox + int(xs[-1])
    top, bottom = oy + int(ys[0]), oy + int(ys[-1])
    if min(left, top) < 0:
        raise ValueError('origin_xy')
    edge = None
    if source_shape is not None:
        height, width = map(int, _pair(source_shape, Integral, 'source_shape'))
        if right >= width or bottom >= height:
            raise ValueError('source_shape')
        edge = left == 0 or top == 0 or right == width - 1 or bottom == height - 1

    area = int(rows.sum())
    # Each shared side was counted twice in the sum of individual cell edges.
    cells = mask[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
    horizontal = 2 * (area - np.count_nonzero(cells[:-1] & cells[1:]))
    vertical = 2 * (area - np.count_nonzero(cells[:, :-1] & cells[:, 1:]))
    perimeter = horizontal + vertical
    hull = _cell_hull(cells)
    maximum, minimum, angle = _feret(hull, 1., 1., feret_overlay)
    covariance = _cell_covariance(cells, area)
    major, minor, orientation, roundness = _ellipse(covariance, area)
    added = np.count_nonzero(manual_added) if manual_added is not None else None
    components = ndimage.label(cells, structure=np.ones((3, 3), bool))[1]
    # One background component connects all pixels outside the mask bounds.
    holes = ndimage.label(np.pad(~cells, 1, constant_values=True))[1] - 1
    result = dict.fromkeys(METRIC_FIELDS)
    result.update(area_px2=area, perimeter_px=perimeter,
                  centroid_x=ox + float(xs @ columns[xs]) / area,
                  centroid_y=oy + float(ys @ rows[ys]) / area,
                  bbox_x=left, bbox_y=top, bbox_width=right - left + 1, bbox_height=bottom - top + 1,
                  feret_max_px=maximum, feret_min_px=minimum, feret_angle_deg=angle,
                  circularity=min(1., 4 * math.pi * area / perimeter**2),
                  components=components, holes=holes, touches_source_edge=edge,
                  manual_added_px=added, manual_added_fraction=added / area if added is not None else None,
                  ellipse_major_px=major, ellipse_minor_px=minor,
                  ellipse_angle_deg=orientation, roundness=roundness)
    if pixel_size_xy_um is not None:
        try:
            sx, sy = map(float, _pair(pixel_size_xy_um, Real, 'pixel_size_xy_um'))
        except OverflowError as error:
            raise ValueError('pixel_size_xy_um') from error
        area_um2 = area * (sx * sy)
        perimeter_um = horizontal * sx + vertical * sy
        if not (sx > 0 and sy > 0 and 0 < area_um2 < math.inf and 0 < perimeter_um < math.inf):
            raise ValueError('pixel_size_xy_um')
        if sx == sy:
            maximum, minimum = maximum * sx, minimum * sx
            major, minor = major * sx, minor * sx
        else:
            maximum, minimum, angle = _feret(hull, sx, sy)
            major, minor, orientation, _ = _ellipse(covariance, area_um2, sx, sy)
        result.update(area_um2=area_um2, perimeter_um=perimeter_um,
                      feret_max_um=maximum, feret_min_um=minimum, feret_angle_um_deg=angle,
                      ellipse_major_um=major, ellipse_minor_um=minor, ellipse_angle_um_deg=orientation)
    if image is not None:
        values = image[mask]
        total = int(values.sum(dtype=np.uint64))
        mean = float(values.mean())
        mode, skewness, excess = _signal_moments(values, mean)
        if total:
            wx = image.sum(axis=0, where=mask, dtype=np.float64)
            wy = image.sum(axis=1, where=mask, dtype=np.float64)
            result.update(intensity_center_x=ox + float(np.sum(xs * wx[xs])) / total,
                          intensity_center_y=oy + float(np.sum(ys * wy[ys])) / total)
        result.update(intensity_count=area, intensity_min=int(values.min()), intensity_max=int(values.max()),
                      intensity_mean=mean, intensity_median=float(np.median(values)),
                      intensity_std=float(values.std(ddof=1)) if area > 1 else None,
                      intensity_sum=total, intensity_mode=mode,
                      intensity_skewness=skewness, intensity_excess=excess)
    return result
