"""Portable ROI snapshots. Files never supply the path of a TIFF to open."""
import base64
from copy import deepcopy
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import uuid

import cv2
import numpy as np

from src.default_settings import ROI_DEFAULTS, ROI_DEFAULTS_VERSION, TIFF_VIEW_DEFAULTS
from src.image_io import inspect_tiff, read_tiff_overview
from src.mask_metrics import METHODS
from src.roi_geometry import MAX_RASTER_PIXELS, MAX_VERTICES, validate_roi
from src.tile_edits import file_sha256
from .export_safety import publish_new, require_export_folder
from . import service
from .file_revision import file_revision
from .i18n import tr
from .project import timestamp
from .provenance import runtime_provenance
from .storage_names import version_path

_FORMAT = 'solodata-roi-set-v1'
_LIMIT = 64 * 1024**2
_POS = ('c', 'z', 't', 'legacy')
_MASK_LAYERS = {'mask': 'bits', 'manual_added': 'manual_added_bits', 'clipped': 'clipped_bits'}


def _source(project, path):
    root = Path(project.workspace).resolve()
    path = Path(path).resolve()
    if root in path.parents:
        for item in project.sources:
            if Path(item['path']).resolve() == path:
                return item
    raise ValueError('Source TIFF is not registered in the current project')


def open_image(project, path, channel, plane, cancelled=None, *, with_display=False):
    """Bind a fresh overview and its scientific grid to a single file revision."""
    path = Path(path).resolve()
    item = _source(project, path)
    before = file_revision(path)
    info = inspect_tiff(path)
    if any(key in item and info[key] != item[key] for key in ('axes', 'shape', 'dtype')):
        raise ValueError('The TIFF layout has changed')
    service._check_cancel(cancelled)
    sha = file_sha256(path)
    raw, _ = read_tiff_overview(path, channel, plane, TIFF_VIEW_DEFAULTS['preview_side'])
    after = file_revision(path)
    if before != after or (None in before and file_sha256(path) != sha):
        raise ValueError('Source changed while reading the TIFF')
    service._check_cancel(cancelled)
    grid = dict(source_id=item['id'], source_sha256=sha, series=0, plane=plane,
                **{key: info[key] for key in ('axes', 'plane_axis', 'height', 'width', 'channels', 'dtype')})
    # Contrast stretching is confined to the display overview.
    low, high = int(raw.min()), int(raw.max())
    if low < high:
        raw = np.rint((raw.astype(np.float32) - low) * (255 / (high - low))).astype(np.uint8)
    elif raw.dtype.itemsize == 2:
        raw = (raw >> 8).astype(np.uint8)
    image = grid, info['calibration'], raw
    return (*image, (low, high, after)) if with_display else image


def scale_from_line(roi, known_um):
    if roi['kind'] != 'line' or len(roi['points']) != 2 or type(known_um) not in (int, float):
        raise ValueError('Select one straight reference segment')
    length = math.dist(*roi['points'])
    if not 0 < length < math.inf or not 0 < known_um / length < math.inf:
        raise ValueError('Invalid scale')
    return dict(kind='line', points=roi['points'], known_um=known_um, roi_id=roi['id'],
                pixel_um=known_um / length)


def scales(metadata, scale):
    if scale is not None:
        expected = scale_from_line(dict(scale, id=scale['roi_id']), scale['known_um'])
        if expected != scale:
            raise ValueError('Invalid scale')
        return (scale['pixel_um'],) * 2
    if metadata.get('status') in ('valid', 'anisotropic'):
        return metadata['x_um'], metadata['y_um']
    return None


def _channel(grid, pos, default):
    if (not isinstance(pos, dict) or set(pos) != set(_POS)
            or any(type(n) is not int or n < 0 for n in pos.values())):
        raise ValueError('Invalid C/Z/T position')
    c, z, t, index = (pos[k] for k in _POS)
    if index:
        if c or z or t:
            raise ValueError('Conflicting stack positions')
        plane, c = divmod(index - 1, grid['channels'])
        if plane != grid['plane']:
            raise ValueError('Different stack position')
        return c
    for axis, pos_index in (('Z', z), ('T', t)):
        expected = grid['plane'] if grid['plane_axis'] == axis else 0
        if pos_index and pos_index - 1 != expected:
            raise ValueError('Different ' + axis + ' position')
    channel = c - 1 if c else default
    if type(channel) is not int or not 0 <= channel < grid['channels']:
        raise ValueError('Invalid TIFF channel')
    return channel


