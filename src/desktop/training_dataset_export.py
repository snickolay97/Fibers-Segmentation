"""Export reviewed regions on a shared model grid or in native coordinates."""

from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import tempfile

import cv2
import numpy as np
from PIL import Image
import tifffile

from src.default_settings import ANNOTATION_DEFAULTS, FACTORY_DEFAULTS
from src.image_io import _processing_uint8
from src.object_classes import CLASS_CATALOG_VERSION, OBJECT_CLASS_CATALOG
from src.partition_geometry import png_shape
from src.tile_edits import EDIT_ARTIFACTS, active_tile_edits, effective_tile_record, file_sha256, tile_artifact_path
from src.tile_scale import fixed_canvas, scale_metadata
from .dataset_identity import tile_matches
from .i18n import register_translations, tr
from .project import atomic_json
from .service import _check_cancel, dataset_manifest
from .segmentation_groups import GroupConnections, SourceGroups
from .storage_names import filesystem_path
from .export_safety import publish_new, require_new_export
from .training_versions import context_key, require_recorded_heads, token, version_folders
from .training_annotations import (AnnotationSession, StaleAnnotationError, _mask_hash, image_fingerprint, reopen_active,
                                   reviewed_instance)


_EMPTY = 'No current saved regions have reviewed training pixels.'
_SIZE = 'The export grid is too large. Select Export dataset at native size in Mask editor settings.'
_CHANGED = 'The training pixels or saved annotations changed during export. Run the export again.'
_GRID = 'The prepared tile or its scale does not match the annotation. Check tile {tile}.'
register_translations({
    _GRID: 'Готовый тайл или его масштаб не соответствует разметке. Проверьте тайл {tile}.',
    _SIZE: 'Сетка экспорта слишком велика. В настройках редактора масок включите «Экспортировать датасет в исходном размере».',
    _EMPTY: 'В актуальных сохранённых областях нет проверенных обучающих пикселей.',
    _CHANGED: 'Во время экспорта изменились обучающие пиксели или сохранённая разметка. Повторите экспорт.',
}, hebrew={
    _GRID: 'האריח המוכן או קנה המידה שלו אינם תואמים לסימון. בדקו את האריח {tile}.',
    _SIZE: 'רשת הייצוא גדולה מדי. בחרו ייצוא מערך הנתונים בגודל המקורי בהגדרות עורך המסכות.',
    _EMPTY: 'באזורים השמורים העדכניים אין פיקסלים שאושרו לאימון.',
    _CHANGED: 'פיקסלי האימון או הסימונים השמורים השתנו במהלך הייצוא. יש לייצא שוב.',
})


def _catalog(root):
    """Keep the numeric order of immutable versions even when timestamps tie."""
    entries = {}
    for folder in (root / 'annotations').glob('*/Training'):
        for version, draft in version_folders(folder):
            path = draft / 'annotation.json'
            entries[path] = (version, token(path), token(draft / 'masks.npz'))
    return entries


