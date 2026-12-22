"""Verified 2D fiber measurements on original TIFF pixels, independent of training labels."""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from src.default_settings import FIBER_DEFAULTS as D
from src.fiber_axis import fiber_graph
from src.fiber_orientation import distributions, gradient_distribution
from src.image_io import (_close_mapping, inspect_tiff, open_tiff_array, read_tiff_region, tiff_plane)
from src.tile_edits import file_sha256
from . import roi_sets, service
from .file_revision import file_revision
from .mask_measurement_inputs import selected_mask_rois
from .roi_channels import _alignment


@dataclass
class FiberInput:
    path: Path
    info: dict
    mask: np.ndarray
    image: np.ndarray
    manual: np.ndarray | None
    clipped: np.ndarray
    graph: dict
    candidate: list
    method: str
    reason: str
    comparison: list

    @property
    def scales(self):
        return self.info['pixel_size_xy_um']

    @property
    def section_exclusions(self):
        # Publication marks every pixel of a drawn object as manual. Keep that
        # provenance for overlays, but distinguish it from local repair pixels.
        if (self.info['reference'].get('mask_origin') in ('manual_annotation', 'manual_contour')
                and self.manual is not None and np.array_equal(self.manual, self.mask)):
            return None
        return self.manual

    @property
    def origin(self):
        return self.info['crop_origin_xy']


def _bounds(roi, shape):
    """Retain surrounding context while bounding graph/EDT memory on large TIFFs."""
    x, y = roi['origin']
    h, w = roi['mask'].shape
    height, width = shape
    if min(x, y) < 0 or x+w > width or y+h > height:
        raise ValueError('stale')
    for margin in (D['radius']+2, 16, 4, 1):
        a, b = max(0, x-margin), max(0, y-margin)
        c, d = min(width, x+w+margin), min(height, y+h+margin)
        if (c-a)*(d-b) <= D['max_crop_pixels']:
            return a, b, c, d
    raise ValueError('crop_limit')


def _resolve(project, dataset_id, key, stored=None):
    dataset = project.get_dataset(dataset_id)
    path, channel, plane, masks = selected_mask_rois(project, dataset, [key])
    roi = masks[0]
    if stored is not None:
        ref, saved = roi['reference'], stored['reference']
        if (stored.get('kind') != 'mask' or stored.get('creation_channel') != channel
                or any(saved.get(k) != ref[k] for k in ('source_id', 'dataset_id', 'source_sha256', 'channel',
                                                        'plane', 'tile_name', 'object_id',
                                                        'measurement_signature', 'mask_sha256'))
                or stored.get('origin') != roi['origin'] or not np.array_equal(stored.get('mask'), roi['mask'])):
            raise ValueError('stale')
    return path, channel, plane, roi


def _digest(roi):
    h = hashlib.sha256(json.dumps(roi['reference'], sort_keys=True, allow_nan=False).encode())
    h.update(json.dumps([roi['origin'], roi['mask'].shape, roi.get('trace_xy')], allow_nan=False).encode())
    for key in ('mask', 'manual_added', 'clipped'):
        layer = roi.get(key)
        h.update(key.encode())
        if layer is not None:
            h.update(np.packbits(layer).tobytes())
    return h.hexdigest()


def require_current(project, data):
    ref = data.info['reference']
    path, _, _, fresh = _resolve(project, ref['dataset_id'], (ref['tile_name'], ref['object_id']))
    if path != data.path or _digest(fresh) != data.info['evidence_sha256']:
        raise ValueError('stale')


def _local(points, origin):
    return [[float(p[0]-origin[0]), float(p[1]-origin[1])] for p in points]


def _calibration(info, ref, from_set, scale):
    meta = info['calibration']
    recorded = ref['calibration'].get('pixel_size_um')
    if recorded and not from_set:
        return [float(recorded)]*2, 'measurement'
    sizes = roi_sets.scales(meta, scale)
    if not sizes:
        return None, 'pixels'
    return list(sizes), 'line' if scale else 'metadata'