def region(grid, channel, data, name):
    """Assign a local ID while preserving unpositioned ImageJ geometry verbatim."""
    if data.get('source_sha256', grid['source_sha256']) != grid['source_sha256']:
        raise ValueError('Mask source has changed')
    pos = dict.fromkeys(_POS, 0)
    if grid['plane_axis'] == 'I':
        pos['legacy'] = grid['plane'] * grid['channels'] + channel + 1
    else:
        pos['c'] = channel + 1
        if grid['plane_axis'] in ('T', 'Z'):
            pos[grid['plane_axis'].lower()] = grid['plane'] + 1
    pos = data.get('position', pos)
    result = dict(data, id=uuid.uuid4().hex, name=data.get('name') or name, position=pos,
                  creation_channel=_channel(grid, pos, channel), visible=True, group='',
                  color=ROI_DEFAULTS['color'])
    _validate(grid, result)
    return result


def _validate(grid, roi):
    channel = roi['creation_channel']
    ref = roi.get('reference', {})
    if (not isinstance(ref, dict) or any(k in ref and ref[k] != grid[k]
            for k in ('source_id', 'source_sha256', 'plane')) or ref.get('channel', channel) != channel):
        raise ValueError('ROI reference does not match the source channel and plane')
    if (type(channel) is not int or _channel(grid, roi['position'], channel) != channel
            or not re.fullmatch('[0-9a-f]{32}', roi['id']) or not isinstance(roi['name'], str)
            or not roi['name'].strip() or not isinstance(roi['group'], str) or type(roi['visible']) is not bool
            or not re.fullmatch('#[0-9A-Fa-f]{6}', roi['color'])
            or roi.get('source_sha256', grid['source_sha256']) != grid['source_sha256']):
        raise ValueError('Invalid ROI identity or position')
    validate_roi(roi, (grid['height'], grid['width']))
    if any(packed in roi for packed in _MASK_LAYERS.values()):
        raise ValueError('Unexpected packed mask data')
    for key in ('manual_added', 'clipped'):
        layer = roi.get(key)
        if layer is not None and (roi['kind'] != 'mask' or not isinstance(layer, np.ndarray)
                or layer.dtype != np.bool_ or layer.shape != roi['mask'].shape
                or np.any(layer & ~roi['mask'])):
            raise ValueError('Invalid ROI mask layer')
    if roi.get('trace_xy') is not None and (roi['kind'] != 'mask' or not trace_inside_mask(
            roi['trace_xy'], roi['origin'], roi['mask'])):
        raise ValueError('Invalid mask trace')


def trace_inside_mask(points, origin, mask):
    """Check a recorded native-grid stroke, including pixels between its vertices."""
    if (not isinstance(points, list) or not 2 <= len(points) <= MAX_VERTICES
            or any(not isinstance(p, list) or len(p) != 2 or any(type(i) is not int for i in p)
                   for p in points)):
        return False
    x, y = origin
    h, w = mask.shape
    if any(not (x <= a < x+w and y <= b < y+h) for a, b in points):
        return False
    local = np.asarray([[a-x, b-y] for a, b in points], dtype=np.int32)
    steps = np.max(np.abs(np.diff(local, axis=0)), axis=1)
    if (steps == 0).any() or steps.sum() > MAX_RASTER_PIXELS:
        return False
    stroke = np.zeros_like(mask, dtype=np.uint8, order='C')
    cv2.polylines(stroke, [local], False, 1, 1, cv2.LINE_8)
    return not np.any(stroke & ~mask)


def legacy_contour(path, source_path, grid, frame_sha256=None):
    """Read v1 overlays on a matching frame. Do not follow paths in a JSON file."""
    path = Path(path)
    if path.stat().st_size > 4_000_000:
        raise ValueError('Contour too large')
    obj = json.loads(path.read_text(encoding='utf8'))
    stat = Path(source_path).stat()
    identity = dict(path=str(Path(source_path).resolve()), size=stat.st_size, mtime_ns=stat.st_mtime_ns)
    if (not isinstance(obj, dict) or obj.get('format') != 'solodata_measurement_contour'
            or obj.get('version') != 1 or obj.get('coordinate_space') != 'image_pixels'
            or obj.get('image_size') != [grid['width'], grid['height']]
            or not (obj.get('image') == identity or frame_sha256 and obj.get('image') == dict(frame_sha256=frame_sha256))
            or type(obj.get('closed')) is not bool or not isinstance(obj.get('points'), list)):
        raise ValueError('Contour belongs to a different frame')
    points = obj['points']
    kind = 'polygon' if obj['closed'] else 'line' if len(points) == 2 else 'polyline'
    if kind != 'polygon':
        # Qt overlays live on pixel edges. The profile sampler indexes pixel centers.
        points = [[x - .5, y - .5] for x, y in points]
    return dict(kind=kind, points=points, name=path.stem, reference=dict(format=obj['format']))


