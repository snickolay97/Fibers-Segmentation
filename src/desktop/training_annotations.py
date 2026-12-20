"""Independent, exact native-grid training annotations and reviewed export.

Background instance value 0 has no relationship to the particle class ID 0.
Only explicitly complete regions establish background for supervised training.
"""
from copy import deepcopy
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid

import numpy as np
import tifffile

from src.object_classes import OBJECT_CLASS_CATALOG, CLASS_CATALOG_VERSION
from src.default_settings import ANNOTATION_DEFAULTS
from src.image_io import STILL_FORMATS
from .i18n import tr, register_translations
from .project import atomic_json, timestamp
from .project_ownership import has_project_marker, require_owned_path
from .export_safety import publish_new, require_new_export
from .segmentation_feedback import ContentStore, FeedbackHistory, image_key, mask_key
from .storage_names import filesystem_path, readable_name
from .training_versions import (
    historical_warning, next_draft, pending_revision, require_recorded_heads, require_revision,
    require_single_history, revision as draft_revision,
)

MICROSCOPY_WORKFLOW = 'microscopy_2d'
_RESOLVE_CROSSING = 'Resolve the crossing and clear its flag before confirming the mask.'
register_translations({
    _RESOLVE_CROSSING: 'Уточните границы объектов и снимите отметку о неразрешённом пересечении перед подтверждением маски.',
}, hebrew={
    _RESOLVE_CROSSING: 'יש לפתור את ההצטלבות ולהסיר את הסימון שלה לפני אישור המסכה.',
})


def reviewed_instance(obj):
    """Require both reviews even for older drafts with conflicting flags."""
    return obj['reviewed'] and obj.get('shape_reviewed', True) and not obj.get('ambiguous_crossing')


def excluded_crossings(session):
    """Return disputed pixels, including historic cases with revoked shape review."""
    excluded = np.zeros(session.valid.shape, bool)
    for obj in session.objects.values():
        if obj.get('ambiguous_crossing') or (obj['reviewed'] and not obj.get('shape_reviewed', True)):
            excluded |= obj['mask']
    return excluded


def _standalone_draft(path):
    """Only an independent copy, outside any live project, can be imported by saving."""
    return (path.parent.parent.parent.name.casefold() != 'annotations'
            and path.resolve() == path
            and not any(has_project_marker(parent) for parent in (path, *path.parents)))


def annotation_workflow_folder(context) -> str:
    """Keep microscopy drafts in their own version namespace."""
    return 'Microscopy' if context and context.get('workflow') == MICROSCOPY_WORKFLOW else 'Training'


register_translations({
    'Object {number}': 'Объект {number}',
    'Select a training object first.': 'Сначала выберите обучающий объект.',
    'Training masks must use the native region grid.': 'Маски разметки должны соответствовать native-сетке области.',
    'The training object is empty or outside valid pixels.': 'Обучающий объект пуст или выходит за действительные пиксели.',
    'Choose one of the six classes before confirming the object.': 'Перед подтверждением объекта выберите один из шести классов.',
    'The annotation image or active version changed. Open a matching draft or start a new one.':
        'Изображение или активная версия изменились. Откройте соответствующий черновик или начните новый.',
    'Training export requires non-overlapping reviewed objects.': 'Для экспорта проверенные объекты не должны пересекаться.',
    'This region still contains unreviewed objects.': 'В этой области остались непроверенные объекты.',
    'Invalid training annotation format.': 'Некорректный формат обучающей разметки.',
    'Training annotations are limited to bounded native regions.': 'Разметка выполняется в ограниченных областях native-изображения.',
    'The export destination already exists. Choose a new folder.': 'Каталог экспорта уже существует. Выберите новую папку.',
    'Select a manually drawn object.': 'Выберите объект, нарисованный вручную.',
    'Split and merge must preserve the exact original pixels.':
        'При разделении и объединении необходимо сохранить все исходные пиксели маски.',
})

_MICROSCOPY_TEXT = {
    'Run Automatic instance segmentation (AIS) to accept its proposals as a batch.':
        ('Запустите автоматическую сегментацию экземпляров (AIS), чтобы принять её предложения одним действием.',
         'הפעילו פילוח מופעים אוטומטי (AIS) כדי לקבל את הצעותיו בפעולה אחת.'),
    'Some AIS proposals share pixels with each other or with existing objects. Edit the masks before accepting the batch.':
        ('У некоторых предложений AIS общие пиксели с другими предложениями или существующими объектами. '
         'Перед групповым принятием исправьте маски.',
         'חלק מהצעות AIS חולקות פיקסלים עם הצעות אחרות או עם עצמים קיימים. ערכו את המסכות לפני קבלת הקבוצה.'),
    'These AIS proposals exceed the undo history limit. Accept them individually or use a smaller region.':
        ('Эти предложения AIS превышают лимит истории отмены. Примите их по одному или откройте меньшую область.',
         'הצעות AIS אלה חורגות ממגבלת היסטוריית הביטול. קבלו אותן בנפרד או השתמשו באזור קטן יותר.'),
}
register_translations({key: values[0] for key, values in _MICROSCOPY_TEXT.items()},
                      hebrew={key: values[1] for key, values in _MICROSCOPY_TEXT.items()})


def _fingerprint_context(context):
    """Keep the v1 identity of direct source tiles, once all labelled source_tiff.

    Only the format matching the source path aliases the old label. A raw tile,
    a different format or a changed path must still invalidate the draft.
    """
    if context.get('pixel_source') == 'original' and isinstance(context.get('image_path'), str):
        fmt = STILL_FORMATS.get(Path(context['image_path']).suffix.lower())
        if fmt and context.get('original_storage') == 'source_' + fmt.lower():
            return dict(context, original_storage='source_tiff')
    return context


def image_fingerprint(image, valid, context):
    """Bind a draft to actual pixels, ownership and its acquisition coordinates."""
    digest = hashlib.sha256()
    digest.update(str(image.dtype).encode('ascii'))
    digest.update(np.asarray(image.shape, dtype=np.int64).tobytes())
    digest.update(np.ascontiguousarray(image).tobytes())
    digest.update(np.packbits(valid).tobytes())
    digest.update(json.dumps(_fingerprint_context(context), sort_keys=True, ensure_ascii=False).encode('utf8'))
    return digest.hexdigest()


def _mask_hash(mask):
    return hashlib.sha256(np.packbits(mask).tobytes()).hexdigest()


def _bool_array(value):
    pixels = np.asarray(value)
    if pixels.dtype != np.bool_:
        raise ValueError(tr('Invalid training annotation format.'))
    return pixels


def _binary_tiff(value):
    """Decode the export's explicit 0/1 mask encoding without truthiness."""
    pixels = np.asarray(value)
    if pixels.dtype not in (np.dtype('uint8'),np.dtype('bool')) or not np.isin(pixels,[0,1]).all():
        raise ValueError(tr('Invalid training annotation format.'))
    return pixels.astype(bool)


def _uuid_id(value):
    try:
        if type(value) is not str or str(uuid.UUID(value)) != value:
            raise ValueError()
        return value
    except (ValueError,TypeError,AttributeError):
        raise ValueError(tr('Invalid training annotation format.')) from None


def _json_provenance(value):
    """Validate and detach finite JSON metadata before changing a draft."""
    def convert(item):
        if item is None or type(item) in (str,bool,int):
            return item
        if type(item) is float and np.isfinite(item):
            return item
        if type(item) in (list,tuple):
            return [convert(part) for part in item]
        if type(item) is dict and all(type(key) is str for key in item):
            return {key:convert(part) for key,part in item.items()}
        raise ValueError()
    try:
        if type(value) is not dict:
            raise ValueError()
        return convert(value)
    except (ValueError,TypeError,RecursionError):
        raise ValueError(tr('Invalid training annotation format.')) from None


def _relocation_history(document):
    history = document.get('relocation_history', [])
    if not isinstance(history, list):
        raise ValueError(tr('Invalid training annotation format.'))
    return [_json_provenance(item) for item in history]


