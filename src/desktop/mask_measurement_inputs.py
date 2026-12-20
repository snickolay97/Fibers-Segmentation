"""Read immutable v3 object masks and sample only observed source intensities."""

from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np

from src.default_settings import TILE_VIEW_DEFAULTS
from src.image_io import inspect_tiff
from src.mask_metrics import METRIC_FIELDS, mask_metrics
from src.partition_geometry import dataset_path, png_shape
from src.tile_edits import file_sha256, tile_artifact_path
from . import service
from .file_revision import file_revision
from .i18n import register_translations, tr
from .object_labels import object_key
from .object_merging import UNVERIFIED_MANUAL, UnverifiedManualMask, check_manual_digest, decode_locations
from .storage_names import filesystem_path
from .tile_pixels import read_original_tile_region, tile_origin


_STALE = 'This measurement version is missing, outdated or inconsistent. Recalculate features.'
_TILE = 'The tile is excluded, damaged or missing its original coordinate mapping.'
_MASK = 'The exact mask is missing, damaged or outside the owned pixels of the tile.'
_SOURCE = 'Original pixels are unavailable or have changed. Only geometry was measured.'
_ROI_SOURCE = 'The original project TIFF or its saved channel and plane could not be verified. No regions were added.'
_ROI_KEYS = 'Choose one or more current objects without duplicates.'
_TEXT = {
    _ROI_SOURCE: ('Не удалось проверить исходный TIFF проекта, его канал или плоскость. Области не добавлены.',
                  'לא ניתן לאמת את קובץ ה־TIFF המקורי של הפרויקט, את הערוץ או את המישור שנשמרו. לא נוספו אזורים.'),
    _ROI_KEYS: ('Выберите один или несколько текущих объектов без повторов.',
                'בחרו עצם עדכני אחד או יותר ללא כפילויות.'),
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
            path = filesystem_path(dataset_path(project.workspace, relative))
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
        if not filesystem_path(resolved).exists():
            self.snapshots.setdefault(resolved.relative_to(self.root).as_posix(), dict(missing=True))
        return resolved

    def record(self, path, revision, data=None):
        relative = self.owned(path).relative_to(self.root).as_posix()
        path = filesystem_path(path)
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
        revision = file_revision(filesystem_path(path))
        data = filesystem_path(path).read_bytes()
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


def _version(files, dataset, *, require_digests=False, per_tile=False):
    files.owned(dataset['path'])
    folder = files.owned(dataset['results_dir'])
    if dataset.get('labels_dir'):
        files.owned(dataset['labels_dir'])
    run = json.loads(files.read(dataset_path(folder, 'measurement_run.json'))[0])
    if (require_digests and not (run.get('csv_sha256') and run.get('object_locations_sha256'))
            or run['dataset_id'] != dataset['id'] or service.fingerprint(run) != dataset['measurement_signature']
            or service._measurement_status(dataset, per_tile=per_tile) != 'current'):
        raise ValueError(_STALE)
    csv = files.owned(dataset['last_csv'])
    if csv.parent != folder or run.get('csv_sha256') not in (None, files.record(csv, file_revision(filesystem_path(csv)))):
        raise ValueError(_STALE)
    verification = dataset_path(folder, 'verification_masks')
    data, _ = files.read(dataset_path(verification, 'object_locations.json'))
    locations = decode_locations(data, run)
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
    return manifest, records, indexed, verification, calibration, run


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
                       validity_sha256=digest, native_sha256=files.record(native, file_revision(filesystem_path(native))),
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


def _manual_layer(files, verification, entry, mask):
    if 'manual_added_mask' not in entry:
        if 'manual_added_sha256' in entry:
            raise ValueError(_MASK)
        return None
    manual, digest = files.binary(dataset_path(verification, entry['manual_added_mask']), mask.shape)
    check_manual_digest(entry, digest)
    if manual.shape != mask.shape or np.any(manual & ~mask):
        raise ValueError(_MASK)
    return manual


def _verified_mask(files, verification, row, entry, valid, info):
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
    manual = _manual_layer(files, verification, entry, mask)
    if manual is not None:
        info['manual_added_sha256'] = entry['manual_added_sha256']
        manual = manual[inside]
    elif entry.get('mask_origin') in ('automatic_threshold', 'yolo_assisted_threshold',
                                      'manual_union', 'manual_correction'):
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
    return mask[inside], (tx+x0, ty+y0), manual, tile


def _measure(files, verification, row, entry, valid, pixels, info, save_calipers):
    mask, origin, manual, tile = _verified_mask(files, verification, row, entry, valid, info)
    scale = info['calibration'].get('pixel_size_um')
    calipers = {} if save_calipers else None
    metrics = mask_metrics(mask, origin_xy=origin, source_shape=tuple(info['source_shape']),
                           pixel_size_xy_um=(scale, scale) if scale else None,
                           image=None if pixels is None else pixels[tile], manual_added=manual,
                           feret_overlay=calipers)
    info['manual_added_fraction'] = metrics['manual_added_fraction']
    if save_calipers:
        calipers['source_corner_xy'] = [metrics['bbox_x'] - .5, metrics['bbox_y'] - .5]
        info['feret_overlay'] = calipers
    return metrics


def feret_preview_mask(project, dataset, row):
    """Verify the saved crop and return a tight view. Do not recompute old reports."""
    files = _Files(project, {}, None)
    try:
        info = row['provenance']
        if (info['dataset_id'] != dataset['id'] or info['measurement_signature'] != dataset['measurement_signature']
                or not info.get('feret_overlay') or row['status'] == 'rejected'):
            raise ValueError
        _, _, indexed, verification, _, _ = _version(files, dataset)
        entry = indexed[row['Tile_Name'], row['Object_ID']]
        h, w = info['tile_shape']
        mask, digest = files.binary(dataset_path(verification, entry['mask']), (h+4, w+4))
        _manual_layer(files, verification, entry, mask)
        if (digest != info['mask_sha256'] or np.count_nonzero(mask) != row['area_px2']
                or not inputs_are_current(project, files.snapshots)):
            raise ValueError
        x, y, w, h = cv2.boundingRect(mask.view(np.uint8))
        ox, oy = info['source_origin_xy']
        if [ox+x-.5, oy+y-.5] != info['feret_overlay']['source_corner_xy']:
            raise ValueError
        return mask[y:y+h, x:x+w]
    except UnverifiedManualMask:
        raise
    except _INPUT_ERRORS as error:
        raise ValueError(tr(_MASK)) from error


def _roi_source(files, project, dataset, manifest):
    """Bind regions to a registered project TIFF, never to a RAW tile or a path in run_info."""
    source, = [s for s in project.sources if s['id'] == dataset['source_id']]
    path = files.owned(source['path'])
    if dataset.get('source_path') and files.owned(dataset['source_path']) != path:
        raise ValueError(_ROI_SOURCE)
    revision = file_revision(path)
    run = manifest.get('run_info', {})
    saved = run.get('source') or dataset.get('source_signature') or {}
    stat = path.stat()
    if (saved.get('size_bytes', saved.get('size')) != stat.st_size
            or saved.get('mtime_ns') != stat.st_mtime_ns):
        raise ValueError(_ROI_SOURCE)
    current = inspect_tiff(path)
    if [current['height'], current['width']] != manifest['image_shape']:
        raise ValueError(_ROI_SOURCE)
    for snapshot in (source, run.get('source_image') or {}):
        for key in ('axes', 'shape', 'dtype'):
            if key in snapshot and snapshot[key] != current[key]:
                raise ValueError(_ROI_SOURCE)
    settings = run.get('settings') or dataset.get('settings') or {}
    channel = settings.get('channel', 0 if current['channels'] == 1 else None)
    plane = settings.get('plane', 0 if current['plane_count'] == 1 else None)
    if (type(channel) is not int or not 0 <= channel < current['channels']
            or type(plane) is not int or not 0 <= plane < current['plane_count']):
        raise ValueError(_ROI_SOURCE)
    digest = files.record(path, revision)
    if saved.get('sha256', digest) != digest or source.get('sha256', digest) != digest:
        raise ValueError(_ROI_SOURCE)
    return path, channel, plane, digest


def _clipped_pixels(mask, valid, local_xy, source_shape, ref, bounds, ignore):
    """Use the eight neighbours in the native tile, including a halo outside the tight crop."""
    x, y = local_xy
    h, w = mask.shape
    height, width = valid.shape
    tx, ty = ref['tile_origin_xy']
    left, top = max(0, x-1), max(0, y-1)
    halo = valid[top:y+h+1, left:x+w+1]
    # Distinguish invalid pixels inside the tile from edges beyond the tile.
    interior = cv2.erode(halo.view(np.uint8), np.ones((3, 3), np.uint8),
                         borderType=cv2.BORDER_CONSTANT, borderValue=1)
    clipped = mask & (interior[y-top:y-top+h, x-left:x-left+w] == 0)
    reasons = {'invalid_neighbor'} if clipped.any() else set()
    if bounds is None:
        reasons.add('unknown_annotation_bounds')
        bounds = (0, 0, width, height)
    elif ref['input_region_fingerprint']:
        if ignore is None:
            reasons.add('unknown_annotation_ignore')
        else:
            recorded, pixels, digest = ignore
            if recorded != bounds:
                raise ValueError(_MASK)
            ref['annotation_ignore_sha256'] = digest
            u, v = x-bounds[0], y-bounds[1]
            if (mask & pixels[v:v+h, u:u+w]).any():
                raise ValueError(_MASK)
            a, b = max(0, u-1), max(0, v-1)
            halo = pixels[b:v+h+1, a:u+w+1]
            near = cv2.dilate(halo.view(np.uint8), np.ones((3, 3), np.uint8))
            affected = mask & (near[v-b:v-b+h, u-a:u-a+w] != 0)
            if affected.any():
                reasons.add('ignored_neighbor')
                clipped |= affected
    for side, at_image, at_tile, at_annotation in (
            (np.s_[:, 0], tx+x == 0, x == 0, x == bounds[0]),
            (np.s_[0, :], ty+y == 0, y == 0, y == bounds[1]),
            (np.s_[:, -1], tx+x+w == source_shape[1], x+w == width, x+w == bounds[2]),
            (np.s_[-1, :], ty+y+h == source_shape[0], y+h == height, y+h == bounds[3])):
        if at_tile or at_annotation:
            clipped[side] |= mask[side]
            reasons.add('source_edge' if at_image else 'tile_edge' if at_tile else 'annotation_edge')
    ref['clipping_reasons'] = sorted(reasons)
    return clipped


def _annotation_ignore(files, folder, run, tile, shape):
    """Use only the archive created by this publication, never an active training draft."""
    lineage = run.get('segmentation_lineage') or {}
    archive = lineage.get('native_input') or {}
    if (run.get('operation') != 'publish_training_annotations' or lineage.get('tile_name') != tile
            or 'ignore' not in archive):
        return None
    record = archive['ignore']
    pixels, digest = files.binary(dataset_path(folder, record['path']), shape)
    x0, y0, x1, y1 = archive['bounds']
    if digest != record['sha256'] or pixels.shape != (y1-y0, x1-x0):
        raise ValueError(_MASK)
    return archive['bounds'], pixels, digest


def _annotation_bounds(annotation, entry, ref):
    """Only the matching publication can establish an annotation's native crop."""
    height, width = ref['tile_shape']
    if not entry.get('input_region_fingerprint'):
        return [0, 0, width, height]
    context = annotation.get('context') or {}
    ident = entry.get('annotation_object_id')
    obj = annotation['objects'].get(ident)
    if (annotation.get('image_fingerprint') != entry['input_region_fingerprint']
            or context.get('dataset_id') != ref['dataset_id'] or context.get('tile_name') != ref['tile_name']
            or not obj or not entry.get('annotation_revision_id')
            or obj.get('revision_id') != entry['annotation_revision_id']
            or annotation['links'].get(ident) != dict(tile_name=ref['tile_name'], object_id=ref['object_id'],
                                                      annotation_id=annotation.get('id'))):
        return None
    bounds = context.get('local_bounds', [0, 0, width, height])
    if (not isinstance(bounds, list) or len(bounds) != 4 or any(type(v) is not int for v in bounds)
            or not (0 <= bounds[0] < bounds[2] <= width and 0 <= bounds[1] < bounds[3] <= height)):
        raise ValueError(_MASK)
    ref.update(annotation_bounds_xyxy=bounds, annotation_object_id=ident,
               annotation_revision_id=obj['revision_id'], manually_corrected=obj.get('manually_corrected'))
    return bounds


def _trace_candidate(roi, bounds, annotation):
    """Reuse only the reviewed, unedited first child of a recorded crossing-fiber split."""
    from .roi_sets import trace_inside_mask
    from .segmentation_feedback import mask_key

    ref = roi['reference']
    ident = ref['annotation_object_id']
    obj = annotation['objects'][ident]
    event = annotation['events'].get(obj.get('replacement_event_id'))
    if (not event or event.get('kind') != 'split' or obj.get('manually_corrected') is not False
            or obj.get('reviewed') is not True or obj.get('shape_reviewed') is not True
            or obj.get('ambiguous_crossing') is not False or ref['shape_reviewed'] is not True
            or ref['ambiguous_crossing'] is not False or ref['manual_class'] != 'fiber'
            or len(event.get('children', [])) != 2 or event['children'][0] != ident
            or len(event.get('child_masks', [])) != 2):
        return
    geometry = event.get('geometry') or {}
    if geometry.get('convention') != 'native-local-xy;foreground-tube-first;remainder-second-v1':
        return
    # The feedback digest covers the entire native annotation region, not the padded PNG.
    x0, y0, x1, y1 = bounds
    tx, ty = ref['tile_origin_xy']
    x, y = roi['origin'][0]-tx-x0, roi['origin'][1]-ty-y0
    h, w = roi['mask'].shape
    if (x1-x0)*(y1-y0) > 32_000_000:
        return
    child = np.zeros((y1-y0, x1-x0), bool)
    child[y:y+h, x:x+w] = roi['mask']
    points = geometry.get('line_xy')
    if (mask_key(child) == event['child_masks'][0]
            and trace_inside_mask(points, (x, y), roi['mask'])):
        roi['trace_xy'] = [[tx+x0+a, ty+y0+b] for a, b in points]
        ref.update(trace_event_id=event['id'], trace_child_sha256=event['child_masks'][0])


def selected_mask_rois(project, dataset, keys):
    """Return independent tight masks in the original TIFF grid, or fail the entire selection."""
    if (not isinstance(keys, (list, tuple)) or not keys
            or any(not isinstance(k, (list, tuple)) or len(k) != 2 or type(k[0]) is not str
                   or type(k[1]) is not int or k[1] <= 0 for k in keys)):
        raise ValueError(tr(_ROI_KEYS))
    requested = [tuple(k) for k in keys]
    if len(set(requested)) != len(requested):
        raise ValueError(tr(_ROI_KEYS))
    files = _Files(project, {}, None)
    reason = _STALE
    try:
        active = project.get_dataset(dataset['id'])
        signature = dataset['measurement_signature']
        if active['measurement_signature'] != signature:
            raise ValueError(_STALE)
        manifest, records, indexed, verification, calibration, run = _version(files, active, require_digests=True)
        _, rows = service.read_results(active)
        by_key = {(r['Tile_Name'], int(r['Object_ID'])): r for r in rows}
        if len(rows) != len(by_key) or not by_key.keys() >= set(requested):
            raise ValueError(_STALE)
        # Manual targets are mutable and version-scoped. Never infer them from YOLO Class_ID.
        labels = service.get_object_labels(active, current=True, project=project)
        training = run.get('training_annotation') or {}
        annotation = dict(training, links=run.get('training_annotation_links', {}),
                          objects={obj['id']: obj for obj in training.get('objects', [])},
                          events={event['id']: event for event in training.get('replacement_events', [])})
        reason = _ROI_SOURCE
        path, channel, plane, digest = _roi_source(files, project, active, manifest)
        groups = defaultdict(list)
        for tile, ident in requested:
            groups[tile].append(ident)
        regions = {}
        for tile, ids in groups.items():
            reason = _TILE
            valid, details = _tile(files, active, records[tile], manifest['image_shape'])
            reason = _MASK
            ignore = None
            if any(indexed[tile, i].get('input_region_fingerprint') for i in ids):
                ignore = _annotation_ignore(files, verification.parent, run, tile, valid.shape)
            for ident in ids:
                entry = indexed[tile, ident]
                if (not entry.get('mask_sha256') or any(entry.get(k) is not None and type(entry[k]) is not bool
                        for k in ('ambiguous_crossing', 'shape_reviewed'))):
                    raise ValueError(_MASK)
                label = labels['labels'].get(object_key(tile, ident), {})
                ref = dict(details, dataset_id=active['id'], measurement_signature=signature,
                           tile_name=tile, object_id=ident, source_id=active['source_id'],
                           manual_class_id=label.get('Manual_Class_ID'), manual_class=label.get('Manual_Class'),
                           class_catalog_version=labels['class_catalog_version'],
                           channel=channel, plane=plane, source_sha256=digest, calibration=calibration)
                mask, (ox, oy), manual, _ = _verified_mask(files, verification, by_key[tile, ident], entry, valid, ref)
                x, y, w, h = cv2.boundingRect(mask.view(np.uint8))
                crop = np.s_[y:y+h, x:x+w]
                roi = dict(kind='mask', points=[], origin=[ox+x, oy+y], mask=mask[crop].copy(),
                           name=f'{tile} #{ident}', reference=ref, source_sha256=digest)
                if manual is not None:
                    roi['manual_added'] = manual[crop].copy()
                ref['manually_corrected'] = True if ref['mask_origin'] == 'manual_correction' else None
                bounds = _annotation_bounds(annotation, entry, ref)
                tx, ty = ref['tile_origin_xy']
                u, v = ox+x-tx, oy+y-ty
                if bounds and not (bounds[0] <= u and u+w <= bounds[2] and bounds[1] <= v and v+h <= bounds[3]):
                    raise ValueError(_MASK)
                roi['clipped'] = _clipped_pixels(roi['mask'], valid, (u, v), manifest['image_shape'],
                                                 ref, bounds, ignore)
                if 'annotation_object_id' in ref:
                    _trace_candidate(roi, bounds, annotation)
                regions[tile, ident] = roi
        reason = _STALE
        if (active['measurement_signature'] != signature or not service.results_are_current(active)
                or not inputs_are_current(project, files.snapshots)):
            raise ValueError(_STALE)
        return path, channel, plane, [regions[k] for k in requested]
    except UnverifiedManualMask:
        raise
    except _INPUT_ERRORS as error:
        raise ValueError(tr(reason)) from error


def iter_measurements(project, dataset, rows, keys=None, *, include_intensity=True,
                      cancelled=None, snapshots=None, save_calipers=False):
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
        manifest, records, indexed, verification, calibration, _ = _version(files, dataset, per_tile=True)
        originals = {item['id']: item for item in manifest['tiles']}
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
                # A damaged sibling must not invalidate an independently verified mask.
                if 'content_revision' in dataset:
                    from .dataset_identity import tile_matches
                    if not tile_matches(dataset, originals[record['id']]):
                        raise ValueError(_TILE)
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
                    result.update(_measure(files, verification, row, indexed[tile, ident], valid, pixels,
                                           provenance, save_calipers))
                    result['status'] = 'geometry_only' if reason else 'ok'
                except UnverifiedManualMask:
                    result['reason'] = UNVERIFIED_MANUAL
                except _INPUT_ERRORS:
                    result['reason'] = _MASK
            yield result
