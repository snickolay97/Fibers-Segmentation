"""Numeric draft ordering and revision checks shared by the editor and exporters."""
import hashlib
import json
from pathlib import Path, PureWindowsPath

from .i18n import tr
from .file_revision import file_revision
from .project_relocation import resolve_project_path
from .storage_names import filesystem_path


def region_key(target, channel, plane, bounds):
    if not isinstance(target, dict) or not isinstance(bounds, (list, tuple)) or len(bounds) != 4:
        return None
    return (target.get('kind'), target.get('id'), target.get('tile_name'),
            target.get('pixel_source', 'active'), channel, plane, tuple(bounds))


def context_key(context):
    if not isinstance(context, dict):
        return None
    return region_key(context.get('target'), context.get('channel'), context.get('plane'),
                      context.get('local_bounds', context.get('bounds')))


def _known_other_region(folder, ident, context):
    """Older metadata can identify a missing head without opening any masks."""
    key = context_key(context)
    if not ident or key is None:
        return False
    for _, path in version_folders(folder):
        file = path / 'annotation.json'
        try:
            if file.resolve() != file:
                continue
            doc = json.loads(file.read_text(encoding='utf8'))
            if doc['id'] == ident:
                other = context_key(doc['context'])
                return other is not None and other != key
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return False


def require_recorded_heads(project, folder=None, context=None):
    """Require each selected history's latest recorded directory, even after relocation."""
    root = filesystem_path(project.workspace).resolve() / 'annotations'
    selected = filesystem_path(folder).resolve() if folder else None
    workflow = selected.name if selected else 'Training'
    heads = {}
    for event in project.history:
        if not isinstance(event, dict) or event.get('action') != 'save_training_annotation':
            continue
        raw = event.get('path')
        if not isinstance(raw, str):
            continue
        tail = PureWindowsPath(raw)
        suffix = tail.name.removeprefix('Annotation_')
        if tail.parent.name != workflow or suffix == tail.name or not suffix.isdecimal():
            continue
        if selected and Path(tail.parent.parent.name) != Path(selected.parent.name):
            continue
        path = filesystem_path(resolve_project_path(project, raw))
        if path.parent.parent.parent != root or (selected and path.parent != selected):
            continue
        ident = event.get('annotation_id')
        identity = (path.parent, ident if isinstance(ident, str) else None)
        if identity not in heads or int(suffix) > heads[identity][0]:
            heads[identity] = int(suffix), path
    for (parent, ident), (_, path) in heads.items():
        if not path.is_dir() and not _known_other_region(parent, ident, context):
            raise ValueError(tr('Could not verify {version}. Retry reading the drafts.', version=path.name))
    # An unrelated history in this folder can reserve a higher version number.
    return max((number for number, _ in heads.values()), default=0)


def require_single_history(folder, context, fingerprints, *, expected_id=None):
    """Compare manifests, including local branches of an already saved session."""
    key = context_key(context)
    if key is None:
        return
    folder = filesystem_path(folder).resolve()
    root = folder.parent.parent
    if root.name != 'annotations' or folder.name not in ('Training', 'Microscopy'):
        return
    for sibling in root.glob(f'*/{folder.name}'):
        if (sibling == folder and expected_id is None) or sibling.resolve() != sibling:
            continue
        for file in sibling.glob('Annotation_*/annotation.json'):
            if not file.parent.name.removeprefix('Annotation_').isdecimal():
                continue
            try:
                if file.resolve() != file:
                    continue
                doc = json.loads(file.read_text(encoding='utf8'))
                if sibling == folder and doc.get('id') == expected_id:
                    continue
                other = doc['context']
                matches = (doc['image_fingerprint'] in fingerprints and
                           other.get('workflow') == context.get('workflow') and context_key(other) == key)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                # An unknown manifest outside this region's directory cannot identify a second history.
                continue
            if matches:
                raise ValueError(tr('Conflicting annotation histories. Open a saved version to review it.'))


def version_folders(folder):
    """Include missing manifests: an unverified directory is not an empty region."""
    try:
        paths = list(filesystem_path(folder).iterdir())
    except FileNotFoundError:
        return []
    result = {}
    for path in paths:
        suffix = path.name.removeprefix('Annotation_')
        if suffix == path.name or not suffix.isdecimal():
            continue
        version = int(suffix)
        if version in result or path.resolve().parent != path.parent.resolve():
            raise ValueError(tr('Conflicting annotation histories. Open a saved version to review it.'))
        result[version] = path
    return sorted(result.items(), reverse=True)


def token(path):
    """Use content if the filesystem does not provide a reliable change time."""
    try:
        stamp = file_revision(path)
        return stamp if stamp[-1] is not None else hashlib.sha256(path.read_bytes()).digest()
    except FileNotFoundError:
        return None


def revision(folder):
    """Detect changed selection and late publication while the editor is open."""
    return tuple((number, token(path / 'annotation.json'), token(path / 'masks.npz'))
                 for number, path in version_folders(folder))


def pending_revision(folder, target, staged):
    """Snapshot the exact files being published, before any post-rename failure."""
    number = int(target.name.removeprefix('Annotation_'))
    return ((number, token(staged / 'annotation.json'), token(staged / 'masks.npz')), *revision(folder))


def require_revision(folder, expected, context=None):
    actual = revision(folder)
    if actual == expected:
        return
    # New drafts for unrelated regions can legitimately share the same directory.
    if context and context_key(context) and set(expected) < set(actual):
        new = {number for number, *_ in set(actual) - set(expected)}
        for number, path in version_folders(folder):
            if number in new:
                try:
                    other = json.loads((path / 'annotation.json').read_text(encoding='utf8'))['context']
                except (OSError, ValueError, TypeError, KeyError) as error:
                    raise ValueError(tr('Could not verify {version}. Retry reading the drafts.',
                                        version=path.name)) from error
                if not context_key(other) or context_key(other) == context_key(context):
                    break
        else:
            return
    raise ValueError(tr('The saved drafts changed. Reopen the region before continuing.'))


def historical_warning(path, document):
    """Direct reopening is inspection, not permission to supersede a newer draft."""
    for _, folder in version_folders(path.parent):
        if folder.name == path.name:
            break
        try:
            other = json.loads((folder / 'annotation.json').read_text(encoding='utf8'))
            same_pixels = document['image_fingerprint'] == other['image_fingerprint']
            if (same_pixels or other['id'] == document['id']) and (
                    context_key(document['context']) == context_key(other['context'])):
                return review_message(path, '')
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return review_message(path, tr('Could not verify {version}. Retry reading the drafts.',
                                           version=folder.name))
    return ''


def next_draft(folder, recorded=0):
    entries = version_folders(folder)
    number = max(recorded, entries[0][0] if entries else 0) + 1
    return Path(folder) / f'Annotation_{number:03d}'


def review_message(folder, reason):
    return ' '.join(filter(None, (reason, tr('Viewing {version} only. Saving and export are blocked.',
                                             version=Path(folder).name))))
