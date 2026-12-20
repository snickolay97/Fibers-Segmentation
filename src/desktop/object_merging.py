"""Exact measured-mask loading and reversible measurement version selection."""
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from src.partition_geometry import dataset_path
from . import segmentation_text as segmentation_text  # Register the worker's translated errors.
from .i18n import register_translations, tr
from .storage_names import filesystem_path


_PARENT_DAMAGED = ('The previous measurement is missing or damaged. Restore it from a backup. '
                   'The current version is unchanged.')
register_translations({
    _PARENT_DAMAGED: ('Предыдущее измерение отсутствует или повреждено. Восстановите его из резервной копии. '
                      'Текущая версия сохранена.'),
}, hebrew={
    _PARENT_DAMAGED: 'המדידה הקודמת חסרה או פגומה. שחזרו אותה מגיבוי. הגרסה הנוכחית נשארה ללא שינוי.',
})


UNVERIFIED_MANUAL = ('This older manual layer has no saved checksum. View it for reference only. '
                     'Restore a verified version or measure again and review the edits.')
_INVALID = 'Exact object masks are unavailable or inconsistent. Recalculate measurements.'
register_translations({
    UNVERIFIED_MANUAL: ('У старой карты дорисовки нет сохранённой контрольной суммы. Она доступна только для просмотра. '
                        'Восстановите проверенную версию или повторите измерение и проверьте правки.'),
}, hebrew={
    UNVERIFIED_MANUAL: ('לשכבת התוספות הידניות הישנה אין סכום ביקורת שמור. היא זמינה לצפייה בלבד. '
                        'שחזרו גרסה מאומתת או מדדו מחדש ובדקו את העריכות.'),
})


class UnverifiedManualMask(ValueError):
    """No original digest exists. Never infer one from the current bytes."""

    def __init__(self):
        super().__init__(tr(UNVERIFIED_MANUAL))


def decode_locations(raw, run):
    """Check the bytes actually read, including a staged copy before any changes."""
    if ('object_locations_sha256' in run
            and run['object_locations_sha256'] != hashlib.sha256(raw).hexdigest()):
        raise ValueError(tr(_INVALID))
    manifest = json.loads(raw)
    if (not isinstance(manifest, dict) or manifest.get('schema_version') != 1
            or not isinstance(manifest.get('objects'), list)):
        raise ValueError(tr(_INVALID))
    for entry in manifest['objects']:
        if not isinstance(entry, dict):
            raise ValueError(tr(_INVALID))
        # An unsigned historical index cannot authenticate a newly supplied hash.
        if ('manual_added_sha256' in entry and not run.get('object_locations_sha256')
                or run.get('manual_added_hashes') and entry.get('manual_added_mask')
                and not entry.get('manual_added_sha256')):
            raise ValueError(tr(_INVALID))
    return manifest


def verified_locations(dataset, *, base=None):
    """Verify the run and exact mask index without opening the image files."""
    from . import service
    folder = Path(dataset['results_dir'])
    if base is None:
        base = folder / 'verification_masks'
    try:
        run = json.loads(filesystem_path(folder / 'measurement_run.json').read_bytes())
        if not isinstance(run, dict) or service.fingerprint(run) != dataset['measurement_signature']:
            raise ValueError('version')
        return decode_locations(filesystem_path(base / 'object_locations.json').read_bytes(), run)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(tr(_INVALID)) from error


def check_manual_digest(entry, digest, *, allow_unverified_manual=False):
    """Validate manual pixels separately from the measured foreground."""
    if 'manual_added_sha256' not in entry:
        if allow_unverified_manual and digest is not None:
            return
        raise UnverifiedManualMask()
    if digest is None or entry['manual_added_sha256'] != digest:
        raise ValueError(tr(_INVALID))


def read_exact_masks(base, entry, *, allow_unverified_manual=False):
    """Decode both layers from the same bytes that were checked against the index."""
    def binary(name, *, manual=False):
        data = filesystem_path(dataset_path(base, name)).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if manual:
            check_manual_digest(entry, digest, allow_unverified_manual=allow_unverified_manual)
        elif entry.get('mask_sha256', digest) != digest:
            raise ValueError(tr(_INVALID))
        pixels = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if (pixels is None or pixels.dtype != np.uint8 or pixels.ndim != 2
                or not np.isin(pixels, (0, 255)).all()):
            raise ValueError(tr(_INVALID))
        return pixels != 0, digest

    try:
        mask, digest = binary(entry['mask'])
        if not mask.any():
            raise ValueError(tr(_INVALID))
        if 'manual_added_mask' in entry:
            manual, _ = binary(entry['manual_added_mask'], manual=True)
            if manual.shape != mask.shape or np.any(manual & ~mask):
                raise ValueError(tr(_INVALID))
        else:
            if 'manual_added_sha256' in entry:
                raise ValueError(tr(_INVALID))
            manual = np.zeros(mask.shape, bool)
        return mask, manual, digest
    except UnverifiedManualMask:
        raise
    except (OSError, KeyError, TypeError, ValueError, cv2.error) as error:
        raise ValueError(tr(_INVALID)) from error


