"""Verified, portable snapshots of a SoLoData project directory."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from src.app_settings import PipelineCancelled
from src.partition_geometry import dataset_path, validate_dataset
from src.tile_edits import tile_edit_signature
from .dataset_trash import all_datasets
from .export_safety import in_synthetic_store
from .i18n import register_translations, tr
from .label_database import DATABASE_FILENAME, STORAGE_FILENAME, LabelDatabase
from .object_labels import _load_document, _measurement
from .object_merging import exact_objects
from .project import Project, is_unfinished_preparation
from .project_relocation import DATASET_PATHS, PREVIEW_PATHS, pending_label_path, resolve_project_path
from .service import _measurement_labels, measurement_status
from .storage_names import filesystem_path


INDEX = 'solodata-project-archive.json'
PAYLOAD = 'project/'
VERSION = 1

_TEXT = {
    'Save project to archive…': ('Сохранить проект в архив…', 'שמירת הפרויקט בארכיון…'),
    'SoLoData project archive (*.zip)': ('Архив проекта SoLoData (*.zip)', 'ארכיון פרויקט SoLoData‏ (*.zip)'),
    'SoLoData projects and archives (*.json *.zip)': (
        'Проекты и архивы SoLoData (*.json *.zip)', 'פרויקטים וארכיוני SoLoData‏ (*.json *.zip)'),
    'Choose where to unpack the project': (
        'Выберите родительскую папку для распаковки проекта', 'בחרו תיקיית אב לחילוץ הפרויקט'),
    'Preparing project archive…': ('Подготовка архива проекта…', 'מכינים את ארכיון הפרויקט…'),
    'Packing project files…': ('Упаковка файлов проекта…', 'אורזים את קובצי הפרויקט…'),
    'Checking archived files…': ('Проверка файлов архива…', 'בודקים את קובצי הארכיון…'),
    'Checking project data…': ('Проверка данных проекта…', 'בודקים את נתוני הפרויקט…'),
    'Project archive verified and saved to {path}': (
        'Архив проекта проверен и сохранён в {path}', 'ארכיון הפרויקט נבדק ונשמר בנתיב {path}'),
    'Project archive opened from {path}': ('Проект распакован из архива в {path}', 'הפרויקט חולץ מהארכיון לנתיב {path}'),
    'Project archive operation cancelled.': ('Операция с архивом отменена.', 'פעולת הארכיון בוטלה.'),
    'Cancel': ('Отмена', 'ביטול'),
    'Cancelling…': ('Отмена операции…', 'מבטלים את הפעולה…'),
    'Choose an archive path outside the current project folder.': (
        'Выберите путь для архива за пределами папки текущего проекта.', 'בחרו נתיב לארכיון מחוץ לתיקיית הפרויקט הנוכחי.'),
    'Unpack the archive outside the current project folder.': (
        'Распакуйте архив за пределами папки текущего проекта.', 'חלצו את הארכיון מחוץ לתיקיית הפרויקט הנוכחי.'),
    'Choose a new name. This path already exists: {path}': (
        'Выберите новое имя. Этот путь уже существует: {path}', 'בחרו שם חדש. הנתיב כבר קיים: {path}'),
    'Unsupported or damaged SoLoData project archive.': (
        'Неподдерживаемый или повреждённый архив проекта SoLoData.', 'ארכיון פרויקט SoLoData פגום או שאינו נתמך.'),
    'Unsafe file or folder in the project archive: {path}': (
        'Недопустимый файл или папка в архиве проекта: {path}', 'קובץ או תיקייה לא בטוחים בארכיון הפרויקט: {path}'),
    'A project file is missing or outside the project. Restore or import it first: {path}': (
        'Файл проекта отсутствует или находится за пределами проекта. Сначала восстановите или импортируйте его: {path}',
        'קובץ הפרויקט חסר או נמצא מחוץ לתיקיית הפרויקט. שחזרו או ייבאו אותו תחילה: {path}'),
    'Project file verification failed: {path}': (
        'Файл проекта не прошёл проверку: {path}', 'בדיקת קובץ הפרויקט נכשלה: {path}'),
    'Check the mask index {path} and its images. Restore the complete measurement.': (
        'Проверьте индекс масок {path} и связанные изображения. Восстановите версию измерения целиком.',
        'בדקו את אינדקס המסכות {path} ואת התמונות המשויכות. שחזרו את גרסת המדידה המלאה.'),
    'The project files changed during archiving. Try again when the project is idle.': (
        'Файлы проекта изменились при архивации. Повторите операцию после завершения обработки.',
        'קובצי הפרויקט השתנו במהלך יצירת הארכיון. נסו שוב לאחר סיום העיבוד.'),
    'There is not enough free space to unpack and verify the project.': (
        'Недостаточно свободного места для распаковки и проверки проекта.', 'אין די מקום פנוי לחילוץ הפרויקט ולבדיקתו.'),
    'Finish or stop project processing before creating an archive.': (
        'Завершите или остановите обработку проекта перед архивацией.', 'סיימו או עצרו את עיבוד הפרויקט לפני יצירת ארכיון.'),
}
register_translations({key: values[0] for key, values in _TEXT.items()},
                      hebrew={key: values[1] for key, values in _TEXT.items()})


def _notify(progress, message, done=0, total=0):
    if progress:
        progress(tr(message), done, total)


def _check_cancel(cancelled):
    if cancelled and cancelled():
        raise PipelineCancelled(tr('Project archive operation cancelled.'))


def _unsafe(path):
    return ValueError(tr('Unsafe file or folder in the project archive: {path}', path=path))


def _invalid():
    return ValueError(tr('Unsupported or damaged SoLoData project archive.'))


def _failed(path):
    return ValueError(tr('Project file verification failed: {path}', path=path))


def _parts(name):
    if not isinstance(name, str):
        raise _invalid()
    parts = name.split('/')
    if any(not part or part in ('.', '..') or part.endswith(('.', ' '))
           or PureWindowsPath(part).is_reserved() or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
           for part in parts):
        raise _unsafe(name)
    return parts


def _inventory(root, project_name, cancelled):
    """Capture file identities and empty directories without following links."""
    root = filesystem_path(root)
    files, directories = {}, []
    pending = [root]
    while pending:
        _check_cancel(cancelled)
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                path = Path(entry.path)
                name = path.relative_to(root).as_posix()
                if name == project_name + '.lock':
                    continue
                _parts(name)
                info = entry.stat(follow_symlinks=False)
                if entry.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                    raise _unsafe(name)
                if stat.S_ISDIR(info.st_mode):
                    directories.append(name)
                    pending.append(path)
                elif stat.S_ISREG(info.st_mode):
                    files[name] = _revision(info)
                else:
                    raise _unsafe(name)
    return sorted(directories), files


def _revision(info):
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _copy_and_hash(reader, writer, cancelled):
    digest = hashlib.sha256()
    while chunk := reader.read(1024 * 1024):
        _check_cancel(cancelled)
        digest.update(chunk)
        writer.write(chunk)
    return digest.hexdigest()


def _validate_locations(project):
    root = Path(project.workspace)

    def check(value, *, directory=False):
        if value is None:
            return
        path = Path(value) if isinstance(value, str) else None
        # Resolving a stale absolute path can itself contact the former location.
        if (path is None or not path.is_absolute() or not path.is_relative_to(root)
                or '..' in path.parts or not path.resolve().is_relative_to(root)
                or not (filesystem_path(path).is_dir() if directory else filesystem_path(path).is_file())):
            raise ValueError(tr(
                'A project file is missing or outside the project. Restore or import it first: {path}', path=value))

    for source in project.sources:
        check(source.get('path') or '')
        preview = source.get('last_preview')
        if isinstance(preview, dict):
            for key in PREVIEW_PATHS:
                check(preview.get(key))
    for dataset in all_datasets(project):
        unfinished = is_unfinished_preparation(dataset)
        if 'pending_labels' in dataset:
            check(str(pending_label_path(project, dataset)), directory=True)
        for key in DATASET_PATHS:
            if unfinished and key in ('path', 'raw_path'):
                continue
            check(dataset.get(key, '' if key == 'path' else None),
                  directory=key in ('path', 'raw_path', 'labels_dir', 'results_dir'))


def _validate_project(project, files, cancelled):
    """Check prepared data and current measurements through the normal readers."""
    from src.image_io import inspect_tiff

    root = Path(project.workspace)
    _validate_locations(project)
    # Read each authoritative store before a normal reader can recover a hot journal.
    for name in files:
        leaf = Path(name).name
        if Path(name).parts[0] != 'measurements':
            continue
        if leaf == STORAGE_FILENAME:
            LabelDatabase((root / name).parent).present
        elif leaf == DATABASE_FILENAME:
            _check_cancel(cancelled)
            store = LabelDatabase((root / name).parent)
            with closing(store.connect(readonly=True, recover_journal=False)) as db:
                if ([row[0] for row in db.execute('PRAGMA integrity_check')] != ['ok']
                        or db.execute('PRAGMA foreign_key_check').fetchone() is not None):
                    raise _failed(name)
                db.execute('BEGIN')
                store.checked_contents(db, project=project)
    for source in project.sources:
        _check_cancel(cancelled)
        # Unpacking already checked these SHA-256 values against the extracted bytes.
        # Also bind each source to the original import, when the project recorded it.
        if 'sha256' in source:
            relative = Path(source['path']).resolve().relative_to(root).as_posix()
            if relative not in files or files[relative][2] != source['sha256']:
                raise _failed(relative)
        if in_synthetic_store(Path(source['path'])) or inspect_tiff(source['path']).get('solodata_synthetic'):
            raise _failed(source['path'])
    for dataset in all_datasets(project):
        _check_cancel(cancelled)
        if not is_unfinished_preparation(dataset):
            for key in ('path', 'raw_path'):
                if dataset.get(key):
                    validate_dataset(dataset[key], require_v3=False)
                    tile_edit_signature(dataset[key])
        if 'pending_labels' in dataset:
            _measurement_labels(project, dataset)
        if dataset.get('last_csv') or dataset.get('results_current'):
            csv_path = dataset.get('last_csv')
            # A prior algorithm does not invalidate a restorable historical archive.
            status = measurement_status(dataset)
            if (not csv_path or not dataset.get('results_dir')
                    or dataset.get('results_current') and status == 'stale'):
                raise _failed(csv_path or dataset.get('results_dir'))
            _validate_measurement_chain(project, dataset, cancelled)
    verify_segmentation_files(project, cancelled)
    _verify_generation_storage(project, files, cancelled)


def _verify_generation_storage(project, files, cancelled):
    """Bind the copy's verified archive digests to library records and generation recipes."""
    root = filesystem_path(project.workspace)

    def check(name, digest):
        if name not in files or files[name][2] != digest:
            raise _failed(name)

    if (root / 'mask_library').is_dir():
        from .mask_library import _library, _verified_record
        # Only inspect the unpacked copy. Include archived donors needed by earlier versions.
        with _library(project) as db:
            if db is not None:
                if [r[0] for r in db.execute('PRAGMA integrity_check')] != ['ok']:
                    raise _failed('mask_library/library.sqlite3')
                for ident, document, digest in db.execute('SELECT id,metadata,sha256 FROM donors'):
                    _check_cancel(cancelled)
                    _verified_record(ident, document)
                    check(f'mask_library/objects/{ident}.npz', digest)

    def document(name):
        if name not in files or files[name][0] > 64 * 1024**2:
            raise _failed(name)
        return json.loads((root / name).read_bytes())

    for folder in (root / 'synthetic').glob('Generation_*'):
        if not folder.is_dir() or not re.fullmatch(r'Generation_[0-9]+', folder.name):
            continue
        from .synthetic_generation import FORMAT, TILE
        prefix = 'synthetic/' + folder.name + '/'
        try:
            manifest = document(prefix + 'manifest.json')
            if (manifest['format'] != FORMAT or not manifest['samples']
                    or len(manifest['samples']) != manifest['count']):
                raise _failed(prefix)
            for index, sample in enumerate(manifest['samples'], 1):
                _check_cancel(cancelled)
                tile = f'Tile_{index:03d}'
                if sample['path'] != tile or sample['id'] != tile:
                    raise _failed(prefix)
                name = prefix + tile + '/recipe.json'
                check(name, sample['sha256'])
                recipe = document(name)
                if recipe['format'] != TILE or not recipe['layers']:
                    raise _failed(name)
                for path, digest in recipe['files'].items():
                    check(prefix + tile + '/' + path, digest)
                for assets in (recipe['background_files'], *(layer['assets'] for layer in recipe['layers'])):
                    for path, digest in assets.items():
                        check(prefix + path, digest)
        except (KeyError, TypeError, AttributeError) as error:
            raise _failed(prefix) from error


