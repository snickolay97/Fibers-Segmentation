"""Navigate native annotation regions and recover verified immutable drafts."""
from copy import deepcopy
import json
from pathlib import Path
from zipfile import BadZipFile

from .i18n import tr
from .storage_names import filesystem_path, readable_name
from .training_annotations import (
    AnnotationSession, acquisition_for_draft, annotation_workflow_folder, image_fingerprint, _matches_relocated_context,
)


def _region_key(target, channel, plane, bounds):
    if not isinstance(target, dict) or not isinstance(bounds, (list, tuple)) or len(bounds) != 4:
        return None
    return (target.get('kind'), target.get('id'), target.get('tile_name'),
            target.get('pixel_source', 'active'), channel, plane, tuple(bounds))


def _context_key(context):
    return _region_key(context.get('target'), context.get('channel'), context.get('plane'),
                       context.get('local_bounds', context.get('bounds')))


def restored_region(project, image, valid, context, *, strict=False):
    """Find this region's newest compatible draft after reading its current native pixels."""
    key = _context_key(context)
    if key is None:
        return image, valid, context, None
    managed = Path(project.workspace) / 'annotations'
    root = filesystem_path(managed).resolve()
    name = readable_name(context.get('tile_name') or context.get('source_name') or
                         context.get('source_id') or 'Region')
    versions = root / name / annotation_workflow_folder(context)
    candidates = []
    unreadable = None
    for file in versions.glob('Annotation_*/annotation.json'):
        suffix = file.parent.name.removeprefix('Annotation_')
        if not suffix.isdecimal() or root not in file.resolve().parents:
            continue
        try:
            document = json.loads(file.read_text(encoding='utf8'))
        except (OSError, ValueError) as error:
            if strict:
                raise ValueError(tr('Invalid training annotation format.')) from error
            unreadable = error
            continue
        previous = document.get('context') if isinstance(document, dict) else None
        if (isinstance(previous, dict) and _context_key(previous) == key
                and previous.get('workflow') == context.get('workflow')):
            folder = managed / file.parent.relative_to(root)
            candidates.append((str(document.get('time', '')), int(suffix), folder,
                               previous, document.get('image_fingerprint')))
    roots = getattr(project, '_relocation_roots', ())
    active_fingerprint = image_fingerprint(image, valid, context) if candidates else None
    for _, _, folder, previous, saved in sorted(candidates, key=lambda item: item[:2], reverse=True):
        try:
            if not isinstance(saved, str) or len(saved) != 64:
                raise ValueError(str(folder / 'annotation.json'))
            acquisition = acquisition_for_draft(project, previous, context)
            fingerprint = active_fingerprint if acquisition is context else image_fingerprint(image, valid, acquisition)
            if fingerprint != saved:
                if not _matches_relocated_context(previous, acquisition, roots, project.workspace):
                    continue
                if image_fingerprint(image, valid, previous) != saved:
                    continue
            # The canonical loader also checks mask hashes, classes and review state.
            session = AnnotationSession.load(folder, image, valid, acquisition,
                                             relocation_roots=roots, workspace=project.workspace)
        except (OSError, ValueError, TypeError, KeyError, BadZipFile, EOFError) as error:
            if strict:
                raise ValueError(tr('Invalid training annotation format.')) from error
            unreadable = error
            continue
        return image, valid, acquisition, session
    if unreadable is not None:
        raise ValueError(tr('Invalid training annotation format.') + ' ' + str(unreadable)) from unreadable
    return image, valid, context, None


class RegionNavigation:
    """Keep one previous location without retaining another native image or undo stack."""

    def __init__(self, editor):
        self.editor = editor
        self.previous = None

    def remember(self, session):
        if session is not None and _context_key(session.context) is not None:
            self.previous = deepcopy(session.context)
            self.editor.back_button.setEnabled(True)

    def update_button(self):
        session = self.editor.session
        self.editor.back_button.setEnabled(self.previous is not None and
            (session is None or _context_key(self.previous) != _context_key(session.context)))

    def keep_current(self):
        editor = self.editor
        if editor.session is None:
            return False
        target = editor.targets.currentData()
        if not target:
            return False
        if target['kind'] == 'tile':
            target = dict(target, pixel_source=editor.tile_pixels.currentData())
        x, y, w, h = [field.value() for field in editor.region_fields]
        wanted = _region_key(target, editor.channel.value(), editor.plane.value(), [x, y, x+w, y+h])
        if wanted != _context_key(editor.session.context):
            return False
        try:
            return editor._active_image_matches()
        except (OSError, ValueError):
            return False

    def back(self):
        if self.previous is None:
            return
        editor = self.editor
        destination = self.previous
        target = {key: value for key, value in destination['target'].items() if key != 'pixel_source'}
        if not any(editor.targets.itemData(i) == target for i in range(editor.targets.count())):
            editor._error(tr('The image changed. Reopen the region.'))
            return
        if not editor._leave_region():
            return
        try:
            editor._set_region_controls(destination)
            editor._read_selected_region()
        except (OSError, ValueError, StopIteration) as error:
            editor._error(error)
            editor.viewer.set_caption(str(error))
