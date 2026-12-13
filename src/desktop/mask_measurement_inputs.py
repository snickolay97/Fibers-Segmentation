"""Read immutable v3 object masks and sample only observed source intensities."""

from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np

from src.default_settings import TILE_VIEW_DEFAULTS
from src.mask_metrics import METRIC_FIELDS, mask_metrics
from src.partition_geometry import dataset_path, png_shape
from src.tile_edits import file_sha256, tile_artifact_path
from . import service
from .file_revision import file_revision
from .i18n import register_translations
from .tile_pixels import read_original_tile_region, tile_origin


_STALE = 'This measurement version is missing, outdated or inconsistent. Recalculate features.'
_TILE = 'The tile is excluded, damaged or missing its original coordinate mapping.'
_MASK = 'The exact mask is missing, damaged or outside the owned pixels of the tile.'
_SOURCE = 'Original pixels are unavailable or have changed. Only geometry was measured.'
_TEXT = {
    _STALE: ('Версия измерений отсутствует, устарела или повреждена. Пересчитайте признаки.',
             'גרסת המדידות חסרה, מיושנת או פגומה. חשבו מחדש את המאפיינים.'),
    _TILE: ('Тайл исключён, повреждён или потерял привязку к исходным координатам.',
            'האריח הוחרג, נפגם או איבד את המיפוי לקואורדינטות המקור.'),
    _MASK: ('Точная маска отсутствует, повреждена или выходит за границы пикселей тайла.',
            'המסכה המדויקת חסרה, פגומה או חורגת מהפיקסלים השייכים לאריח.'),
    _SOURCE: ('Исходные пиксели недоступны или изменились. Измерена только геометрия.',
              'פיקסלי המקור אינם זמינים או השתנו. נמדדה גאומטריה בלבד.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})

# Cancellation (PipelineCancelled) must propagate to the worker.
_INPUT_ERRORS = (ValueError, TypeError, KeyError, OSError, IndexError, OverflowError, AttributeError, cv2.error)


def inputs_are_current(project, snapshots):
    """Check the stored inputs after reopening, including relocated projects."""
    if not isinstance(snapshots, dict) or not snapshots:
        return False
    try:
        for relative, saved in snapshots.items():
            path = dataset_path(project.workspace, relative)
            if saved == {'missing': True}:
                if path.exists():
                    return False
                continue
            revision = file_revision(path)
            if not isinstance(saved['sha256'], str) or len(saved['sha256']) != 64:
                return False
            if revision[-1] is None or list(revision) != saved['revision']:
                if file_sha256(path) != saved['sha256'] or file_revision(path) != revision:
                    return False
    except _INPUT_ERRORS:
        return False
    return True


class _Files:
    """Capture only project-relative paths. Hash a shared TIFF once per job."""

    def __init__(self, project, snapshots, cancelled):
        self.root = Path(project.workspace).resolve()
        self.snapshots = {} if snapshots is None else snapshots
        self.cancelled = cancelled

    def owned(self, path):
        resolved = Path(path).resolve()
        if self.root not in resolved.parents:
            raise ValueError(_STALE)
        if not resolved.exists():
            self.snapshots.setdefault(resolved.relative_to(self.root).as_posix(), dict(missing=True))
        return resolved

    def record(self, path, revision, data=None):
        relative = self.owned(path).relative_to(self.root).as_posix()
        previous = self.snapshots.get(relative)
        if previous and previous['revision'] != list(revision):
            raise ValueError(_STALE)
        if data is not None:
            digest = hashlib.sha256(data).hexdigest()
        elif previous and revision[-1] is not None:
            digest = previous['sha256']
        else:
            hasher = hashlib.sha256()
            with path.open('rb') as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b''):
                    service._check_cancel(self.cancelled)
                    hasher.update(block)
            digest = hasher.hexdigest()
        if file_revision(path) != revision or previous and digest != previous['sha256']:
            raise ValueError(_STALE)
        self.snapshots[relative] = dict(sha256=digest, revision=list(revision))
        return digest

    def read(self, path):
        path = self.owned(path)
        revision = file_revision(path)
        data = path.read_bytes()
        return data, self.record(path, revision, data)

    def binary(self, path, max_shape):
        shape = png_shape(self.owned(path))
        if any(n > maximum for n, maximum in zip(shape, max_shape)):
            raise ValueError(_MASK)
        data, digest = self.read(path)
        mask = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if (mask is None or mask.shape != shape or mask.dtype != np.uint8
                or not np.isin(mask, (0, 255)).all()):
            raise ValueError(_MASK)
        return mask != 0, digest


def _version(files, dataset):
    files.owned(dataset['path'])
    folder = files.owned(dataset['results_dir'])
    if dataset.get('labels_dir'):
        files.owned(dataset['labels_dir'])
    run = json.loads(files.read(dataset_path(folder, 'measurement_run.json'))[0])
    if (run['dataset_id'] != dataset['id'] or service.fingerprint(run) != dataset['measurement_signature']
            or not service.results_are_current(dataset)):
        raise ValueError(_STALE)
    csv = files.owned(dataset['last_csv'])
    if csv.parent != folder or run.get('csv_sha256') not in (None, files.record(csv, file_revision(csv))):
        raise ValueError(_STALE)
    verification = dataset_path(folder, 'verification_masks')
    data, sha = files.read(dataset_path(verification, 'object_locations.json'))
    if run.get('object_locations_sha256') not in (None, sha):
        raise ValueError(_STALE)
    locations = json.loads(data)
    manifest = service.dataset_manifest(dataset)
    if (locations['schema_version'] != 1 or manifest['schema_version'] != 3
            or run['manifest_signature'] != service.fingerprint(manifest)):
        raise ValueError(_STALE)
    indexed = {}
    for entry in locations['objects']:
        key = entry['tile_name'], entry['object_id']
        if type(key[1]) is not int or key[1] <= 0 or key in indexed:
            raise ValueError(_STALE)
        indexed[key] = entry
    records = {Path(r['filename']).stem: r for r in service.tile_records(dataset, manifest=manifest)}
    scale = run['settings'].get('pixel_size_um')
    if scale is not None and (type(scale) not in (float, int) or not math.isfinite(scale) or scale <= 0):
        raise ValueError(_STALE)
    calibration = run.get('calibration') or dict(pixel_size_um=scale)
    if (calibration.get('pixel_size_um') != scale or scale is not None
            and calibration.get('status') not in (None, 'valid', 'manual')):
        raise ValueError(_STALE)
    return manifest, records, indexed, verification, calibration


def _tile(files, dataset, record, source_shape):
    height, width = record['transform']['native_crop_shape']
    x, y = tile_origin(record)
    if (record['excluded'] or height * width > TILE_VIEW_DEFAULTS['native_pixels']
            or not (0 <= x < x + width <= source_shape[1] and 0 <= y < y + height <= source_shape[0])
            or [x, y, x+width, y+height] != [record[k] for k in ('x1', 'y1', 'x2', 'y2')]):
        raise ValueError(_TILE)
    native = files.owned(tile_artifact_path(dataset['path'], record, 'native_filename'))
    if png_shape(native) != (height, width):
        raise ValueError(_TILE)
    valid, digest = files.binary(tile_artifact_path(dataset['path'], record, 'valid_mask'), (height, width))
    if valid.shape != (height, width) or np.count_nonzero(valid) != record['valid_pixels']:
        raise ValueError(_TILE)
    revision = record.get('edit_reference')
    synthetic = False
    if revision:
        metadata = files.read(dataset_path(dataset['path'], revision + '/edit.json'))[0]
        synthetic = bool(json.loads(metadata).get('contains_synthetic_signal'))
    return valid, dict(tile_id=record['id'], tile_origin_xy=[x, y], tile_shape=[height, width],
                       validity_sha256=digest, native_sha256=files.record(native, file_revision(native)),
                       edit_reference=revision, contains_synthetic_signal=synthetic)


def _original(files, project, dataset, manifest, record, valid, info):
    """An imported manifest's original filesystem paths are never followed."""
    raw = dataset.get('raw_path')
    if raw and files.owned(raw) == Path(dataset['path']).resolve():
        raise ValueError(_SOURCE)
    source = next((s for s in project.sources if s['id'] == dataset.get('source_id')), None)
    path = source['path'] if source else dataset.get('source_path')
    if path:
        files.owned(path)
    h, w = valid.shape
    settings = dict(channel=info['channel'], plane=info['plane'])
    pixels, path, revision, storage = read_original_tile_region(
        project, dict(dataset, settings=settings), record, (0, 0, w, h), valid)
    if path == tile_artifact_path(dataset['path'], record, 'native_filename'):
        raise ValueError(_SOURCE)
    expected = manifest.get('run_info', {}).get('source_image', {}).get('dtype')
    if expected and pixels.dtype.name != expected:
        raise ValueError(_SOURCE)
    info.update(storage=storage, image_sha256=files.record(path, revision), image_dtype=pixels.dtype.name,
                intensity_uses_synthetic_signal=False)
    return pixels


def _measure(files, verification, row, entry, valid, pixels, info):
    """Align the padded mask crop with the owned native grid, never the model canvas."""
    height, width = valid.shape
    if (entry['tile_shape'] != [height, width] or entry['measurement_space'] != 'source_pixels'
            or row['Measurement_Space'] != 'source_pixels'
            or entry.get('input_validity_sha256') not in (None, info['validity_sha256'])
            or entry.get('input_image_sha256') not in (None, info['native_sha256'])):
        raise ValueError(_MASK)
    x, y = entry['origin_xy']
    if type(x) is not int or type(y) is not int:
        raise ValueError(_MASK)
    mask, digest = files.binary(dataset_path(verification, entry['mask']), (height+4, width+4))
    area = int(np.count_nonzero(mask))
    if not area or float(row['Area']) != area or entry.get('mask_sha256') not in (None, digest):
        raise ValueError(_MASK)
    h, w = mask.shape
    x0, y0, x1, y1 = max(0, x), max(0, y), min(width, x+w), min(height, y+h)
    if x1 <= x0 or y1 <= y0:
        raise ValueError(_MASK)
    # Negative crop offsets are normal for padding at the upper/left edge.
    inside = np.s_[y0-y:y1-y, x0-x:x1-x]
    tile = np.s_[y0:y1, x0:x1]
    if np.count_nonzero(mask[inside] & valid[tile]) != area:
        raise ValueError(_MASK)
    manual = None
    if entry.get('manual_added_mask'):
        manual, manual_hash = files.binary(dataset_path(verification, entry['manual_added_mask']), mask.shape)
        if manual.shape != mask.shape or np.any(manual & ~mask):
            raise ValueError(_MASK)
        info['manual_added_sha256'] = manual_hash
        manual = manual[inside]
    elif entry.get('mask_origin'):
        # Old exports with no edit provenance leave the manual count unknown.
        manual = np.broadcast_to(False, mask[inside].shape)
    tx, ty = info['tile_origin_xy']
    info.update(mask_sha256=digest, mask_origin_xy=[x, y], mask_shape=[h, w],
                source_origin_xy=[tx+x, ty+y], mask_origin=entry.get('mask_origin', 'unknown'),
                input_variant=entry.get('input_variant', 'active' if entry.get('input_image_sha256') else None),
                input_region_fingerprint=entry.get('input_region_fingerprint'),
                shape_reviewed=entry.get('shape_reviewed'), ambiguous_crossing=entry.get('ambiguous_crossing'))
    scale = info['calibration'].get('pixel_size_um')
    if row.get('Area_um2') and (not scale or not math.isclose(float(row['Area_um2']), area*scale*scale)):
        raise ValueError(_MASK)
    return mask_metrics(mask[inside], origin_xy=(tx+x0, ty+y0), source_shape=tuple(info['source_shape']),
                        pixel_size_xy_um=(scale, scale) if scale else None,
                        image=None if pixels is None else pixels[tile], manual_added=manual)


def iter_measurements(project, dataset, rows, keys=None, *, include_intensity=True,
                      cancelled=None, snapshots=None):
    """Yield selected identities, including failed ones, processing at most one tile at a time."""
    service._check_cancel(cancelled)
    selected = defaultdict(dict)
    for row in rows:
        tile, ident = row['Tile_Name'], int(row['Object_ID'])
        if keys is None or (tile, ident) in keys:
            selected[tile][ident] = row
    if keys is not None:
        for tile, ident in sorted(keys):
            selected[tile].setdefault(ident, None)
    files = _Files(project, snapshots, cancelled)
    info = dict(dataset_id=dataset['id'], measurement_signature=dataset.get('measurement_signature'),
                source_id=dataset.get('source_id'), series=0)
    error = ''
    try:
        manifest, records, indexed, verification, calibration = _version(files, dataset)
        prep = manifest.get('run_info', {}).get('settings') or dataset.get('settings') or {}
        source = manifest.get('run_info', {}).get('source_image') or {}
        info.update(calibration=calibration, source_shape=manifest['image_shape'],
                    source_axes=source.get('axes'), plane_axis=source.get('plane_axis'),
                    source_dtype=source.get('dtype'), measurement_version=Path(dataset['results_dir']).name,
                    channel=prep.get('channel', 0), plane=prep.get('plane', 0))
    except _INPUT_ERRORS:
        error = _STALE
    for tile, objects in selected.items():
        service._check_cancel(cancelled)
        common, reason, pixels = dict(info), error, None
        if not reason:
            try:
                record = records[tile]
                valid, details = _tile(files, dataset, record, info['source_shape'])
                common.update(details)
            except _INPUT_ERRORS:
                reason = _TILE
        if not reason and include_intensity:
            try:
                pixels = _original(files, project, dataset, manifest, record, valid, common)
            except _INPUT_ERRORS:
                reason = _SOURCE
        for ident, row in objects.items():
            service._check_cancel(cancelled)
            provenance = dict(common)
            result = dict.fromkeys(METRIC_FIELDS)
            result.update(Tile_Name=tile, Object_ID=ident, status='rejected', reason=reason, provenance=provenance)
            if reason in ('', _SOURCE):
                try:
                    result.update(_measure(files, verification, row, indexed[tile, ident], valid, pixels, provenance))
                    result['status'] = 'geometry_only' if reason else 'ok'
                except _INPUT_ERRORS:
                    result['reason'] = _MASK
            yield result