def verify_segmentation_files(project, cancelled=None):
    """Check native feedback, saved drafts and local model artifacts without following external locators."""
    from . import segmentation_runs as runs
    from .segmentation_snapshot import load_snapshot
    from .training_annotations import AnnotationSession

    root = Path(project.workspace).resolve()
    report = dict(annotation_versions=0, snapshots=0, runs=0, external_dependencies=[], missing_model_preferences=[])

    def local(locator, origin, field):
        if not isinstance(locator, str) or not locator:
            raise _failed(origin)
        value = resolve_project_path(project, locator)
        if not (Path(value).is_absolute() or PureWindowsPath(value).is_absolute()):
            return dataset_path(root, value)
        if not Path(value).is_relative_to(root):
            entry = dict(source=origin, field=field, locator=locator)
            if entry not in report['external_dependencies']:
                report['external_dependencies'].append(entry)
            return None
        return dataset_path(root, Path(value).relative_to(root).as_posix())

    for workflow in ('Training', 'Microscopy'):
        for annotation in (root/'annotations').glob(f'*/{workflow}/Annotation_*'):
            _check_cancel(cancelled)
            if annotation.is_dir():
                AnnotationSession.load(annotation)
                report['annotation_versions'] += 1
    models = runs.model_root(root)
    snapshots = set()
    for folder in (models/'Snapshots').glob('Snapshot_*'):
        _check_cancel(cancelled)
        if folder.is_dir():
            load_snapshot(folder)
            snapshots.add(folder)
    for folder in (models/'Runs').glob('Run_*'):
        _check_cancel(cancelled)
        if not folder.is_dir():
            continue
        spec = runs._spec(folder)
        source = (folder/'run.json').relative_to(root).as_posix()
        snapshot = local(spec['snapshot'], source, 'snapshot')
        if snapshot is not None:
            if runs.file_hash(snapshot/'manifest.json') != spec['snapshot_sha256']:
                raise _failed(source)
            if snapshot not in snapshots:
                load_snapshot(snapshot)
                snapshots.add(snapshot)
        base = local(spec['base'], source, 'base')
        if base is not None and (not base.is_file() or runs.file_hash(base) != spec['base_sha256']):
            raise _failed(source)
        if (folder/'candidate.json').is_file() or runs.read_json(folder/'state.json')['state'] == 'completed':
            runs.verified_candidate(root, folder.name)
        report['runs'] += 1
    report['snapshots'] = len(snapshots)
    for filename in ('sam_settings.json', 'microscopy_sam_settings.json'):
        settings = root/'models'/filename
        if not settings.is_file():
            continue
        preferences = runs.read_json(settings)
        for field in ('checkpoint', 'decoder', 'python'):
            if preferences.get(field):
                item = local(preferences[field], settings.relative_to(root).as_posix(), field)
                if item is not None and not item.exists():
                    report['missing_model_preferences'].append(dict(field=field, path=item.relative_to(root).as_posix()))
    for path in runs.selections(root):
        _check_cancel(cancelled)
        deployment = runs.read_json(path)
        for role in ('selected', 'previous'):
            model = deployment.get(role)
            if not model:
                continue
            if model.get('kind') == 'candidate':
                candidate = runs.verified_candidate(root, model['run'])
                if any(model[field] != candidate[name] for field, name in (
                        ('sha256','checkpoint_sha256'), ('snapshot_sha256','snapshot_sha256'), ('profile','profile'))):
                    raise _failed(path)
            elif model.get('kind') == 'previous':
                locator = model.get('model_files', model.get('settings', {}))
                owned = {field: local(locator[field], path.relative_to(root).as_posix(), role+'.'+field)
                         for field in ('checkpoint', 'decoder') if locator.get(field)}
                if model.get('model_identity') and owned and all(owned.values()):
                    settings = model['settings']
                    backend, profile = settings['profile']
                    identity = runs.SamModel(backend, profile, str(owned['checkpoint']), settings.get('device','cpu'),
                                             str(owned['decoder']) if 'decoder' in owned else None).validate()
                    if identity != model['model_identity']:
                        raise _failed(path)
            else:
                raise _failed(path)
    return report


