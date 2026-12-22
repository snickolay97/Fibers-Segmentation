"""Project operations used by both the desktop UI and isolated workers."""
from pathlib import Path
from datetime import datetime, timezone
from contextlib import ExitStack, contextmanager
import csv
import hashlib
import io
import json
import os
import shutil
import tempfile
import uuid

from src.desktop.project import ProjectRevisionError, atomic_json, timestamp
from src.measurement_method import uses_current_method
from src.label_profiles import (CHANGED, INVALID, PROFILE_FILENAME, content_signature,
                                label_files, resolve_profile, verify_profile, write_profile)
from src.desktop.i18n import register_translations, tr
from src.default_settings import FACTORY_DEFAULTS, STRAIGHT_SHIFT_FIELDS, TIFF_VIEW_DEFAULTS
from .storage_names import (filesystem_path, next_measurement_path, readable_name, reserved_dataset_folders,
                            unused_file, new_version, version_path)
from .source_options import imported_options, measurement_matches_preparation, source_options
from .dataset_identity import active_tile_ids, dataset_matches, dataset_revision, file_sha256, published_revision_matches
from .identity_text import TILES_CHANGED, UNVERIFIED_LABELS
from .export_safety import in_synthetic_store, publish_new
from .file_revision import file_revision
from .project_ownership import can_reuse_dataset, require_current, require_owned_dataset, require_owned_path

INVALID_STILL = 'Cannot read {name}. Choose a valid single-frame PNG, JPEG, BMP or WebP image.'
SYNTHETIC_SOURCE = 'Synthetic data cannot be imported as an experimental source. Select an original image.'
CSV_CHANGED = 'The CSV does not match this measurement. Restore the complete version or measure again.'

HISTORICAL_TABLE = ('Read-only table. The local Otsu version is unverified. '
                    'Measure again before using these results and review the classes.')

register_translations({
    SYNTHETIC_SOURCE: 'Синтетические данные нельзя импортировать как экспериментальный источник. Выберите исходное изображение.',
    CSV_CHANGED: 'CSV не соответствует измерению. Восстановите версию целиком или повторите измерение.',
    INVALID_STILL: 'Не удалось прочитать {name}. Выберите исправное однокадровое изображение PNG, JPEG, BMP или WebP.',
    HISTORICAL_TABLE: ('Таблица только для чтения. Версия локального Otsu не подтверждена. '
                       'Перед использованием результатов повторите измерение и проверьте классы.'),
    'Tile edits changed during measurement. Recalculate the features.': 'Правки тайлов изменились во время измерения. Пересчитайте признаки.',
    'Tile file {name} is missing from both {path} and its excluded_tiles folder. Restore the complete dataset folder.':
        'Файл тайла {name} отсутствует и в {path}, и в подпапке excluded_tiles. Восстановите папку набора целиком.',
    'The saved preview no longer matches this TIFF. Calculate the selected TIFF preview again.':
        'Сохранённый предпросмотр больше не соответствует этому TIFF. Рассчитайте предпросмотр для выбранного TIFF заново.',
    'Select a supported display resolution.': 'Выберите доступное разрешение просмотра.',
}, hebrew={
    SYNTHETIC_SOURCE: 'אין לייבא נתונים סינתטיים כמקור ניסויי. בחרו תמונה מקורית.',
    CSV_CHANGED: 'קובץ ה־CSV אינו תואם למדידה. שחזרו את הגרסה המלאה או מדדו שוב.',
    INVALID_STILL: 'לא ניתן לקרוא את {name}. בחרו תמונה תקינה בעלת מסגרת אחת מסוג PNG, JPEG, BMP או WebP.',
    HISTORICAL_TABLE: ('הטבלה לקריאה בלבד. גרסת Otsu המקומי לא אומתה. '
                       'לפני השימוש בתוצאות, מדדו מחדש ובדקו את הסיווגים.'),
    'Tile edits changed during measurement. Recalculate the features.': 'עריכות האריחים השתנו במהלך המדידה. חשבו מחדש את התכונות.',
    'Tile file {name} is missing from both {path} and its excluded_tiles folder. Restore the complete dataset folder.':
        'קובץ האריח {name} חסר גם בתיקייה {path} וגם בתיקיית המשנה excluded_tiles. שחזרו את תיקיית המערך בשלמותה.',
    'The saved preview no longer matches this TIFF. Calculate the selected TIFF preview again.':
        'התצוגה השמורה כבר אינה תואמת ל־TIFF הזה. חשבו מחדש תצוגה מקדימה ל־TIFF הנבחר.',
    'Select a supported display resolution.': 'בחרו רזולוציית תצוגה נתמכת.',
})


def _copy_file(source, destination, cancelled=None):
    """Copy exact bytes in cancellable chunks, then preserve source metadata."""
    source, destination = Path(source), Path(destination)
    before = source_signature(source)
    with source.open('rb') as reader, destination.open('xb') as writer:
        while True:
            _check_cancel(cancelled)
            chunk = reader.read(4 * 1024 * 1024)
            if not chunk:
                break
            writer.write(chunk)
    if source_signature(source) != before:
        raise ValueError(tr('The source changed during import. Import it again.'))
    shutil.copystat(source, destination)


