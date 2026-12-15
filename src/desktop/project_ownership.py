"""Check every write location against the local project, including legacy references."""
from pathlib import Path
import os
import stat

from .i18n import tr
from .label_database import DATABASE_FILENAME


def require_current(project):
    """Keep the caller's writer lock and reject stale project handles."""
    if project is not None and hasattr(project, 'require_current'):
        project.require_current()


def _read_only():
    return ValueError(tr('This dataset is read-only. Import a private copy into this project before editing.'))


def _check_component(path):
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return
    if (stat.S_ISLNK(entry.st_mode)
            or getattr(entry, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(entry.st_mode) and entry.st_nlink > 1)):
        raise _read_only()


def has_project_marker(folder):
    """Recognize managed roots using directory entries only, never file contents."""
    if os.path.lexists(folder / 'project.json'):
        return True
    try:
        # Legacy projects may use an arbitrary JSON name with a matching index
        # or writer lock. A manual label DB can have a legacy JSON twin too.
        with os.scandir(folder) as entries:
            for entry in entries:
                name = entry.name.casefold()
                if name.endswith('.json.lock'):
                    return True
                if (name.endswith('.sqlite3') and name != DATABASE_FILENAME.casefold()
                        and Path(entry.path).with_suffix('.json').is_file()):
                    return True
    except FileNotFoundError:
        pass
    return False


def require_owned_path(project, path):
    """Resolve a write target without accepting links, nested projects or traversal."""
    root = Path(project.workspace).resolve()
    target = Path(path)
    if (not target.is_absolute() or '..' in target.parts or not target.is_relative_to(root)
            or Path(project.path).resolve().parent != root):
        raise _read_only()
    current = root
    for part in target.relative_to(root).parts:
        current /= part
        _check_component(current)
        if current.is_dir() and has_project_marker(current):
            raise _read_only()
    if not target.resolve().is_relative_to(root):
        raise _read_only()
    return target


def require_owned_dataset(project, dataset):
    """A private tile root alone does not prove ownership of raw files or labels."""
    require_current(project)
    base = require_owned_path(project, dataset['path'])
    for key in ('raw_path', 'results_dir', 'last_csv', 'labels_dir', 'source_path'):
        if dataset.get(key):
            require_owned_path(project, dataset[key])
    if dataset.get('raw_path'):
        # TileManager reconstructs the raw directory using the model's name.
        require_owned_path(project, Path(dataset['raw_path']).parent / base.name)


def can_reuse_dataset(project, dataset):
    """External references may be read but never count as an imported working copy."""
    try:
        require_owned_dataset(project, dataset)
    except (OSError, ValueError):
        return False
    return Path(dataset['path']).is_dir()