def _validate_measurement_chain(project, dataset, cancelled):
    """Check the active table and the immutable parent bundles required by Undo."""
    managed = Path(project.workspace) / 'measurements'
    seen = set()
    while True:
        _check_cancel(cancelled)
        run_path = Path(dataset['results_dir']) / 'measurement_run.json'
        location = run_path.relative_to(project.workspace).as_posix()
        if run_path in seen or not filesystem_path(run_path).is_file():
            raise _failed(location)
        seen.add(run_path)
        measurement, _, fields, rows, indexed, identity = _measurement(dataset, fresh=True)
        _load_document(measurement, indexed, identity, project=project)
        run = json.loads(filesystem_path(run_path).read_bytes())
        if run.get('dataset_id', dataset['id']) != dataset['id']:
            raise _failed(location)
        _validate_object_files(dataset, run, fields, rows, cancelled, root=project.workspace)
        parent = run.get('parent_measurement')
        if parent is None:
            return
        # Never read an absolute locator from the previous computer. The ZIP
        # extraction tree is link-free, and both paths must map into this copy.
        if not isinstance(parent, dict) or not all(
                isinstance(parent.get(k), str) and parent[k]
                for k in ('results_dir', 'last_csv', 'measurement_signature')):
            raise _failed(location)
        folder = Path(resolve_project_path(project, parent['results_dir']))
        csv = Path(resolve_project_path(project, parent['last_csv']))
        if managed not in folder.parents or csv.parent != folder or '..' in folder.parts:
            raise _failed(location)
        dataset = dict(id=identity['dataset_id'], results_dir=str(folder), last_csv=str(csv),
                       measurement_signature=parent['measurement_signature'])


