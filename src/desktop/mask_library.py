"""Versioned, project-local donors for synthetic images, independent of measurements."""
from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from zipfile import BadZipFile, ZipFile

import numpy as np
from scipy import ndimage

from src.default_settings import SYNTHETIC_DEFAULTS
from src.fiber_axis import fiber_graph, MAX_MASK_PIXELS
from src.fiber_sections import analyze_axis
from src.object_classes import CLASS_CATALOG_VERSION
from .export_safety import publish_new
from .i18n import register_translations, tr
from .project_ownership import require_current, require_owned_path
from .segmentation_feedback import image_key, mask_key
from .segmentation_groups import SourceGroups
from .segmentation_lock import OperationLock
from .source_options import source_options
from .storage_names import filesystem_path
from .training_annotations import acquisition_for_draft, image_fingerprint, reviewed_instance


_APPLICATION = 0x53444D4C  # SDML
_VERSION = 1
_PAD = 4  # Native context ring in storage format v1.
_EIGHT = np.ones((3, 3), bool)
_BLOB_LIMIT = 9 * MAX_MASK_PIXELS  # Two uint16 crops, four binary layers and headers.
_ARRAYS = ('image', 'mask', 'background_mask', 'valid', 'ignore', 'peer_image')
_INVALID = 'The mask library is incomplete or incompatible. Restore it from a complete project backup.'
_STALE = 'The source or tile changed. Reopen the annotation before copying fibers.'
_REAL = 'Open an observed fiber image without drawn signal to create donors.'
_FIBER = 'Select a confirmed, isolated fiber away from borders, other masks and excluded pixels.'
_EDGE = 'The mask reaches the region edge. Open a larger region.'
_CONTACT = 'The fiber touches another mask or excluded pixels. Choose an isolated object.'
_FRAGMENTS = 'The mask must contain a single connected fiber.'
_MISSING = 'This fiber is not in the project mask library.'
_LARGE = 'Select fewer fibers or use smaller crops.'
_TEXT = {
    _EDGE: ('Маска доходит до края. Откройте область большего размера.',
            'המסכה מגיעה לגבול האזור. יש לפתוח אזור גדול יותר.'),
    _CONTACT: ('Волокно касается другой маски или исключённых пикселей. Выберите отдельный объект.',
               'הסיב נוגע במסכה אחרת או בפיקסלים שהוחרגו. יש לבחור עצם מבודד.'),
    _FRAGMENTS: ('Маска должна содержать одно связное волокно.', 'המסכה חייבת לכלול סיב רציף אחד.'),
    _LARGE: ('Выберите меньше волокон или уменьшите область.', 'יש לבחור פחות סיבים או להשתמש באזורים קטנים יותר.'),
    _INVALID: ('Библиотека масок неполна или несовместима. Восстановите её из полной резервной копии проекта.',
               'ספריית המסכות חסרה או אינה תואמת. יש לשחזר אותה מגיבוי מלא של הפרויקט.'),
    _STALE: ('Исходное изображение или тайл изменились. Перед копированием волокон заново откройте разметку.',
             'המקור או האריח השתנו. יש לפתוח מחדש את הסימון לפני העתקת הסיבים.'),
    _REAL: ('Для библиотеки откройте изображение волокон без дорисованного сигнала.',
            'ליצירת דוגמאות יש לפתוח תמונת סיבים ללא אות שצויר ידנית.'),
    _FIBER: ('Выберите подтверждённое отдельное волокно вдали от границ, других масок и исключённых пикселей.',
             'יש לבחור סיב בודד ומאושר הרחוק מהגבולות, ממסכות אחרות ומפיקסלים שהוחרגו.'),
    _MISSING: ('Этого волокна нет в библиотеке масок проекта.', 'הסיב אינו קיים בספריית המסכות של הפרויקט.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _metadata(project, session, groups):
    from .training_editor import read_annotation_region
    context = session.context
    target = context.get('target', {})
    if (target.get('kind') not in ('source', 'tile') or context.get('workflow')
            or context.get('contains_synthetic_signal')):
        raise ValueError(tr(_REAL))
    require_current(project)
    session.require_current_draft()
    try:
        image, valid, active = read_annotation_region(
            project, target, context['channel'], context['plane'], context['local_bounds'])
        if (active.get('contains_synthetic_signal')
                or image_fingerprint(image, valid, acquisition_for_draft(project, context, active))
                != session.image_fingerprint
                or image_fingerprint(session.image, session.valid, context) != session.image_fingerprint):
            raise ValueError(tr(_STALE))
        source_id = active.get('source_id')
        source = next((s for s in project.sources if s['id'] == source_id), None)
        digest, linked = groups.identify(active)
        if source_id and (not source or not digest or source.get('sha256') not in (None, digest)):
            raise ValueError(tr(_STALE))
        tile = target['kind'] == 'tile'
        dataset = project.get_dataset(target['id']) if tile else None
        options, calibration = source_options(project, project.settings, source=source, dataset=dataset)
    except (OSError, KeyError, ValueError, StopIteration) as error:
        raise ValueError(tr(_STALE)) from error
    experiments = groups.experiments(active)
    return dict(schema_version=_VERSION, class_catalog_version=CLASS_CATALOG_VERSION,
                source_id=source_id, source_sha256=digest,
                experiment_id=experiments[0] if len(experiments) == 1 else None,
                experiment_ids=experiments, linked_experiments=linked, grouping_sha256=groups.grouping['sha256'],
                requires_group_confirmation=not source_id or not digest or len(experiments) > 1,
                channel=active['channel'], plane=active['plane'], pixel_size_um=options.pixel_size_um,
                calibration=calibration, dataset_id=active.get('dataset_id'), tile_name=active.get('tile_name'),
                active_edit=active.get('active_edit'),
                pixel_source=target.get('pixel_source', 'active') if tile else 'original',
                region_bounds=list(active['bounds']), annotation_id=session.id, contains_synthetic_signal=False,
                image_fingerprint=session.image_fingerprint)


def session_metadata(project, session):
    """Check original pixels, ownership, acquisition, current group and file identity."""
    groups = SourceGroups(project)
    meta = _metadata(project, session, groups)
    if not groups.unchanged(project):
        raise ValueError(tr(_STALE))
    return meta


def _other_variant(project, session):
    """Optionally keep aligned native pixels, never claiming a second reviewed label."""
    from .training_editor import read_annotation_region
    context = session.context
    target = context['target']
    if target['kind'] != 'tile':
        return None
    peer = dict(target, pixel_source='active' if target.get('pixel_source') == 'original' else 'original')
    try:
        image, valid, meta = read_annotation_region(
            project, peer, context['channel'], context['plane'], context['local_bounds'])
    except (OSError, ValueError, KeyError, StopIteration):
        return None
    if (meta.get('contains_synthetic_signal') or not np.array_equal(session.valid, valid)
            or any(context.get(k) != meta.get(k) for k in ('active_edit', 'bounds', 'channel', 'plane', 'source_id'))):
        return None
    return image


def _geometry(mask, image):
    """Store optional geometry proposals in crop-local XY pixel centres."""
    result = dict(axis_xy=[], length_px=None, mean_width_px=None, widths_px=[])
    try:
        graph = fiber_graph(mask)
        if graph['axis']:
            result.update(axis_xy=graph['axis'], axis_method=graph['axis_method'])
            stats, rows, _ = analyze_axis(mask, graph['axis'], image=image, geometry_only=True)
            result.update(length_px=stats['length_px'], mean_width_px=stats['mean_width_px'],
                          widths_px=[r['width_px'] for r in rows if r['width_px'] is not None])
    except ValueError:
        # The axis and section samplers have stricter work limits than annotation.
        pass
    return result


def _summary(meta):
    row = {k: meta[k] for k in ('name', 'class_id', 'width', 'height', 'pixel_source', 'source_id',
                                'pixel_size_um', 'length_px', 'mean_width_px', 'area_px')}
    row['name'] = row['name'] or tr('Object {number}', number=meta['object_number'])
    return row


def _item(meta, image, mask, background_mask, valid, ignore, peer_image):
    return dict(_summary(meta), id=sha256(_json(meta).encode()).hexdigest(), metadata=meta,
                image=image, mask=mask, background=meta['background'], background_mask=background_mask,
                peer_image=peer_image, valid=valid, ignore=ignore)


class _ExcludedFiber(ValueError):
    """A donor-specific exclusion is skippable only when collecting all eligible fibers."""


def _donor(session, obj, occupancy, available, meta, peer):
    if not obj or not reviewed_instance(obj) or obj['class_id'] != 1:
        raise _ExcludedFiber(tr(_FIBER))
    mask = obj['mask']
    event = session.feedback.by_id.get(obj.get('revision_id'), {})
    if not event.get('shape_reviewed') or event.get('target') != mask_key(mask):
        raise _ExcludedFiber(tr(_FIBER))
    if obj.get('tile_pair', {}).get('contains_synthetic_signal'):
        raise _ExcludedFiber(tr(_REAL))
    rows, cols = np.flatnonzero(mask.any(1)), np.flatnonzero(mask.any(0))
    h, w = mask.shape
    if not rows.size or not rows[0] or not cols[0] or rows[-1] == h - 1 or cols[-1] == w - 1:
        raise _ExcludedFiber(tr(_EDGE))
    x0, y0 = max(0, int(cols[0]) - _PAD), max(0, int(rows[0]) - _PAD)
    x1, y1 = min(w, int(cols[-1]) + 1 + _PAD), min(h, int(rows[-1]) + 1 + _PAD)
    box = np.s_[y0:y1, x0:x1]
    mask = mask[box].copy()
    if mask.size > MAX_MASK_PIXELS:
        raise _ExcludedFiber(tr(_LARGE))
    if ndimage.label(mask, structure=_EIGHT)[1] != 1:
        raise _ExcludedFiber(tr(_FRAGMENTS))
    adjacent = ndimage.binary_dilation(mask, structure=_EIGHT)
    if np.any(adjacent & (~available[box] | (occupancy[box] != mask))):
        raise _ExcludedFiber(tr(_CONTACT))
    image = session.image[box].copy()
    valid, ignore = session.valid[box].copy(), session.ignore[box].copy()
    peer_crop = peer[box].copy() if peer is not None else None
    ring = ndimage.binary_dilation(mask, structure=_EIGHT, iterations=_PAD) & available[box] & (occupancy[box] == 0)
    left, top = meta['region_bounds'][:2]
    record = dict(meta, object_id=obj['id'], revision_id=obj['revision_id'], name=obj['name'],
                  previous_revision_id=event.get('previous_id'), parent_object_ids=list(obj['parent_object_ids']),
                  object_number=obj['number'], reviewed=True, shape_reviewed=True, ambiguous_crossing=False,
                  class_id=obj['class_id'], area_px=int(mask.sum()), width=x1-x0, height=y1-y0,
                  bounds=[x0, y0, x1, y1], crop_bounds=[x0, y0, x1, y1],
                  source_bounds=[left+x0, top+y0, left+x1, top+y1],
                  background=float(np.median(image[ring])), background_verified=bool(session.complete),
                  image_sha256=image_key(image), mask_sha256=mask_key(mask), ring_sha256=mask_key(ring),
                  valid_sha256=mask_key(valid), ignore_sha256=mask_key(ignore),
                  peer_image_sha256=image_key(peer_crop) if peer_crop is not None else None,
                  **_geometry(mask, image))
    return _item(record, image, mask, ring, valid, ignore, peer_crop)


def items_from_session(project, session, ids=None):
    """Extract without writing. Explicit selections are strict, None filters eligible donors."""
    groups = SourceGroups(project)
    meta = _metadata(project, session, groups)
    selected = list(session.objects) if ids is None else list(dict.fromkeys(ids))
    occupancy = np.zeros(session.valid.shape, np.int32)
    for obj in session.objects.values():
        occupancy += obj['mask']
    available = session.valid & ~session.ignore
    peer = _other_variant(project, session)
    items = []
    pixels = 0
    for key in selected:
        if key not in session.objects:
            raise ValueError(tr(_MISSING))
        try:
            donor = _donor(session, session.objects[key], occupancy, available, meta, peer)
        except _ExcludedFiber as error:
            if ids is not None:
                raise ValueError(f'{session.object_display_name(key)} — {error}') from error
            continue
        pixels += donor['image'].size
        if pixels > SYNTHETIC_DEFAULTS['max_layer_pixels']:
            raise ValueError(tr(_LARGE))
        items.append(donor)
    if not items:
        raise ValueError(tr(_FIBER))
    if not groups.unchanged(project):
        raise ValueError(tr(_STALE))
    return items


def item_from_session(project, session, ident):
    return items_from_session(project, session, [ident])[0]


def _owned(project, *parts):
    return require_owned_path(project, Path(project.workspace).resolve() / 'mask_library' / Path(*parts))


@contextmanager
def _library(project, *, write=False, create=False):
    path = _owned(project, 'library.sqlite3')
    for suffix in ('-shm', '-wal', '-journal'):
        _owned(project, path.name + suffix)
    missing = not path.exists()
    if missing and _owned(project, 'objects').exists():
        raise ValueError(tr(_INVALID))
    if missing and not create:
        yield None
        return
    try:
        mode = 'rwc' if missing else 'rw' if write else 'ro'
        with closing(sqlite3.connect(path.as_uri() + '?mode=' + mode, uri=True, timeout=2)) as db, db:
            db.execute('PRAGMA trusted_schema=OFF')
            if write:
                db.execute('BEGIN IMMEDIATE')
            if missing:
                db.execute('PRAGMA application_id=0x53444D4C')
                db.execute('PRAGMA user_version=1')
                db.execute('CREATE TABLE donors (id TEXT PRIMARY KEY, metadata TEXT NOT NULL, '
                           'sha256 TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0)')
                db.commit()
                db.execute('BEGIN IMMEDIATE')
            if (db.execute('PRAGMA application_id').fetchone()[0] != _APPLICATION
                    or db.execute('PRAGMA user_version').fetchone()[0] != _VERSION):
                raise ValueError(tr(_INVALID))
            yield db
            if write:
                require_current(project)
    except sqlite3.Error as error:
        raise ValueError(tr(_INVALID)) from error


def _payload(project, ident):
    if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{64}', ident):
        raise ValueError(tr(_MISSING))
    return filesystem_path(_owned(project, 'objects', ident + '.npz'))


def _persist(project, db, item):
    ident = item['id']
    path = _payload(project, ident)
    prior = db.execute('SELECT metadata,sha256 FROM donors WHERE id=?', (ident,)).fetchone()
    if prior:
        _decode(path, ident, *prior)
        db.execute('UPDATE donors SET archived=0 WHERE id=?', (ident,))
        return
    arrays = {k: item[k] for k in _ARRAYS if item[k] is not None}
    path.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / 'crop.npz'
        np.savez_compressed(staged, **arrays)
        digest = sha256(staged.read_bytes()).hexdigest()
        if path.exists():
            # A rolled-back catalogue transaction may leave an immutable orphan.
            _decode(path, ident, _json(item['metadata']), digest)
        else:
            publish_new(staged, path)
    db.execute('INSERT INTO donors (id,metadata,sha256) VALUES (?,?,?)',
               (ident, _json(item['metadata']), digest))


def add_objects(project, session, ids=None):
    """Publish one batch transaction, reusing the exact immutable review on retries."""
    items = items_from_session(project, session, ids)
    with OperationLock(_owned(project, '.write.lock')), _library(project, write=True, create=True) as db:
        for item in items:
            _persist(project, db, item)
    return [item['id'] for item in items]


def list_items(project):
    """List active summaries without decoding the pixel archive."""
    with _library(project) as db:
        if db is None:
            return []
        rows = db.execute('SELECT id,metadata FROM donors WHERE archived=0 ORDER BY rowid')
        try:
            return [dict(_summary(_verified_record(ident, doc)), id=ident) for ident, doc in rows]
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(tr(_INVALID)) from error


def _verified_record(ident, document):
    if not isinstance(document, str) or sha256(document.encode()).hexdigest() != ident:
        raise ValueError(tr(_INVALID))
    meta = json.loads(document)
    if (meta['schema_version'] != _VERSION or meta['class_catalog_version'] != CLASS_CATALOG_VERSION
            or meta['class_id'] != 1 or meta['contains_synthetic_signal'] is not False
            or not reviewed_instance(meta)):
        raise ValueError(tr(_INVALID))
    return meta


def _decode(path, ident, document, digest):
    try:
        meta = _verified_record(ident, document)
        if path.stat().st_size > _BLOB_LIMIT:
            raise ValueError
        payload = path.read_bytes()
        if sha256(payload).hexdigest() != digest:
            raise ValueError
        with ZipFile(BytesIO(payload)) as archive:
            if sum(f.file_size for f in archive.infolist()) > _BLOB_LIMIT:
                raise ValueError
        with np.load(BytesIO(payload), allow_pickle=False) as arrays:
            image, mask, ring = arrays['image'], arrays['mask'], arrays['background_mask']
            valid, ignore = arrays['valid'], arrays['ignore']
            peer = arrays.get('peer_image')
        if (image.shape != (meta['height'], meta['width']) or image.dtype not in (np.uint8, np.uint16)
                or mask.shape != image.shape or ring.shape != mask.shape or image.size > MAX_MASK_PIXELS
                or valid.shape != image.shape or ignore.shape != image.shape
                or image_key(image) != meta['image_sha256'] or mask_key(mask) != meta['mask_sha256']
                or mask_key(ring) != meta['ring_sha256']
                or mask_key(valid) != meta['valid_sha256'] or mask_key(ignore) != meta['ignore_sha256']
                or (mask & (~valid | ignore | ring)).any() or (ring & (~valid | ignore)).any()
                or not ring.any() or not mask.any() or meta['background'] != float(np.median(image[ring]))
                or (peer is not None and (peer.shape != image.shape or peer.dtype not in (np.uint8, np.uint16)))
                or (image_key(peer) if peer is not None else None) != meta['peer_image_sha256']):
            raise ValueError
        return _item(meta, image, mask, ring, valid, ignore, peer)
    except (OSError, ValueError, BadZipFile, KeyError, TypeError, EOFError) as error:
        raise ValueError(tr(_INVALID)) from error


def load_item(project, item_id):
    """Archived IDs remain readable for reproduction of existing scenes."""
    path = _payload(project, item_id)
    with _library(project) as db:
        row = db and db.execute('SELECT metadata,sha256 FROM donors WHERE id=?', (item_id,)).fetchone()
        if not row:
            raise ValueError(tr(_MISSING))
        return _decode(path, item_id, *row)


def archive_item(project, item_id):
    require_current(project)
    with OperationLock(_owned(project, '.write.lock')), _library(project, write=True) as db:
        if db is None or not db.execute('UPDATE donors SET archived=1 WHERE id=?', (item_id,)).rowcount:
            raise ValueError(tr(_MISSING))
