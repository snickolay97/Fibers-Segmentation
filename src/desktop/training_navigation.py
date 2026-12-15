"""Navigate native annotation regions and recover verified immutable drafts."""
from copy import deepcopy
import json
from pathlib import Path
from zipfile import BadZipFile

from .i18n import tr
from .training_versions import (
    context_key as _context_key, region_key as _region_key, require_revision,
    require_recorded_heads, require_single_history, revision, review_message, version_folders,
)
from .storage_names import filesystem_path, readable_name
from .training_annotations import (
    AnnotationSession, acquisition_for_draft, annotation_workflow_folder, image_fingerprint, _matches_relocated_context,
)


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
    if root not in versions.resolve().parents:
        raise ValueError(tr('Invalid training annotation format.'))
    stamp = revision(versions)
    candidates = []
    fingerprints = set()
    warning = ''
    roots = getattr(project, '_relocation_roots', ())
    active_fingerprint = None
    for number, folder in version_folders(versions):
        try:
            file = folder / 'annotation.json'
            if file.resolve().parent != folder.resolve():
                raise ValueError()
            document = json.loads(file.read_text(encoding='utf8'))
            previous = document['context']
            if not isinstance(previous, dict) or _context_key(previous) is None:
                raise ValueError()
            if _context_key(previous) != key or previous.get('workflow') != context.get('workflow'):
                continue
            saved = document['image_fingerprint']
            if not isinstance(saved, str) or len(saved) != 64:
                raise ValueError()
            acquisition = acquisition_for_draft(project, previous, context)
            if active_fingerprint is None:
                active_fingerprint = image_fingerprint(image, valid, context)
            fingerprint = active_fingerprint if acquisition is context else image_fingerprint(image, valid, acquisition)
            if fingerprint != saved:
                if not _matches_relocated_context(previous, acquisition, roots, project.workspace):
                    continue
                if image_fingerprint(image, valid, previous) != saved:
                    continue
            if not isinstance(document['id'], str):
                raise ValueError()
            candidates.append((managed / folder.relative_to(root), acquisition, document['id']))
            fingerprints.add(saved)
        except (OSError, ValueError, TypeError, KeyError) as error:
            detail = tr('Could not verify {version}. Retry reading the drafts.', version=folder.name)
            if strict:
                raise ValueError(detail) from error
            if not candidates and not warning:
                warning = detail
    if len({ident for _, _, ident in candidates}) > 1:
        raise ValueError(tr('Conflicting annotation histories. Open a saved version to review it.'))
    fingerprints.add(active_fingerprint or image_fingerprint(image, valid, context))
    require_single_history(versions, context, fingerprints)
    require_recorded_heads(project, versions, context)
    for folder, acquisition, _ in candidates:
        try:
            session = AnnotationSession.load(folder, image, valid, acquisition,
                                             relocation_roots=roots, workspace=project.workspace)
        except (OSError, ValueError, TypeError, KeyError, BadZipFile, EOFError) as error:
            detail = tr('Could not verify {version}. Retry reading the drafts.', version=folder.name)
            if strict:
                raise ValueError(detail) from error
            warning = warning or detail
            continue
        require_revision(versions, stamp)
        if warning:
            session.recovery_warning = review_message(folder, warning)
        return image, valid, acquisition, session
    if warning:
        raise ValueError(warning)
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
        if editor.session is None or editor.recovery_pending:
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