def _validate_object_files(dataset, run, fields, rows, cancelled, *, root):
    from PIL import Image

    verification = Path(dataset['results_dir']) / 'verification_masks'
    index = verification / 'object_locations.json'
    if filesystem_path(index).is_file():
        try:
            # Preserve older manual layers without inferring a new digest or
            # allowing new versions to skip their required checksums.
            exact_objects(dataset, None, rows, cancelled=cancelled, allow_unverified_manual=True)
        except ValueError as error:
            raise ValueError(tr('Check the mask index {path} and its images. Restore the complete measurement.',
                                path=index.relative_to(root).as_posix())) from error
    else:
        # Tile-edit provenance and exact object locations were introduced together.
        if ('object_locations_sha256' in run or 'tile_edit_signature' in run
                or filesystem_path(verification / 'object_locations').exists()):
            raise _failed(index.relative_to(root).as_posix())
        if 'Measurement_Space' not in fields:
            return  # Older measurements may also predate the current crop layout.
    for row in rows:
        _check_cancel(cancelled)
        tile, ident, class_name = row['Tile_Name'], int(row['Object_ID']), row['Class_Name']
        crop = dataset_path(verification, f'{tile}/obj_{ident:03d}_{class_name}.png')
        try:
            # Historical results may have only the crop. Check its PNG chunks
            # and checksums without retaining another full-size pixel array.
            with Image.open(filesystem_path(crop), formats=('PNG',)) as image:
                image.verify()
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
            raise _failed(crop.relative_to(root).as_posix()) from error


