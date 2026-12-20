"""Relocate owned active paths without rewriting scientific provenance or files."""
import hashlib
import os
from pathlib import Path, PurePosixPath, PureWindowsPath

from .dataset_trash import removed_datasets
from .i18n import register_translations, tr
from .storage_names import new_version


register_translations({
    'A relocated project path leaves the project folder. Restore an intact project copy.':
        'Путь перенесённого проекта выходит за его папку. Восстановите целую копию проекта.',
    'The project changed after opening. Reopen it before saving relocated paths.':
        'Проект изменился после открытия. Откройте его заново перед сохранением перенесённых путей.',
    'The saved project relocation record is invalid.':
        'Сохранённая запись о переносе проекта повреждена.',
    'Relocation metadata backup verification failed.':
        'Резервная копия метаданных перед переносом не прошла проверку.',
}, hebrew={
    'A relocated project path leaves the project folder. Restore an intact project copy.':
        'נתיב בפרויקט שהועבר יוצא מתיקיית הפרויקט. שחזרו עותק שלם של הפרויקט.',
    'The project changed after opening. Reopen it before saving relocated paths.':
        'הפרויקט השתנה מאז הפתיחה. פתחו אותו מחדש לפני שמירת הנתיבים שהועברו.',
    'The saved project relocation record is invalid.':
        'רשומת העברת הפרויקט השמורה אינה תקינה.',
    'Relocation metadata backup verification failed.':
        'בדיקת גיבוי המטא־נתונים לפני ההעברה נכשלה.',
})


DATASET_PATHS = ('path', 'raw_path', 'source_path', 'labels_dir', 'results_dir', 'last_csv')
PREVIEW_PATHS = ('input_path', 'filtered_path', 'mask_path', 'native_filtered_path', 'native_mask_path')


def pending_label_path(project, dataset):
    """Pending imports use a project-relative locator, even after a move."""
    from .project_ownership import require_owned_path
    draft = dataset.get('pending_labels')
    folder = draft.get('folder') if isinstance(draft, dict) else None
    root = Path(project.workspace)
    if (not isinstance(folder, str) or not folder or PureWindowsPath(folder).anchor
            or PurePosixPath(folder).anchor or '..' in PureWindowsPath(folder).parts
            or root / 'annotations' not in (root / folder).parents):
        raise ValueError(tr('A relocated project path leaves the project folder. Restore an intact project copy.'))
    return require_owned_path(project, root / folder)


def _absolute(value):
    if not isinstance(value, str) or not value:
        return None
    windows = PureWindowsPath(value)
    path = windows if windows.is_absolute() else PurePosixPath(value)
    return path if path.is_absolute() else None


def relocated_path(value, old_root, new_root):
    """Return the owned replacement, or None; never access the old location."""
    old, candidate = _absolute(str(old_root)), _absolute(value)
    if old is None or candidate is None or type(old) is not type(candidate):
        return None
    if '..' in old.parts or '..' in candidate.parts:
        raise ValueError(tr('A relocated project path leaves the project folder. Restore an intact project copy.'))
    try:
        relative = candidate.relative_to(old)
    except ValueError:
        return None
    root = Path(new_root).resolve()
    destination = root.joinpath(*relative.parts)
    # Resolve only the new location. This rejects symlink/junction escape even
    # when the final artifact is absent and only an ancestor exists.
    if not destination.resolve().is_relative_to(root):
        raise ValueError(tr('A relocated project path leaves the project folder. Restore an intact project copy.'))
    return str(destination)


def resolve_project_path(project, value):
    """Resolve a locator embedded in immutable metadata at its point of use."""
    current = relocated_path(value, project.workspace, project.workspace)
    if current is not None:
        return current
    for old_root in getattr(project, '_relocation_roots', ()):
        relocated = relocated_path(value, old_root, project.workspace)
        if relocated is not None:
            return relocated
    return value


def relocation_matches(project, previous, active):
    """Check an old/new owned locator pair; callers must verify actual content."""
    mapped = resolve_project_path(project, previous)
    if mapped == previous:
        return False
    return Path(mapped).resolve() == Path(active).resolve()


def _records(project):
    records = getattr(project, '_extra_fields', {}).get('storage_relocations', [])
    if not isinstance(records, list) or any(
            not isinstance(item, dict) or _absolute(item.get('old_root')) is None
            or _absolute(item.get('new_root')) is None for item in records):
        raise ValueError(tr('The saved project relocation record is invalid.'))
    return records


