"""Read a tile's other pixel variant and transfer one exact native object."""
import numpy as np

from . import tile_pair_text as tile_pair_text  # Register tile pair controls.
from .file_revision import file_revision
from .i18n import tr
from .segmentation_feedback import mask_key
from .training_annotations import AnnotationSession, acquisition_for_draft, image_fingerprint
from .training_navigation import restored_region


_GRID = ('dataset_id', 'tile_name', 'source_id', 'channel', 'plane', 'bounds', 'local_bounds',
         'source_offset', 'transform', 'active_edit', 'validity_path', 'validity_revision')


def read_tile_peer(project, session):
    """Resolve the same prepared region, never another dataset or a model canvas."""
    from .training_editor import read_annotation_region
    context = session.context
    target = context.get('target', {})
    if target.get('kind') != 'tile':
        raise ValueError(tr('Choose processed or original tile pixels.'))
    other = target.copy()
    if other.pop('pixel_source', 'active') == 'active':
        other['pixel_source'] = 'original'
    image, valid, peer = read_annotation_region(
        project, other, context['channel'], context['plane'], context['local_bounds'])
    if list(file_revision(context['image_path'])) != context['image_revision']:
        raise ValueError(tr('The image changed. Reopen the region.'))
    if (any(context.get(key) != peer.get(key) for key in _GRID)
            or not np.array_equal(valid, session.valid)):
        raise ValueError(tr('The two variants do not share the same native grid and valid pixels. Reopen the tile.'))
    image, valid, peer, saved = restored_region(project, image, valid, peer, strict=True)
    return saved or AnnotationSession(image, valid, peer)


def _state(obj):
    return dict(mask=mask_key(obj['mask']), name=obj['name'], class_id=obj['class_id'],
                reviewed=obj['reviewed'], shape_reviewed=obj['shape_reviewed'],
                ambiguous_crossing=obj['ambiguous_crossing'])


def prepare_tile_transfer(project, source):
    """Validate both inputs and prepare a private copy before publishing either version."""
    from .training_editor import read_annotation_region
    obj = source.objects.get(source.selected_id)
    if obj is None:
        raise ValueError(tr('Select a training object first.'))
    context = source.context
    if context.get('target', {}).get('kind') != 'tile':
        raise ValueError(tr('Choose processed or original tile pixels.'))
    image, valid, current = read_annotation_region(
        project, context['target'], context['channel'], context['plane'], context['local_bounds'])
    if image_fingerprint(image, valid, acquisition_for_draft(project, context, current)) != source.image_fingerprint:
        raise ValueError(tr('The image changed. Reopen the region.'))
    peer = read_tile_peer(project, source)
    mask = obj['mask']
    if not mask.any() or np.any(mask & (~peer.valid | peer.ignore | source.ignore)):
        raise ValueError(tr('The training object is empty or outside valid pixels.'))
    ident = obj['id']
    if any(np.any(mask & other['mask']) for key, other in peer.objects.items() if key != ident):
        raise ValueError(tr('This mask overlaps another object on the other tile. Check both drafts.'))
    state = _state(obj)
    if ident in peer.objects:
        previous = peer.objects[ident]
        old = _state(previous)
        if old == state:
            return peer, False
        # In either direction the recipient of the last copy records its baseline.
        # Never use position, class or object number to guess correspondence.
        if not any(record.get('annotation_id') == owner and record.get('state') == old
                   for record, owner in ((previous.get('tile_pair', {}), source.id),
                                         (obj.get('tile_pair', {}), peer.id))):
            raise ValueError(tr('The other mask was edited separately. Check both drafts before replacing it.'))
    transfer = dict(annotation_id=source.id, object_id=ident, revision_id=obj['revision_id'],
                    pixel_source=context.get('pixel_source', 'active'), image_fingerprint=source.image_fingerprint,
                    contains_synthetic_signal=context.get('contains_synthetic_signal', False), state=state)
    peer.receive_tile_object(obj, transfer)
    return peer, True
