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


def _feret(hull, sx, sy):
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

        def cross(k):
            x, y = points[k]
            return dx * (y - ay) - dy * (x - ax)

        j = max(j, i + 1)
        while j + 1 < i + n and cross(j + 1) > cross(j):
            j += 1
        width = cross(j) * (sx * sy / math.hypot(dx * sx, dy * sy))
        narrowest = min(narrowest, width)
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
    return longest, narrowest, angle


def mask_metrics(mask, *, origin_xy=(0, 0), source_shape=None, pixel_size_xy_um=None,
                 image=None, manual_added=None) -> dict:
    """Measure native cells and optional unprocessed intensities without mutation.

    The caller verifies ownership and source identity before supplying the
    aligned arrays. Background padding may fall outside the source bounds.
    Unknown evidence stays null. A supplied all-false manual layer means that
    no mask additions were recorded. Both legacy predictors and labels are
    independent of these measurements.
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
    maximum, minimum, angle = _feret(hull, 1., 1.)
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
                  manual_added_px=np.count_nonzero(manual_added) if manual_added is not None else None)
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
        else:
            maximum, minimum, angle = _feret(hull, sx, sy)
        result.update(area_um2=area_um2, perimeter_um=perimeter_um,
                      feret_max_um=maximum, feret_min_um=minimum, feret_angle_um_deg=angle)
    if image is not None:
        values = image[mask]
        result.update(intensity_count=area, intensity_min=int(values.min()), intensity_max=int(values.max()),
                      intensity_mean=float(values.mean()), intensity_median=float(np.median(values)),
                      intensity_std=float(values.std(ddof=1)) if area > 1 else None,
                      intensity_sum=int(values.sum(dtype=np.uint64)))
    return result
