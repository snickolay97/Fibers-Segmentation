"""Recover a provable accidental tile eraser as native binary mask corrections."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

import cv2
import numpy as np

from src.partition_geometry import dataset_path, png_shape
from src.tile_edits import (ACTIVE_EDITS_FILE, EDIT_ARTIFACTS, active_tile_edits,
                            effective_tile_record, file_sha256, tile_edit_signature)
from src.tile_scale import fixed_canvas
from . import service
from .i18n import register_translations, tr
from .mask_connection import MaskBatchCorrection
from .object_corrections import correct_objects
from .object_labels import _measurement
from .object_merging import exact_objects
from .project import atomic_json, timestamp
from .qt import QtCore
from .storage_names import new_version
from .tile_edit import ERASE_RADIUS, MAX_MASK_PIXELS, TileEdit, TileEditContext


_UNSUPPORTED = 'Recovery requires one eraser-only edit of the measured prepared tile, with at most 500 affected mask pixels.'
_CHANGED = 'Recovery inputs changed. Reload the project before trying again.'
_EMPTY = 'The erased pixels do not overlap any measured mask.'
_ROLLBACK = 'Mask-edit recovery could not restore all metadata. Keep the backup at {path}.'
register_translations({
    _UNSUPPORTED: 'Восстановление поддерживает одну правку ластиком исходного измеренного тайла и не более 500 затронутых пикселей масок.',
    _CHANGED: 'Данные восстановления изменились. Откройте проект заново перед повторной попыткой.',
    _EMPTY: 'Стёртые пиксели не пересекают ни одну измеренную маску.',
    _ROLLBACK: 'Не удалось полностью отменить восстановление масок. Сохраните резервную копию: {path}.',
    'Recovering object masks': 'Восстановление масок объектов',
}, hebrew={
    _UNSUPPORTED: 'השחזור תומך בעריכת מחק יחידה של האריח המקורי שנמדד, עם עד 500 פיקסלי מסכה מושפעים.',
    _CHANGED: 'נתוני השחזור השתנו. פתחו את הפרויקט מחדש לפני ניסיון נוסף.',
    _EMPTY: 'הפיקסלים שנמחקו אינם חופפים למסכה שנמדדה.',
    _ROLLBACK: 'לא ניתן היה לשחזר את כל המטא־נתונים לאחר הכשל. שמרו את הגיבוי בנתיב {path}.',
    'Recovering object masks': 'שחזור מסכות אובייקטים',
})


def _require(condition, message=_UNSUPPORTED):
    if not condition:
        raise ValueError(tr(message))


def _image(path):
    height, width = png_shape(path)
    _require(height * width <= MAX_MASK_PIXELS)
    pixels = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
    _require(pixels is not None and pixels.ndim == 2)
    return pixels


def _atomic_bytes(path, content):
    """Restore the exact original bytes, including legacy JSON formatting."""
    with tempfile.NamedTemporaryFile(prefix='.mask_recovery_', dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _plan(project, dataset, tile_id, cancelled):
    base = Path(dataset['path']).resolve()
    workspace = Path(project.workspace).resolve()
    _require(workspace in base.parents)
    run = json.loads((Path(dataset['results_dir']) / 'measurement_run.json').read_text(encoding='utf-8'))
    _require(run.get('tile_edit_signature') == {})
    active = active_tile_edits(base)
    _require(type(tile_id) is int and set(active) == {str(tile_id)})
    signature = tile_edit_signature(base)  # Also verifies every immutable bundle hash.
    record = next((r for r in service.dataset_manifest(dataset)['tiles'] if r['id'] == tile_id), None)
    _require(record is not None and record.get('native_filename') and record.get('valid_mask'))
    effective_tile_record(base, record, active)
    version = active[str(tile_id)]['version']
    folder = dataset_path(base, version)
    metadata = json.loads((folder / 'edit.json').read_text(encoding='utf-8'))
    native_path, valid_path = (dataset_path(base, record[key]) for key in ('native_filename', 'valid_mask'))
    _require(metadata.get('schema_version') == 2 and metadata.get('dataset_id') == dataset['id']
             and metadata.get('tile_id') == tile_id and metadata.get('space') == 'native'
             and metadata.get('parent_revision') is None and not metadata.get('contains_synthetic_signal')
             and metadata.get('pixel_coordinates') == 'zero_based_xy'
             and metadata.get('rectangle_bounds') == 'right_and_bottom_exclusive'
             and metadata.get('source_image') == record['native_filename']
             and metadata.get('source_mask') == record['valid_mask']
             and metadata.get('source_sha256') == file_sha256(native_path)
             and metadata.get('source_mask_sha256') == file_sha256(valid_path)
             and metadata.get('prepared_native_sha256') == file_sha256(native_path)
             and metadata.get('prepared_mask_sha256') == file_sha256(valid_path))
    context = TileEditContext(project.workspace, dataset['id'], str(base), record, 'native')
    replay = TileEdit(native_path, context)
    _require(metadata.get('shape') == list(replay.pixels.shape)
             and metadata.get('dtype') == replay.pixels.dtype.name)
    operations = metadata.get('operations')
    _require(isinstance(operations, list) and 1 <= len(operations) <= 500)
    height, width = replay.pixels.shape
    for operation in operations:
        service._check_cancel(cancelled)
        _require(isinstance(operation, dict))
        points, radius = operation.get('points'), operation.get('radius_px')
        _require(operation.get('tool') in ('freehand', 'line')
                 and type(radius) is int and ERASE_RADIUS[0] <= radius <= ERASE_RADIUS[1]
                 and isinstance(points, list) and 1 <= len(points) <= 100_000)
        _require(all(isinstance(point, list) and len(point) == 2 and
                     all(type(value) is int for value in point) and
                     0 <= point[0] < width and 0 <= point[1] < height for point in points))
        replay.erase(points, radius, operation['tool'])
    edited, edited_valid = _image(folder / 'native.png'), _image(folder / 'valid_mask.png')
    _require(edited.dtype == replay.pixels.dtype and np.array_equal(edited, replay.pixels)
             and edited_valid.dtype == np.uint8 and np.array_equal(edited_valid, replay.valid.astype(np.uint8) * 255))
    for key, expected in (('filename', fixed_canvas(replay.pixels, record['transform'])),
                          ('coverage_mask', fixed_canvas(replay.valid.astype(np.uint8) * 255,
                                                       record['transform'], mask=True))):
        _require(np.array_equal(_image(folder / EDIT_ARTIFACTS[key]), expected))
    valid = _image(valid_path) > 0
    removed = valid & ~replay.valid
    _require(removed.any() and metadata.get('valid_pixels') == int(replay.valid.sum())
             and metadata.get('removed_prepared_pixels') == int(removed.sum()))
    # Preflight reads the stored table against its CSV digest; it does not make
    # a stale measurement usable. Publication below still requires the full
    # current-input guard after the prepared tile has been restored.
    rows = _measurement(dataset)[3]
    tile_name = Path(record['filename']).stem
    objects = exact_objects(dataset, tile_name, rows)
    affected, mask_pixels = [], np.zeros(valid.shape, bool)
    for obj in objects:
        service._check_cancel(cancelled)
        _require(tuple(obj['entry']['tile_shape']) == valid.shape)
        x, y = obj['origin']
        yy, xx = np.nonzero(obj['mask'])
        touched = removed[yy + y, xx + x]
        if touched.any():
            affected.append(int(obj['row']['Object_ID']))
            mask_pixels[yy[touched] + y, xx[touched] + x] = True
    _require(bool(affected), _EMPTY)
    _require(np.count_nonzero(mask_pixels) <= 500)
    yy, xx = np.nonzero(mask_pixels)
    strokes = [dict(tool='erase', points=[[int(x), int(y)]], width=1) for y, x in zip(yy, xx)]
    # Replaying individual pixels avoids the implicit connecting segments of a
    # polyline and proves that the legacy eraser can produce valid exact masks.
    preview = MaskBatchCorrection(objects, affected, valid, replay.pixels)
    for stroke in strokes:
        preview.apply(stroke, update_view=False)
    preview.validate()
    return dict(base=base, version=version, signature=signature, tile_name=tile_name,
                affected=sorted(affected), strokes=strokes, removed_valid=int(removed.sum()),
                removed_mask=int(mask_pixels.sum()), parent_signature=dataset['measurement_signature'])


def recover_tile_eraser(project, dataset_id, tile_id, *, progress=None, cancelled=None):
    """Convert a narrowly provable tile erasure without re-running extraction.

    The caller owns the project's writer lock. The dataset edit lock remains
    held throughout selection, publication and rollback; calling the ordinary
    activation helper here would recursively acquire that same lock.
    """
    dataset = project.get_dataset(dataset_id)
    base = Path(dataset['path']).resolve()
    workspace = Path(project.workspace).resolve()
    _require(workspace in base.parents)
    lock = QtCore.QLockFile(str(base / '.tile_edits.lock'))
    if not lock.tryLock(0):
        raise ValueError(tr('Another tile edit is being saved. Try again.'))
    try:
        service._check_cancel(cancelled)
        plan = _plan(project, dataset, tile_id, cancelled)
        service._check_cancel(cancelled)
        project_path, registry = Path(project.path), base / ACTIVE_EDITS_FILE
        _require(not project_path.is_symlink() and not registry.is_symlink())
        original_project, original_registry = project_path.read_bytes(), registry.read_bytes()
        state, dataset_references = deepcopy(project.__dict__), list(project.datasets)
        backup_parent = workspace / 'backups'
        _require(workspace in backup_parent.resolve().parents)
        backup = new_version(backup_parent, 'Mask_edit_recovery')
        (backup / 'project.json').write_bytes(original_project)
        (backup / ACTIVE_EDITS_FILE).write_bytes(original_registry)
        journal = dict(schema_version=1, stage='backed_up', time=timestamp(), dataset_id=dataset_id,
                       tile_id=tile_id, source_edit=plan['version'], tile_edit_signature=plan['signature'],
                       parent_measurement=plan['parent_signature'], changed_object_ids=plan['affected'],
                       removed_valid_pixels=plan['removed_valid'], removed_mask_pixels=plan['removed_mask'],
                       project_sha256=hashlib.sha256(original_project).hexdigest(),
                       registry_sha256=hashlib.sha256(original_registry).hexdigest())
        journal['stages'] = [dict(stage='backed_up', time=journal['time'])]
        atomic_json(backup / 'recovery.json', journal)
        expected_registry = original_registry
        recoverable_registry_values = {original_registry}
        def record_stage(stage, **details):
            journal.update(stage=stage, **details)
            journal['stages'].append(dict(stage=stage, time=timestamp()))
            atomic_json(backup / 'recovery.json', journal)
        try:
            _require(registry.read_bytes() == expected_registry and
                     tile_edit_signature(base) == plan['signature'], _CHANGED)
            selected = json.loads(original_registry.decode('utf-8'))
            selected.update(tiles={}, history=selected.get('history', []) +
                            [dict(time=timestamp(), tile_id=tile_id, version=None)])
            expected_registry = json.dumps(selected, ensure_ascii=False, indent=2).encode('utf-8')
            # A failed replacement may have left either complete version. Both
            # are ours; no unknown registry bytes are eligible for rollback.
            recoverable_registry_values.add(expected_registry)
            _atomic_bytes(registry, expected_registry)
            record_stage('prepared_selected')
            service._event(progress, 'mask_recovery', tr('Recovering object masks'), phase='prepared_selected')
            service._check_cancel(cancelled)
            candidate = dict(dataset, results_current=True)
            _require(service.results_are_current(candidate), _CHANGED)
            dataset['results_current'] = True
            result = correct_objects(project, dataset_id, plan['tile_name'], plan['affected'],
                                     plan['parent_signature'], plan['strokes'],
                                     progress=progress, cancelled=cancelled, keep_separate=True)
            record_stage('measurement_published', results_dir=dataset['results_dir'])
            service._event(progress, 'mask_recovery', tr('Recovering object masks'), phase='measurement_published')
            service._check_cancel(cancelled)
            _require(service.results_are_current(dataset) and registry.read_bytes() == expected_registry, _CHANGED)
            project.add_history('recover_tile_eraser', dataset_id=dataset_id, tile_id=tile_id,
                                source_edit=plan['version'], backup=str(backup),
                                changed_object_ids=plan['affected'], removed_mask_pixels=plan['removed_mask'])
            record_stage('completed')
            return dict(result, recovery_backup=str(backup), recovered_tile_id=tile_id,
                        recovered_mask_pixels=plan['removed_mask'], erased_valid_pixels=plan['removed_valid'],
                        background_erased_pixels=plan['removed_valid'] - plan['removed_mask'])
        except Exception as original_error:
            failures = []
            try:
                _require(registry.read_bytes() in recoverable_registry_values, _CHANGED)
                _atomic_bytes(registry, original_registry)
            except Exception as error:
                failures.append(str(error))
            # Keep references held by the caller valid while restoring every
            # project field. Inactive immutable outputs are retained for audit.
            restored = deepcopy(state)
            for reference, previous in zip(dataset_references, restored['datasets']):
                reference.clear()
                reference.update(previous)
            restored['datasets'] = dataset_references
            project.__dict__.clear()
            project.__dict__.update(restored)
            try:
                _atomic_bytes(project_path, original_project)
            except Exception as error:
                failures.append(str(error))
            try:
                project.catalog().synchronize()
            except (OSError, ValueError, sqlite3.Error):
                pass  # The JSON digest makes an unsynchronized derived catalog unusable.
            try:
                record_stage('rollback_failed' if failures else 'rolled_back',
                             rollback_errors=failures, rollback_time=timestamp())
            except Exception as error:
                failures.append(str(error))
            if failures:
                raise RuntimeError(tr(_ROLLBACK, path=str(backup))) from original_error
            raise
    finally:
        lock.unlock()
