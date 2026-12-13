"""Auditable 2D skeleton graphs and editable centreline proposals.

Coordinates are local XY pixel centres, starting at (0, 0). A graph branch
follows raw, adjacent skeleton pixels. Its length excludes travel inside
merged nodes. The optional axis is a separate estimate for manual review.
"""
import math
from numbers import Real

import cv2
import numpy as np
from scipy import ndimage
from skimage.morphology import skeletonize

from .default_settings import FIBER_DEFAULTS
from .fiber_sections import validate_axis


MAX_MASK_PIXELS = FIBER_DEFAULTS['max_crop_pixels']
MAX_SKELETON_PIXELS = FIBER_DEFAULTS['max_skeleton_pixels']
MAX_NODES = MAX_AXIS_POINTS = FIBER_DEFAULTS['max_vertices']
_EIGHT = np.ones((3, 3), bool)


def _scale(pair):
    if pair is None:
        return None
    try:
        sx, sy = pair
        if any(isinstance(v, bool) or not isinstance(v, Real) or not 0 < v < math.inf for v in (sx, sy)):
            raise ValueError('Invalid pixel sizes')
        return float(sx), float(sy)
    except (ValueError, TypeError, OverflowError) as error:
        raise ValueError('Expected positive finite X and Y pixel sizes') from error


def _skeleton(mask, labels, components):
    # Avoid erasing short, already thin arms. The connectivity test below
    # handles right-angle turns without adding a diagonal shortcut.
    full = mask[1:, 1:] & mask[1:, :-1] & mask[:-1, 1:] & mask[:-1, :-1]
    if not full.any():
        return mask
    # Lee thinning takes repeated passes. Bound the work on compact blobs,
    # independently of the number of pixels ultimately left on the skeleton.
    if mask.size > 100_000:
        depth = int(ndimage.distance_transform_cdt(np.pad(mask, 1), metric='chessboard').max())
        if depth * mask.size > 128_000_000:
            raise ValueError('Mask exceeds the thinning budget')
    if components == 1:
        return skeletonize(mask, method='lee')
    # A thick component elsewhere must not change an isolated thin drawing.
    thick = np.zeros(components + 1, bool)
    thick[labels[1:, 1:][full]] = True
    selected = thick[labels]
    return skeletonize(selected, method='lee') | (mask & ~selected)


def _adjacency(skeleton):
    """Keep diagonal links only where no intermediate side pixel exists."""
    size = int(skeleton.sum())
    if not 0 < size <= MAX_SKELETON_PIXELS:
        raise ValueError('Empty or oversized skeleton')
    grid = np.pad(skeleton, 1)
    w = grid.shape[1]
    cells = grid.ravel()
    edges = {}
    for p in np.flatnonzero(cells).tolist():
        near = [p + d for d in (-w, -1, 1, w) if cells[p + d]]
        for dy in (-w, w):
            for dx in (-1, 1):
                if cells[p + dy + dx] and not (cells[p + dy] or cells[p + dx]):
                    near.append(p + dy + dx)
        edges[p] = sorted(near)
    return edges, w


def _edge(a, b):
    return (a, b) if a < b else (b, a)