def apply_relocation(project, saved, raw):
    """Adjust only recognized active locators, before any scientific reads."""
    # Validate saved trash even at the original location, before a subsequent
    # save could commit a new root while leaving its hidden paths behind.
    hidden = removed_datasets(project)
    actual = Path(project.workspace)
    old_root = _absolute(saved.get('workspace'))
    if old_root is None and _absolute(saved.get('path')) is not None:
        old_root = _absolute(saved['path']).parent
    roots = [item['old_root'] for item in _records(project)]
    moved = old_root is not None and old_root != _absolute(str(actual))
    if moved:
        roots.append(str(old_root))
    project._relocation_roots = tuple(sorted(dict.fromkeys(
        root for root in roots if _absolute(root) != _absolute(str(actual))),
        key=lambda root: len(_absolute(root).parts), reverse=True))
    if not moved:
        return
    for dataset in (*project.datasets, *hidden):
        if 'pending_labels' in dataset:
            pending_label_path(project, dataset)
    changed = []

    def update(record, key, location):
        value = record.get(key)
        relocated = relocated_path(value, old_root, actual)
        if relocated is not None and relocated != value:
            record[key] = relocated
            changed.append(dict(field=location, previous=value, active=relocated))

    for index, source in enumerate(project.sources):
        update(source, 'path', f'sources[{index}].path')
        preview = source.get('last_preview')
        if isinstance(preview, dict):
            for key in PREVIEW_PATHS:
                update(preview, key, f'sources[{index}].last_preview.{key}')
    for index, dataset in enumerate(project.datasets):
        for key in DATASET_PATHS:
            update(dataset, key, f'datasets[{index}].{key}')
    for index, dataset in enumerate(hidden):
        for key in DATASET_PATHS:
            update(dataset, key, f'dataset_trash.items[{index}].dataset.{key}')
    project._pending_relocation = dict(old_root=str(old_root), new_root=str(actual),
        path_count=len(changed), original_json_sha256=hashlib.sha256(raw).hexdigest())
    project._relocation_original_json = raw
    project._relocated_paths = changed


def prepare_relocation_save(project, document, when):
    """Back up exact loaded JSON, then build an additive relocation record.

    This prepares a new document without mutating the project's persisted state;
    the caller acknowledges it only after the atomic JSON publication succeeds.
    """
    pending = getattr(project, '_pending_relocation', None)
    if pending is None:
        return None
    raw = project._relocation_original_json
    if Path(project.path).read_bytes() != raw:
        raise ValueError(tr('The project changed after opening. Reopen it before saving relocated paths.'))
    backup = getattr(project, '_relocation_backup', None)
    root = Path(project.workspace).resolve()
    backup_parent = root / 'backups'
    if not backup_parent.resolve().is_relative_to(root):
        raise ValueError(tr('A relocated project path leaves the project folder. Restore an intact project copy.'))
    if backup is None:
        folder = new_version(backup_parent, 'Project_relocation')
        destination = folder / 'project.json'
        if not destination.resolve().is_relative_to(root):
            raise ValueError(tr('A relocated project path leaves the project folder. Restore an intact project copy.'))
        # Exclusive creation and fsync make a complete exact metadata backup a
        # prerequisite for rewriting the relocated project's active locators.
        with destination.open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if destination.read_bytes() != raw:
            raise OSError(tr('Relocation metadata backup verification failed.'))
        backup = destination.relative_to(Path(project.workspace)).as_posix()
        project._relocation_backup = backup
    else:
        destination = root / backup
        if not destination.resolve().is_relative_to(root):
            raise ValueError(tr('A relocated project path leaves the project folder. Restore an intact project copy.'))
        if destination.read_bytes() != raw:
            raise OSError(tr('Relocation metadata backup verification failed.'))
    if Path(project.path).read_bytes() != raw:
        raise ValueError(tr('The project changed after opening. Reopen it before saving relocated paths.'))
    record = dict(pending, time=when, metadata_backup=backup)
    document['storage_relocations'] = [*list(_records(project)), record]
    return record


def acknowledge_relocation_save(project, record):
    if record is None:
        return
    project._extra_fields['storage_relocations'] = [*list(_records(project)), record]
    for key in ('_pending_relocation', '_relocation_original_json', '_relocation_backup'):
        project.__dict__.pop(key, None)
