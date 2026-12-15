"""Simple polygon validation and half-open scan conversion in native coordinates."""

from collections import defaultdict

import numpy as np

from src.app_settings import PipelineCancelled
from src.contour_messages import message


def _integer_grid(points):
    """Lift binary64 vertices and pixel centres to one exact dyadic integer grid."""
    ratios = [float(value).as_integer_ratio() for value in points.flat]
    scale = max(2, max(q for _, q in ratios))  # All divisors are powers of two.
    values = iter(n * (scale // q) for n, q in ratios)
    return list(zip(values, values)), scale


def _orientation(a, b, c):
    return (b[0]-a[0]) * (c[1]-a[1]) - (b[1]-a[1]) * (c[0]-a[0])


def _check_intersections(ring):
    """Sweep edge boxes in X. Disallow touching as well as proper crossings."""
    edges = []
    for i, a in enumerate(ring):
        b = ring[(i+1) % len(ring)]
        edges.append((min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), i, a, b))
    active = []
    for edge in sorted(edges):
        xmin, _, ymin, ymax, i, a, b = edge
        active = [other for other in active if other[1] >= xmin]
        for _, _, low, high, j, c, d in active:
            if high < ymin or low > ymax or abs(i-j) in (1, len(ring)-1):
                continue
            if (_orientation(a, b, c) * _orientation(a, b, d) <= 0 and
                    _orientation(c, d, a) * _orientation(c, d, b) <= 0):
                raise ValueError(message('Polygon edges {i} and {j} cross or touch. Check the vertex order.',
                                         i=i+1, j=j+1))
        active.append(edge)


def validate_polygon(points):
    """Validate a simple ring before rounding. Remove one explicit closing vertex."""
    coords = np.asarray(points, dtype=float)
    if coords.ndim != 2 or coords.shape[1] != 2 or not np.isfinite(coords).all():
        raise ValueError(message('Expected finite polygon coordinates in XY pairs.'))
    if len(coords) and np.array_equal(coords[0], coords[-1]):
        coords = coords[:-1]
    if len(coords) < 3:
        raise ValueError(message('A polygon needs at least three distinct vertices.'))
    ring, _ = _integer_grid(coords)
    if len(set(ring)) != len(ring):
        raise ValueError(message('Repeated polygon vertex. Remove duplicates before importing.'))
    for i, middle in enumerate(ring):
        a, b = ring[i-1], ring[(i+1) % len(ring)]
        if not _orientation(a, middle, b) and not min(a, b) < middle < max(a, b):
            raise ValueError(message('Overlapping or reversed polygon edges at vertex {i}.', i=i+1))
    _check_intersections(ring)
    if not sum(_orientation(ring[0], ring[i-1], ring[i]) for i in range(2, len(ring))):
        raise ValueError(message('The polygon has zero area.'))
    return coords


def polygon_key(points):
    """Ignore start, winding and redundant straight-through vertices of a valid ring."""
    ring, _ = _integer_grid(points)
    vertices = [tuple(points[i]) for i, v in enumerate(ring)
                if _orientation(ring[i-1], v, ring[(i+1) % len(ring)])]
    pos = vertices.index(min(vertices))
    ordered = vertices[pos:] + vertices[:pos]
    if ordered[-1] < ordered[1]:
        ordered[1:] = ordered[:0:-1]
    return tuple(ordered)


def check_cancelled(cancelled):
    if cancelled is not None and cancelled():
        raise PipelineCancelled('Operation cancelled')


def _first_cell(numerator, denominator):
    """Smallest integer i with i + 1/2 >= numerator / denominator."""
    return -((denominator - 2*numerator) // (2*denominator))


def edge_mask(points, shape, *, origin=(0, 0), cancelled=None):
    """Fill a validated ring at pixel centres in the requested native XY window.

    Active edges span [top,bottom). At each row the sorted crossing pairs span
    [left,right). Integer arithmetic makes a shared edge independent of winding.
    """
    check_cancelled(cancelled)
    mask = np.zeros(shape, dtype=bool)
    height, width = mask.shape
    left, top = map(int, origin)
    ring, scale = _integer_grid(np.asarray(points, dtype=float))
    starts = defaultdict(list)
    last = top
    for i, a in enumerate(ring):
        b = ring[(i+1) % len(ring)]
        (x0, y0), (x1, y1) = (a, b) if a[1] < b[1] else (b, a)
        start = max(top, _first_cell(y0, scale))
        end = min(top+height, _first_cell(y1, scale))
        if start >= end:
            continue
        dy, dx = y1-y0, x1-x0
        # x = (x0 * dy + (y - y0) * dx) / (scale * dy), y on the integer grid.
        starts[start].append((end, x0*dy-y0*dx, dx, scale*dy))
        last = max(last, end)

    active = []
    for row in range(min(starts, default=last), last):
        if (row-top) % 64 == 0:
            check_cancelled(cancelled)
        active = [item for item in active if item[0] > row]
        active.extend(starts.get(row, ()))
        y = row*scale + scale//2
        stops = sorted(_first_cell(offset + y*dx, den) for _, offset, dx, den in active)
        for i in range(0, len(stops), 2):
            lo, hi = max(left, stops[i]), min(left+width, stops[i+1])
            if lo < hi:
                mask[row-top, lo-left:hi-left] = True
    return mask
