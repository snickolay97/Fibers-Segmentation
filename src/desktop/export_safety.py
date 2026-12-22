"""Protect project data and publish exports without replacing concurrent arrivals."""
import os
from pathlib import Path

from .i18n import tr
from .project_ownership import has_project_marker, require_current, require_owned_path


_SYNTHETIC_STORES = frozenset({'mask_library', 'synthetic'})
_MANAGED = _SYNTHETIC_STORES | frozenset({
    'sources', 'runs', 'previews', 'datasets', 'tiles', 'raw', 'annotations',
    'measurements', 'jobs', 'models', 'backups', 'segmentation_feedback',
    'pixel_segmentation', 'verification_masks', 'tile_edits', 'excluded_tiles',
    'model_evaluations', 'object_predictions', 'roi_sets', 'fiber_measurements',
    'mask_measurements', 'microscopy_measurements', '.sam-models',
})


def in_synthetic_store(path):
    """Recognize generated artifacts even when opening a different project."""
    return any(parent.name.casefold() in _SYNTHETIC_STORES and has_project_marker(parent.parent)
               for parent in (path, *path.parents))


def _project_root(path):
    return next((parent for parent in (path, *path.parents) if has_project_marker(parent)), None)


def _occupied():
    return ValueError(tr('Choose a new export name. Existing files cannot be replaced.'))


def require_export_folder(folder, *, project=None, source=None):
    """Validate an existing or proposed export folder without reserving a name."""
    require_current(project)
    folder = Path(os.path.abspath(folder))
    if folder.resolve() != folder or (os.path.lexists(folder) and not folder.is_dir()):
        raise ValueError(tr('The destination changed. Choose a new export path.'))
    owner = _project_root(folder)
    if owner is not None:
        if project is not None:
            source_root = Path(project.workspace).resolve()
        elif source:
            original = Path(source).resolve()
            source_root = _project_root(original if original.is_dir() else original.parent)
        else:
            source_root = None
        parts = folder.relative_to(owner).parts
        if owner != source_root or (parts and parts[0].casefold() in _MANAGED):
            raise ValueError(tr('Choose an export folder outside protected project data.'))
        if project is not None:
            require_owned_path(project, folder)
    return folder


def require_new_export(target, *, project=None, source=None, extension=None):
    """Allow free names outside managed data, including private export folders."""
    target = Path(target)
    if extension and target.suffix.casefold() != '.' + extension.casefold():
        raise ValueError(tr('Use the .{extension} file extension.', extension=extension))
    if os.path.lexists(target):
        raise _occupied()
    parent = require_export_folder(target.parent, project=project, source=source)
    if (target.name.casefold() in {'project.json', 'project.sqlite3', 'project.json.lock'}
            or (target.name.casefold() in _MANAGED and has_project_marker(parent))):
        raise ValueError(tr('Choose an export folder outside protected project data.'))
    return parent / target.name


def publish_new(staged, target, *, project=None, source=None):
    """A check followed by replace is unsafe even when both files share a volume."""
    staged, target = Path(staged), Path(target)
    if project is not None or source is not None:
        target = require_new_export(target, project=project, source=source)
    if target.parent.resolve() != target.parent or staged.resolve() != staged:
        raise ValueError(tr('The destination changed. Choose a new export path.'))
    if os.path.lexists(target):
        raise _occupied()
    try:
        if os.name == 'nt' or staged.is_dir():
            # Windows rename fails if the destination exists, unlike replace.
            os.rename(staged, target)
        else:
            # POSIX rename can overwrite files. Linking first is exclusive.
            os.link(staged, target)
            staged.unlink()
    except FileExistsError as error:
        raise _occupied() from error