def _write_archive(source, project_name, archive_path, directories, files, progress, cancelled):
    records = {}
    with ZipFile(filesystem_path(archive_path), 'x', ZIP_DEFLATED, compresslevel=1) as archive:
        for name in directories:
            _check_cancel(cancelled)
            archive.writestr(PAYLOAD + name + '/', b'')
        for index, (name, revision) in enumerate(sorted(files.items())):
            _check_cancel(cancelled)
            if index % 128 == 0:
                _notify(progress, 'Packing project files…', index, len(files))
            path = filesystem_path(source / name)
            size, mtime, _ = revision
            if _revision(path.stat()) != revision:
                raise ValueError(tr('The project files changed during archiving. Try again when the project is idle.'))
            with path.open('rb') as reader, archive.open(PAYLOAD + name, 'w', force_zip64=True) as writer:
                checksum = _copy_and_hash(reader, writer, cancelled)
            records[name] = [size, mtime, checksum]
        archive.writestr(INDEX, json.dumps(dict(version=VERSION, project=project_name,
                                               directories=directories, files=records), ensure_ascii=False))


def _read_archive_index(archive):
    members = archive.infolist()
    names = {item.filename: item for item in members}
    if len(names) != len(members) or INDEX not in names:
        raise _invalid()
    index = json.loads(archive.read(INDEX))
    if not isinstance(index, dict) or type(index.get('version')) is not int or index['version'] != VERSION:
        raise _invalid()
    project_name, dirs, files = (index.get(key) for key in ('project', 'directories', 'files'))
    if (not isinstance(files, dict) or not isinstance(dirs, list)
            or not isinstance(project_name, str) or not project_name.lower().endswith('.json')
            or len(_parts(project_name)) != 1 or project_name not in files):
        raise _invalid()

    paths, expected = set(), {INDEX}
    for name, is_dir in [(name, True) for name in dirs] + [(name, False) for name in files]:
        _parts(name)
        member = PAYLOAD + name + ('/' if is_dir else '')
        if (name.casefold() in paths or name.casefold() == (project_name + '.lock').casefold()
                or member not in names):
            raise _unsafe(name)
        paths.add(name.casefold())
        expected.add(member)
        mode = stat.S_IFMT(names[member].external_attr >> 16)
        if mode not in (0, stat.S_IFDIR if is_dir else stat.S_IFREG):
            raise _unsafe(name)
        if not is_dir:
            record = files[name]
            if (not isinstance(record, list) or len(record) != 3 or type(record[0]) is not int
                    or record[0] != names[member].file_size or type(record[1]) is not int
                    or not isinstance(record[2], str) or not re.fullmatch('[0-9a-f]{64}', record[2])):
                raise _failed(name)
    directory_set = set(dirs)
    if set(names) != expected or any(
            '/' in name and name.rsplit('/', 1)[0] not in directory_set for name in (*dirs, *files)):
        raise _invalid()
    return project_name, dirs, files


