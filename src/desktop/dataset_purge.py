"""Permanent deletion of the confirmed, private tile trees of one trashed version."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

from src.app_settings import PipelineCancelled
from .dataset_trash import all_datasets, removed_datasets, _purge_checkpoint
from .i18n import register_translations, tr
from .project_ownership import require_owned_path, has_project_marker
from .project_relocation import DATASET_PATHS, PREVIEW_PATHS
from .storage_names import filesystem_path


_UNSAFE = 'Cannot delete this folder. Check for shared, linked or unmanaged files.'
_CHANGED = 'The dataset or its files changed. Review the selection again.'
_REMOVING = 'Deleting tile files…'
register_translations({
    _UNSAFE: 'Удаление заблокировано. Проверьте, нет ли общих файлов, ссылок или папок вне хранилища наборов.',
    _CHANGED: 'Набор или его файлы изменились. Проверьте выбор ещё раз.',
    _REMOVING: 'Удаление файлов тайлов…',
}, hebrew={
    _UNSAFE: 'המחיקה נחסמה. בדקו אם יש קבצים משותפים, קישורים או תיקיות מחוץ לאחסון המערכים.',
    _CHANGED: 'המערך או קבציו השתנו. בדקו שוב את הבחירה.',
    _REMOVING: 'מחיקת קובצי האריחים…',
})


@dataclass(frozen=True)
class PurgePlan:
    dataset_id: str
    revision: str
    roots: tuple
    entries: tuple
    size: int


def _folders(project, target):
    root = Path(project.workspace).resolve()
    base = require_owned_path(project, target['path'])
    parts = base.relative_to(root).parts
    imported = (len(parts) == 2 and parts[0] == 'datasets'
                and re.fullmatch(r'Imported_.+_\d{3,}', parts[1]))
    prepared = (len(parts) in (4, 5) and parts[0] == 'runs' and parts[-2] == 'tiles'
                and re.fullmatch(r'Preparation_\d{3,}', parts[1]))
    if not (imported or prepared):
        raise ValueError(tr(_UNSAFE))
    roots = [base]
    if target.get('raw_path'):
        raw = require_owned_path(project, target['raw_path'])
        if not prepared or raw != base.parent.parent/'raw'/base.name:
            raise ValueError(tr(_UNSAFE))
        roots.append(raw)

    # Consider both active and trashed versions, including original image locators.
    protected = []
    for source in project.sources:
        protected.append(source.get('path'))
        preview = source.get('last_preview') or {}
        protected.extend(preview.get(k) for k in PREVIEW_PATHS)
    for record in all_datasets(project):
        for key in (*DATASET_PATHS, 'imported_from'):
            if record is target and key in ('path', 'raw_path'):
                continue
            protected.append(record.get(key))
    for locator in filter(None, protected):
        other = (root / locator).resolve()
        if any(other.is_relative_to(path) or path.is_relative_to(other) for path in roots):
            raise ValueError(tr(_UNSAFE))
    return tuple(roots)


def _stamp(path):
    info = filesystem_path(path).lstat()
    directory = stat.S_ISDIR(info.st_mode)
    if (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))
            or (directory and (os.path.ismount(path) or has_project_marker(filesystem_path(path))))):
        raise ValueError(tr(_UNSAFE))
    return directory, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def plan_purge(project, dataset_id, *, cancelled=None, progress=None):
    project.require_current()
    target = next((d for d in removed_datasets(project) if d['id'] == dataset_id), None)
    if target is None:
        raise ValueError(tr(_CHANGED))
    roots = _folders(project, target)
    entries = []
    total = 0

    def visit(path):
        nonlocal total
        if cancelled and cancelled():
            raise PipelineCancelled()
        stamp = _stamp(path)
        if stamp[0]:
            for child in sorted(filesystem_path(path).iterdir()):
                visit(path / child.name)
        else:
            total += stamp[3]
        entries.append((path, stamp))

    for folder in roots:
        try:
            filesystem_path(folder).lstat()
        except FileNotFoundError:
            continue
        if not _stamp(folder)[0]:
            raise ValueError(tr(_UNSAFE))
        visit(folder)
    return PurgePlan(dataset_id, project.revision, roots, tuple(entries), total)


def purge_dataset(project, plan, *, progress=None):
    """Reject stale confirmations and delete only individually inventoried entries."""
    if plan != plan_purge(project, plan.dataset_id):
        raise ValueError(tr(_CHANGED))
    _purge_checkpoint(project, plan.dataset_id, finished=False)
    count = len(plan.entries)
    for index, (path, stamp) in enumerate(plan.entries, 1):
        if progress and (index % 32 == 1 or index == count):
            progress(tr(_REMOVING), index, count)
        # Check ancestors again before each removal. A new child prevents rmdir.
        root = Path(project.workspace)
        if root not in path.parents:
            raise ValueError(tr(_UNSAFE))
        for current in path.parents:
            info = filesystem_path(current).lstat()
            if (not stat.S_ISDIR(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError(tr(_UNSAFE))
            if current == root:
                break
        now = _stamp(path)
        if now[:3] != stamp[:3] or (not stamp[0] and now != stamp):
            raise ValueError(tr(_CHANGED))
        if stamp[0]:
            filesystem_path(path).rmdir()
        else:
            filesystem_path(path).unlink()
    _purge_checkpoint(project, plan.dataset_id, finished=True)
    return plan.size