def _matches_relocated_context(previous, active, roots, workspace):
    """Allow only known owned locators and their file revision tokens to move."""
    if (not workspace or not isinstance(previous, dict) or not isinstance(active, dict)
            or previous.keys() != active.keys() or 'image_path' not in previous):
        return False
    from .project_relocation import relocated_path
    path_keys = ['image_path']
    if 'validity_path' in previous:
        path_keys.append('validity_path')
    for root in roots:
        expected = deepcopy(previous)
        for key in path_keys:
            old, new = previous[key], active[key]
            if not isinstance(old, str) or not isinstance(new, str):
                break
            # Never use relocation to excuse a changed revision at the same path.
            if os.path.normcase(os.path.normpath(old)) == os.path.normcase(os.path.normpath(new)):
                break
            mapped = relocated_path(old, root, workspace)
            if (mapped is None or os.path.normcase(os.path.normpath(str(mapped)))
                    != os.path.normcase(os.path.normpath(new))):
                break
            expected[key] = new
            revision = key.replace('_path', '_revision')
            if revision in previous:
                expected[revision] = active[revision]
        else:
            if _fingerprint_context(expected) == _fingerprint_context(active):
                return True
    return False


class StaleAnnotationError(ValueError):
    """The current pixels, validity or acquisition no longer match the draft."""