def _unpack_verified(archive_path, folder, progress, cancelled):
    extraction = filesystem_path(folder)
    try:
        with ZipFile(filesystem_path(archive_path)) as archive:
            project_name, directories, files = _read_archive_index(archive)
            if shutil.disk_usage(extraction.parent).free < sum(record[0] for record in files.values()):
                raise OSError(tr('There is not enough free space to unpack and verify the project.'))
            extraction.mkdir()
            for name in sorted(directories):
                _check_cancel(cancelled)
                (extraction / name).mkdir()
            for index, (name, (_, mtime, checksum)) in enumerate(files.items()):
                _check_cancel(cancelled)
                if index % 128 == 0:
                    _notify(progress, 'Checking archived files…', index, len(files))
                path = extraction / name
                with archive.open(PAYLOAD + name) as reader, path.open('xb') as writer:
                    if _copy_and_hash(reader, writer, cancelled) != checksum:
                        raise _failed(name)
                os.utime(path, ns=(mtime, mtime))
    except (BadZipFile, json.JSONDecodeError, UnicodeError) as error:
        raise _invalid() from error
    _notify(progress, 'Checking project data…')
    project = Project.load(folder / project_name, recover_labels=False)
    _validate_project(project, files, cancelled)
    # Only run normal recovery after all paths and hot journals were checked.
    opened = Project.load(folder / project_name)
    if getattr(opened, '_label_history_error', None):
        raise ValueError(opened._label_history_error)
    _check_cancel(cancelled)
    return project_name, len(files)