def _graph(skeleton, scale):
    edges, stride = _adjacency(skeleton)
    nodes, branches, owner, used = [], [], {}, set()
    # An even-sized diagonal crossing can leave a filled 2x2 square of
    # junction pixels after thinning. Its four sides do not enclose a hole.
    # Remove one distinct bottom edge per filled face before contraction.
    # The other three sides keep it connected, recursively via the row above.
    for p in edges:
        if all(len(edges.get(q, ())) >= 3 for q in (p, p + 1, p - stride, p - stride + 1)):
            used.add((p, p + 1))

    def xy(index):
        y, x = divmod(index, stride)
        return [x - 1, y - 1]

    def add_node(seed, kind):
        if len(nodes) >= MAX_NODES:
            raise ValueError('Too many graph nodes')
        index = len(nodes) + 1
        group = [seed]
        owner[seed] = index
        if kind == 'junction':
            # Contract a spanning tree, not all edges of the cluster. A
            # residual edge in a cyclic junction survives as a self-loop.
            for a in group:
                for b in edges[a]:
                    if b not in owner and len(edges[b]) >= 3 and _edge(a, b) not in used:
                        used.add(_edge(a, b))
                        group.append(b)
                        owner[b] = index
        pixels = [xy(i) for i in sorted(group)]
        x, y = (sum(coords) / len(pixels) for coords in zip(*pixels))
        nodes.append(dict(id=index, x=x, y=y, kind=kind, pixels=pixels, degree=0))

    for p, adjacent in edges.items():
        if p not in owner and len(adjacent) != 2:
            add_node(p, 'junction' if len(adjacent) >= 3 else 'endpoint' if adjacent else 'isolated')

    def trace(a, b):
        start = owner[a]
        points = [xy(a)]
        while True:
            used.add(_edge(a, b))
            points.append(xy(b))
            if b in owner:
                break
            first, second = edges[b]
            a, b = b, first if first != a else second
        end = owner[b]
        nodes[start-1]['degree'] += 1
        nodes[end-1]['degree'] += 1
        steps = np.abs(np.diff(points, axis=0)).sum(axis=0)
        diagonal = int(steps.sum()) - (len(points) - 1)
        horizontal, vertical = int(steps[0]) - diagonal, int(steps[1]) - diagonal
        length = horizontal + vertical + diagonal * math.sqrt(2.)
        um = None
        if scale:
            sx, sy = scale
            um = horizontal * sx + vertical * sy
            if diagonal:
                um += diagonal * math.hypot(sx, sy)
            if not math.isfinite(um):
                raise ValueError('Physical length out of range')
        branches.append(dict(id=len(branches) + 1, start=start, end=end, points=points,
                             length_px=length, length_um=um))

    for p in sorted(owner):
        for q in edges[p]:
            if _edge(p, q) not in used:
                trace(p, q)
    # A pure loop has no pixels of degree other than two. Introduce exactly
    # one deterministic anchor at its first row-major pixel and close the path.
    for p, adjacent in edges.items():
        if adjacent and _edge(p, adjacent[0]) not in used:
            add_node(p, 'cycle')
            trace(p, adjacent[0])
    return nodes, branches


def _inside(mask, points):
    """Use the section sampler's continuous-path and simplicity checks."""
    try:
        validate_axis(mask, points)
    except ValueError:
        return False
    return True


def _tip(mask, end, direction):
    """Extend a tangent through contiguous cells to the last centre projection."""
    norm = math.hypot(*direction)
    if not norm:
        return end
    dx, dy = direction / norm
    x, y = end
    u, v = math.floor(x + .5), math.floor(y + .5)
    # Grid traversal stops at the first exit, including at a crop boundary.
    h, w = mask.shape
    last = None
    while 0 <= u < w and 0 <= v < h and mask[v, u]:
        last = (u, v)
        tx = (u + math.copysign(.5, dx) - x) / dx if dx else math.inf
        ty = (v + math.copysign(.5, dy) - y) / dy if dy else math.inf
        if math.isclose(tx, ty, abs_tol=1e-10, rel_tol=0.):
            a, b = u + (1 if dx > 0 else -1), v + (1 if dy > 0 else -1)
            # Two terminal side cells can be met simultaneously at their
            # common corner. Their midpoint avoids bias towards either side.
            if 0 <= a < w and 0 <= b < h and mask[v, a] and mask[b, u] and not mask[b, a]:
                return np.array([(a + u) * .5, (b + v) * .5])
        if tx <= ty:
            u += 1 if dx > 0 else -1
        if ty <= tx:
            v += 1 if dy > 0 else -1
    if last is None:
        return end
    u, v = last
    t = (u - x) * dx + (v - y) * dy
    result = np.array((x + t * dx, y + t * dy))
    if not 0 <= result[0] <= w - 1 or not 0 <= result[1] <= h - 1 or np.max(np.abs(result - last)) > .5:
        return np.asarray(last, float)
    return result