def _latest(project, entries, cancelled):
    latest = {}
    by_folder = {}
    histories = {}
    for path, (version, _, _) in entries.items():
        _check_cancel(cancelled)
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
            key = context_key(doc['context'])
            if isinstance(doc['context'], dict) and 'target' not in doc['context']:
                # A legacy standalone draft has no active region. Verify the original
                # fingerprint so a damaged current context cannot masquerade as one.
                standalone = AnnotationSession.load(path.parent, workspace=project.workspace)
                key = ('standalone', standalone.id)
            if key is None or not all(isinstance(doc[k], str) for k in ('id', 'image_fingerprint', 'time')):
                raise ValueError()
            hash(key)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ValueError(tr('Could not verify {version}. Retry reading the drafts.',
                                version=path.parent.name)) from error
        folder_key = (key, doc['image_fingerprint'], path.parent.parent)
        identity = (path.parent.parent, doc['id'])
        if histories.setdefault((key, doc['image_fingerprint']), identity) != identity:
            raise ValueError(tr('Conflicting annotation histories. Open a saved version to review it.'))
        if folder_key not in by_folder or version > by_folder[folder_key][0]:
            by_folder[folder_key] = (version, doc['time'], path, doc.get('complete') is True)
    for (key, fingerprint, _), (version, time, path, complete) in by_folder.items():
        rank = (version, time, path)
        variants = latest.setdefault(key, {})
        if fingerprint not in variants or rank > variants[fingerprint][0]:
            variants[fingerprint] = (rank, complete)
    chosen = []
    for variants in latest.values():
        options = sorted(variants.values(), reverse=True)
        # An active tile edit may be reverted. Keep the newest annotation on
        # the restored pixels; never fall back to older labels on the same grid.
        winner = options[0]
        for option in options:
            _check_cancel(cancelled)
            if len(options) == 1:
                break
            try:
                reopen_active(project, option[0][2].parent)
            except StaleAnnotationError:
                continue
            except (OSError, ValueError, KeyError, StopIteration):
                pass
            winner = option
            break
        chosen.append(winner)
    # Use a predictable output order without discarding overlapping examples.
    chosen.sort(key=lambda item: (item[1], item[0]), reverse=True)
    return [rank[2].parent for rank, complete in chosen]


def _intersection(first, second):
    x0, y0 = max(first[0], second[0]), max(first[1], second[1])
    x1, y1 = min(first[2], second[2]), min(first[3], second[3])
    if x0 < x1 and y0 < y1:
        return x0, y0, x1, y1
    return None


def _rectangle(mask):
    yy = np.flatnonzero(mask.any(axis=1))
    xx = np.flatnonzero(mask.any(axis=0))
    if yy.size and xx.size:
        return int(xx[0]), int(yy[0]), int(xx[-1]) + 1, int(yy[-1]) + 1
    return None


def _window(image, bounds):
    x0, y0, x1, y1 = bounds
    return image[y0:y1, x0:x1]


def _overlaps(bounds, region, previous):
    """Describe shared supervision in source coordinates without changing either review."""
    def pair(layer, old_region, new_slice, old_slice):
        return (tifffile.memmap(filesystem_path(region / layer), mode='r')[new_slice],
                tifffile.memmap(filesystem_path(old_region / layer), mode='r')[old_slice])

    pairs = []
    for old_bounds, old_region in previous:
        shared = _intersection(bounds, old_bounds)
        if shared is None:
            continue
        x0, y0, x1, y1 = shared
        new_slice = np.s_[y0-bounds[1]:y1-bounds[1], x0-bounds[0]:x1-bounds[0]]
        old_slice = np.s_[y0-old_bounds[1]:y1-old_bounds[1], x0-old_bounds[0]:x1-old_bounds[0]]

        new_valid, old_valid = pair('valid.tif', old_region, new_slice, old_slice)
        count = int(np.count_nonzero(new_valid & old_valid))
        if count:
            new_unknown, old_unknown = pair('unknown.tif', old_region, new_slice, old_slice)
            known = (new_unknown == 0) & (old_unknown == 0)
            new_fg, old_fg = pair('foreground.tif', old_region, new_slice, old_slice)
            pairs.append(dict(regions=[old_region.name, region.name], source_bounds_xyxy=list(shared),
                              shared_valid_pixels=count, jointly_known_pixels=int(np.count_nonzero(known)),
                              foreground_disagreement_pixels=int(np.count_nonzero(known & (new_fg != old_fg)))))
    return pairs