def _pack(roi):
    obj = roi.copy()
    if obj['kind'] == 'mask':
        obj['mask_shape'] = list(obj['mask'].shape)
        for key, packed in _MASK_LAYERS.items():
            layer = obj.pop(key, None)
            if layer is not None:
                obj[packed] = base64.b64encode(np.packbits(layer).tobytes()).decode('ascii')
    return obj


def _unpack(obj):
    if obj['kind'] == 'mask':
        h, w = obj.pop('mask_shape')
        if type(h) is not int or type(w) is not int or min(h, w) <= 0 or h*w > MAX_RASTER_PIXELS:
            raise ValueError('Invalid mask size')
        padding = (-h*w) % 8
        for key, packed in _MASK_LAYERS.items():
            if key in obj:
                raise ValueError('Unexpected unpacked mask data')
            if key != 'mask' and packed not in obj:
                # Older snapshots have no pixel-level evidence for this layer.
                continue
            value = obj.pop(packed, None)
            if not isinstance(value, str):
                raise ValueError('Invalid mask data')
            data = base64.b64decode(value, validate=True)
            if len(data) != (h*w+7)//8 or data[-1] & ((1 << padding) - 1):
                raise ValueError('Invalid mask data')
            obj[key] = np.unpackbits(np.frombuffer(data, np.uint8), count=h*w).view(bool).reshape(h, w)
    return obj


def _check_set(grid, metadata, name, rois, settings):
    if not isinstance(name, str) or not name.strip() or not 1 <= len(rois) <= 10000:
        raise ValueError('Invalid ROI set')
    channels, width = settings['channels'], settings['width']
    if (not isinstance(channels, list) or not channels or len(set(channels)) != len(channels)
            or any(type(i) is not int or not 0 <= i < grid['channels'] for i in channels)
            or type(width) is not int or not 1 <= width <= 101 or width % 2 == 0
            or settings['interpolation'] not in ('nearest', 'bilinear')
            or len(set(r['id'] for r in rois)) != len(rois)):
        raise ValueError('Invalid ROI settings or duplicate IDs')
    scales(metadata, settings['scale'])
    for roi in rois:
        _validate(grid, roi)


def document(grid, metadata, name, rois, settings):
    _check_set(grid, metadata, name, rois, settings)
    return deepcopy(dict(format=_FORMAT, id=uuid.uuid4().hex, created_at=timestamp(), name=name,
                grid=grid, metadata=metadata, defaults_version=ROI_DEFAULTS_VERSION,
                settings=settings, rois=[_pack(r) for r in rois]))


def snapshot_region(doc, row):
    """Recover exactly the region that produced a row, preserving its packed snapshot."""
    packed = next((item for item in doc['rois'] if item['id'] == row['roi_id']), None)
    if packed is None or row['plane'] != doc['grid']['plane'] or row['channel'] not in doc['settings']['channels']:
        raise ValueError(tr('This row does not belong to the measured region set.'))
    roi = _unpack(packed.copy())
    _validate(doc['grid'], roi)
    return roi


def _folder(project):
    folder = Path(project.workspace).resolve() / 'measurements' / 'Regions'
    if folder.resolve() != folder:
        raise ValueError('Invalid region folder')
    return folder