def _copy_dataset(source, destination, cancelled=None):
    """Copy a self-contained dataset into a new project-owned folder."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or source in destination.parents:
        raise ValueError(tr('The destination must be outside the imported dataset.'))
    for current, directories, files in os.walk(source, followlinks=False):
        _check_cancel(cancelled)
        current = Path(current)
        for entry in [current / name for name in directories + files]:
            # Reject symbolic links and entries that resolve outside the dataset
            # so the managed copy does not depend on external files.
            if entry.is_symlink() or source not in entry.resolve().parents:
                raise ValueError(tr('Linked files and folders cannot be imported as dataset data.'))
        target = destination / current.relative_to(source)
        target.mkdir(parents=True, exist_ok=True)
        for filename in files:
            _check_cancel(cancelled)
            _copy_file(current / filename, target / filename, cancelled=cancelled)


def add_sources(project, paths, progress=None, cancelled=None):
    """Inspect and stage each source image, then register only the finished local copy."""
    from src.image_io import STILL_FORMATS, inspect_tiff, open_tiff_array
    require_current(project)
    original = Path(project.path).read_bytes()
    staged_revisions = {}
    history_size = len(project.history)
    reserved = {str(Path(s['path']).resolve()).casefold() for s in project.sources if s.get('path')}
    added = []
    try:
        for index, path in enumerate(paths):
            _check_cancel(cancelled)
            source = Path(path).resolve()
            if in_synthetic_store(source):
                raise ValueError(tr(SYNTHETIC_SOURCE))
            signature = _source_revision(source)
            if any(_same_import(s, source, signature) for s in project.sources):
                continue
            ident = uuid.uuid4().hex
            parent = require_owned_path(project, Path(project.workspace) / 'sources')
            parent.mkdir(parents=True, exist_ok=True)
            name = readable_name(source.name)
            if source.suffix.lower() in STILL_FORMATS:
                name = readable_name(source.stem)[:100 - len(source.suffix)] + source.suffix
            target = unused_file(parent, name, reserved)
            _event(progress, 'sources', tr('Copying source into project: {name}', name=source.name),
                   current=index, total=len(paths))
            # Staging can exceed MAX_PATH even when the final source path fits.
            with tempfile.TemporaryDirectory(prefix='.import_', dir=filesystem_path(parent)) as temporary:
                staged = Path(temporary) / 'source'
                staged.mkdir()
                _copy_file(source, staged / source.name, cancelled=cancelled)
                _check_cancel(cancelled)
                if source.suffix.lower() in STILL_FORMATS:
                    from PIL import Image
                    try:
                        info = inspect_tiff(staged / source.name)
                        open_tiff_array(info)  # Reject incomplete files before publication.
                    except (OSError, ValueError, Image.DecompressionBombError) as exc:
                        raise ValueError(tr(INVALID_STILL, name=source.name)) from exc
                    _check_cancel(cancelled)
                else:
                    info = inspect_tiff(staged / source.name)
                    if info.get('solodata_synthetic'):
                        raise ValueError(tr(SYNTHETIC_SOURCE))
                if file_sha256(staged / source.name) != signature['sha256'] or _source_revision(source) != signature:
                    raise ValueError(tr('The source changed during import. Import it again.'))
                require_current(project)
                require_owned_path(project, target)
                publish_new(staged / source.name, target)
                staged_revisions[target] = file_revision(target)
            info.update(id=ident, path=str(target), original_path=str(source), sha256=signature['sha256'])
            project.sources.append(info)
            added.append(info)
            reserved.add(str(target).casefold())
    finally:
        # Earlier completed files remain usable if a later import is cancelled
        # or fails. A partially copied source is never added to project state.
        if added:
            try:
                project.add_history('add_sources', paths=[s['path'] for s in added])
            except Exception:
                # Undo only this call's provisional copies if the on-disk manifest
                # provably stayed at the original revision. An unknown commit
                # outcome is never a reason to discard a possibly referenced file.
                try:
                    unchanged = Path(project.path).read_bytes() == original
                except OSError:
                    unchanged = False
                if unchanged:
                    del project.sources[-len(added):]
                    del project.history[history_size:]
                    for target, revision in staged_revisions.items():
                        require_owned_path(project, target)
                        if (revision[-1] is not None and target.is_file()
                                and file_revision(target) == revision):
                            target.unlink()
                raise
    return added


def dataset_manifest(dataset):
    from src.partition_geometry import find_dataset_manifest, read_manifest
    return read_manifest(find_dataset_manifest(dataset['path']))


def tile_records(dataset, *, filename=None, manifest=None):
    """Combine saved tile geometry with the live inclusion state of model files."""
    base = Path(dataset['path'])
    from src.tile_edits import active_tile_edits, effective_tile_record
    edits = active_tile_edits(base)
    from src.black_tiles import exclusion_state
    state = exclusion_state(base)['tiles']
    records = []
    if manifest is None:
        manifest = dataset_manifest(dataset)
    for tile in manifest['tiles']:
        tile_filename = tile['filename']
        if filename is not None and tile_filename != filename:
            continue
        excluded = not (base / tile_filename).is_file()
        if excluded and not (base / 'excluded_tiles' / tile_filename).is_file():
            raise ValueError(tr(
                'Tile file {name} is missing from both {path} and its excluded_tiles folder. Restore the complete dataset folder.',
                name=tile_filename, path=base))
        record = effective_tile_record(base, tile, edits)
        record.update(excluded=excluded, exclusion_reason=state.get(str(tile['id']), {}).get('kind'))
        records.append(record)
    return records


def hit_test_tile(dataset, x, y):
    """Resolve exact ownership, including irregular and overlapping crop rectangles."""
    import cv2
    from src.partition_geometry import read_tile_image
    manifest = dataset_manifest(dataset)
    height, width = manifest['image_shape']
    x, y = int(x), int(y)
    if not (0 <= x < width and 0 <= y < height):
        return None
    for rec in manifest['tiles']:
        if rec['x1'] <= x < rec['x2'] and rec['y1'] <= y < rec['y2']:
            mask = read_tile_image(Path(dataset['path']) / rec['valid_mask'], cv2.IMREAD_GRAYSCALE)
            if mask is None:
                raise ValueError(tr('Не удалось прочитать маску принадлежности тайла.'))
            owned = bool(mask[y - rec['y1'], x - rec['x1']])
            del mask
            if owned:
                return rec['id']
    return None


def mark_reviewed(project, dataset_id):
    dataset = project.get_dataset(dataset_id)
    dataset['reviewed'] = True
    dataset['status'] = 'ready' if dataset.get('labels_dir') else 'awaiting_annotations'
    project.add_history('mark_reviewed', dataset_id=dataset_id)


@contextmanager
def _tile_change(project, dataset):
    """Retain the original model paths, audit file and in-memory state until JSON commits."""
    from src.black_tiles import STATE_FILE
    from src.tile_manager import TileManager
    require_owned_dataset(project, dataset)
    base = Path(dataset['path'])
    revision = project.revision
    original = dataset.copy()

    def before_write(planned):
        # Inspect all effective destinations, including raw moves, before any rename.
        resources.enter_context(project.write_guard())
        if project.revision != revision:
            # A progress callback may have changed this very handle while
            # automatic exclusion was still examining the native images.
            raise ProjectRevisionError()
        require_owned_dataset(project, dataset)
        state = filesystem_path(require_owned_path(project, base / STATE_FILE))
        for source, target in planned:
            require_owned_path(project, source)
            require_owned_path(project, target)
        if state.exists():
            # Stage a byte-for-byte backup before moving tiles. Restoring it by
            # rename does not require rewriting the sidecar on a full disk.
            directory = resources.enter_context(tempfile.TemporaryDirectory(
                prefix='.prior_', dir=filesystem_path(base)))
            backup = Path(directory) / STATE_FILE
            shutil.copy2(state, backup)
            rollback.callback(os.replace, backup, state)
        else:
            rollback.callback(state.unlink, missing_ok=True)

    raw = Path(dataset['raw_path']).parent if dataset.get('raw_path') else None
    with ExitStack() as resources, ExitStack() as rollback:
        try:
            yield TileManager(output_dir=base.parent, raw_output_dir=raw,
                              before_write=before_write, rollback=rollback)
        except BaseException:
            if project.revision == revision:
                dataset.clear()
                dataset.update(original)
            else:
                # The manifest already names the new state, even if a later
                # acknowledgment or refresh failed.
                rollback.pop_all()
            raise
        rollback.pop_all()


def exclusion(project, dataset_id, specs, excluded=True):
    """Change the active tiles and retire measurements based on the old set."""
    dataset = project.get_dataset(dataset_id)
    base = Path(dataset['path'])
    with _tile_change(project, dataset) as manager:
        count = manager.exclude(base.name, specs) if excluded else manager.restore(base.name, specs)
        if count:
            dataset['last_csv'] = None
            dataset['results_current'] = False
            dataset['status'] = 'ready' if dataset.get('labels_dir') else 'awaiting_annotations'
            project.add_history('exclude' if excluded else 'restore', dataset_id=dataset_id, specs=specs, count=count)
    return {'count': count, 'excluded': excluded}


def exclude_black_tiles(project, dataset_id, progress=None, cancelled=None):
    """Audit only project-owned pixels; retire results when inclusion changes."""
    from src.overview_reconstructor import HighResOverviewReconstructor
    from . import black_tile_text as black_tile_text  # Register automatic tile exclusion messages in the worker.
    dataset = project.get_dataset(dataset_id)
    base = Path(dataset['path']).resolve()
    require_owned_path(project, base / 'overview')
    with _tile_change(project, dataset) as manager:
        report = manager.exclude_black(base.name, progress, cancelled)
        if report['count']:
            dataset.update(results_current=False, last_csv=None)
            project.add_history('exclude_black_tiles', dataset_id=dataset_id, **report)
    # Always refresh this first-audit map so older manual exclusions get labels too.
    HighResOverviewReconstructor().reconstruct_dataset(base,
        target_dim=(dataset.get('settings') or project.settings).get('overview_size',6000),
        progress=progress,cancelled=cancelled)
    return dict(status='completed',**report)


def inspect_labels(project, dataset_id):
    from src.block3_feature_extractor import inspect_labels as inspect
    dataset = project.get_dataset(dataset_id)
    folder, profile = _measurement_labels(project, dataset)
    return inspect(dataset['path'], folder, polygon_profile=profile)


def verify_measurement_csv(dataset, *, digest=None, run=None):
    """Check the bytes used by a consumer against the original signed run, when available."""
    folder = Path(dataset['results_dir']).resolve()
    source = Path(dataset.get('last_csv') or '').resolve()
    if source.parent != folder or not source.is_file():
        raise ValueError(tr(CSV_CHANGED))
    if run is None:
        run = json.loads((folder / 'measurement_run.json').read_bytes())
        if not isinstance(run, dict) or dataset.get('measurement_signature') != fingerprint(run):
            raise ValueError(tr(CSV_CHANGED))
    if 'csv_sha256' in run:
        actual = file_sha256(source, cached=True) if digest is None else digest
        if run['csv_sha256'] != actual:
            raise ValueError(tr(CSV_CHANGED))


def read_results(dataset, *, allow_historical=False):
    path = dataset.get('last_csv')
    status = measurement_status(dataset)
    if (not path or not Path(path).is_file()
            or status != 'current' and not (allow_historical and status == 'historical')):
        return [], []
    raw = Path(path).read_bytes()
    verify_measurement_csv(dataset, digest=hashlib.sha256(raw).hexdigest())
    with io.StringIO(raw.decode('utf-8-sig'), newline='') as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def export_csv(dataset, destination, *, project=None):
    from src.desktop.object_labels import validate_export_destination
    source = dataset.get('last_csv')
    if not source or not results_are_current(dataset) or not Path(source).is_file():
        raise ValueError(tr('У набора нет актуальной таблицы признаков.'))
    target = validate_export_destination(dataset, destination, extension='csv', project=project)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.export_', dir=target.parent) as temporary:
        staged = Path(temporary) / 'features.csv'
        shutil.copy2(source, staged)
        verify_measurement_csv(dataset, digest=file_sha256(staged))
        publish_new(staged, target, project=project, source=source)
    return str(target)


def get_object_labels(dataset, *, current=None, project=None):
    """Load manual targets belonging to the selected measurement version."""
    from src.desktop.object_labels import load_object_labels
    return load_object_labels(dataset, current=current, project=project)


def assign_object_class(project, dataset_id, tile_name, object_id, class_key, *, compact=False):
    from src.desktop.object_labels import save_object_class
    dataset = project.get_dataset(dataset_id)
    require_owned_dataset(project, dataset)
    report = save_object_class(dataset, tile_name, object_id, class_key, compact=compact, project=project)
    # The durable event is committed with the target. JSON is only a later
    # checkpoint, so a click never rewrites the growing project history.
    if report.get('audit_event'):
        project.history.append(report['audit_event'])
    return report


def export_training_csv(dataset, destination, only_labeled=True, *, project=None):
    from src.desktop.object_labels import write_training_csv
    return write_training_csv(dataset, destination, only_labeled=only_labeled, project=project)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _settings_fingerprints(source, settings, **extra):
    """Reuse older runs only where omitted tiling fields have equivalent defaults."""
    key = fingerprint(dict(source=source, settings=settings, **extra))
    omissions = [()]
    if settings['search_window_end'] is None:
        omissions.append(('search_window_end',))
        if all(settings[field] == FACTORY_DEFAULTS[field] for field in STRAIGHT_SHIFT_FIELDS):
            omissions.append(('search_window_end', *STRAIGHT_SHIFT_FIELDS))
    if not settings.get('auto_protection', False):
        omissions += [(*fields, 'auto_protection') for fields in omissions]
    compatible = {key}
    for fields in omissions[1:]:
        previous = {field: value for field, value in settings.items() if field not in fields}
        compatible.add(fingerprint(dict(source=source, settings=previous, **extra)))
    return key, compatible


def source_signature(path):
    path = Path(path).resolve()
    stat = path.stat()
    return dict(path=str(path), size=stat.st_size, mtime_ns=stat.st_mtime_ns)


def _source_revision(path):
    """Use the actual TIFF bytes at reuse boundaries, even with a preserved mtime."""
    return dict(source_signature(path), sha256=file_sha256(path))


def _same_import(item, path, signature):
    if not item.get('path'):
        return False
    owned = Path(item['path']).resolve()
    if path != owned and (not item.get('original_path') or path != Path(item['original_path']).resolve()):
        return False
    if item.get('sha256', signature['sha256']) != signature['sha256']:
        return False
    return owned.is_file() and file_sha256(owned) == signature['sha256']


def _verified_revision(base, *, measurement_inputs=None):
    revision = dataset_revision(base, measurement_inputs=measurement_inputs)
    if published_revision_matches(base, revision=revision) is False:
        raise ValueError(tr(TILES_CHANGED))
    return revision


def _checked_tiles(dataset, *, measurement_inputs=None):
    """Unversioned tiles get a baseline only on a successful new measurement."""
    try:
        actual = _verified_revision(dataset['path'], measurement_inputs=measurement_inputs)
        if 'content_revision' in dataset and dataset['content_revision'] != actual:
            raise ValueError(tr(TILES_CHANGED))
        return actual
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(tr(TILES_CHANGED)) from exc


def measurement_status(dataset):
    """Keep input validity separate from eligibility under the local Otsu revision."""
    return _measurement_status(dataset, per_tile=False)


def _measurement_status(dataset, *, per_tile):
    """Only isolated mask measurements check each original tile separately."""
    if not dataset.get('results_current') or not dataset.get('results_dir'):
        return 'stale'
    try:
        from src.tile_edits import tile_edit_signature
        run = json.loads((Path(dataset['results_dir']) / 'measurement_run.json').read_text(encoding='utf-8'))
        manifest = dataset_manifest(dataset)
        verify_measurement_csv(dataset, run=run)
        if (run['manifest_signature'] != fingerprint(manifest)
                or (run.get('content_revision') is not None and run['content_revision'] != dataset.get('content_revision'))
                or ('content_revision' in dataset and not per_tile and not dataset_matches(dataset, cached=True))
                or not measurement_matches_preparation(dataset, run, manifest)
                or run['annotation_signature'] != content_signature(dataset.get('labels_dir'))
                or run['active_tile_ids'] != [r['id'] for r in tile_records(dataset) if not r['excluded']]
                or run.get('tile_edit_signature', {}) != tile_edit_signature(dataset['path'])):
            return 'stale'
        if not uses_current_method(run):
            return 'historical'
        if dataset.get('measurement_signature') != fingerprint(run):
            return 'stale'
        return 'current'
    except (OSError, ValueError, KeyError, TypeError):
        return 'stale'


def results_are_current(dataset):
    """Only a current measurement can supply labels, exports and downstream analyses."""
    return measurement_status(dataset) == 'current'


def _check_cancel(cancelled):
    from src.app_settings import PipelineCancelled
    if cancelled and cancelled():
        raise PipelineCancelled(tr('Обработка остановлена пользователем.'))


def _event(progress, stage, message, **details):
    if progress:
        progress(dict(stage=stage, message=message, **details))


def connect_dataset(project, dataset_path, progress=None, cancelled=None, *,
                    check_selection=False, selection_token=None):
    """Validate and import a prepared dataset before enabling local review."""
    from src.partition_geometry import validate_dataset, validate_first_revision
    _check_cancel(cancelled)
    require_current(project)
    base = Path(dataset_path).resolve()
    _event(progress, 'validation', tr('Проверка сохранённого набора'))
    manifest = validate_first_revision(base)
    from src.tile_edits import tile_edit_signature
    imported_edits = tile_edit_signature(base)
    revision = _verified_revision(base)
    imported_ids = active_tile_ids(base, manifest)
    duplicate = prior = None
    for candidate in reversed(project.datasets):
        _check_cancel(cancelled)
        local = Path(candidate['path']).resolve() == base
        if not local and (candidate.get('imported_from') != str(base)
                          or candidate.get('imported_edit_signature', {}) != imported_edits):
            continue
        if (candidate.get('content_revision') != revision or not can_reuse_dataset(project, candidate)
                or not dataset_matches(candidate)):
            continue
        # Local review may have changed since import. Compare the original selection only.
        if local or candidate.get('imported_active_tile_ids') == imported_ids:
            duplicate = candidate
            break
        if prior is None:
            prior = candidate
    if duplicate:
        project.active_dataset_id = duplicate['id']
        project.save()
        return {'status': 'completed', 'dataset': duplicate, 'reused': True}
    if prior is not None and check_selection:
        token = fingerprint([str(base), revision, imported_edits, imported_ids, prior['id']])
        if selection_token != token:
            previous = prior.get('imported_active_tile_ids')
            details = dict(previous_active_count=None)
            if isinstance(previous, list) and all(type(tile_id) is int for tile_id in previous):
                before, after = set(previous), set(imported_ids)
                added, removed = sorted(after - before), sorted(before - after)
                details.update(previous_active_count=len(previous), added_count=len(added), removed_count=len(removed),
                               added_ids=added[:10], removed_ids=removed[:10])
            return dict(status='completed', confirm_changed_selection=True, dataset_path=str(base),
                        active_count=len(imported_ids), selection_token=token, **details)
    ident = uuid.uuid4().hex
    require_current(project)
    parent = require_owned_path(project, Path(project.workspace) / 'datasets')
    parent.mkdir(parents=True, exist_ok=True)
    _event(progress, 'validation', tr('Copying prepared tiles into project'))
    with tempfile.TemporaryDirectory(prefix='.import_', dir=parent) as temporary:
        staged = Path(temporary) / base.name
        _copy_dataset(base, staged, cancelled=cancelled)
        copied_manifest = validate_dataset(staged, require_v3=True)
        saved_settings, calibration = imported_options(copied_manifest)
        if (copied_manifest != manifest or tile_edit_signature(staged) != imported_edits
                or _verified_revision(staged) != revision or _verified_revision(base) != revision
                or active_tile_ids(staged, copied_manifest) != imported_ids
                or active_tile_ids(base, manifest) != imported_ids
                or tile_edit_signature(base) != imported_edits):
            raise ValueError(tr('The dataset changed during import. Import it again.'))
        _check_cancel(cancelled)
        target = version_path(parent, 'Imported_' + readable_name(base.name),
                              occupied=reserved_dataset_folders(project, parent))
        from src.tile_manager import TileManager
        black_report = TileManager(output_dir=staged.parent).exclude_black(staged.name,progress,cancelled)
        if black_report['count']:
            from src.overview_reconstructor import HighResOverviewReconstructor
            HighResOverviewReconstructor().reconstruct_dataset(staged,
                target_dim=project.settings.get('overview_size',6000),progress=progress,cancelled=cancelled)
        require_current(project)
        require_owned_path(project, target)
        os.rename(staged, target)
    info = dict(id=ident, name=manifest.get('source_name', base.name),
                path=str(target), raw_path=None, source_path=None, status='awaiting_review',
                settings=saved_settings, calibration=calibration, content_revision=revision,
                labels_dir=None, results_dir=None, last_csv=None, reviewed=False,
                results_current=False, created_at=timestamp(), imported=True, imported_from=str(base),
                imported_edit_signature=imported_edits, imported_active_tile_ids=imported_ids)
    project.datasets.append(info)
    project.active_dataset_id = info['id']
    project.add_history('connect_dataset', dataset_id=info['id'], path=str(base))
    return {'status': 'completed', 'dataset': info, 'tiles': len(manifest['tiles'])}


def prepare(project, source_ids=None, settings=None, progress=None, cancelled=None):
    """Prepare a batch with per-source calibration and independently saved runs."""
    from src.app_settings import PipelineSettings, PipelineCancelled
    from src.pipeline_manager import BiomedicalPipelineManager
    from src.partition_geometry import validate_dataset
    from src.desktop.provenance import runtime_provenance
    base_options = PipelineSettings.from_dict(settings or project.settings).validate()
    project.settings = base_options.to_dict()
    selected = [s for s in project.active_sources if not source_ids or s['id'] in source_ids]
    if not selected:
        raise ValueError(tr('Добавьте и выберите исходные снимки.'))
    overall = dict(status='completed', processed=0, skipped=0, failed=0, datasets=[], errors=[])
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:8]
    runtime = runtime_provenance()
    run_base = None
    used_names = set()
    project.add_history('prepare_start', run_id=run_id, settings=base_options.to_dict())
    for index, source in enumerate(selected):
        _check_cancel(cancelled)
        signature = _source_revision(source['path'])
        options, calibration = source_options(project, base_options.to_dict(), source=source)
        key, compatible_keys = _settings_fingerprints(signature, options.to_dict())
        existing = next((d for d in reversed(project.datasets)
                         if d.get('preparation_key') in compatible_keys and d.get('status') not in ('error', 'cancelled', 'interrupted')
                         and d.get('path') and d.get('calibration') == calibration
                         and d.get('source_signature') == signature), None)
        if existing:
            # A matching fingerprint is only a candidate. Check the stored
            # artifacts before treating that dataset as ready for review.
            try:
                validate_dataset(existing['path'], require_v3=True)
                if not dataset_matches(existing) or (existing.get('raw_path') and
                        existing.get('raw_revision') != _verified_revision(existing['raw_path'])):
                    raise ValueError(tr(TILES_CHANGED))
                overall['skipped'] += 1
                overall['datasets'].append(existing['id'])
                project.active_dataset_id = existing['id']
                _event(progress, 'prepare', tr('Проверенный набор используется повторно'), dataset=source['name'], current=index + 1, total=len(selected))
                continue
            except (ValueError, OSError):
                # Keep the existing version and its review history intact.
                pass
        if run_base is None:
            runs = require_owned_path(project, Path(project.workspace) / 'runs')
            run_base = new_version(runs, 'Preparation', occupied=reserved_dataset_folders(project, runs))
        name = Path(source['path']).stem
        source_run = run_base if name.casefold() not in used_names else new_version(run_base, readable_name(name))
        used_names.add(name.casefold())
        dataset = dict(id=uuid.uuid4().hex, name=Path(source['path']).stem,
                       path=str(source_run / 'tiles' / Path(source['path']).stem),
                       raw_path=str(source_run / 'raw' / Path(source['path']).stem) if options.save_raw_tiles else None,
                       source_path=source['path'], source_id=source['id'], status='running',
                       stage='prepare', run_id=run_id, settings=options.to_dict(),
                       preparation_key=key, source_signature=signature, labels_dir=None,
                       results_dir=None, last_csv=None, reviewed=False, results_current=False,
                       runtime=runtime, created_at=timestamp())
        dataset['calibration'] = calibration
        project.datasets.append(dataset)
        project.active_dataset_id = dataset['id']
        project.save()
        _event(progress, 'prepare', tr('Подготовка {name}', name=source['name']), dataset=source['name'], current=index, total=len(selected))
        try:
            manager = BiomedicalPipelineManager(input_dir=str(Path(source['path']).parent),
                input_files=[source['path']], output_dir=str(source_run / 'tiles'),
                raw_output_dir=str(source_run / 'raw'), labels_dir=str(source_run / 'labels'),
                features_dir=str(source_run / 'features'), settings=options, calibration=calibration,
                progress=progress, cancelled=cancelled)
            result = manager.run('filter_and_slice')
            if result.get('cancelled'):
                raise PipelineCancelled(tr('Обработка остановлена.'))
            if result.get('failed') or not (result.get('processed') or result.get('skipped')):
                raise ValueError(_summary_error(result))
            validate_dataset(dataset['path'], require_v3=True)
            exclude_black_tiles(project,dataset['id'],progress,cancelled)
            if _source_revision(source['path']) != signature:
                raise ValueError(tr('The source changed during import. Import it again.'))
            dataset['content_revision'] = _verified_revision(dataset['path'])
            if dataset.get('raw_path'):
                dataset['raw_revision'] = _verified_revision(dataset['raw_path'])
            dataset['status'] = 'awaiting_review'
            dataset['stage'] = 'tiles'
            dataset['completed_at'] = timestamp()
            overall['processed'] += 1
            overall['datasets'].append(dataset['id'])
        except PipelineCancelled:
            dataset['status'] = 'cancelled'
            project.add_history('prepare_cancelled', dataset_id=dataset['id'])
            raise
        except Exception as error:
            dataset['status'] = 'error'
            dataset['error'] = str(error)
            overall['failed'] += 1
            overall['errors'].append(dict(dataset=dataset['name'], error=str(error)))
            _event(progress, 'error', str(error), dataset=dataset['name'])
        finally:
            project.save()
        _event(progress, 'prepare', tr('Набор обработан'), dataset=source['name'], current=index + 1, total=len(selected))
    overall['status'] = 'failed' if overall['failed'] else 'completed'
    project.add_history('prepare_finished', summary=overall)
    return overall


def _summary_error(summary):
    errors = summary.get('errors') or []
    if errors:
        first = errors[0]
        return str(first.get('error', first) if isinstance(first, dict) else first)
    for item in summary.get('datasets', []):
        if isinstance(item, dict) and item.get('error'):
            return item['error']
    return tr('Подготовка не завершилась. Подробности в журнале выполнения.')


def _measurement_labels(project, dataset, labels_mode=None):
    """Keep a draft separate until the run that consumes it can be committed."""
    draft = dataset.get('pending_labels')
    if draft is not None:
        if not isinstance(draft, dict) or not isinstance(draft.get('folder'), str):
            raise ValueError(tr(INVALID))
        root = Path(project.workspace)
        folder = require_owned_path(project, root / draft['folder'])
        if (not folder.is_relative_to(root / 'annotations') or Path(draft['folder']).is_absolute()
                or not draft.get('signature') or not draft.get('polygon_profile')):
            raise ValueError(tr(INVALID))
        expected = draft['signature']
        profile = draft['polygon_profile']
    elif dataset.get('labels_dir'):
        folder = Path(dataset['labels_dir'])
        expected = dataset.get('labels_signature')
        # Project-managed versions imported before D3 used inclusive OpenCV filling.
        profile = dataset.get('polygon_profile', 'legacy')
        if not expected:
            # An unsigned legacy folder is usable only on an explicit TXT-only
            # request with complete coverage. A missing file must never mean auto.
            if profile != 'legacy' or labels_mode not in ('annotations_only', 'require_annotations'):
                raise ValueError(tr(UNVERIFIED_LABELS))
            records = tile_records(dataset)
            matched = label_files(folder, records) if folder.is_dir() else {}
            if any(Path(r['filename']).stem+'.txt' not in matched
                   for r in records if not r['excluded']):
                raise ValueError(tr(UNVERIFIED_LABELS))
    else:
        absent = Path(project.workspace) / '.missing_labels'
        if (dataset.get('labels_signature') or dataset.get('polygon_profile') or absent.exists()
                or dataset.get('labels_mode') in ('annotations_only', 'require_annotations')):
            raise ValueError(tr(UNVERIFIED_LABELS))
        # A lost pointer and a project with no import history are different
        # even if the project document has lost all three annotation fields.
        # A recovery placeholder can reserve a version number without a run.
        if (dataset.get('measurement_signature') or dataset.get('last_csv')
                or (dataset.get('results_dir') and Path(dataset['results_dir']).is_dir())):
            try:
                previous = Path(dataset['results_dir']) / 'measurement_run.json'
                run = json.loads(previous.read_text(encoding='utf8'))
                if run['annotation_signature'] != content_signature(None):
                    raise ValueError(tr(UNVERIFIED_LABELS))
            except (OSError, ValueError, TypeError, KeyError) as exc:
                raise ValueError(tr(UNVERIFIED_LABELS)) from exc
        return str(absent), 'pixel_edges'
    if not folder.is_dir() or (expected and expected != content_signature(folder)):
        raise ValueError(tr(CHANGED))
    if profile != 'legacy':
        if profile != verify_profile(folder, tile_records(dataset)):
            raise ValueError(tr(INVALID))
    elif draft is not None or (folder / PROFILE_FILENAME).exists():
        raise ValueError(tr(INVALID))
    return str(folder), profile


def discard_pending_labels(project, dataset_id, progress=None, cancelled=None):
    """Drop the reference, preserving imported files and the active version."""
    dataset = project.get_dataset(dataset_id)
    require_current(project)
    _check_cancel(cancelled)
    if 'pending_labels' not in dataset:
        raise ValueError(tr('No pending annotations to discard.'))
    draft = dataset.pop('pending_labels')
    try:
        project.add_history('discard_pending_labels', dataset_id=dataset_id)
    except Exception:
        dataset['pending_labels'] = draft
        raise
    return dict(status='completed')


def import_labels(project, dataset_id, labels_source, progress=None, cancelled=None,
                  *, polygon_profile=None, expected_signature=None):
    """Copy and validate matched files without invalidating current measurements."""
    from src.block3_feature_extractor import inspect_labels as inspect
    from src.yolo_polygons import iter_polygons, validate_indices

    dataset = project.get_dataset(dataset_id)
    require_owned_dataset(project, dataset)
    source = Path(labels_source).resolve()
    if not source.is_dir():
        raise ValueError(tr('Выберите папку с текстовыми файлами разметки.'))
    _check_cancel(cancelled)
    _event(progress, 'labels', tr('Проверка полигонов разметки'))
    before = content_signature(source)
    if expected_signature is not None and before != expected_signature:
        raise ValueError(tr(CHANGED))
    records = tile_records(dataset)
    known = {Path(r['filename']).stem + '.txt': r for r in records}
    files = label_files(source, records)
    matched = [file for name, file in files.items() if name in known]
    if not matched:
        raise ValueError(tr('No matching tile files were found. Select a folder with TXT files named after these tiles.'))
    profile = resolve_profile(source, polygon_profile, matched=matched)
    if profile == 'legacy':
        raise ValueError(tr(INVALID))
    if (source / PROFILE_FILENAME).exists():
        verify_profile(source, records)
    target = version_path(Path(project.workspace) / 'annotations' / readable_name(dataset['name']), 'Labels')
    require_owned_path(project, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.import_', dir=target.parent) as temporary:
        staged = Path(temporary) / 'labels'
        staged.mkdir()
        for file in matched:
            _copy_file(file, staged / file.name, cancelled)
        if before != content_signature(source):
            raise ValueError(tr(CHANGED))
        # Include excluded tiles. They may later rejoin the active measurement.
        for file in staged.glob('*.txt'):
            _check_cancel(cancelled)
            record = known[file.name]
            for line, _, points in iter_polygons(file, profile):
                if profile == 'pixel_indices':
                    try:
                        validate_indices(points, record['transform']['output_shape'])
                    except ValueError as error:
                        raise ValueError(tr('{path}, line {line}. {reason}', path=file.name,
                                            line=line, reason=str(error))) from error
        write_profile(staged, profile, records)
        report = inspect(dataset['path'], str(staged), polygon_profile=profile)
        if report['errors']:
            raise ValueError(tr('Разметка содержит ошибки:\n') + '\n'.join(str(e) for e in report['errors'][:20]))
        report['orphan_names'] = sorted(files.keys() - known.keys())
        signature = content_signature(staged)
        _check_cancel(cancelled)
        require_current(project)
        require_owned_path(project, target)
        os.rename(staged, target)
    prior = dict(dataset)
    dataset['pending_labels'] = dict(folder=target.relative_to(project.workspace).as_posix(),
                                     signature=signature, polygon_profile=profile, report=report)
    try:
        project.add_history('import_labels', dataset_id=dataset_id, source=str(source), report=report,
                            signature=signature, polygon_profile=profile, pending=True)
    except Exception:
        dataset.clear()
        dataset.update(prior)
        raise
    return dict(status='completed', report=report, labels_dir=str(target), polygon_profile=profile, pending=True)


def extract(project, dataset_id, labels_mode='annotations_only', settings=None, progress=None, cancelled=None):
    """Measure active native tiles and publish a new results version with provenance."""
    from src.block3_feature_extractor import TopologicalFeatureExtractor, inspect_labels as inspect
    from src.partition_geometry import validate_first_revision
    dataset = project.get_dataset(dataset_id)
    from src.tile_edits import tile_edit_signature
    require_owned_dataset(project, dataset)
    edit_signature = tile_edit_signature(dataset['path'])
    measurement_inputs = {}
    revision = _checked_tiles(dataset, measurement_inputs=measurement_inputs)
    validate_first_revision(dataset['path'])
    options, calibration = source_options(project, settings or project.settings or dataset.get('settings'), dataset=dataset)
    if labels_mode not in ('auto', 'annotations_only', 'require_annotations'):
        raise ValueError(tr('Неизвестный режим получения объектов.'))
    labels, profile = _measurement_labels(project, dataset, labels_mode)
    signature = content_signature(labels)
    manifest_signature = fingerprint(dataset_manifest(dataset))
    active_ids = [r['id'] for r in tile_records(dataset) if not r['excluded']]
    report = inspect(dataset['path'], labels, polygon_profile=profile)
    if report['errors']:
        raise ValueError(tr('Исправьте ошибки разметки перед расчётом.') + '\n'
                         + '\n'.join(item['error'] for item in report['errors'][:20]))
    if labels_mode == 'require_annotations' and report['missing']:
        raise ValueError(tr('Для части активных тайлов отсутствуют файлы разметки.'))
    if profile == 'legacy' and not dataset.get('labels_signature') and report['missing']:
        raise ValueError(tr(UNVERIFIED_LABELS))
    if labels_mode == 'annotations_only' and not (report['annotated'] or report['empty']):
        raise ValueError(tr('Сначала импортируйте разметку или выберите автоматическое выделение объектов.'))
    _check_cancel(cancelled)
    # A crash, cancellation or invalid component must leave both active pointers intact.
    prior = dict(dataset)
    out = require_owned_path(project, next_measurement_path(project, dataset))
    extractor = TopologicalFeatureExtractor(image_dir=dataset['path'], labels_dir=labels,
        output_dir=str(out), large_image_name=dataset['name'], settings=options,
        progress=progress, cancelled=cancelled, labels_mode=labels_mode, allow_legacy=False,
        polygon_profile=profile, measurement_inputs=measurement_inputs)
    summary = extractor.execute()
    _check_cancel(cancelled)
    if tile_edit_signature(dataset['path']) != edit_signature:
        raise ValueError(tr('Tile edits changed during measurement. Recalculate the features.'))
    if (summary['annotation_signature'] != signature or summary['polygon_profile'] != profile
            or signature != content_signature(labels)):
        raise ValueError(tr(CHANGED))
    provenance = dict(dataset_id=dataset_id, dataset_path=dataset['path'],
        calibration=calibration, content_revision=revision, local_otsu_method=summary['local_otsu_method'],
        object_locations_sha256=hashlib.sha256((out/'verification_masks'/'object_locations.json').read_bytes()).hexdigest(),
        csv_sha256=hashlib.sha256(Path(summary['csv_path']).read_bytes()).hexdigest(),
        manifest_signature=manifest_signature, settings=options.to_dict(),
        annotation_signature=signature, polygon_profile=profile, labels_mode=labels_mode,
        tile_edit_signature=edit_signature, active_tile_ids=active_ids,
        time=timestamp(), summary=summary)
    from src.desktop.provenance import runtime_provenance
    provenance['runtime'] = runtime_provenance()
    atomic_json(out / 'measurement_run.json', provenance)
    _check_cancel(cancelled)
    require_current(project)
    if _checked_tiles(dataset) != revision:
        raise ValueError(tr(TILES_CHANGED))
    if (manifest_signature != fingerprint(dataset_manifest(dataset))
            or active_ids != [r['id'] for r in tile_records(dataset) if not r['excluded']]
            or tile_edit_signature(dataset['path']) != edit_signature
            or signature != content_signature(labels)):
        raise ValueError(tr(CHANGED))
    if 'pending_labels' in dataset:
        dataset.pop('pending_labels')
        dataset.update(labels_dir=labels, labels_signature=signature, polygon_profile=profile)
    elif profile == 'legacy' and not dataset.get('labels_signature'):
        dataset['labels_signature'] = signature
    dataset.update(status='completed', stage='features', content_revision=revision, results_dir=str(out), last_csv=summary['csv_path'],
                   results_current=True, labels_mode=labels_mode, objects=summary['objects'],
                   measured_at=timestamp(), measurement_signature=fingerprint(provenance))
    try:
        project.add_history('extract_finished', dataset_id=dataset_id,
                            summary={k: v for k, v in summary.items() if k != 'annotation_tiles'})
    except Exception:
        dataset.clear()
        dataset.update(prior)
        raise
    return summary


def use_saved_tile_edit(project, dataset_id, tile_id, metadata_file=None, restore=False,
                        progress=None, cancelled=None):
    from .tile_edit import TileEditContext, activate_tile_version, import_saved_tile_edit
    dataset = project.get_dataset(dataset_id)
    require_owned_dataset(project, dataset)
    record = next(r for r in tile_records(dataset) if r['id'] == tile_id)
    context = TileEditContext(project.workspace, dataset_id, dataset['path'], record, 'native',
                              expected_revision=record.get('edit_reference'))
    _check_cancel(cancelled)
    if restore:
        activate_tile_version(context, None)
        path = None
    else:
        imported = (dataset.get('imported_edit_signature') or {}).get(str(tile_id)) if dataset.get('imported') else None
        path = import_saved_tile_edit(context, metadata_file, imported=imported)
    dataset['results_current'] = False
    project.add_history('tile_edit_restored' if restore else 'tile_edit_imported',
                        dataset_id=dataset_id, tile_id=tile_id, path=str(path) if path else None)
    return dict(status='completed', tile_id=tile_id, path=str(path) if path else None)


def overview(project, dataset_id, full_resolution=False, progress=None, cancelled=None):
    from src.overview_reconstructor import HighResOverviewReconstructor
    dataset = project.get_dataset(dataset_id)
    _check_cancel(cancelled)
    require_owned_dataset(project, dataset)
    require_owned_path(project, Path(dataset['path']) / 'overview')
    target_dim = (max(dataset_manifest(dataset)['image_shape']) if full_resolution else
                  (dataset.get('settings') or project.settings).get('overview_size', 6000))
    result = HighResOverviewReconstructor().reconstruct_dataset(dataset['path'],
        target_dim=target_dim,
        progress=progress, cancelled=cancelled)
    return dict(status='completed', path=str(result), full_resolution=bool(full_resolution))


def _native_preview_layers(cached, root, shape, opened):
    """Open a compatible pair of managed native preview artifacts."""
    import tifffile
    from src.image_io import _close_mapping

    paths, layers = {}, []
    for key in ('native_filtered_path', 'native_mask_path'):
        try:
            path = Path(cached[key]).resolve()
            if root not in path.parents or not path.is_file():
                return {}, ()
            pixels = tifffile.memmap(path, mode='r')
            opened.callback(_close_mapping, pixels)
            if pixels.shape != shape or pixels.dtype.name != 'uint8':
                return {}, ()
        except (KeyError, TypeError, OSError, RuntimeError, ValueError):
            return {}, ()
        paths[key] = str(path)
        layers.append(pixels)
    return paths, layers


def preview(project, source_id=None, source_ids=None, settings=None, progress=None, cancelled=None,
            native_resolution=False, display_limit=TIFF_VIEW_DEFAULTS['preview_side'], display_only=False):
    """Filter the whole selected plane and publish three display-size previews."""
    from src.app_settings import PipelineSettings
    from src.image_io import fit_image_size, inspect_tiff, load_tiff_channel
    from src.block1_preprocessor import GlobalPreprocessor
    from src.partition_geometry import checked_imwrite
    import cv2
    import tifffile
    _check_cancel(cancelled)
    selected_id = source_id or ((source_ids or [None])[0])
    source = next((s for s in project.sources if s['id'] == selected_id), None)
    if source is None:
        raise ValueError(tr('Выберите снимок для предпросмотра.'))
    if type(display_limit) is not int or display_limit not in TIFF_VIEW_DEFAULTS['preview_sides']:
        raise ValueError(tr('Select a supported display resolution.'))
    cached = source.get('last_preview') or {}
    stale_message = 'The saved preview no longer matches this TIFF. Calculate the selected TIFF preview again.'
    if display_only:
        if not isinstance(cached.get('settings'), dict):
            raise ValueError(tr(stale_message))
        options = PipelineSettings.from_dict(cached['settings']).validate()
        calibration = cached.get('calibration') or {}
    else:
        options, calibration = source_options(project, settings or project.settings, source=source)
    signature = _source_revision(source['path'])
    key, compatible_keys = _settings_fingerprints(signature, options.to_dict(), preview_version=2)
    matching = cached.get('key') in compatible_keys
    if display_only and not matching:
        raise ValueError(tr(stale_message))
    info = inspect_tiff(source['path'])
    height, width = info['height'], info['width']
    size = fit_image_size(width, height, display_limit)
    root = (Path(project.workspace) / 'previews').resolve()
    required = ['input_path', 'filtered_path', 'mask_path']
    if native_resolution:
        required += ['native_filtered_path', 'native_mask_path']
    if matching and cached.get('display_shape') == [size[1], size[0]]:
        try:
            paths = [Path(cached[key]).resolve() for key in required]
            if all(root in path.parents and path.is_file() for path in paths):
                return dict(cached, reused=True)
        except (KeyError, TypeError, OSError, RuntimeError, ValueError):
            pass
    require_current(project)
    parent = require_owned_path(project, root / readable_name(Path(source['path']).stem))
    parent.mkdir(parents=True, exist_ok=True)
    folder = version_path(parent, 'Preview')
    with tempfile.TemporaryDirectory(prefix='.preview_', dir=parent) as temporary, ExitStack() as opened:
        staged = Path(temporary)
        native_paths, native_layers = _native_preview_layers(cached if matching else {}, root,
                                                            (height, width), opened)
        if not native_layers:
            _event(progress, 'preview', tr('Reading and filtering the whole image at source resolution'))
        _raw, image = load_tiff_channel(source['path'], channel=options.channel, plane=options.plane)
        del _raw
        filtered, mask = (native_layers or
                          GlobalPreprocessor(settings=options, progress=progress, cancelled=cancelled).process(image))
        if options.auto_protection:
            if native_layers:
                protection = cached['auto_protection']
            else:
                from src.block2_slicer import SmartSlicer
                slicer = SmartSlicer(settings=options, progress=progress, cancelled=cancelled)
                mask, protection = slicer.preview_protection(filtered, mask, staged)
        _check_cancel(cancelled)
        # Filter on the source grid before resizing any display layer.
        for name, array in [('before_filters', image), ('after_filters', filtered), ('protective_mask', mask)]:
            _check_cancel(cancelled)
            display = cv2.resize(array, size, interpolation=cv2.INTER_AREA if name != 'protective_mask' else cv2.INTER_NEAREST)
            checked_imwrite(staged / (name + '.png'), display)
        report = dict(status='completed', key=key, source_id=source['id'], source_name=source['name'],
                      source_shape=[height, width], display_shape=[size[1], size[0]],
                      input_path=str(folder/'before_filters.png'), filtered_path=str(folder/'after_filters.png'),
                      mask_path=str(folder/'protective_mask.png'), approximate=False,
                      settings=options.to_dict(), calibration=calibration)
        report.update(native_paths)
        if options.auto_protection:
            report['auto_protection'] = protection
        if native_resolution and not native_paths:
            # Keep native products mappable so opening a region does not decode
            # the entire processed image again.
            for path_key, name, array in (('native_filtered_path', 'filtered_native.tif', filtered),
                                          ('native_mask_path', 'mask_native.tif', mask)):
                _check_cancel(cancelled)
                tifffile.imwrite(staged / name, array, photometric='minisblack', metadata={'axes': 'YX'})
                report[path_key] = str(folder / name)
        atomic_json(staged / 'preview.json', report)
        _check_cancel(cancelled)
        if _source_revision(source['path']) != signature:
            raise ValueError(tr('The source changed during import. Import it again.'))
        require_current(project)
        require_owned_path(project, folder)
        os.rename(staged, folder)
    source.update(calibration=info['calibration'], last_preview=report)
    project.add_history('preview_complete', source_id=source['id'], folder=str(folder))
    return report


def pick_tile(project, dataset_id, x, y, progress=None, cancelled=None):
    _check_cancel(cancelled)
    ident = hit_test_tile(project.get_dataset(dataset_id), x, y)
    _check_cancel(cancelled)
    return dict(status='completed', tile_id=ident, dataset_id=dataset_id)


def execute_action(project, request, progress=None, cancelled=None):
    """Dispatch the worker protocol with an explicit argument list per action."""
    action = request['action']
    if action == 'measure_masks':
        from .mask_measurements import measure_masks
        return measure_masks(project, request['dataset_id'], request['expected_signature'], request['fields'],
                             request.get('object_keys'), progress=progress, cancelled=cancelled)
    if action == 'export_mask_measurements':
        from .mask_measurements import export_measurements
        return export_measurements(project, request['dataset_id'], request['report_id'], request['destination'],
                                   request['object_keys'], request['filters'], progress=progress, cancelled=cancelled)
    if action == 'publish_training_annotations':
        from .training_annotations import AnnotationSession
        from .training_publication import publish_annotations
        folder = Path(request['session_path']).resolve()
        managed = (Path(project.workspace) / 'annotations').resolve()
        if managed not in folder.parents:
            raise ValueError(tr('Open a saved annotation inside the selected project.'))
        session = AnnotationSession.load(folder)
        return publish_annotations(project, request['dataset_id'], request['tile_name'], session,
                                   expected_signature=request.get('expected_signature'),
                                   progress=progress, cancelled=cancelled)
    if action == 'model_evaluation':
        from .model_evaluation_data import run_evaluation
        fields = ('dataset_ids', 'groups', 'area', 'seed', 'folds', 'preview', 'planned_signature',
                  'training_file', 'class_ids', 'split_mode', 'forest_tree_count', 'model_ids')
        return run_evaluation(project, progress=progress, cancelled=cancelled,
                              **{key: request[key] for key in fields if key in request})
    if action == 'object_prediction':
        from .object_prediction import predict_objects
        return predict_objects(project, request['evaluation_path'], request['model_key'], request['dataset_id'],
                               request.get('tile_names'), object_keys=request.get('object_keys'),
                               progress=progress, cancelled=cancelled)
    if action == 'train_pixel_segmentation':
        from .pixel_segmentation import train_pixel_segmentation
        fields = ('dataset_ids', 'class_ids', 'forest_tree_count', 'seed')
        return train_pixel_segmentation(project, progress=progress, cancelled=cancelled,
                                        **{key: request[key] for key in fields if key in request})
    if action == 'apply_pixel_segmentation':
        from .pixel_segmentation import apply_pixel_segmentation
        return apply_pixel_segmentation(project, request['dataset_id'], request['tile_id'], request['model_path'],
                                        progress=progress, cancelled=cancelled)
    functions = {'prepare': prepare, 'extract': extract, 'preview': preview,
                 'add_sources': lambda project, paths, progress=None, cancelled=None: dict(
                     status='completed', added=len(add_sources(project, paths, progress=progress, cancelled=cancelled))),
                 'discard_pending_labels': discard_pending_labels,
                 'connect': connect_dataset, 'import_labels': import_labels, 'overview': overview, 'pick_tile': pick_tile,
                 'tile_edit': use_saved_tile_edit, 'exclude_black': exclude_black_tiles}
    if action in ('merge_objects', 'undo_object_merge'):
        from .object_merging import merge_objects, undo_merge
        functions.update(merge_objects=merge_objects, undo_object_merge=undo_merge)
    if action in ('correct_objects', 'delete_objects', 'add_object'):
        from .object_corrections import correct_objects, delete_objects, add_object
        functions.update(correct_objects=correct_objects, delete_objects=delete_objects, add_object=add_object)
    if action not in functions:
        raise ValueError(tr('Неизвестная операция: {action}', action=action))
    allowed = {
        'prepare': ('source_ids', 'settings'),
        'add_sources': ('paths',),
        'extract': ('dataset_id', 'labels_mode', 'settings'),
        'preview': ('source_id', 'source_ids', 'settings', 'native_resolution', 'display_limit', 'display_only'),
        'connect': ('dataset_path', 'check_selection', 'selection_token'),
        'import_labels': ('dataset_id', 'labels_source', 'polygon_profile', 'expected_signature'),
        'discard_pending_labels': ('dataset_id',),
        'overview': ('dataset_id', 'full_resolution'),
        'pick_tile': ('dataset_id', 'x', 'y'),
        'tile_edit': ('dataset_id', 'tile_id', 'metadata_file', 'restore'),
        'exclude_black': ('dataset_id',),
        'merge_objects': ('dataset_id', 'tile_name', 'object_ids', 'expected_signature'),
        'undo_object_merge': ('dataset_id', 'expected_signature'),
        'correct_objects': ('dataset_id', 'tile_name', 'object_ids', 'expected_signature', 'operations', 'keep_separate'),
        'delete_objects': ('dataset_id', 'tile_name', 'object_ids', 'expected_signature'),
        'add_object': ('dataset_id', 'tile_name', 'expected_signature', 'points', 'operations'),
    }
    args = {k: request[k] for k in allowed[action] if k in request}
    return functions[action](project, progress=progress, cancelled=cancelled, **args)