def _split_groups(project, regions):
    """Keep every common source/experiment connected, including linked tile variants."""
    from .segmentation_snapshot import _previous

    connections = GroupConnections()
    current_aliases = {}
    for row in regions:
        context = row['context']
        identifiers = {f'{kind}:{context[key]}' for kind, key in
                       [('source', 'source_id'), ('experiment', 'experiment_id'), ('dataset', 'dataset_id')]
                       if context.get(key)}
        identifiers.update('experiment:' + value for value in row['linked_experiment_ids'])
        if row['source_sha256']:
            identifiers.add('tiff-sha256:' + row['source_sha256'])
        current_aliases[row['id']] = sorted(identifiers) or ['region:' + row['id']]
        connections.connect(current_aliases[row['id']])
    # A previous snapshot can connect two current groups even after a rename.
    # Only the frozen manifest is needed, never the stored sample files.
    for prior in _previous(project):
        for group in prior['groups']:
            connections.connect(group['aliases'])
    groups = defaultdict(list)
    for row in regions:
        groups[connections.root(current_aliases[row['id']][0])].append(row)
    result = []
    for number, members in enumerate(groups.values(), 1):
        name = f'group_{number:06d}'
        identifiers = {tuple(key.split(':', 1)) for row in members for key in current_aliases[row['id']]}
        for row in members:
            row['split_group'] = name
        result.append(dict(id=name, regions=sorted(row['id'] for row in members),
                           source_ids=sorted(key for kind, key in identifiers if kind == 'source'),
                           experiment_ids=sorted(key for kind, key in identifiers if kind == 'experiment'),
                           dataset_ids=sorted(key for kind, key in identifiers if kind == 'dataset'),
                           requires_group_confirmation=any(
                               row['context'].get('source_identity', {}).get('requires_group_confirmation', False)
                               or (bool(row['context'].get('source_id')) and not row['source_sha256'])
                               or not (row['context'].get('source_id') or row['context'].get('experiment_id'))
                               for row in members)))
    return result


def _object_crops(known, rectangles):
    """Return disjoint fully supervised rectangles containing complete instances."""
    extent = _rectangle(known)
    if extent and _window(known, extent).all():
        return [extent]
    groups = []
    for rect in rectangles:
        # A growing bounding box can intersect a group visited before the merge.
        while True:
            merged = next((item for item in groups if _intersection(rect, item)), None)
            if merged is None:
                break
            groups.remove(merged)
            rect = (min(rect[0], merged[0]), min(rect[1], merged[1]),
                    max(rect[2], merged[2]), max(rect[3], merged[3]))
        groups.append(rect)
    crops = []
    height, width = known.shape
    for rect in groups:
        for padding in (16, 8, 4, 2, 1, 0):
            candidate = (max(0, rect[0]-padding), max(0, rect[1]-padding),
                         min(width, rect[2]+padding), min(height, rect[3]+padding))
            if (_window(known, candidate).all()
                    and not any(_intersection(candidate, other) for other in groups if other != rect)
                    and not any(_intersection(candidate, other) for other in crops)):
                crops.append(candidate)
                break
    return crops


def _coco_rle(mask):
    """COCO's column-major alternating runs, delta-coded with signed 5-bit groups."""
    flat = mask.ravel(order='F')
    changes = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    boundaries = np.concatenate(([0], changes, [flat.size]))
    counts = np.diff(boundaries)
    if flat[0]:
        counts = np.concatenate(([0], counts))
    counts[3:] -= counts[1:-2].copy()
    encoded = bytearray()
    for value in counts.tolist():
        while True:
            chunk = value & 31
            value >>= 5
            end = value == (-1 if chunk & 16 else 0)
            encoded.append(48 + chunk + (0 if end else 32))
            if end:
                break
    return {'size': list(mask.shape), 'counts': encoded.decode('ascii')}