def prepare_fiber(project, dataset_id, key, *, stored=None, line=None, scale=None, cancelled=None):
    """Revalidate even a reopened ROI against the active measurement and its current owner."""
    service._check_cancel(cancelled)
    path, channel, plane, roi = _resolve(project, dataset_id, key, stored)
    ref = roi['reference']
    before = file_revision(path)
    info = inspect_tiff(path)
    _alignment(path, info, plane, {channel}, False)
    sizes, source = _calibration(info, ref, stored is not None, scale)
    shape = (info['height'], info['width'])
    x, y, right, bottom = _bounds(roi, shape)
    service._check_cancel(cancelled)
    image = read_tiff_region(path, channel, plane, (x, y, right, bottom))
    if file_sha256(path) != roi['source_sha256'] or file_revision(path) != before:
        raise ValueError('stale')
    ox, oy = roi['origin']
    h, w = roi['mask'].shape

    def placed(layer):
        if layer is None:
            return None
        out = np.zeros(image.shape, dtype=bool)
        out[oy-y:oy-y+h, ox-x:ox-x+w] = layer
        return out

    mask = placed(roi['mask'])
    manual = placed(roi.get('manual_added'))
    clipped = placed(roi.get('clipped'))
    if clipped is None:
        clipped = np.zeros_like(mask)
    # A contact with the TIFF boundary is evidence of potential truncation.
    for idx in (0, -1):
        clipped[idx, :] |= mask[idx, :]
        clipped[:, idx] |= mask[:, idx]
    service._check_cancel(cancelled)
    graph = fiber_graph(mask, pixel_size_xy_um=sizes)
    service._check_cancel(cancelled)
    reason = graph['reason']
    if not reason and (ref.get('ambiguous_crossing') or ref.get('manual_class') not in (None, '', 'fiber')):
        reason = 'review_class'
    if not reason and (ref.get('contains_synthetic_signal') or ref.get('shape_reviewed') is False):
        reason = 'review_shape'
    origin = [x, y]
    candidate, method = ([], 'manual') if reason else ([list(p) for p in graph['axis']], 'suggested')
    grid = dict(height=shape[0], width=shape[1], channels=info['channels'], source_id=ref['source_id'],
                plane=plane, plane_axis=info['plane_axis'], source_sha256=roi['source_sha256'])
    if stored is not None:
        roi_sets._validate(grid, stored)
    if line is not None:
        if (stored is None or line['kind'] not in ('line', 'polyline') or line['creation_channel'] != channel):
            raise ValueError('line_mismatch')
        roi_sets._validate(grid, line)
        candidate, method = _local(line['points'], origin), 'roi'
    elif roi.get('trace_xy'):
        candidate, method = _local(roi['trace_xy'], origin), 'trace'
    if candidate and any(not (0 <= a < image.shape[1] and 0 <= b < image.shape[0]) for a, b in candidate):
        raise ValueError('line_mismatch')
    meta = dict(reference=ref, source_id=ref['source_id'], source_sha256=roi['source_sha256'],
                series=0, channel=channel, plane=plane, plane_axis=info['plane_axis'], source_shape_yx=list(shape),
                dtype=info['dtype'], crop_origin_xy=origin, crop_shape_yx=list(mask.shape),
                mask_origin_xy=roi['origin'], mask_shape_yx=list(roi['mask'].shape), evidence_sha256=_digest(roi),
                calibration=source, pixel_size_xy_um=sizes, source_calibration=info['calibration'], scale_line=scale,
                roi_id=stored.get('id') if stored else None, line_id=line.get('id') if line else None,
                manual_map_known=manual is not None, clipped_map_known=roi.get('clipped') is not None)
    return FiberInput(path, meta, mask, image, manual, clipped, graph, candidate, method, reason,
                      [] if reason else graph['axis'])


def whole_plane(data, cancelled=None):
    """Extra comparison on the source channel only, with a two-pixel halo between blocks."""
    revision = file_revision(data.path)
    if file_sha256(data.path) != data.info['source_sha256']:
        raise ValueError('stale')
    info = inspect_tiff(data.path)
    owner = open_tiff_array(info, max_decode_bytes=64*1024**2)
    try:
        image = tiff_plane(owner, info, data.info['channel'], data.info['plane'])
        hist = gradient_distribution(image, lambda: service._check_cancel(cancelled))
    finally:
        _close_mapping(owner)
    if file_sha256(data.path) != data.info['source_sha256'] or revision != file_revision(data.path):
        raise ValueError('stale')
    return hist


def _axis_length(points, scale):
    return sum(math.hypot((b[0]-a[0])*scale[0], (b[1]-a[1])*scale[1])
               for a, b in zip(points, points[1:]))


def evaluate(data, points, method, step, radius, *, whole=None, cancelled=None):
    """Compute a non-persistent preview. A separate explicit decision is needed to publish."""
    from src.fiber_sections import analyze_axis
    if (method not in ('manual', 'suggested', 'trace', 'roi') or
            method != 'manual' and (method != data.method or not np.array_equal(points, data.candidate))
            or method == 'suggested' and data.reason):
        raise ValueError('invalid_axis')
    if file_sha256(data.path) != data.info['source_sha256']:
        raise ValueError('stale')
    service._check_cancel(cancelled)
    summary, sections, strip = analyze_axis(data.mask, points, image=data.image,
            pixel_size_xy_um=data.scales, manual_added=data.section_exclusions, clipped=data.clipped,
            step=step, radius=radius, cancelled=cancelled)
    if data.comparison:
        for unit, scales in (('px', (1., 1.)), ('um', data.scales)):
            if scales:
                base = _axis_length(data.comparison, scales)
                summary['suggested_length_'+unit] = base
                summary['delta_suggested_length_'+unit] = summary['length_'+unit] - base
    orientation = distributions(points, data.image, data.scales, whole, lambda: service._check_cancel(cancelled))
    service._check_cancel(cancelled)
    return dict(summary=summary, sections=sections, strip=strip, orientation=orientation,
                evidence_sha256=data.info['evidence_sha256'], pixel_size_xy_um=data.scales,
                method=method, points=np.asarray(points, dtype=float).tolist(), step=step, radius=radius)


def comparison(summary, unit, length, width):
    """A reference is a user observation. Do not use it to tune the measurement."""
    if unit not in ('px', 'um') or any(not 0 <= n <= 1e9 for n in (length, width)):
        raise ValueError('invalid_input')
    result = {}
    for kind, ref in [('length', length), ('median', width)]:
        if ref:
            key = kind+'_'+unit
            value = summary.get(key)
            result['reference_'+key] = ref
            result['delta_'+key] = None if value is None else value - ref
    return result