def _write(path, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf8')
    if len(raw) > _LIMIT:
        raise ValueError('ROI set exceeds 64 MiB')
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _current(project, path, grid):
    item = _source(project, path)
    if item['id'] != grid['source_id'] or file_sha256(path) != grid['source_sha256']:
        raise ValueError('Source TIFF has changed')
    return item


def save_set(project, path, grid, metadata, name, rois, settings, cancelled=None):
    """Publish the directory first, then add a relative reference to project.json."""
    doc = document(grid, metadata, name, rois, settings)
    folder = _folder(project)
    folder.mkdir(parents=True, exist_ok=True)
    target = version_path(folder, 'Regions')
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        staged = Path(temporary) / 'payload'
        staged.mkdir()
        digest = _write(staged/'set.json', doc)
        source = _current(project, path, grid)
        service._check_cancel(cancelled)
        staged.rename(target)
    ref = dict(id=doc['id'], name=name, count=len(rois), plane=grid['plane'], sha256=digest,
               path=(target/'set.json').relative_to(Path(project.workspace).resolve()).as_posix())
    versions = source.setdefault('roi_sets', [])
    previous = len(project.history)
    versions.append(ref)
    try:
        project.add_history('save_regions', source_id=source['id'], set_id=doc['id'])
    except Exception:
        del project.history[previous:]
        versions.pop()
        if not versions:
            source.pop('roi_sets', None)
        raise
    return ref


def versions(project, path, plane):
    return [r for r in _source(project, path).get('roi_sets', [])
            if isinstance(r, dict) and r.get('plane') == plane]


def load_set(project, path, grid, ref):
    source = _current(project, path, grid)
    if (ref not in source.get('roi_sets', []) or
            not re.fullmatch(r'measurements/Regions/Regions_\d{3,5}/set\.json', ref['path'])):
        raise ValueError('Invalid ROI reference')
    file = _folder(project) / Path(ref['path']).parent.name / 'set.json'
    if file.resolve() != file or file.stat().st_size > _LIMIT:
        raise ValueError('Invalid ROI path or file size')
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != ref['sha256']:
        raise ValueError('ROI set integrity check failed')
    doc = json.loads(data)
    if (doc['format'] != _FORMAT or doc['id'] != ref['id'] or doc['grid'] != grid
            or not isinstance(doc['rois'], list) or len(doc['rois']) != ref['count']):
        raise ValueError('Wrong ROI source, plane or version')
    rois = [_unpack(r) for r in doc['rois']]
    _check_set(grid, doc['metadata'], doc['name'], rois, doc['settings'])
    return doc


def export_csv(parent, doc, rows, profiles, cancelled=None, *, project=None, histogram=None):
    """Export the exact measured snapshot, even when the working selection changes later."""
    parent = require_export_folder(parent, project=project)
    target = version_path(parent, 'RegionMeasurements')
    with tempfile.TemporaryDirectory(dir=parent) as temporary:
        staged = Path(temporary) / 'payload'
        staged.mkdir()
        files = {}
        for name, values in [('measurements.csv', rows), ('profiles.csv', profiles)]:
            if not values:
                continue
            file = staged / name
            with file.open('w', encoding='utf-8-sig', newline='') as out:
                writer = csv.DictWriter(out, fieldnames=list(values[0]))
                writer.writeheader()
                for i, row in enumerate(values):
                    if i % 256 == 0:
                        service._check_cancel(cancelled)
                    # Keep imported names literal when opened by spreadsheet software.
                    label = row['name']
                    if label.lstrip().startswith(('=', '-', '+', '@')):
                        row = dict(row, name="'" + label)
                    writer.writerow(row)
            files[name] = file_sha256(file)
        manifest = dict(snapshot=doc, files=files, methods=METHODS,
                        profile=dict(step='arc length <= 1 px', edges='exclude outside centers',
                                     mean='arithmetic mean of strip means'), runtime=runtime_provenance())
        if histogram is not None:
            from .roi_channels import validate_histogram
            row, = rows
            validate_histogram(histogram, row)
            key = ('roi_id', 'channel', 'plane')
            identity = tuple(row[k] for k in key)
            file = staged / 'histogram.csv'
            with file.open('w', encoding='utf-8-sig', newline='') as out:
                writer = csv.writer(out)
                writer.writerow((*key, 'intensity_dn', 'count'))
                for i, dn in enumerate(np.flatnonzero(histogram)):
                    if i % 256 == 0:
                        service._check_cancel(cancelled)
                    writer.writerow((*identity, dn, histogram[dn]))
            files[file.name] = file_sha256(file)
            manifest['histogram'] = dict(zip(key, identity), levels=len(histogram),
                                         method='native DN counts including zero, empty levels omitted')
        _write(staged/'manifest.json', manifest)
        service._check_cancel(cancelled)
        require_export_folder(parent, project=project)
        publish_new(staged, target, project=project)
    return target