def _write_coco(summary, rows, root, coco, image, instances, known, *, padded):
    if summary.get('lost_object_ids'):
        return set(), 'unrepresentable_instances'
    if not summary['complete']:
        return set(), 'partial_region'
    if summary.get('whole_prepared_tile') and known.any():
        # The prepared PNG already blacks out unowned pixels, even on jagged seams.
        crops = [(0, 0, image.shape[1], image.shape[0])]
    else:
        crops = _object_crops(known, [row['rect'] for row in rows])
    included = set()
    for crop in crops:
        x0, y0, x1, y1 = crop
        image_id = len(coco['images']) + 1
        name = f'images/{image_id:06d}.png'
        gray = _processing_uint8(_window(image, crop))
        if padded and gray.shape != image.shape:
            # Preserve TIFF coordinates while hiding everything outside this reviewed crop.
            canvas = np.zeros(image.shape, np.uint8)
            canvas[y0:y1, x0:x1] = gray
            gray = canvas
            x0 = y0 = 0
        Image.fromarray(gray).convert('RGB').save(root / name)
        coco['images'].append(dict(id=image_id, width=gray.shape[1], height=gray.shape[0], file_name=name,
                                  solodata_region=summary['id'], region_crop_xyxy=list(crop)))
        for row in rows:
            if _intersection(crop, row['rect']) != row['rect']:
                continue
            ident = row['object_id']
            mask = (instances if padded else _window(instances, crop)) == row['instance_id']
            coco['annotations'].append(dict(
                id=len(coco['annotations']) + 1, image_id=image_id, category_id=row['class_id']+1,
                iscrowd=0, segmentation=_coco_rle(mask), area=row['area_px'],
                bbox=[row['x']-x0, row['y']-y0, row['width'], row['height']],
                solodata_object_id=ident, solodata_object_name=row['object_name']))
            included.add(ident)
    reason = 'no_fully_known_rectangle' if not crops or len(included) < len(rows) else None
    return included, reason


_FIELDS = ('region', 'instance_id', 'object_id', 'object_number', 'object_name', 'class_id', 'class_key',
           'x', 'y', 'width', 'height', 'area_px', 'native_image', 'instance_mask', 'source_id', 'experiment_id')


def _stage_region(session, region_id, staged, selection):
    region = staged / 'regions' / region_id
    session._stage_export(region)
    manifest = json.loads((region / 'manifest.json').read_text(encoding='utf-8'))
    instances = tifffile.memmap(region / 'instances.tif', mode='r')
    tifffile.imwrite(region / 'foreground.tif', (instances != 0).astype(np.uint8), metadata={'axes':'YX'})
    del instances
    prefix = f'regions/{region_id}/'
    rows = []
    for item in manifest['instances']:
        obj = session.objects[item['object_id']]
        rect = _rectangle(obj['mask'])
        x, y, right, bottom = rect
        offset_x, offset_y = session.context['source_offset']
        source_rect = (x+offset_x, y+offset_y, right+offset_x, bottom+offset_y)
        shape_hash = hashlib.sha256(np.packbits(_window(obj['mask'], rect)).tobytes()).hexdigest()
        rows.append(dict(region=region_id, instance_id=item['instance_id'], object_id=obj['id'],
                         object_number=obj['number'], object_name=item['object_name'],
                         class_id=obj['class_id'], class_key=OBJECT_CLASS_CATALOG[obj['class_id']]['key'],
                         x=x, y=y, width=right-x, height=bottom-y, rect=rect,
                         source_rect=source_rect, mask_hash=shape_hash,
                         area_px=int(np.count_nonzero(obj['mask'])), native_image=prefix+'image.tif',
                         instance_mask=prefix+'instances.tif', source_id=session.context.get('source_id'),
                         experiment_id=session.context.get('experiment_id')))
    summary = dict(id=region_id, annotation_id=session.id, saved_version=selection,
                   image_fingerprint=session.image_fingerprint, context=session.context,
                   complete=session.complete, objects=len(rows), native_image=prefix+'image.tif',
                   instances=prefix+'instances.tif', foreground=prefix+'foreground.tif',
                   unknown=prefix+'unknown.tif', manifest=prefix+'manifest.json',
                   valid=prefix+'valid.tif', ignore=prefix+'ignore.tif', native_shape=list(session.image.shape))
    return summary, rows