def _require_new(path):
    if in_synthetic_store(path):
        raise _unsafe(path)
    if os.path.lexists(filesystem_path(path)):
        raise FileExistsError(tr('Choose a new name. This path already exists: {path}', path=path))


def save_project_archive(project_file, destination, *, progress=None, cancelled=None):
    """Write, unpack and verify a ZIP before publishing it. Caller holds the project writer lock."""
    project_file = Path(project_file).resolve(strict=True)
    root = project_file.parent
    destination = Path(destination).resolve()
    if destination.is_relative_to(root):
        raise ValueError(tr('Choose an archive path outside the current project folder.'))
    _require_new(destination)
    _notify(progress, 'Preparing project archive…')
    project = Project.load(project_file, recover_labels=False)
    if any(dataset.get('status') == 'running' for dataset in project.datasets):
        raise ValueError(tr('Finish or stop project processing before creating an archive.'))
    _validate_locations(project)
    directories, files = _inventory(root, project_file.name, cancelled)
    with TemporaryDirectory(prefix='.solodata_archive_', dir=filesystem_path(destination.parent)) as temporary:
        # Keep extended paths at the filesystem boundary and out of project metadata.
        temporary = destination.parent / Path(temporary).name
        archive_path = temporary / 'snapshot.zip'
        _write_archive(root, project_file.name, archive_path, directories, files, progress, cancelled)
        _, count = _unpack_verified(archive_path, temporary / 'check', progress, cancelled)
        if _inventory(root, project_file.name, cancelled) != (directories, files):
            raise ValueError(tr('The project files changed during archiving. Try again when the project is idle.'))
        _check_cancel(cancelled)
        if os.name == 'nt':
            filesystem_path(archive_path).rename(filesystem_path(destination))
        else:
            os.link(archive_path, destination)
    return count


def restore_project_archive(archive_path, destination, *, progress=None, cancelled=None):
    """Verify the archive and publish a new workspace. Return the project JSON path."""
    destination = Path(destination).resolve()
    _require_new(destination)
    with TemporaryDirectory(prefix='.solodata_restore_', dir=filesystem_path(destination.parent)) as temporary:
        # Exercise paths at least as long as the final ones, accounting for
        # the staging directory already present in the temporary path.
        staging = destination.parent / Path(temporary).name
        folder = staging / ('r' * max(8, len(destination.name) - len(staging.name) - 1))
        project_name, _ = _unpack_verified(archive_path, folder, progress, cancelled)
        if os.name == 'nt':
            filesystem_path(folder).rename(filesystem_path(destination))
        else:
            # Reserve an empty directory so a concurrent restore cannot replace an existing folder.
            destination.mkdir()
            try:
                folder.replace(destination)
            except OSError:
                destination.rmdir()
                raise
    return destination / project_name