def _axis(mask, branch):
    """Smooth digitization steps, centre the path and correct inset endpoints."""
    points = branch['points']
    raw = np.asarray(points, dtype=float)
    width = mask.sum() / (branch['length_px'] + 1.)
    sigma = min(4., max(1.25, width / 4))
    centre = ndimage.gaussian_filter1d(raw, sigma, axis=0, mode='nearest')
    tangent = np.gradient(centre, axis=0)
    normal = np.column_stack((-tangent[:, 1], tangent[:, 0]))
    normal /= np.maximum(np.hypot(*normal.T), 1e-12)[:, None]
    # Estimate offsets from opposite sides locally. Distances are for axis
    # placement only and never exported as a physical diameter measurement.
    height, cols = mask.shape
    reach = min(256, math.ceil(width * 1.5) + 1)
    # Midstep sampling avoids a directional bias on half-integer edges.
    offsets = np.arange(.125, reach, .25)
    for i in range(0, len(raw), 256):
        s = slice(i, i + 256)
        exits = []
        for sign in (-1, 1):
            x, y = (raw[s, None, :] + normal[s, None, :] * (offsets * sign)[:, None]).transpose(2, 0, 1)
            x, y = np.floor(x + .5).astype(int), np.floor(y + .5).astype(int)
            valid = (x >= 0) & (x < cols) & (y >= 0) & (y < height)
            valid[valid] = mask[y[valid], x[valid]]
            exits.append(np.where(valid.all(axis=1), np.nan, (~valid).argmax(axis=1) * .25))
        shift = np.nan_to_num((exits[1] - exits[0]) / 2)
        centre[s] = raw[s] + normal[s] * shift[:, None]
    centre = ndimage.gaussian_filter1d(centre, sigma, axis=0, mode='nearest')
    span = min(len(centre) - 1, max(3, math.ceil(2 * sigma)))
    first = _tip(mask, centre[0], centre[0] - centre[span])
    last = _tip(mask, centre[-1], centre[-1] - centre[-1-span])
    centre[0], centre[-1] = first, last
    # A subpixel simplification makes long straight sections easy to edit.
    # No approximation may introduce an excursion across the background.
    reduced = cv2.approxPolyDP(centre.astype(np.float32), .125, False).reshape(-1, 2).tolist()
    if len(reduced) >= 2 and reduced[0] != reduced[-1] and _inside(mask, reduced):
        return reduced, 'centred'
    # A one-cell-wide diagonal can pass through the common corner only.
    # Include the equivalent corner of each two-step orthogonal turn as well,
    # so a chord cannot cut across the outside of a staircase. Simplify only
    # collinear vertices, then validate the entire continuous path.
    contacts = [raw[0]]
    i = previous = 0
    while i + 1 < len(raw):
        j = i + 2 if i + 2 < len(raw) and np.all(np.abs(raw[i+2] - raw[i]) == 1) else i + 1
        if raw[i, 0] != raw[j, 0] and raw[i, 1] != raw[j, 1]:
            corner = (raw[i] + raw[j]) * .5
            if np.any(contacts[-1] == corner):
                # At a turning point, two contacts can lie on the same
                # outer cell edge. Route through the centre of the run.
                contacts.append((raw[previous] + raw[i]) * .5)
            contacts.append(corner)
            previous = j
        i = j
    contacts.append(raw[-1])
    path = cv2.approxPolyDP(np.asarray(contacts, np.float32), 0., False).reshape(-1, 2).tolist()
    if _inside(mask, path):
        return path, 'diagonal_contacts'
    if _inside(mask, points):
        return [p.copy() for p in points], 'skeleton'
    return [], ''


def fiber_graph(mask, *, pixel_size_xy_um=None):
    """Return a JSON-ready graph and, only for one open chain, an axis proposal.

    The graph counts maximal branches and independent cycles (E - V + C).
    True holes use the complementary four-connected background. A single
    ring node anchors an unbranched loop. A self-loop contributes two to its
    node's degree. No branch or network is selected by a longest-path rule.
    """
    if (not isinstance(mask, np.ndarray) or mask.ndim != 2 or mask.dtype != np.bool_
            or mask.size > MAX_MASK_PIXELS or not mask.any()):
        raise ValueError('Expected a bounded nonempty 2D boolean mask')
    scale = _scale(pixel_size_xy_um)
    labels, components = ndimage.label(mask, structure=_EIGHT)
    components = int(components)
    if components > MAX_NODES:
        raise ValueError('Too many components')
    skeleton = _skeleton(mask, labels, components)
    del labels
    holes = int(ndimage.label(np.pad(~mask, 1, constant_values=True))[1]) - 1
    parts = int(ndimage.label(skeleton, structure=_EIGHT)[1])
    nodes, branches = _graph(skeleton, scale)
    endpoints = sum(n['kind'] == 'endpoint' for n in nodes)
    junctions = sum(n['kind'] == 'junction' for n in nodes)
    isolated = sum(n['kind'] == 'isolated' for n in nodes)
    cycles = len(branches) - len(nodes) + parts
    axis, method, reason = [], '', ''
    if components != 1 or parts != 1:
        reason = 'disconnected'
    elif cycles or holes:
        reason = 'cycle'
    elif junctions:
        reason = 'junction'
    elif isolated:
        reason = 'isolated'
    elif len(branches) != 1 or endpoints != 2 or (branches[0]['length_px'] + 1.)**2 <= mask.sum():
        reason = 'ambiguous'
    elif len(branches[0]['points']) > MAX_AXIS_POINTS:
        reason = 'axis_limit'
    else:
        axis, method = _axis(mask, branches[0])
        if not axis:
            reason = 'axis_limit'
    return dict(nodes=nodes, branches=branches, components=components, skeleton_components=parts,
                skeleton_pixels=int(skeleton.sum()), endpoints=endpoints, junctions=junctions,
                cycles=cycles, holes=holes, isolated=isolated, axis=axis, axis_method=method, reason=reason)