def _labels_on_grid(layer, transform, *, fill=0):
    """Sample pixel centres without interpolating classes or narrowing uint32 IDs."""
    side = transform['output_shape'][0]
    extent = transform['padded_native_shape'][0]
    indices = ((2 * np.arange(side, dtype=np.int64) + 1) * extent) // (2 * side)
    y = indices[indices < layer.shape[0]]
    x = indices[indices < layer.shape[1]]
    result = np.full((side, side), fill, dtype=layer.dtype)
    result[:len(y), :len(x)] = layer[np.ix_(y, x)]
    return result


def _export_side(project, regions):
    """Use prepared sizes only. No object can change the export resolution."""
    limit = ANNOTATION_DEFAULTS['max_region_side']
    sizes = [(r['context'].get('transform') or {}).get('output_shape') for r in regions]
    sides = [shape[0] for shape in sizes if shape] or [project.settings.get('target_size', FACTORY_DEFAULTS['target_size'])]
    if any(type(s) is not int or not 0 < s <= limit for s in sides):
        raise ValueError(tr(_SIZE))
    return max(sides)


def _prepared_image(project, context, transform, dtype, valid, files):
    """Resolve the same immutable processed, edited or raw tile as the draft."""
    dataset = project.get_dataset(context['dataset_id'])
    name = context['target']['tile_name']
    error = tr(_GRID, tile=name)
    saved = next((r for r in dataset_manifest(dataset)['tiles'] if r['filename'] == name), None)
    if not saved or saved.get('transform') != transform:
        raise ValueError(error)
    base = dataset['path']
    edits = active_tile_edits(base)
    record = effective_tile_record(base, saved, edits)
    if record.get('edit_reference') != context.get('active_edit'):
        raise ValueError(tr(_CHANGED))
    expected = None
    if context.get('pixel_source') == 'original':
        if context.get('original_storage') != 'prepared_raw':
            return None
        base, record = dataset['raw_path'], saved
        if context.get('active_edit'):
            # A raw model PNG predates manual cuts. Never restore removed pixels.
            original = cv2.imdecode(np.frombuffer(filesystem_path(
                tile_artifact_path(base, saved, 'valid_mask')).read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
            if original is None or not np.array_equal(original > 0, valid):
                return None
    elif record.get('edit_reference'):
        expected = edits[str(record['id'])]['sha256'][EDIT_ARTIFACTS['filename']]
    elif dataset.get('content_revision') and not tile_matches(dataset, saved, cached=True):
        raise ValueError(error)
    path = filesystem_path(tile_artifact_path(base, record, 'filename'))
    if png_shape(path) != tuple(transform['output_shape']):
        raise ValueError(error)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError(error)
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None or image.dtype != dtype or list(image.shape) != transform['output_shape']:
        raise ValueError(error)
    files[path] = digest
    return image


def _model_image(project, summary, image, valid, side, files):
    context = summary['context']
    saved = context.get('transform') or {}
    h, w = image.shape
    full = (context['target']['kind'] == 'tile' and saved.get('output_shape')
            and context['local_bounds'] == [0, 0, w, h] and saved.get('native_crop_shape') == [h, w])
    if full:
        # Validate the stored transform, but apply that transform, not the batch side.
        transform = saved
        if transform != scale_metadata(h, w, transform['output_shape'][0]):
            raise ValueError(tr(_GRID, tile=context['target']['tile_name']))
        prepared = _prepared_image(project, context, transform, image.dtype, valid, files)
        if prepared is not None:
            summary['image_source'] = 'prepared_png'
            return prepared, transform
    else:
        transform = scale_metadata(h, w, side)
    # A source ROI or a raw variant without a matching prepared PNG has its own pixels.
    summary['image_source'] = 'native_region'
    image[valid == 0] = 0
    return fixed_canvas(image, transform), transform


def _project_instances(native, rows, transform, valid, ignore, unknown):
    """For labels missed by inverse sampling, project their actual native pixel centres."""
    instances = _labels_on_grid(native, transform)
    projected, lost = [], []
    side = transform['output_shape'][0]
    extent = transform['padded_native_shape'][0]
    if side < extent and rows:
        present = set(np.unique(instances))
        for row in rows:
            ident = row['instance_id']
            if ident in present:
                continue
            x0, y0, x1, y1 = row['rect']
            y, x = np.nonzero(native[y0:y1, x0:x1] == ident)
            y = ((2 * (y + y0) + 1) * side) // (2 * extent)
            x = ((2 * (x + x0) + 1) * side) // (2 * extent)
            free = (instances[y, x] == 0) & (valid[y, x] != 0) & (ignore[y, x] == 0)
            if not free.any():
                lost.append(row['object_id'])
                continue
            instances[y[free], x[free]] = ident
            unknown[y[free], x[free]] = 0
            projected.append(row['object_id'])
    return instances, projected, lost


def _finish_region(staged, summary, rows, coco, side, project, files):
    """Transform only after all overlap and duplicate checks have used native coordinates."""
    folder = staged / 'regions' / summary['id']
    image = tifffile.imread(folder / 'image.tif')
    instances = tifffile.imread(folder / 'instances.tif')
    unknown = tifffile.imread(folder / 'unknown.tif')
    if side is not None:
        valid = tifffile.imread(folder / 'valid.tif')
        image, transform = _model_image(project, summary, image, valid, side, files)
        valid = _labels_on_grid(valid, transform)
        ignore = tifffile.imread(folder / 'ignore.tif')
        summary['whole_prepared_tile'] = (summary['image_source'] == 'prepared_png'
                                           and summary['complete'] and not ignore.any())
        ignore = _labels_on_grid(ignore, transform)
        unknown = _labels_on_grid(unknown, transform, fill=1)
        instances, projected, lost = _project_instances(instances, rows, transform, valid, ignore, unknown)
        extra = side - image.shape[0]
        if extra:
            # Mixed preparations: retain each model's scale, adding only outer padding.
            pad = ((0, extra), (0, extra))
            image, instances, valid, ignore = (np.pad(a, pad) for a in (image, instances, valid, ignore))
            unknown = np.pad(unknown, pad, constant_values=1)
        layers = dict(image=image, instances=instances, valid=valid, ignore=ignore,
                      unknown=unknown, foreground=(instances != 0).astype(np.uint8))
        for name, pixels in layers.items():
            tifffile.imwrite(folder / (name+'.tif'), pixels, metadata={'axes': 'YX'})
        path = folder / 'manifest.json'
        doc = json.loads(path.read_text(encoding='utf-8'))
        if lost:
            omitted = set(lost)
            rows[:] = [r for r in rows if r['object_id'] not in omitted]
            doc['instances'] = [r for r in doc['instances'] if r['object_id'] not in omitted]
            doc['objects'] = [r for r in doc['objects'] if r['id'] not in omitted]
            if doc.get('selected_id') in omitted:
                doc['selected_id'] = None
            with (folder/'objects.csv').open('w', encoding='utf8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=['instance_id', 'object_id', 'class_id',
                                                            'object_number', 'object_name'])
                writer.writeheader()
                writer.writerows(doc['instances'])
        mapping = dict(projected_object_ids=projected, lost_object_ids=lost,
                       outer_padding_ltrb=[0, 0, extra, extra], no_known_pixels=bool(unknown.all()))
        doc.update(mapping)
        summary.update(mapping, objects=len(rows))
        objects = {obj['id']: obj for obj in doc['objects']}
        for row in rows:
            mask = instances == row['instance_id']
            x, y, right, bottom = rect = _rectangle(mask)
            row.update(x=x, y=y, width=right-x, height=bottom-y, rect=rect, area_px=int(mask.sum()))
            objects[row['object_id']]['mask_sha256'] = _mask_hash(mask)
        # A reduced grid cannot be reimported as an exact native draft.
        doc.update(format='solodata-model-tiff-v1', shape=list(image.shape), export_transform=transform,
                   native_image_fingerprint=doc['image_fingerprint'], ignore_sha256=_mask_hash(ignore),
                   image_fingerprint=image_fingerprint(image, valid.astype(bool), doc['context']))
        atomic_json(path, doc)
        summary.update(export_transform=transform, image=summary.pop('native_image'),
                       native_image_fingerprint=doc['native_image_fingerprint'], image_fingerprint=doc['image_fingerprint'])
        for row in rows:
            row['image'] = row.pop('native_image')
    included, reason = _write_coco(summary, rows, staged/'coco', coco, image, instances,
                                   unknown == 0, padded=side is not None)
    summary.update(coco_objects=len(included), coco_exclusion=reason,
                   coco_omitted_objects=[r['object_id'] for r in rows if r['object_id'] not in included])


def export_training_dataset(project, destination, *, native=ANNOTATION_DEFAULTS['export_native_dataset'],
                            progress=None, cancelled=None):
    """Publish a project-wide dataset in a new folder. Progress receives (done, total)."""
    root = filesystem_path(project.workspace).resolve()
    target = require_new_export(destination, project=project)
    _check_cancel(cancelled)
    entries = _catalog(root)
    sources = SourceGroups(project, cancelled)
    require_recorded_heads(project)
    selected = _latest(project, entries, cancelled)
    regions, skipped, overlaps = [], [], []
    ownership, mask_locations = defaultdict(list), defaultdict(list)
    categories = [dict(id=c['id']+1, name=c['key'], solodata_class_id=c['id']) for c in OBJECT_CLASS_CATALOG]
    coco = dict(info=dict(description='Reviewed SoLoData native regions' if native else 'Reviewed SoLoData model tiles', version='1'),
                licenses=[], images=[], annotations=[], categories=categories)
    parent = filesystem_path(target.parent)
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.dataset_', dir=parent) as temp:
        staged = Path(temp) / 'dataset'
        (staged / 'coco' / 'images').mkdir(parents=True)
        with (staged / 'objects.csv').open('w', encoding='utf-8', newline='') as handle:
            fields = _FIELDS if native else tuple('image' if key == 'native_image' else key for key in _FIELDS)
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            region_rows = []
            for index, path in enumerate(selected):
                if progress:
                    progress(index, len(selected))
                _check_cancel(cancelled)
                selection = path.relative_to(root).as_posix()
                try:
                    session = reopen_active(project, path)
                except (OSError, ValueError, KeyError, StopIteration) as error:
                    skipped.append(dict(saved_version=selection, reason='unavailable_or_stale', detail=str(error)))
                    continue
                if not (session.complete and np.any(session.valid & ~session.ignore)
                        or any(reviewed_instance(obj) for obj in session.objects.values())):
                    skipped.append(dict(saved_version=selection, reason='no_reviewed_pixels'))
                    continue
                context = session.context
                try:
                    binary, experiments = sources.identify(context)
                except (OSError, ValueError):
                    # Keep portable data when source identity cannot be verified.
                    binary = None
                    experiments = sources.linked_experiments(source_id=context.get('source_id'))
                coordinate_space = (('tiff-sha256', binary) if binary else ('source', context['source_id'])
                                    if context.get('source_id') else ('dataset', context['dataset_id']))
                group = (coordinate_space, context['channel'], context['plane'])
                region_id = f'{len(regions)+1:06d}'
                summary, rows = _stage_region(session, region_id, staged, selection)
                summary.update(source_sha256=binary, experiment_ids=sources.experiments(context),
                               linked_experiment_ids=experiments)
                region_rows.append(rows)
                regions.append(summary)
                region = staged/'regions'/region_id
                overlaps.extend(_overlaps(context['bounds'], region, ownership[group]))
                ownership[group].append((context['bounds'], region))
                for row in rows:
                    mask_key = group, row['source_rect'], row['mask_hash']
                    mask_locations[mask_key].append(dict(region=region_id, object_id=row['object_id'],
                                                         class_id=row['class_id']))
            side = None if native or not regions else _export_side(project, regions)
            prepared_files = {}
            for region, rows in zip(regions, region_rows):
                _check_cancel(cancelled)
                _finish_region(staged, region, rows, coco, side, project, prepared_files)
                writer.writerows(rows)
        if not regions:
            detail = skipped[0].get('detail') if skipped else None
            raise ValueError(tr(_EMPTY) + (' ' + detail if detail else ''))
        _check_cancel(cancelled)
        summary = dict(regions=len(regions), objects=sum(r['objects'] for r in regions),
                       coco_images=len(coco['images']), coco_objects=len(coco['annotations']), skipped=len(skipped))
        if not native:
            summary.update(projected_objects=sum(len(r['projected_object_ids']) for r in regions),
                           lost_objects=sum(len(r['lost_object_ids']) for r in regions),
                           empty_regions=sum(r['no_known_pixels'] for r in regions))
        split_groups = _split_groups(project, regions)
        group_by_region = {region['id']: region['split_group'] for region in regions}
        for image in coco['images']:
            image['solodata_split_group'] = group_by_region[image['solodata_region']]
        atomic_json(staged/'coco'/'instances.json', coco)
        atomic_json(staged/'manifest.json', dict(
            format='solodata-training-dataset-v1' if native else 'solodata-training-dataset-v2',
            schema_version=1 if native else 2, class_catalog_version=CLASS_CATALOG_VERSION,
            export_grid='native' if native else 'model', export_side=side,
            mask_resampling='none' if native else 'nearest pixel centre with forward projection of missing instances',
            object_coordinates='Exported image pixels. COCO region_crop_xyxy uses the exported TIFF grid.',
            class_catalog=list(OBJECT_CLASS_CATALOG), project_name=project.name, counts=summary,
            semantic_target='Supervise only pixels where unknown.tif == 0. In foreground.tif, 0 is background and 1 is foreground.',
            coco_image_conversion='uint8 identity or uint16 >>8, repeated into RGB',
            overlap_coordinates='Half-open native source XYXY on the same channel and plane. Imported tiles without a source ID are compared within their dataset.',
            repeated_mask_encoding='SHA-256 of the bounding-box crop flattened in row-major order and bit-packed most significant bit first.',
            split=None, split_groups=split_groups, superseded_versions=len(entries)-len(selected),
            experiment_grouping={key: sources.grouping[key] for key in ('version', 'sha256')},
            regions=regions, skipped=skipped, overlaps=overlaps,
            repeated_masks=[dict(source_bounds_xyxy=list(rect), mask_sha256=checksum, objects=matches,
                                 class_disagreement=len({obj['class_id'] for obj in matches}) > 1)
                            for (_, rect, checksum), matches in mask_locations.items() if len(matches)>1]))
        if progress:
            progress(len(selected), len(selected))
        _check_cancel(cancelled)
        # Source selection, active edits and validity can change while earlier
        # regions are being written. Check native bytes again before publication.
        from .training_editor import read_annotation_region
        for row in regions:
            _check_cancel(cancelled)
            context = row['context']
            try:
                image, valid, active = read_annotation_region(
                    project, context['target'], context['channel'], context['plane'], context['local_bounds'])
            except (OSError, ValueError, KeyError, StopIteration) as error:
                raise ValueError(tr(_CHANGED)) from error
            if image_fingerprint(image, valid, active) != row.get('native_image_fingerprint', row['image_fingerprint']):
                raise ValueError(tr(_CHANGED))
        for path, digest in prepared_files.items():
            _check_cancel(cancelled)
            if file_sha256(path) != digest:
                raise ValueError(tr(_CHANGED))
        if _catalog(root) != entries or not sources.unchanged(project):
            raise ValueError(tr(_CHANGED))
        _check_cancel(cancelled)
        publish_new(staged, target, project=project)
    return dict(path=str(target), export_side=side, **summary)