class AnnotationSession:
    """User actions on one bounded native region; never mutate image intensities."""

    def __init__(self, image, valid=None, context=None):
        image = np.asarray(image)
        if image.ndim != 2 or image.dtype not in (np.dtype('uint8'), np.dtype('uint16')):
            raise ValueError(tr('Training masks must use the native region grid.'))
        if image.size > 32_000_000:
            raise ValueError(tr('Training annotations are limited to bounded native regions.'))
        self.image = np.array(image, order='C', copy=True)
        self.image.flags.writeable = False
        self.valid = np.ones(image.shape, bool) if valid is None else _bool_array(valid).copy()
        if self.valid.shape != image.shape:
            raise ValueError(tr('Training masks must use the native region grid.'))
        self.valid.flags.writeable = False
        self.context = deepcopy(context or {})
        self.image_fingerprint = image_fingerprint(self.image, self.valid, self.context)
        self.id = str(uuid.uuid4())
        self.objects = {}
        self._next_object_number = 1
        self.pending_proposals = []
        self.ignore = np.zeros(image.shape, bool)
        self.complete = False
        self.shape_complete = False
        self.feedback = FeedbackHistory()
        self.selected_id = None
        self._undo = []
        self._redo = []
        self.saved_path = None
        self._standalone_source = None
        self.recovery_warning = ''
        self._draft_revision = None
        self._continued_from = None
        self._pending_history = None
        self._pending_peer = None
        self.relocation_history = []

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def undo_changes_proposals(self):
        return bool(self._undo and self._undo[-1][5] is not None)

    @property
    def redo_changes_proposals(self):
        return bool(self._redo and self._redo[-1][5] is not None)

    def _snapshot(self, proposals=False):
        # Packed snapshots keep undo lossless without multiplying full native
        # boolean canvases by eight at every action.
        objects = {ident:dict({key:deepcopy(value) for key,value in obj.items() if key != 'mask'},
                              mask=np.packbits(obj['mask'])) for ident,obj in self.objects.items()}
        pending = None
        if proposals:
            pending = [dict({k:deepcopy(v) for k,v in item.items() if k != 'mask'},
                            mask=np.packbits(item['mask'])) for item in self.pending_proposals]
        return (objects, np.packbits(self.ignore), self.complete, self.selected_id, self.shape_complete,
                pending, self.feedback.false_positives.copy())

    def _restore(self, snapshot):
        objects, ignore, self.complete, self.selected_id, self.shape_complete, pending, fp = snapshot
        self.objects = {ident:dict(obj,mask=np.unpackbits(obj['mask'],count=self.image.size)
                                  .reshape(self.image.shape).astype(bool)) for ident,obj in objects.items()}
        self.ignore = np.unpackbits(ignore,count=self.image.size).reshape(self.image.shape).astype(bool)
        self.feedback.false_positives = fp.copy()
        if pending is not None:
            self.pending_proposals = [dict(item, mask=np.unpackbits(item['mask'], count=self.image.size)
                                           .reshape(self.image.shape).view(bool)) for item in pending]
        if self.pending_proposals:
            self.complete = False
            self.shape_complete = False

    def _trim_history(self):
        def size(snapshot):
            objects, ignore, _, _, _, pending, _ = snapshot
            return (ignore.nbytes + sum(obj['mask'].nbytes for obj in objects.values())
                    + sum(item['mask'].nbytes for item in pending or []))
        while (len(self._undo)+len(self._redo) > 40 or
               sum(size(item) for item in self._undo+self._redo) > ANNOTATION_DEFAULTS['max_undo_bytes']):
            (self._undo if self._undo else self._redo).pop(0)

    def _remember(self, *, proposals=False):
        self._undo.append(self._snapshot(proposals))
        self._redo.clear()
        self._trim_history()

    def undo(self):
        if not self._undo:
            return False
        self._redo.append(self._snapshot(self._undo[-1][5] is not None))
        self._restore(self._undo.pop())
        self._record_heads('undo')
        self._trim_history()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append(self._snapshot(self._redo[-1][5] is not None))
        self._restore(self._redo.pop())
        self._record_heads('redo')
        self._trim_history()
        return True

    def _record_heads(self, action):
        self.feedback.append(action, object_heads={k:v.get('revision_id') for k,v in self.objects.items()},
                             proposal_heads={v['id']:v.get('revision_id') for v in self.pending_proposals},
                             false_positives=self.feedback.false_positives, shape_complete=self.shape_complete,
                             ignore=self.feedback.mask(self.ignore))

    def _revision(self, obj, action, **fields):
        obj['revision_id'] = self.feedback.append(action, object_id=obj['id'],
            previous_id=obj.get('revision_id'), proposal_id=obj.get('proposal_id'),
            target=self.feedback.mask(obj['mask']), shape_reviewed=obj['shape_reviewed'],
            ambiguous_crossing=obj['ambiguous_crossing'], **fields)

    def _insert_object(self, mask, metadata, proposal_id=None, parents=(), *, copy_mask=True, ident=None):
        ident = ident or str(uuid.uuid4())
        self.objects[ident] = dict(id=ident, number=self._next_object_number, name='',
                                  mask=mask.copy() if copy_mask else mask,
                                  class_id=None, reviewed=False, shape_reviewed=False, ambiguous_crossing=False,
                                  proposal_id=proposal_id, parent_object_ids=list(parents), revision_id=None,
                                  provenance=metadata, manually_corrected=False, edits=[])
        self._next_object_number += 1
        self.selected_id = ident
        self.complete = self.shape_complete = False
        return ident

    def receive_tile_object(self, obj, transfer):
        """Apply one verified transfer to a freshly loaded peer draft, retaining local history."""
        ident = obj['id']
        if ident not in self.objects:
            # Preserve the displayed ordinal when available, never reuse a retired number.
            self._next_object_number = max(self._next_object_number, obj['number'])
            self._insert_object(obj['mask'], dict(origin='tile_pair', **transfer), ident=ident)
        else:
            self.objects[ident]['mask'] = obj['mask'].copy()
        peer = self.objects[ident]
        for key in ('name', 'class_id', 'reviewed', 'shape_reviewed', 'ambiguous_crossing'):
            peer[key] = obj[key]
        peer['tile_pair'] = transfer
        self.selected_id = ident
        self.complete = self.shape_complete = False
        self._revision(peer, 'tile_mask_transferred', transfer=transfer, class_id=peer['class_id'],
                       reviewed=peer['reviewed'], valid=self.feedback.mask(self.valid),
                       ignore=self.feedback.mask(self.ignore))

    def select(self, ident):
        if ident is not None and ident not in self.objects:
            raise ValueError(tr('Select a training object first.'))
        self.selected_id = ident

    def _selected(self):
        if self.selected_id not in self.objects:
            raise ValueError(tr('Select a training object first.'))
        return self.objects[self.selected_id]

    def object_display_name(self, ident):
        """Return the user's label, or the stable ordinal in the current language."""
        obj = self.objects[ident]
        return obj['name'] or tr('Object {number}', number=obj['number'])

    def rename_object(self, name):
        """Rename the selected object without changing its pixels or review."""
        if not isinstance(name, str):
            raise ValueError(tr('Invalid training annotation format.'))
        obj = self._selected()
        name = name.strip()
        if obj['name'] == name or self.object_display_name(self.selected_id) == name:
            return False
        self._remember()
        obj['name'] = name
        return True

    def _restore_object_numbers(self, document):
        """Migrate old sessions in saved order and preserve the high-water mark."""
        used = set()
        legacy = 'next_object_number' not in document
        for index, obj in enumerate(self.objects.values(), 1):
            if legacy and 'number' not in obj and 'name' not in obj:
                obj.update(number=index, name='')
            number = obj.get('number')
            if (type(number) is not int or number < 1 or number in used
                    or not isinstance(obj.get('name'), str)):
                raise ValueError(tr('Invalid training annotation format.'))
            used.add(number)
        minimum = max(used, default=0) + 1
        next_number = document.get('next_object_number', minimum)
        if type(next_number) is not int or next_number < minimum:
            raise ValueError(tr('Invalid training annotation format.'))
        self._next_object_number = next_number

    def create_object(self, mask=None, points=None, provenance=None):
        """Create an unreviewed object from exact pixels or a simple contour."""
        contour = None
        if mask is None:
            mask = np.zeros(self.image.shape, bool)
            if points is not None:
                from src.polygon_geometry import edge_mask, validate_polygon
                p = np.asarray(points, dtype=float)
                h, w = mask.shape
                if (p.ndim != 2 or p.shape[1:] != (2,) or not 3 <= len(p) <= 2000
                        or not np.isfinite(p).all() or (p < 0).any()
                        or (p[:, 0] > w).any() or (p[:, 1] > h).any()):
                    raise ValueError(tr('Invalid object contour.'))
                p = validate_polygon(p)
                x0, y0 = np.floor(p.min(axis=0)).astype(int)
                x1, y1 = np.ceil(p.max(axis=0)).astype(int)
                mask[y0:y1, x0:x1] = edge_mask(p, (y1-y0, x1-x0), origin=(x0, y0))
                if not mask.any():
                    raise ValueError(tr('The training object is empty or outside valid pixels.'))
                contour = dict(polygon_profile='pixel_edges', coordinate_space='region_pixel_edges',
                               rasterization='half_open_pixel_centres_v1', points=p.tolist())
        mask = _bool_array(mask)
        if mask.shape != self.image.shape:
            raise ValueError(tr('Training masks must use the native region grid.'))
        if np.any(mask & ~self.valid):
            raise ValueError(tr('The training object is empty or outside valid pixels.'))
        metadata = _json_provenance({'origin':'manual'} if provenance is None else provenance)
        if contour is not None:
            metadata['contour'] = contour
        self._remember()
        ident = self._insert_object(mask, metadata)
        self._revision(self.objects[ident], 'object_created', origin=metadata.get('origin', 'unknown'))
        return ident

    def delete_object(self, ident=None):
        ident = ident or self.selected_id
        if ident not in self.objects:
            raise ValueError(tr('Select a training object first.'))
        self._remember()
        self.feedback.append('object_deleted', object_id=ident, previous_id=self.objects[ident].get('revision_id'),
                             target=self.feedback.mask(self.objects[ident]['mask']))
        del self.objects[ident]
        self.selected_id = next(iter(self.objects), None)
        self.complete = self.shape_complete = False

    def _proposal_mask(self, mask):
        mask = _bool_array(mask)
        if mask.shape != self.image.shape or np.any(mask & ~self.valid):
            raise ValueError(tr('Training masks must use the native region grid.'))
        return mask.copy()

    def record_attempt(self, provenance, *, request_id, status, request_key=None, mode=None, parameters=None):
        if (not isinstance(request_id, str) or not request_id or not isinstance(status, str) or not status
                or request_key is not None and not isinstance(request_key, str)
                or mode is not None and not isinstance(mode, str)
                or parameters is not None and not isinstance(parameters, dict)):
            raise ValueError(tr('Invalid training annotation format.'))
        provenance = _json_provenance(provenance)
        last = self.feedback.attempts.get(request_id)
        if last and (last['request_key'] != request_key or last.get('mode') != mode
                     or last.get('parameters') != (parameters or {})):
            raise ValueError(tr('Invalid training annotation format.'))
        # A late worker keeps the acquisition domain submitted with its first event.
        inputs = ({key: last[key] for key in ('image_fingerprint', 'context', 'valid', 'ignore')} if last else
                  dict(image_fingerprint=self.image_fingerprint, context=self.context,
                       valid=self.feedback.mask(self.valid), ignore=self.feedback.mask(self.ignore)))
        fields = _json_provenance(dict(request_id=request_id, request_key=request_key, status=status,
            provenance=provenance, mode=mode, parameters=parameters or {}, **inputs))
        if last and all(last.get(key) == value for key, value in fields.items()):
            return last['id']
        return self.feedback.append('attempt', **fields)

    def set_proposals(self, masks, provenance, *, request_id=None, request_key=None, scores=None,
                      mode=None, parameters=None, result_indices=None, present=True, raw_masks=None):
        """Archive exact returned masks before replacing the editable selection."""
        metadata = _json_provenance(provenance)
        outputs = [self._proposal_mask(mask) for mask in masks]
        original = outputs
        if raw_masks is not None:
            original = [_bool_array(mask) for mask in raw_masks]
            previous = self.feedback.attempts.get(request_id)
            domain = ((self.feedback.read_mask(previous['valid'], self.image.shape)
                       & ~self.feedback.read_mask(previous['ignore'], self.image.shape))
                      if previous else self.valid & ~self.ignore)
            if (len(original) != len(outputs) or any(raw.shape != domain.shape or
                    not np.array_equal(raw & domain, visible) for raw, visible in zip(original, outputs))):
                raise ValueError(tr('Invalid training annotation format.'))
        supplied_scores = list(scores) if scores is not None else [None]*len(outputs)
        indices = list(result_indices) if result_indices is not None else list(range(len(outputs)))
        if (type(present) is not bool or len(outputs) != len(indices) or len(outputs) != len(supplied_scores)
                or any(type(i) is not int or i < 0 for i in indices) or len(set(indices)) != len(indices)):
            raise ValueError(tr('Invalid training annotation format.'))
        _json_provenance(dict(scores=supplied_scores))
        request_id = request_id or str(uuid.uuid4())
        returned = self.feedback.results.get(request_id)
        if returned:
            past_attempt = self.feedback.by_id[returned['attempt_id']]
            past = [event for event in self.feedback.generated.values() if event['request_id'] == request_id]
            if (past_attempt['provenance'] != metadata or past_attempt.get('request_key') != request_key
                    or past_attempt.get('mode') != mode or past_attempt.get('parameters') != (parameters or {})
                    or [(p['result_index'], p['score'], p['p0']) for p in past] !=
                       [(i, score, mask_key(m)) for i, score, m in zip(indices, supplied_scores, original)]):
                raise ValueError(tr('Invalid training annotation format.'))
            active = {p['id'] for p in self.pending_proposals}
            return [p['proposal_id'] for p in past if p['proposal_id'] in active]
        attempt = self.record_attempt(metadata, request_id=request_id, request_key=request_key,
                                      status='completed' if present else 'superseded', mode=mode, parameters=parameters)
        self.feedback.append('prediction_returned', request_id=request_id, attempt_id=attempt,
                             presented=present, result_count=len(outputs))
        old_ids = [item['id'] for item in self.pending_proposals]
        proposals = []
        for mask, raw, score, index in zip(outputs, original, supplied_scores, indices):
            ident = str(uuid.uuid4())
            revision = self.feedback.append('generated', proposal_id=ident, attempt_id=attempt,
                request_id=request_id, request_key=request_key, result_index=index, score=score,
                p0=self.feedback.mask(raw), target=self.feedback.mask(mask),
                p0_domain='visible_only' if raw_masks is None and metadata.get('clipped_invalid_pixels')
                          else 'native_before_validity')
            if present and mask.any():
                proposals.append(dict(id=ident, mask=mask, revision_id=revision, provenance=deepcopy(metadata)))
        if not present:
            return []
        if old_ids:
            self.feedback.append('proposals_superseded', previous_proposal_ids=old_ids, request_id=request_id,
                                 replacement_ids=[item['id'] for item in proposals])
        self.pending_proposals = proposals
        if proposals:
            self.complete = self.shape_complete = False
        return [item['id'] for item in proposals]

    def update_proposal(self, index, mask, provenance=None, *, edit=None):
        """Persist an ordinary brush refinement without granting expert review."""
        proposal = self.pending_proposals[index]
        pixels = self._proposal_mask(mask)
        metadata = _json_provenance(proposal['provenance'])
        if provenance is not None:
            metadata.update(_json_provenance(provenance))
        revision = self.feedback.append('proposal_edited', proposal_id=proposal['id'],
                        previous_id=proposal.get('revision_id'), target=self.feedback.mask(pixels),
                        edit=_json_provenance(edit or {}))
        proposal.update(mask=pixels,provenance=metadata,revision_id=revision)
        self.complete = False

    def _accept_proposal_as_draft(self, item, *, copy_mask=True):
        metadata = {**deepcopy(item['provenance']), 'origin':'model'}
        ident = self._insert_object(item['mask'], metadata, item['id'], copy_mask=copy_mask)
        self._revision(self.objects[ident], 'accepted_as_draft', proposal_revision_id=item.get('revision_id'))
        return ident

    def accept_proposal(self, index):
        item = self.pending_proposals[index]
        if not item['mask'].any() or (item['mask'] & (self.ignore | ~self.valid)).any():
            raise ValueError(tr('The training object is empty or outside valid pixels.'))
        self._remember(proposals=True)
        self.pending_proposals.pop(index)
        return self._accept_proposal_as_draft(item)

    def accept_microscopy_proposals(self) -> list[tuple[str, str]]:
        """Accept AIS masks as distinct unreviewed drafts and return (object ID, proposal ID) pairs."""
        items = self.pending_proposals
        if not items:
            return []
        packed_bytes = ((self.image.size + 7) // 8) * (len(items) + len(self.objects) + 1)
        if packed_bytes > ANNOTATION_DEFAULTS['max_undo_bytes']:
            raise ValueError(tr('These AIS proposals exceed the undo history limit. Accept them individually or use a smaller region.'))

        occupied = np.zeros(self.image.shape, dtype=bool)
        for obj in self.objects.values():
            occupied |= obj['mask']
        invalid = self.ignore | ~self.valid
        for item in items:
            generated = self.feedback.generated.get(item['id'], {})
            attempt = self.feedback.by_id.get(generated.get('attempt_id'), {})
            if attempt.get('mode') != 'ais':
                raise ValueError(tr('Run Automatic instance segmentation (AIS) to accept its proposals as a batch.'))
            mask = item['mask']
            if not mask.any() or (mask & invalid).any():
                raise ValueError(tr('The training object is empty or outside valid pixels.'))
            if (mask & occupied).any():
                raise ValueError(tr('Some AIS proposals share pixels with each other or with existing objects. Edit the masks before accepting the batch.'))
            occupied |= mask

        self._remember(proposals=True)
        self.pending_proposals = []
        # Both collections are session-owned. Keep the exact arrays and avoid a second dense batch.
        return [(self._accept_proposal_as_draft(item, copy_mask=False), item['id']) for item in items]

    def reject_proposal(self, index, *, false_positive=False):
        if type(false_positive) is not bool:
            raise ValueError(tr('Invalid training annotation format.'))
        item = self.pending_proposals[index]
        self._remember(proposals=True)
        self.pending_proposals.pop(index)
        fields = dict(proposal_id=item['id'], previous_id=item.get('revision_id'),
                      target=self.feedback.mask(item['mask']))
        if false_positive:
            fields['coverage'] = self.feedback.mask(item['mask'] & self.valid & ~self.ignore)
            ident = self.feedback.append('false_positive', **fields)
            self.feedback.false_positives.append(ident)
        else:
            self.feedback.append('rejected_ambiguous', **fields)
        return item

    def remove_proposal(self, index):
        return self.reject_proposal(index)

    def clear_proposals(self):
        if self.pending_proposals:
            self._remember(proposals=True)
            self.feedback.append('proposals_cleared', proposal_ids=[p['id'] for p in self.pending_proposals])
            self.pending_proposals = []

    def paint(self, points, width, erase=False, target='object', *, create=False, gesture_ms=None):
        """Apply a round brush in region-native coordinates, clipped to validity."""
        from .mask_connection import footprint
        if target not in ('object', 'ignore'):
            raise ValueError(tr('Invalid mask stroke.'))
        if type(erase) is not bool:
            raise ValueError(tr('Invalid mask stroke.'))
        edit = dict(tool='erase' if erase else 'paint', points=deepcopy(points), width=width)
        if gesture_ms is not None:
            if type(gesture_ms) != int or gesture_ms < 0:
                raise ValueError(tr('Invalid mask stroke.'))
            edit['gesture_ms'] = gesture_ms
        box, stroke = footprint(self.image.shape, points, width)
        x0, y0, x1, y1 = box
        effective = stroke & self.valid[y0:y1, x0:x1]
        if create and target == 'object' and self.selected_id is None and not erase:
            if not effective.any():
                return False
            mask = np.zeros(self.image.shape, bool)
            mask[y0:y1, x0:x1] = effective
            ident = self.create_object(mask)
            self.objects[ident]['manually_corrected'] = True
            self.objects[ident]['edits'].append(edit)
            self._revision(self.objects[ident], 'object_edited', edit=edit)
            return True
        if target == 'object':
            obj = self._selected()
            mask = obj['mask']
        else:
            obj, mask = None, self.ignore
        region = mask[y0:y1, x0:x1]
        changed = bool(np.any(effective & (region if erase else ~region)))
        if not changed:
            return False
        self._remember()
        region[effective] = not erase
        if obj is not None:
            obj['reviewed'] = False
            obj['shape_reviewed'] = False
            obj['manually_corrected'] = True
            obj['edits'].append(edit)
            self._revision(obj, 'object_edited', edit=obj['edits'][-1])
        elif not erase:
            for other in self.objects.values():
                if np.any(other['mask'][y0:y1, x0:x1] & effective):
                    other['reviewed'] = False
                    other['shape_reviewed'] = False
                    self._revision(other, 'coverage_invalidated')
        if target == 'ignore':
            self.feedback.append('ignore_edited', ignore=self.feedback.mask(self.ignore), erase=erase)
        self.complete = self.shape_complete = False
        return True

    def set_ambiguous_crossing(self, value):
        if type(value) is not bool:
            raise ValueError(tr('Invalid training annotation format.'))
        obj = self._selected()
        if obj['ambiguous_crossing'] != value:
            self._remember()
            obj['ambiguous_crossing'] = value
            obj['reviewed'] = obj['shape_reviewed'] = False
            self.complete = self.shape_complete = False
            self._revision(obj, 'crossing_flag_changed')

    def mark_missed_object(self, *, request_id=None):
        obj = self._selected()
        if obj.get('proposal_id') or obj['provenance'].get('origin') != 'manual':
            raise ValueError(tr('Select a manually drawn object.'))
        if request_id is not None and request_id not in self.feedback.attempts:
            raise ValueError(tr('Invalid training annotation format.'))
        if not obj.get('missed_object'):
            self._remember()
            obj['missed_object'] = True
            self._revision(obj, 'missed_object', request_id=request_id)

    def import_measured_objects(self, items):
        checked = []
        for item in items:
            mask = self._proposal_mask(item['mask'])
            provenance = _json_provenance(item['provenance'])
            class_id = item.get('class_id')
            ambiguous = item.get('ambiguous_crossing', provenance.get('ambiguous_crossing', False))
            if (provenance.get('origin') != 'measurement' or not mask.any() or type(ambiguous) is not bool
                    or class_id is not None and (type(class_id) is not int or class_id not in range(6))):
                raise ValueError(tr('Invalid training annotation format.'))
            checked.append((mask, provenance, class_id, ambiguous))
        if not checked:
            return []
        self._remember()
        ids = []
        for mask, provenance, class_id, ambiguous in checked:
            ident = self._insert_object(mask, provenance)
            obj = self.objects[ident]
            obj.update(class_id=class_id, ambiguous_crossing=ambiguous)
            self._revision(obj, 'measurement_imported', origin='measurement')
            ids.append(ident)
        return ids

    def import_microscopy_objects(self, items):
        """Add exact, unreviewed microscopy instances as one annotation action."""
        checked = []
        invalid = ~self.valid
        for mask, metadata in items:
            mask = _bool_array(mask)
            provenance = _json_provenance(metadata)
            if (mask.shape != self.image.shape or not mask.any() or (mask & invalid).any()
                    or provenance.get('origin') != 'microscopy_instance_map'):
                raise ValueError(tr('Invalid training annotation format.'))
            checked.append((mask.copy(), provenance))
        if not checked:
            return []
        self._remember()
        ids = []
        for mask, provenance in checked:
            ident = self._insert_object(mask, provenance, copy_mask=False)
            self._revision(self.objects[ident], 'microscopy_imported', origin=provenance['origin'],
                           provenance=provenance)
            ids.append(ident)
        return ids

    def replace_objects(self, parent_ids, child_masks, *, operation, geometry=None):
        parents = list(parent_ids)
        masks = [self._proposal_mask(m) for m in child_masks]
        if (operation not in ('merge', 'split') or not parents or len(set(parents)) != len(parents)
                or any(i not in self.objects for i in parents) or not masks or any(not m.any() for m in masks)
                or operation == 'split' and (len(parents) != 1 or len(masks) < 2)
                or operation == 'merge' and (len(parents) < 2 or len(masks) != 1)):
            raise ValueError(tr('Invalid training annotation format.'))
        geometry = _json_provenance(geometry or {})
        parent_objects = [self.objects[i] for i in parents]
        union = np.zeros(self.image.shape, bool)
        for mask in masks:
            if (union & mask).any():
                raise ValueError(tr('Training export requires non-overlapping reviewed objects.'))
            union |= mask
        original = np.zeros_like(union)
        measured = []
        for obj in parent_objects:
            original |= obj['mask']
            provenance = obj['provenance']
            items = list(provenance.get('measurement_parents', []))
            if provenance.get('measurement_feedback'):
                items.append(provenance['measurement_feedback'])
            for item in items:
                if item not in measured:
                    measured.append(deepcopy(item))
        if not np.array_equal(union, original):
            raise ValueError(tr('Split and merge must preserve the exact original pixels.'))
        self._remember()
        for ident in parents:
            del self.objects[ident]
        provenance = dict(origin=operation)
        if measured:
            provenance['measurement_parents'] = measured
        children = [self._insert_object(mask, deepcopy(provenance), parents=parents) for mask in masks]
        event = self.feedback.append(operation, parents=parents, children=children, geometry=geometry,
            parent_revision_ids=[o.get('revision_id') for o in parent_objects],
            parent_proposal_ids=[o.get('proposal_id') for o in parent_objects],
            parent_masks=[self.feedback.mask(o['mask']) for o in parent_objects],
            child_masks=[self.feedback.mask(m) for m in masks])
        for ident in children:
            obj = self.objects[ident]
            obj['replacement_event_id'] = event
            self._revision(obj, 'replacement_draft', operation_id=event)
        return children

    def set_class(self, class_id):
        if class_id is not None and (type(class_id) is not int or class_id not in range(6)):
            raise ValueError(tr('Unknown manual object class'))
        obj = self._selected()
        if obj['class_id'] != class_id:
            self._remember()
            obj['class_id'], obj['reviewed'] = class_id, False
            self.complete = False

    def set_reviewed(self, reviewed=False):
        if type(reviewed) is not bool:
            raise ValueError(tr('Invalid training annotation format.'))
        if reviewed:
            return self.confirm()
        obj = self._selected()
        if obj['reviewed']:
            self._remember()
            obj['reviewed'] = False
            self.complete = False

    def confirm(self):
        obj = self._selected()
        if obj.get('ambiguous_crossing'):
            raise ValueError(tr(_RESOLVE_CROSSING))
        if obj['class_id'] is None:
            raise ValueError(tr('Choose one of the six classes before confirming the object.'))
        if not obj['mask'].any() or np.any(obj['mask'] & (~self.valid | self.ignore)):
            raise ValueError(tr('The training object is empty or outside valid pixels.'))
        if any(np.any(obj['mask'] & other['mask']) for key, other in self.objects.items()
               if key != self.selected_id and other['reviewed']):
            raise ValueError(tr('Training export requires non-overlapping reviewed objects.'))
        self._remember()
        obj['reviewed'] = True
        self._approve_shape(obj)

    def confirm_shape(self):
        obj = self._selected()
        if obj.get('ambiguous_crossing'):
            raise ValueError(tr(_RESOLVE_CROSSING))
        if not obj['mask'].any() or np.any(obj['mask'] & (~self.valid | self.ignore)):
            raise ValueError(tr('The training object is empty or outside valid pixels.'))
        if not obj['shape_reviewed']:
            self._remember()
            self._approve_shape(obj)

    def _approve_shape(self, obj):
        obj['shape_reviewed'] = True
        generated = self.feedback.generated.get(obj.get('proposal_id'))
        if generated:
            disposition = ('accepted_unchanged' if generated.get('target', generated['p0']) == self.feedback.mask(obj['mask'])
                           else 'corrected_accepted')
        else:
            disposition = 'missed_object' if obj.get('missed_object') else 'shape_reviewed'
        self._revision(obj, disposition, valid=self.feedback.mask(self.valid),
                       ignore=self.feedback.mask(self.ignore), coverage=self.feedback.mask(obj['mask']))

    def set_shape_complete(self, complete):
        if type(complete) is not bool:
            raise ValueError(tr('Invalid training annotation format.'))
        if complete and (self.pending_proposals or any(not obj['shape_reviewed'] and not obj['ambiguous_crossing']
                                                     for obj in self.objects.values())):
            raise ValueError(tr('This region still contains unreviewed objects.'))
        if self.shape_complete != complete:
            self._remember()
            self.shape_complete = complete
            self._record_heads('shape_coverage_changed')

    def set_complete(self, complete):
        if type(complete) is not bool:
            raise ValueError(tr('Invalid training annotation format.'))
        if complete and (self.pending_proposals or any(not reviewed_instance(obj) and not obj['ambiguous_crossing']
                                                      for obj in self.objects.values())):
            raise ValueError(tr('This region still contains unreviewed objects.'))
        self._remember()
        self.complete = complete
        self.shape_complete = complete and all(o['shape_reviewed'] or o['ambiguous_crossing'] for o in self.objects.values())
        self._record_heads('coverage_changed')

    def _manifest(self):
        document = dict(schema_version=1, id=self.id, context=deepcopy(self.context),
                    image_fingerprint=self.image_fingerprint, shape=list(self.image.shape),
                    dtype=str(self.image.dtype), complete=self.complete, shape_complete=self.shape_complete,
                    selected_id=self.selected_id,
                    next_object_number=self._next_object_number, ignore_sha256=_mask_hash(self.ignore),
                    proposals=[dict(id=item['id'], revision_id=item.get('revision_id'), provenance=deepcopy(item['provenance']),
                                    mask_sha256=_mask_hash(item['mask'])) for item in self.pending_proposals],
                    class_catalog_version=CLASS_CATALOG_VERSION, time=timestamp(),
                    objects=[dict({k:deepcopy(v) for k,v in obj.items() if k not in ('mask','mask_sha256')},
                                  mask_sha256=_mask_hash(obj['mask'])) for obj in self.objects.values()])
        if self._continued_from:
            document['continued_from'] = self._continued_from
        if self.relocation_history:
            document['relocation_history'] = deepcopy(self.relocation_history)
        return document

    def require_current_draft(self):
        """A previous version may be inspected without becoming publishable."""
        self._require_local_draft()
        if self.saved_path:
            self._require_history(Path(self.saved_path).parent)

    def _require_history(self, folder):
        fingerprints = {self.image_fingerprint}
        for item in self.relocation_history:
            fingerprints.add(item['previous_image_fingerprint'])
        require_single_history(folder, self.context, fingerprints,
                               expected_id=self.id if self.saved_path else None)

    def _require_local_draft(self):
        if self.recovery_warning:
            raise ValueError(self.recovery_warning)
        if self._draft_revision is not None:
            require_revision(Path(self.saved_path).parent, self._draft_revision, self.context)

    def continue_from_review(self, project):
        """Record an explicitly confirmed recovery as a new immutable version."""
        warning = self.recovery_warning
        if not warning:
            raise ValueError(tr('Invalid training annotation format.'))
        self.recovery_warning = ''
        self._continued_from = Path(self.saved_path).name
        try:
            return self.save(project)
        except Exception:
            # Once published this is the confirmed new version, not the older preview.
            # Keep its original continued_from and let Save complete the pending event.
            if not self.history_pending:
                self.recovery_warning = warning
            raise

    def _require_draft_owner(self, project, *, importing=False):
        project.require_current()
        if self.saved_path:
            # Preserve the extended Windows spelling used by long draft paths.
            workspace = Path(project.workspace)
            root = filesystem_path(workspace / 'annotations')
            path = filesystem_path(self.saved_path)
            if not path.is_relative_to(root):
                if importing and self._standalone_source == path and _standalone_draft(path):
                    return None
                raise ValueError(tr('Open a saved annotation inside the selected project.'))
            require_owned_path(project, workspace / 'annotations' / path.relative_to(root))
            return require_recorded_heads(project, path.parent, self.context)

    @property
    def history_pending(self):
        return self._pending_history is not None or self._pending_peer is not None

    def save_peer(self, project, peer):
        """Keep a published second draft alive until its history entry is durable."""
        try:
            peer.save(project)
        except Exception:
            if peer.history_pending:
                self._pending_peer = (peer, self._manifest_state())
            raise

    def save(self, project):
        """Publish an immutable draft version inside the selected project."""
        recorded = self._require_draft_owner(project, importing=True)
        self.require_current_draft()
        if self._pending_peer is not None:
            # The first draft already exists. Retry the missing history before any new version.
            from .training_pair import read_tile_peer
            peer, saved_state = self._pending_peer
            # Ctrl+S and close can also resume a pair, without visiting the transfer button.
            current = read_tile_peer(project, self)
            if current.id != peer.id or current.image_fingerprint != peer.image_fingerprint:
                raise ValueError(tr('The image changed. Reopen the region.'))
            peer.save(project)
            self._pending_peer = None
            if self._manifest_state() == saved_state:
                return Path(self.saved_path)
        if self._pending_history is not None:
            details = self._pending_history
            if any(e.get('action') == 'save_training_annotation' and e.get('path') == details['path']
                   for e in project.history):
                project.save()
            else:
                project.add_history('save_training_annotation', **details)
            self._pending_history = None
            if self._manifest_state() == self._published_state:
                self._continued_from = None
                return Path(details['path'])
        name = readable_name(self.context.get('tile_name') or self.context.get('source_name') or self.context.get('source_id') or 'Region')
        folder = Path(project.workspace)/'annotations'/name/annotation_workflow_folder(self.context)
        require_owned_path(project, folder)
        if recorded is None:
            self._require_history(folder)
            recorded = require_recorded_heads(project, folder, self.context)
        blobs = require_owned_path(project, Path(project.workspace)/'segmentation_feedback'/'blobs')
        target = next_draft(filesystem_path(folder), recorded)
        published = folder / target.name
        details = dict(annotation_id=self.id, path=str(published), source_id=self.context.get('source_id'),
                       objects=len(self.objects))
        if self._continued_from:
            details['continued_from'] = self._continued_from
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.annotation_', dir=target.parent) as temporary:
            staged = Path(temporary)/'draft'
            staged.mkdir()
            store = ContentStore(blobs)
            native_key = store.link_image(self.image, staged/'image.tif')
            head = self.feedback.stage(store, staged, session_id=self.id, native_key=native_key,
                                       valid_key=self.feedback.mask(self.valid))
            masks = {obj['id']:obj['mask'] for obj in self.objects.values()}
            masks.update({'proposal_'+item['id']:item['mask'] for item in self.pending_proposals})
            np.savez_compressed(staged/'masks.npz', ignore=self.ignore, valid=self.valid, **masks)
            manifest = self._manifest()
            state = self._manifest_state(manifest)
            manifest.update(feedback_sha256=head, native_image_sha256=native_key)
            atomic_json(staged/'annotation.json', manifest)
            expected = pending_revision(folder, target, staged)
            self._require_local_draft()
            self._require_history(folder)
            project.require_current()
            require_owned_path(project, published)
            os.rename(staged, target)
            # Any subsequent failure must leave the exact publication available for a verified retry.
            self._pending_history = details
            self._published_state = state
            self.saved_path = details['path']
            self._standalone_source = None
            self._draft_revision = expected
            self.feedback.published(store, head)
        if draft_revision(folder) != expected:
            raise ValueError(tr('The saved drafts changed. Reopen the region before continuing.'))
        project.add_history('save_training_annotation', **details)
        self._pending_history = None
        self._published_state = None
        self._continued_from = None
        return published

    def _manifest_state(self, manifest=None):
        doc = self._manifest() if manifest is None else manifest.copy()
        doc.pop('time')
        return doc, len(self.feedback.events), tuple(self.feedback.false_positives)

    @classmethod
    def load(cls, path, image=None, valid=None, context=None, *, relocation_roots=(), workspace=None):
        """Reopen a draft, refusing mismatched acquisition or active pixel versions."""
        display_path = Path(path)
        path = filesystem_path(display_path)
        if path.is_file():
            path = path.parent
            display_path = display_path.parent
        doc = json.loads((path/'annotation.json').read_text(encoding='utf8'))
        if (not isinstance(doc,dict) or type(doc.get('schema_version')) is not int
                or doc['schema_version'] != 1 or type(doc.get('class_catalog_version')) is not int
                or doc['class_catalog_version'] != CLASS_CATALOG_VERSION
                or type(doc.get('complete')) is not bool or not isinstance(doc.get('objects'),list)
                or not isinstance(doc.get('proposals',[]),list)):
            raise ValueError(tr('Invalid training annotation format.'))
        with np.load(path/'masks.npz', allow_pickle=False) as data:
            own_valid = _bool_array(data['valid'])
            session = cls(tifffile.imread(path/'image.tif') if image is None else image,
                          own_valid if valid is None else valid, doc['context'] if context is None else context)
            session.relocation_history = _relocation_history(doc)
            if session.image_fingerprint != doc['image_fingerprint']:
                relocated = (image is not None and valid is not None and context is not None
                             and _matches_relocated_context(doc['context'], session.context,
                                                            relocation_roots, workspace))
                # Validate both the saved snapshot and the current native pixels
                # against the original fingerprint. File times/IDs change on copy;
                # content, ownership and all acquisition/edit metadata must not.
                if (not relocated
                        or image_fingerprint(session.image, session.valid, doc['context']) != doc['image_fingerprint']
                        or image_fingerprint(tifffile.imread(path/'image.tif'), own_valid,
                                             doc['context']) != doc['image_fingerprint']):
                    raise StaleAnnotationError(tr('The annotation image or active version changed. Open a matching draft or start a new one.'))
                session.relocation_history.append(dict(time=timestamp(),
                    previous_context=deepcopy(doc['context']),
                    previous_image_fingerprint=doc['image_fingerprint'],
                    image_fingerprint=session.image_fingerprint))
            session.id = _uuid_id(doc.get('id'))
            session.ignore = _bool_array(data['ignore']).copy()
            session.complete = doc['complete'] is True
            session.shape_complete = doc.get('shape_complete', session.complete)
            if type(session.shape_complete) is not bool:
                raise ValueError(tr('Invalid training annotation format.'))
            if 'feedback_sha256' in doc:
                native_key = image_key(session.image)
                if native_key != doc.get('native_image_sha256'):
                    raise ValueError(tr('Invalid training annotation format.'))
                session.feedback = FeedbackHistory.load(path, doc['feedback_sha256'], session.image.shape,
                    session_id=session.id, native_key=native_key, valid_key=mask_key(session.valid))
            if session.ignore.shape != session.image.shape or _mask_hash(session.ignore) != doc.get('ignore_sha256'):
                raise ValueError(tr('Invalid training annotation format.'))
            for item in doc['objects']:
                item = _json_provenance(item)
                ident = _uuid_id(item.get('id'))
                if ident in session.objects:
                    raise ValueError(tr('Invalid training annotation format.'))
                item['provenance'] = _json_provenance(item.get('provenance'))
                mask = _bool_array(data[item['id']]).copy()
                if (mask.shape != session.image.shape or np.any(mask & ~session.valid)
                        or _mask_hash(mask) != item.get('mask_sha256')
                        or type(item.get('reviewed')) is not bool
                        or item.get('class_id') is not None and (type(item['class_id']) is not int or item['class_id'] not in range(6))
                        or item.get('reviewed') is True and (item.get('class_id') is None
                            or not mask.any() or np.any(mask & session.ignore))):
                    raise ValueError(tr('Invalid training annotation format.'))
                session.objects[item['id']] = dict(item, mask=mask)
                session._load_review_fields(session.objects[item['id']], new_feedback='feedback_sha256' in doc)
            session._restore_object_numbers(doc)
            proposal_ids = set()
            for item in doc.get('proposals', []):
                item = _json_provenance(item)
                ident = _uuid_id(item.get('id'))
                if ident in proposal_ids:
                    raise ValueError(tr('Invalid training annotation format.'))
                proposal_ids.add(ident)
                metadata = _json_provenance(item.get('provenance'))
                mask = _bool_array(data['proposal_'+item['id']]).copy()
                if (mask.shape != session.image.shape or np.any(mask & ~session.valid)
                        or _mask_hash(mask) != item.get('mask_sha256')):
                    raise ValueError(tr('Invalid training annotation format.'))
                revision = item.get('revision_id')
                if revision:
                    event = session.feedback.by_id.get(revision, {})
                    if (event.get('proposal_id') != ident or event.get('target', event.get('p0')) != mask_key(mask)):
                        raise ValueError(tr('Invalid training annotation format.'))
                session.pending_proposals.append(dict(id=ident,mask=mask,provenance=metadata,revision_id=revision))
            if session.complete and (session.pending_proposals or any(not obj['reviewed'] and not obj['ambiguous_crossing']
                                                                      for obj in session.objects.values())):
                raise ValueError(tr('Invalid training annotation format.'))
            if session.shape_complete and (session.pending_proposals or any(not obj['shape_reviewed'] and
                    not obj['ambiguous_crossing'] for obj in session.objects.values())):
                raise ValueError(tr('Invalid training annotation format.'))
            session.selected_id = doc.get('selected_id') if doc.get('selected_id') in session.objects else next(iter(session.objects), None)
            session.saved_path = str(display_path)
            if workspace is None and image is None and valid is None and context is None and _standalone_draft(path):
                session._standalone_source = path
            session._draft_revision = draft_revision(display_path.parent)
            session.recovery_warning = historical_warning(display_path, doc)
            return session

    def _load_review_fields(self, obj, *, new_feedback):
        for key, default in (('shape_reviewed', obj['reviewed']), ('ambiguous_crossing', False)):
            if type(obj.setdefault(key, default)) is not bool:
                raise ValueError(tr('Invalid training annotation format.'))
        if obj['shape_reviewed'] and (not obj['mask'].any() or (obj['mask'] & self.ignore).any()):
            raise ValueError(tr('Invalid training annotation format.'))
        obj.setdefault('proposal_id', None)
        obj.setdefault('revision_id', None)
        obj.setdefault('parent_object_ids', [])
        if not new_feedback:
            obj.update(proposal_id=None, revision_id=None)
            obj.pop('replacement_event_id', None)
        if new_feedback and obj['revision_id']:
            event = self.feedback.by_id.get(obj['revision_id'], {})
            if (event.get('object_id') != obj['id'] or event.get('proposal_id') != obj['proposal_id']
                    or event.get('shape_reviewed') != obj['shape_reviewed']
                    or event.get('ambiguous_crossing') != obj['ambiguous_crossing']
                    or event.get('target') != mask_key(obj['mask'])):
                raise ValueError(tr('Invalid training annotation format.'))

    def _model_origin(self, proposal_id):
        generated = self.feedback.generated.get(proposal_id, {})
        attempt = self.feedback.by_id.get(generated.get('attempt_id'), {})
        provenance = attempt.get('provenance', {})
        # Old workers could prove only the clipped output if validity removed pixels.
        domain = generated.get('p0_domain') or ('visible_only' if provenance.get('clipped_invalid_pixels')
                                                else 'native_before_validity')
        return dict(proposal_id=proposal_id, request_id=attempt.get('request_id'), request_key=attempt.get('request_key'),
                    provenance=deepcopy(provenance), mode=attempt.get('mode'),
                    parameters=deepcopy(attempt.get('parameters', {})), score=generated.get('score'),
                    input_context=deepcopy(attempt.get('context')), input_fingerprint=attempt.get('image_fingerprint'),
                    result_index=generated.get('result_index'),
                    p0_domain=domain if generated else 'unknown',
                    p0=self.feedback.read_mask(generated['p0'], self.image.shape)
                        if generated and domain == 'native_before_validity' else None)

    def feedback_for_object(self, object_id, *, reviewed_only=False):
        obj = self.objects[object_id]
        event = self.feedback.by_id.get(obj.get('revision_id'), {})
        target = obj['mask'].copy()
        if reviewed_only:
            if obj['ambiguous_crossing']:
                return None
            if not obj['shape_reviewed']:
                while event and not event.get('shape_reviewed'):
                    if event['kind'] in ('crossing_flag_changed', 'coverage_invalidated'):
                        return None
                    event = self.feedback.by_id.get(event.get('previous_id'), {})
                if not event or event.get('ambiguous_crossing'):
                    return None
                target = self.feedback.read_mask(event['target'], self.image.shape)
                if (target & (~self.valid | self.ignore)).any():
                    return None
        result = self._model_origin(obj.get('proposal_id'))
        if not result['provenance']:
            result['provenance'] = deepcopy(obj['provenance'])
        result.update(object_id=object_id, feedback_id=obj.get('proposal_id') or object_id,
                      revision_id=event.get('id'), active_revision_id=obj.get('revision_id'),
                      disposition=event.get('kind', 'unknown'), target=target,
                      shape_reviewed=obj['shape_reviewed'] or reviewed_only,
                      ambiguous_crossing=obj['ambiguous_crossing'], parent_object_ids=list(obj['parent_object_ids']))
        operation = self.feedback.by_id.get(obj.get('replacement_event_id'))
        if operation and operation['kind'] == 'split':
            result['split_lineage'] = dict(parent_id=operation['parents'][0], event_id=operation['id'],
                    children=operation['children'].copy(), geometry=deepcopy(operation['geometry']),
                    line_xy=deepcopy(operation['geometry'].get('line_xy', [])))
            result['parent_p0'] = self._model_origin(operation['parent_proposal_ids'][0])['p0']
        if operation:
            result['parent_proposal_ids'] = operation['parent_proposal_ids'].copy()
        # Gestures are observed pointer-down intervals, never estimates of total review time.
        actions = [e['edit'] for e in self.feedback.events if e.get('edit') and
                   (e.get('object_id') == object_id or
                    obj.get('proposal_id') is not None and e.get('proposal_id') == obj['proposal_id'])]
        times = [edit['gesture_ms'] for edit in actions if 'gesture_ms' in edit]
        result['recorded_edit_effort'] = dict(
            brush_strokes=sum(e.get('tool') in ('paint','erase') for e in actions),
            proposal_undo_redo=sum(e.get('tool') in ('undo','redo') for e in actions),
            timed_strokes=len(times), pointer_down_ms=sum(times) if times else None)
        return result

    def false_positive_feedback(self):
        result = []
        for ident in self.feedback.false_positives:
            event = self.feedback.by_id[ident]
            item = self._model_origin(event['proposal_id'])
            item.update(object_id=None, feedback_id=event['proposal_id'], revision_id=ident, disposition='false_positive',
                        shape_reviewed=True, ambiguous_crossing=False, target=np.zeros(self.image.shape, bool),
                        negative_scope='prompted_instance',
                        coverage=self.feedback.read_mask(event['coverage'], self.image.shape) & self.valid & ~self.ignore)
            for obj in self.objects.values():
                if obj['ambiguous_crossing']:
                    item['coverage'] &= ~obj['mask']
            result.append(item)
        return result

    def export(self, destination, *, project=None):
        """Export uint32 instances, stable class mapping, exact image and unknown mask."""
        self.require_current_draft()
        if project is not None:
            self._require_draft_owner(project)
        target = require_new_export(destination, project=project, source=self.saved_path)
        parent = filesystem_path(target.parent)
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.training_export_', dir=parent) as temporary:
            staged = Path(temporary)/'export'
            count = self._stage_export(staged)
            self.require_current_draft()
            if project is not None:
                self._require_draft_owner(project)
            publish_new(staged, target, project=project, source=self.saved_path)
        return dict(path=str(target), objects=count, complete=self.complete)

    def _stage_export(self, staged):
        """Write a region inside its caller's private transaction directory."""
        # The caller already checked sibling histories for this region or the full dataset.
        self._require_local_draft()
        instances = np.zeros(self.image.shape, np.uint32)
        # Exclusions must survive a portable round trip even though their
        # objects are omitted. Do not alter the original user ignore mask.
        excluded = self.ignore | excluded_crossings(self)
        selected = [obj for obj in self.objects.values() if reviewed_instance(obj)]
        rows = []
        for obj in selected:
            mask = obj['mask']
            if np.any(mask & ((instances > 0) | self.ignore | ~self.valid)) or not mask.any():
                raise ValueError(tr('Training export requires non-overlapping reviewed objects.'))
            if np.any(mask & excluded):
                # A partial instance would misrepresent the reviewed boundary.
                excluded |= mask
                continue
            ident = len(rows) + 1
            instances[mask] = ident
            rows.append(dict(instance_id=ident, object_id=obj['id'], class_id=obj['class_id'],
                             object_number=obj['number'], object_name=self.object_display_name(obj['id'])))
        unknown = (~self.valid) | excluded
        if not self.complete:
            unknown |= instances == 0
        staged.mkdir(parents=True)
        tifffile.imwrite(staged/'image.tif', self.image, metadata={'axes': 'YX'})
        tifffile.imwrite(staged/'instances.tif', instances, metadata={'axes': 'YX'})
        tifffile.imwrite(staged/'ignore.tif', excluded.astype(np.uint8), metadata={'axes': 'YX'})
        tifffile.imwrite(staged/'valid.tif', self.valid.astype(np.uint8), metadata={'axes': 'YX'})
        tifffile.imwrite(staged/'unknown.tif', unknown.astype(np.uint8), metadata={'axes': 'YX'})
        with (staged/'objects.csv').open('w', newline='', encoding='utf8') as handle:
            writer = csv.DictWriter(handle, fieldnames=['instance_id','object_id','class_id','object_number','object_name'])
            writer.writeheader()
            writer.writerows(rows)
        manifest = self._manifest()
        included = {row['object_id'] for row in rows}
        manifest.update(format='solodata-instance-tiff-v1', instance_dtype='uint32',
                        background_instance_id=0, background_requires_complete_region=True,
                        ignore_sha256=_mask_hash(excluded),
                        shape_complete=self.complete and self.shape_complete,
                        instances=rows, class_catalog=list(OBJECT_CLASS_CATALOG),
                        proposals=[],
                        objects=[item for item in manifest['objects'] if item['id'] in included])
        atomic_json(staged/'manifest.json', manifest)
        return len(rows)

    @classmethod
    def import_export(cls, path):
        """Read the documented instance export without polygonizing its masks."""
        path = filesystem_path(path)
        doc = _json_provenance(json.loads((path/'manifest.json').read_text(encoding='utf8')))
        if (doc.get('format') != 'solodata-instance-tiff-v1' or type(doc.get('schema_version')) is not int
                or doc['schema_version'] != 1 or type(doc.get('class_catalog_version')) is not int
                or doc['class_catalog_version'] != CLASS_CATALOG_VERSION
                or type(doc.get('complete')) is not bool or not isinstance(doc.get('objects'),list)
                or not isinstance(doc.get('instances'),list) or doc.get('proposals',[]) != []
                or doc.get('instance_dtype') != 'uint32' or type(doc.get('background_instance_id')) is not int
                or doc['background_instance_id'] != 0):
            raise ValueError(tr('Invalid training annotation format.'))
        session = cls(tifffile.imread(path/'image.tif'), _binary_tiff(tifffile.imread(path/'valid.tif')), doc['context'])
        session.relocation_history = _relocation_history(doc)
        if session.image_fingerprint != doc['image_fingerprint']:
            raise ValueError(tr('Invalid training annotation format.'))
        instances = tifffile.imread(path/'instances.tif')
        ignore = _binary_tiff(tifffile.imread(path/'ignore.tif'))
        if (instances.dtype != np.uint32 or instances.shape != session.image.shape
                or ignore.shape != session.image.shape or _mask_hash(ignore) != doc.get('ignore_sha256')):
            raise ValueError(tr('Invalid training annotation format.'))
        session.id, session.ignore, session.complete = _uuid_id(doc.get('id')), ignore, doc['complete']
        session.shape_complete = doc.get('shape_complete', session.complete)
        if type(session.shape_complete) is not bool:
            raise ValueError(tr('Invalid training annotation format.'))
        metadata = {}
        for item in doc['objects']:
            item = _json_provenance(item)
            ident = _uuid_id(item.get('id'))
            if (ident in metadata or item.get('reviewed') is not True
                    or type(item.get('class_id')) is not int or item['class_id'] not in range(6)):
                raise ValueError(tr('Invalid training annotation format.'))
            item['provenance'] = _json_provenance(item.get('provenance'))
            metadata[ident] = item
        used = set()
        for row in doc['instances']:
            row = _json_provenance(row)
            ident, number, class_id = row['object_id'], row['instance_id'], row['class_id']
            _uuid_id(ident)
            if (type(number) is not int or not 0 < number <= np.iinfo(np.uint32).max
                    or number in used or ident in session.objects or ident not in metadata
                    or type(class_id) is not int or class_id not in range(6)
                    or metadata[ident]['class_id'] != class_id):
                raise ValueError(tr('Invalid training annotation format.'))
            used.add(number)
            mask = instances == number
            if not mask.any() or np.any(mask & (~session.valid | session.ignore)):
                raise ValueError(tr('Invalid training annotation format.'))
            if _mask_hash(mask) != metadata[ident].get('mask_sha256'):
                raise ValueError(tr('Invalid training annotation format.'))
            session.objects[ident] = dict(metadata[ident], mask=mask)
            obj = session.objects[ident]
            # The legacy labeled-instance exchange does not embed the feedback journal.
            obj.update(proposal_id=None, revision_id=None)
            obj.pop('replacement_event_id', None)
            session._load_review_fields(obj, new_feedback=False)
        if set(np.unique(instances)) - {0, *used} or set(session.objects) != set(metadata):
            raise ValueError(tr('Invalid training annotation format.'))
        session._restore_object_numbers(doc)
        session.selected_id = next(iter(session.objects), None)
        return session


def list_sessions(project, context=None):
    """Find saved versions for the given workflow, defaulting to training drafts."""
    result = []
    managed = Path(project.workspace)/'annotations'
    root = filesystem_path(managed)
    workflow_folder = annotation_workflow_folder(context)
    for path in root.glob(f'*/{workflow_folder}/Annotation_*/annotation.json'):
        try:
            doc = json.loads(path.read_text(encoding='utf8'))
            if context is None or doc.get('context') == context:
                result.append(dict(path=str(managed/path.parent.relative_to(root)), **doc))
        except (OSError, ValueError):
            continue
    return sorted(result, key=lambda item:item.get('time',''), reverse=True)


def acquisition_for_draft(project, previous, active):
    """Rebuild the exact historical experiment field for drafts predating explicit membership."""
    if active.get('experiment_metadata_version') != 2 or 'experiment_metadata_version' in previous:
        return active
    target = active['target']
    legacy = active.copy()
    del legacy['experiment_metadata_version']
    if target['kind'] == 'source':
        source = next(s for s in project.sources if s['id'] == target['id'])
        legacy['experiment_id'] = source.get('experiment_id', source['id'])
    else:
        dataset = project.get_dataset(target['id'])
        legacy['experiment_id'] = dataset.get('experiment_id') or dataset.get('source_id')
    return legacy


def reopen_active(project, path):
    """Resolve a saved target and exact region before trusting its saved masks."""
    resolved = filesystem_path(path).resolve()
    if resolved.is_file():
        resolved = resolved.parent
    folder = Path(project.workspace)/'annotations'
    managed = filesystem_path(folder).resolve()
    if managed not in resolved.parents:
        raise ValueError(tr('Open a saved annotation inside the selected project.'))
    doc = json.loads((resolved/'annotation.json').read_text(encoding='utf8'))
    context = doc.get('context', {})
    target = context.get('target')
    if target is None:
        raise ValueError(tr('Open the matching image region first.'))
    from .training_editor import read_annotation_region
    image, valid, active = read_annotation_region(project, target, context['channel'], context['plane'],
                                                 context['local_bounds'],
                                                 microscopy=context.get('workflow') == MICROSCOPY_WORKFLOW)
    session = AnnotationSession.load(resolved, image=image, valid=valid, context=acquisition_for_draft(project, context, active),
                                     relocation_roots=getattr(project, '_relocation_roots', ()),
                                     workspace=project.workspace)
    session.saved_path = str(folder/resolved.relative_to(managed))
    return session