def iter_exact_masks(base, manifest, rows, *, tile_name=None, cancelled=None, allow_unverified_manual=False):
    """Validate an entire index or tile in bounded memory, including staged outputs."""
    from . import service
    try:
        expected = {}
        for row in rows:
            if tile_name is not None and row['Tile_Name'] != tile_name:
                continue
            key = row['Tile_Name'], int(row['Object_ID'])
            if key in expected:
                raise ValueError('duplicate row')
            expected[key] = row
        shapes = {}
        for entry in manifest['objects']:
            tile = entry['tile_name']
            if tile_name is not None and tile != tile_name:
                continue
            service._check_cancel(cancelled)
            if type(entry['object_id']) is not int or entry['object_id'] <= 0:
                raise ValueError('identity')
            row = expected.pop((tile, entry['object_id']))
            mask, manual, digest = read_exact_masks(base, entry, allow_unverified_manual=allow_unverified_manual)
            origin, shape = entry['origin_xy'], entry['tile_shape']
            if (float(row['Area']) != np.count_nonzero(mask) or len(origin) != 2 or len(shape) != 2
                    or not all(type(v) is int for v in [*origin, *shape])
                    or min(shape) <= 0 or entry['measurement_space'] != row['Measurement_Space']):
                raise ValueError('mask')
            x, y = origin
            left, top, w, h = cv2.boundingRect(mask.view(np.uint8))
            if (x+left < 0 or y+top < 0 or x+left+w > shape[1] or y+top+h > shape[0]
                    or shapes.setdefault(tile, shape) != shape):
                raise ValueError('coordinates')
            yield dict(entry=entry, row=row, mask=mask, manual_added=manual, origin=(x, y), mask_sha256=digest,
                       manual_verified='manual_added_mask' not in entry or 'manual_added_sha256' in entry)
        if expected:
            raise ValueError('missing masks')
    except UnverifiedManualMask:
        raise
    except (OSError, KeyError, TypeError, ValueError, cv2.error) as error:
        raise ValueError(tr(_INVALID)) from error


def exact_objects(dataset, tile_name, rows, *, cancelled=None, allow_unverified_manual=False):
    """Allow unverified legacy layers only for preservation or visibly read-only inspection."""
    base = Path(dataset['results_dir']) / 'verification_masks'
    objects = iter_exact_masks(base, verified_locations(dataset), rows, tile_name=tile_name,
                               cancelled=cancelled, allow_unverified_manual=allow_unverified_manual)
    if tile_name is not None:
        return list(objects)
    for _ in objects:
        pass
    return []


def merge_objects(project, dataset_id, tile_name, object_ids, expected_signature,
                  progress=None, cancelled=None):
    """Publish an exact union without adding any connecting pixels."""
    from .object_corrections import change_objects
    return change_objects(project, dataset_id, tile_name, object_ids, expected_signature,
                          progress=progress, cancelled=cancelled)


def undo_merge(project, dataset_id, expected_signature, progress=None, cancelled=None):
    """Reactivate the intact parent bundle; retain the merged version on disk."""
    from . import service
    dataset = project.get_dataset(dataset_id)
    if not service.results_are_current(dataset) or dataset.get('measurement_signature') != expected_signature:
        raise ValueError(tr('Measurements changed. Reload the tile before merging.'))
    run = json.loads(filesystem_path(Path(dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
    if run.get('operation') not in ('merge_objects', 'correct_objects', 'delete_objects', 'add_object',
                                   'publish_training_annotations') or not run.get('parent_measurement'):
        raise ValueError(tr('No previous merge to undo.'))
    from .project_relocation import resolve_project_path
    parent = dict(run['parent_measurement'])
    for key in ('results_dir', 'last_csv'):
        if parent.get(key):
            parent[key] = resolve_project_path(project, parent[key])
    parent_path = Path(parent['results_dir']).resolve()
    managed = (Path(project.workspace)/'measurements').resolve()
    if managed not in parent_path.parents:
        raise ValueError(tr('Current measurements are required for merging.'))
    candidate = dict(dataset, **parent, results_current=True)
    from .object_labels import _measurement, _load_document
    from .project_ownership import require_owned_dataset
    try:
        require_owned_dataset(project, candidate)
        parent_run = json.loads(filesystem_path(parent_path/'measurement_run.json').read_bytes())
        if (not isinstance(parent_run, dict) or parent_run.get('dataset_id') != dataset_id
                or service.fingerprint(parent_run) != parent['measurement_signature']
                or not service.results_are_current(candidate)):
            raise ValueError('parent')
        output, _, fields, rows, indexed, identity = _measurement(candidate, fresh=True)
        # Pre-native measurements can predate the entire exact-mask format.
        if ('Measurement_Space' in fields or 'object_locations_sha256' in parent_run
                or 'tile_edit_signature' in parent_run or (output / 'verification_masks').exists()):
            exact_objects(candidate, None, rows, cancelled=cancelled)
        _load_document(output, indexed, identity, project=project)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(tr(_PARENT_DAMAGED)) from error
    service._check_cancel(cancelled)
    from .segmentation_measurements import commit_measurement
    commit_measurement(project, dataset, dict(parent, results_current=True, status='completed'),
                       'undo_object_merge', dict(measurement_signature=expected_signature))
    return dict(status='completed', tile_name=(run.get('merge') or run.get('summary', {}))['tile_name'])
