"""Publish immutable mask unions, connected corrections and object deletions."""
import csv
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace

import cv2
import numpy as np

from src.block3_feature_extractor import TopologicalFeatureExtractor
from src.measurement_row import child_rows, native_contexts
from src.partition_geometry import dataset_path, checked_imwrite
from src.tile_edits import tile_artifact_path
from src.default_settings import MASK_EDITOR_DEFAULTS, MASK_EDITOR_DEFAULTS_VERSION
from .i18n import register_translations, tr
from .mask_connection import MaskBatchCorrection, MaskCorrection, MaskCrop
from .project import atomic_json, timestamp
from .storage_names import filesystem_path, next_measurement_path


_DUPLICATE = ('Objects {first} and {second} on tile {tile} cover exactly the same pixels. '
              'Check both masks before publishing. The previous version is unchanged.')
register_translations({
    _DUPLICATE: ('Объекты {first} и {second} на тайле {tile} занимают одни и те же пиксели. '
                 'Проверьте обе маски перед публикацией. Прежняя версия сохранена.'),
}, hebrew={
    _DUPLICATE: ('העצמים {first} ו־{second} באריח {tile} מכסים בדיוק את אותם פיקסלים. '
                 'בדקו את שתי המסכות לפני הפרסום. הגרסה הקודמת נשמרה.'),
})


def write_manual_layer(verification, entry, pixels):
    """Bind the encoded addition layer to its index before validation and signing."""
    path = Path(entry['mask'])
    manual_path = path.with_name(path.stem + '_manual.png')
    ok, encoded = cv2.imencode('.png', pixels)
    if not ok:
        raise ValueError(tr('Exact object masks are unavailable or inconsistent. Recalculate measurements.'))
    filesystem_path(verification / manual_path).write_bytes(memoryview(encoded))
    entry.update(manual_added_mask=manual_path.as_posix(), manual_added_sha256=hashlib.sha256(encoded).hexdigest())


def _check_child_masks(rows, locations, records, verification, cancelled):
    """Check all staged layers, including copied files on otherwise untouched tiles."""
    from .object_merging import iter_exact_masks, read_exact_masks

    def tight(mask):
        x, y, w, h = cv2.boundingRect(mask.view(np.uint8))
        return x, y, np.ascontiguousarray(mask[y:y+h, x:x+w])

    shapes = {Path(r['filename']).stem: r['transform']['native_crop_shape'] for r in records if not r['excluded']}
    seen = {}
    for obj in iter_exact_masks(verification, locations, rows, cancelled=cancelled):
        entry = obj['entry']
        tile = entry['tile_name']
        if shapes.get(tile) != entry['tile_shape']:
            raise ValueError(tr('Exact object masks are unavailable or inconsistent. Recalculate measurements.'))
        x, y, mask = tight(obj['mask'])
        ox, oy = obj['origin']
        key = tile, ox+x, oy+y, mask.shape, hashlib.sha256(mask).digest()
        prior = seen.get(key)
        if prior is not None and np.array_equal(mask, tight(read_exact_masks(verification, prior)[0])[2]):
            raise ValueError(tr(_DUPLICATE, first=prior['object_id'], second=entry['object_id'], tile=tile))
        seen[key] = entry


def correction_context(dataset, tile_name, identifiers, rows, *, editable=True, keep_separate=False):
    """Load exact native-grid selection, foreign masks and active ownership."""
    from . import service
    from .object_merging import exact_objects
    from .result_tile import find_result_tile_record, resolve_tile_image
    objects = exact_objects(dataset, tile_name, rows)
    selected = [o for o in objects if int(o['row']['Object_ID']) in identifiers]
    if len(selected) != len(identifiers) or not selected:
        raise ValueError(tr('Select one or more masks from one tile.'))
    record = find_result_tile_record(selected[0]['row'], service.tile_records(dataset))
    path, space = resolve_tile_image(dataset, record)
    if space != 'native' or any(o['entry']['measurement_space'] != 'source_pixels' for o in selected):
        raise ValueError(tr('Exact object masks are unavailable or inconsistent. Recalculate measurements.'))
    shape = tuple(selected[0]['entry']['tile_shape'])
    if editable and shape[0]*shape[1] > MASK_EDITOR_DEFAULTS['max_editor_pixels']:
        raise ValueError(tr('Mask editing is limited to 32 MP native tiles.'))
    image, input_hash = _read_tile_image(path)
    if image is None or image.shape != shape:
        raise ValueError(tr('Mask and tile dimensions do not match.'))
    origin=(0,0)
    pixel_um = None
    valid_path = tile_artifact_path(dataset['path'], record, 'valid_mask')
    valid_data = filesystem_path(valid_path).read_bytes()
    validity_hash = hashlib.sha256(valid_data).hexdigest()
    if editable:
        try:
            run = json.loads((Path(dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
            pixel_um = run['settings'].get('pixel_size_um')
        except (OSError, ValueError, KeyError):
            pass
        valid = cv2.imdecode(np.frombuffer(valid_data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if valid is None or valid.shape != shape: raise ValueError(tr('Mask and tile dimensions do not match.'))
        canvas=shape
        if keep_separate:
            model = MaskBatchCorrection(objects, identifiers, valid > 0, image)
            return dict(model=model, objects=objects, selected=selected, path=path, input_hash=input_hash,
                        validity_path=valid_path, validity_hash=validity_hash,
                        origin=origin, tile_shape=shape, pixel_um=pixel_um)
    else:
        # Ordinary unions retain their previous oversized-tile support and
        # allocate only the selected bounding crop, not full native canvases.
        boxes=[]
        for obj in selected:
            ys,xs=np.nonzero(obj['mask']);x,y=obj['origin']
            boxes.append((x+int(xs.min()),y+int(ys.min()),x+int(xs.max())+1,y+int(ys.max())+1))
        left,top=min(b[0] for b in boxes),min(b[1] for b in boxes)
        right,bottom=max(b[2] for b in boxes),max(b[3] for b in boxes)
        origin=(left,top);canvas=(bottom-top,right-left);image=image[top:bottom,left:right]
    union, manual = (np.zeros(canvas,bool) for _ in range(2))
    other=np.zeros(canvas,bool) if editable else None
    for obj in objects:
        ys, xs = np.nonzero(obj['mask']); x, y = obj['origin']
        is_selected = int(obj['row']['Object_ID']) in identifiers
        if not editable and not is_selected: continue
        target = union if is_selected else other
        target[ys+y-origin[1], xs+x-origin[0]] = True
        if is_selected and obj['entry'].get('manual_added_mask'):
            my, mx = np.nonzero(obj['manual_added']); manual[my+y-origin[1], mx+x-origin[0]] = True
    model = MaskCorrection(union, valid > 0, other, image) if editable else SimpleNamespace(mask=union,original=union,gray=image)
    return dict(model=model, objects=objects, selected=selected, path=path, input_hash=input_hash, manual=manual,
                validity_path=valid_path, validity_hash=validity_hash,
                origin=origin, tile_shape=shape, pixel_um=pixel_um)


def correct_objects(project, dataset_id, tile_name, object_ids, expected_signature, operations,
                    progress=None, cancelled=None, *, keep_separate=False):
    if type(keep_separate) is not bool:
        raise ValueError(tr('Invalid mask stroke.'))
    return change_objects(project,dataset_id,tile_name,object_ids,expected_signature,
                          operations=operations,action='correct_objects',progress=progress,cancelled=cancelled,
                          keep_separate=keep_separate)


def delete_objects(project, dataset_id, tile_name, object_ids, expected_signature, progress=None, cancelled=None):
    return change_objects(project,dataset_id,tile_name,object_ids,expected_signature,
                          action='delete_objects',progress=progress,cancelled=cancelled)


def add_object(project, dataset_id, tile_name, expected_signature, points, progress=None, cancelled=None, *, operations=None):
    return change_objects(project, dataset_id, tile_name, [], expected_signature,
                          action='add_object', operations=points, mask_operations=operations,
                          progress=progress, cancelled=cancelled)


def _read_tile_image(path):
    data = filesystem_path(path).read_bytes()
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE), hashlib.sha256(data).hexdigest()


def contour_context(dataset, tile_name, rows, points, cancelled=None):
    """Rasterize a simple contour at native pixel centres, without thresholding."""
    from . import service
    from .object_merging import exact_objects
    from src.polygon_geometry import edge_mask, validate_polygon
    from .result_tile import resolve_tile_image
    record = next((r for r in service.tile_records(dataset) if Path(r['filename']).stem == tile_name), None)
    if record is None:
        raise ValueError(tr('Invalid object contour.'))
    path, space = resolve_tile_image(dataset, record)
    image, input_hash = _read_tile_image(path)
    valid_path = tile_artifact_path(dataset['path'], record, 'valid_mask')
    valid_data = filesystem_path(valid_path).read_bytes()
    valid = cv2.imdecode(np.frombuffer(valid_data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if space != 'native' or image is None or valid is None or image.shape != valid.shape or image.size > MASK_EDITOR_DEFAULTS['max_editor_pixels']:
        raise ValueError(tr('Mask and tile dimensions do not match.'))
    if not isinstance(points, list) or not 3 <= len(points) <= 2000:
        raise ValueError(tr('Invalid object contour.'))
    height, width = image.shape
    for p in points:
        if (not isinstance(p, list) or len(p) != 2 or any(type(v) not in (int,float) or not np.isfinite(v) for v in p)
                or not 0 <= p[0] <= width or not 0 <= p[1] <= height):
            raise ValueError(tr('Invalid object contour.'))
    vertices = validate_polygon(points)
    left, top = np.floor(vertices.min(axis=0)).astype(int).tolist()
    right, bottom = np.ceil(vertices.max(axis=0)).astype(int).tolist()
    crop = edge_mask(vertices, (bottom-top, right-left), origin=(left, top), cancelled=cancelled)
    from .mask_connection import component_count
    if not crop.any() or component_count(crop) != 1 or np.any(crop & (valid[top:bottom,left:right] == 0)):
        raise ValueError(tr('The contour must form one object inside valid tile pixels.'))
    objects = exact_objects(dataset, tile_name, rows)
    foreign = np.zeros(image.shape, np.uint8)
    for obj in objects:
        ys,xs = np.nonzero(obj['mask']); x,y = obj['origin']; foreign[ys+y,xs+x] = 1
    if np.any(crop & (cv2.dilate(foreign,np.ones((3,3),np.uint8))[top:bottom,left:right] > 0)):
        raise ValueError(tr('The contour touches an existing object. Edit that mask instead.'))
    return dict(objects=objects, selected=[], tile_shape=image.shape, path=path, input_hash=input_hash,
                validity_path=valid_path, validity_hash=hashlib.sha256(valid_data).hexdigest(),
                image=image, valid=valid>0, foreign=foreign>0), crop, image[top:bottom,left:right], left, top


def contour_editor_context(dataset, tile_name, rows, points, cancelled=None):
    """Build the same unpublished native-grid draft in the UI and worker."""
    context,crop,gray,left,top = contour_context(dataset,tile_name,rows,points,cancelled)
    original=np.zeros(context['tile_shape'],bool)
    original[top:top+crop.shape[0],left:left+crop.shape[1]]=crop
    context['model']=MaskCorrection(original,context['valid'],context['foreign'],context['image'])
    run=json.loads((Path(dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
    context['pixel_um']=run.get('settings',{}).get('pixel_size_um')
    return context


def validate_new_object(model):
    from .mask_connection import component_count
    if component_count(model.mask) != 1 or np.any(model.mask & model.forbidden):
        raise ValueError(tr('The contour must form one object inside valid tile pixels.'))


def _replacement(row, pixels, manual, gray, x, y, fields, old_run):
    """Recompute scientific features and format exact, manual and review crops."""
    mask = np.pad(pixels.astype(np.uint8)*255, 2)
    manual = np.pad(manual.astype(np.uint8)*255, 2)
    gray = np.pad(gray, 2)
    gray[mask == 0] = 0
    row = dict(row)
    row.update(TopologicalFeatureExtractor._extract_geometry(mask),
               **TopologicalFeatureExtractor._extract_topology(mask))
    if 'Area_um2' in fields:
        scale = old_run['settings']['pixel_size_um']
        if scale is None or not np.isfinite(scale) or scale <= 0:
            raise ValueError('Invalid measurement calibration')
        row['Area_um2'] = row['Area']*scale*scale
    return dict(row=row, mask=mask, manual=manual, gray=gray, origin=[x-2, y-2])


def change_objects(project, dataset_id, tile_name, object_ids, expected_signature, *, action='merge_objects',
                   operations=None, progress=None, cancelled=None, keep_separate=False, mask_operations=None):
    from . import service
    from .label_database import LabelDatabase, bind_initial_labels
    from .object_labels import _measurement, _load_document, object_key
    from .object_merging import exact_objects, verified_locations
    dataset = project.get_dataset(dataset_id)
    service._check_cancel(cancelled)
    if not service.results_are_current(dataset):
        raise ValueError(tr('Current measurements are required for merging.'))
    if dataset.get('measurement_signature') != expected_signature:
        raise ValueError(tr('Measurements changed. Reload the tile before merging.'))
    minimum = 0 if action == 'add_object' else 2 if action == 'merge_objects' else 1
    if (not isinstance(object_ids,list) or len(object_ids) < minimum or
            any(type(i) is not int or i <= 0 for i in object_ids) or len(set(object_ids)) != len(object_ids)):
        raise ValueError(tr('Merge at least two objects from one tile.' if minimum == 2 else 'Select one or more masks from one tile.'))
    output, source, fields, rows, indexed, identity = _measurement(dataset)
    labels = _load_document(output, indexed, identity, project=project)
    keys = {object_key(tile_name,i) for i in object_ids}
    if not keys <= indexed.keys(): raise ValueError(tr('Select one or more masks from one tile.'))
    old_run = json.loads(filesystem_path(output/'measurement_run.json').read_text(encoding='utf8'))
    records = service.tile_records(dataset)
    contexts = native_contexts(dataset['name'], records, {tile_name, *(row['Tile_Name'] for row in rows)})
    deleting = action == 'delete_objects'
    replacements = []
    changed_ids = object_ids
    added_pixels, removed_pixels = 0, 0
    if action == 'add_object':
        context=contour_editor_context(dataset,tile_name,rows,operations,cancelled)
        model=context['model']
        if mask_operations is None:
            mask_operations=[]
        if not isinstance(mask_operations,list) or len(mask_operations)>500:
            raise ValueError(tr('Invalid mask stroke.'))
        for stroke in mask_operations:
            service._check_cancel(cancelled)
            if not isinstance(stroke,dict) or stroke.get('tool') not in ('paint','erase'):
                raise ValueError(tr('Invalid mask stroke.'))
            model.apply(stroke)
        validate_new_object(model)
        ys,xs=np.nonzero(model.mask)
        left,top,right,bottom=int(xs.min()),int(ys.min()),int(xs.max())+1,int(ys.max())+1
        crop=model.mask[top:bottom,left:right];gray=model.gray[top:bottom,left:right]
        objects, selected = context['objects'], []
        new_id = max((int(o['row']['Object_ID']) for o in objects), default=0)+1
        row = {field: '' for field in fields}
        row.update(contexts[tile_name], Object_ID=str(new_id), Class_ID='-1', Class_Name='Unknown')
        replacements.append(_replacement(row,crop,crop,gray,left,top,fields,old_run))
        added_pixels = int(crop.sum())
    elif deleting:
        objects = exact_objects(dataset,tile_name,rows)
        selected = [o for o in objects if int(o['row']['Object_ID']) in object_ids]
        removed_pixels = sum(np.count_nonzero(o['mask']) for o in selected)
    else:
        context = correction_context(dataset,tile_name,object_ids,rows,editable=action == 'correct_objects',
                                     keep_separate=keep_separate)
        model, objects, selected = context['model'],context['objects'],context['selected']
        if action == 'correct_objects':
            if not isinstance(operations,list) or not 1 <= len(operations) <= 500:
                raise ValueError(tr('Invalid mask stroke.'))
            for operation in operations:
                service._check_cancel(cancelled); model.apply(operation)
            validated = model.validate()
        if keep_separate:
            changed_ids = validated
            for obj in selected:
                service._check_cancel(cancelled)
                ident = int(obj['row']['Object_ID'])
                if ident not in changed_ids:
                    continue
                crop = model.crops[ident]
                left, top, right, bottom = crop.box
                original = model.original_crop(ident)
                added = crop.pixels & ~original.raster(crop.box)
                removed = original.pixels & ~crop.raster(original.box)
                manual = MaskCrop(*obj['origin'], obj['manual_added']).raster(crop.box)
                manual = (manual | added) & crop.pixels
                added_pixels += np.count_nonzero(added)
                removed_pixels += np.count_nonzero(removed)
                replacements.append(_replacement(obj['row'], crop.pixels, manual,
                    model.gray[top:bottom, left:right], left, top, fields, old_run))
        else:
            ys, xs = np.nonzero(model.mask)
            left, top, right, bottom = int(xs.min()),int(ys.min()),int(xs.max())+1,int(ys.max())+1
            region = np.s_[top:bottom, left:right]
            added = model.mask & ~model.original
            added_pixels = np.count_nonzero(added)
            removed_pixels = np.count_nonzero(model.original & ~model.mask)
            manual = (context['manual'] | added) & model.mask
            new_id = max(int(o['row']['Object_ID']) for o in objects)+1
            merged = dict(selected[0]['row'], **contexts[tile_name], Object_ID=str(new_id))
            if len({o['row']['Class_ID'] for o in selected}) != 1:
                merged.update(Class_ID='-1',Class_Name='Unknown')
            replacements.append(_replacement(merged, model.mask[region], manual[region], model.gray[region],
                left+context['origin'][0], top+context['origin'][1], fields, old_run))
    keys = {object_key(tile_name, i) for i in changed_ids}
    if keep_separate:
        edited_rows = {object_key(tile_name, replacement['row']['Object_ID']): replacement['row']
                       for replacement in replacements}
        new_rows = [edited_rows.get(object_key(r['Tile_Name'], r['Object_ID']), r) for r in rows]
    else:
        new_rows = [r for r in rows if object_key(r['Tile_Name'],r['Object_ID']) not in keys]
        new_rows.extend(replacement['row'] for replacement in replacements)
    new_rows = child_rows(new_rows, contexts)
    target = next_measurement_path(project, dataset)
    filesystem_path(target.parent).mkdir(parents=True, exist_ok=True)
    parent = {k:deepcopy(dataset.get(k)) for k in ('results_dir','last_csv','measurement_signature','objects','measured_at')}
    operation = dict(method='separate_mask_edits' if keep_separate else
        {'merge_objects':'pixelwise_union','correct_objects':'manual_mask','delete_objects':'delete_masks','add_object':'manual_contour'}[action],
        tile_name=tile_name,object_ids=sorted(object_ids),time=timestamp(),source_csv_sha256=identity['csv_sha256'],
        input_masks=[dict(object_id=int(o['row']['Object_ID']),sha256=o['mask_sha256']) for o in selected],
        added_pixels=int(added_pixels), removed_pixels=int(removed_pixels))
    if keep_separate:
        operation['changed_object_ids'] = changed_ids
    elif not deleting:
        operation['object_id'] = new_id
    if action == 'correct_objects':
        operation.update(strokes=deepcopy(operations),editor_defaults_version=MASK_EDITOR_DEFAULTS_VERSION,
                         editor_defaults=dict(MASK_EDITOR_DEFAULTS))
    if action == 'add_object':
        operation.update(points=deepcopy(operations), strokes=deepcopy(mask_operations),
                         editor_defaults_version=MASK_EDITOR_DEFAULTS_VERSION,
                         polygon_profile='pixel_edges', coordinate_space='native_pixel_edges',
                         rasterization='half_open_pixel_centres_v1')
    with tempfile.TemporaryDirectory(prefix='.merge_', dir=filesystem_path(target.parent)) as temporary:
        staged = Path(temporary)/'measurement'; staged.mkdir()
        def copy_checked(src,dst):
            service._check_cancel(cancelled); return shutil.copy2(src,dst)
        shutil.copytree(filesystem_path(output/'verification_masks'), staged/'verification_masks', copy_function=copy_checked)
        verification = staged/'verification_masks'
        manifest = verified_locations(dataset, base=verification)
        manifest['objects'] = [e for e in manifest['objects'] if not(e['tile_name'] == tile_name and e['object_id'] in changed_ids)]
        for obj in selected:
            if int(obj['row']['Object_ID']) not in changed_ids:
                continue
            dataset_path(verification,obj['entry']['mask']).unlink()
            if obj['entry'].get('manual_added_mask'): dataset_path(verification,obj['entry']['manual_added_mask']).unlink()
            for file in dataset_path(verification,tile_name).glob(f"obj_{int(obj['row']['Object_ID']):03d}_*.png"): file.unlink()
        for replacement in replacements:
            service._check_cancel(cancelled)
            row = replacement['row']
            ident = int(row['Object_ID'])
            mask_path = Path('object_locations')/tile_name/f'obj_{ident:03d}.png'
            (verification/mask_path).parent.mkdir(parents=True,exist_ok=True)
            checked_imwrite(verification/mask_path,replacement['mask'])
            entry = dict(tile_name=tile_name,object_id=ident,origin_xy=replacement['origin'],tile_shape=list(context['tile_shape']),
                         mask=mask_path.as_posix(),measurement_space='source_pixels')
            if replacement['manual'].any():
                write_manual_layer(verification, entry, replacement['manual'])
            manifest['objects'].append(entry)
            review_dir = dataset_path(verification,tile_name); review_dir.mkdir(exist_ok=True)
            mode = old_run.get('settings',{}).get('mask_save_mode','gray_3filter')
            checked_imwrite(review_dir/f"obj_{ident:03d}_{row['Class_Name']}.png",
                            replacement['gray'] if mode == 'gray_3filter' else replacement['mask'])
        _check_child_masks(new_rows, manifest, records, verification, cancelled)
        atomic_json(verification/'object_locations.json',manifest)
        with (staged/source.name).open('w',encoding='utf8',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=fields); writer.writeheader(); writer.writerows(new_rows)
        run = deepcopy(old_run)
        run.update(time=timestamp(), operation=action, parent_measurement=parent, merge=operation,
                   manual_labels_storage='sqlite')
        if action in ('correct_objects', 'add_object'):
            run['contains_manual_mask_edits'] = True
            run['mask_corrections'] = run.get('mask_corrections',[])+[operation]
        summary = dict(status='completed',objects=len(new_rows),csv_path=str(target/source.name),tile_name=tile_name,
                       mask_operation=action,deleted_count=len(selected) if deleting else 0)
        summary.update({k: run[k] for k in ('polygon_profile', 'annotation_signature') if k in run})
        if keep_separate:
            summary['changed_object_ids'] = changed_ids
        elif not deleting:
            summary['object_id'] = new_id
        run['summary'] = summary
        from .segmentation_measurements import archive_measurement_input, commit_measurement, file_sha256, record_lineage
        if keep_separate:
            relations = [('revision', [i], [i]) for i in changed_ids]
        else:
            relation = ('deleted' if deleting else 'manual_addition' if not selected
                        else 'merge' if len(selected)>1 else 'revision')
            relations = [(relation, sorted(object_ids), [] if deleting else [new_id])]
        source_kind = {'merge_objects':'manual_union', 'correct_objects':'manual_correction',
                       'delete_objects':'deletion', 'add_object':'manual_contour'}[action]
        metadata = {int(r['row']['Object_ID']):dict(mask_origin=source_kind, input_image_sha256=context['input_hash'],
                    input_validity_sha256=context['validity_hash'], input_variant='active', shape_reviewed=False,
                    ambiguous_crossing=None) for r in replacements}
        if action == 'add_object':
            metadata[new_id].update(polygon_profile=operation['polygon_profile'],
                                    rasterization=operation['rasterization'])
        record_lineage(project, dataset, staged, run, tile_name, objects, labels['labels'], identity,
                       relations, metadata, source.name)
        if replacements:
            run['segmentation_lineage']['native_input'] = archive_measurement_input(staged, correction=context)
        else:
            run['segmentation_lineage']['input_kind'] = 'selected_measurement_masks_only'
        # A later measurement may reuse a deleted numeric ID. Changed shapes
        # cannot continue to stand for the old annotation revision.
        if run.get('training_annotation_links'):
            run['training_annotation_links'] = {k:v for k,v in run['training_annotation_links'].items()
                if not (v['tile_name'] == tile_name and v['object_id'] in changed_ids)}
        from .provenance import runtime_provenance
        inherited = {k:v for k,v in labels['labels'].items() if k not in keys}
        bind_initial_labels(run, inherited)
        run['runtime'] = runtime_provenance(); signature = service.fingerprint(run)
        atomic_json(staged/'measurement_run.json',run)
        atomic_json(staged/'object_merges.json',dict(schema_version=1,parent_measurement=parent,operation=operation,
                                                   source_rows=[o['row'] for o in selected]))
        labels.update(measurement_signature=signature,measurement_reference=dataset_id+':'+signature,
                      csv_sha256=hashlib.sha256((staged/source.name).read_bytes()).hexdigest(),
                      labels=inherited,object_count=len(new_rows),updated_at=timestamp())
        labels['assigned_count'] = len(labels['labels'])
        child_index = {object_key(row['Tile_Name'], row['Object_ID']): row for row in new_rows}
        LabelDatabase(staged).initialize(labels, child_index, legacy_revision=None)
        service._check_cancel(cancelled)
        if not service.results_are_current(dataset) or dataset.get('measurement_signature') != expected_signature:
            raise ValueError(tr('Measurements changed. Reload the tile before merging.'))
        if replacements and (file_sha256(context['path']) != context['input_hash']
                             or file_sha256(context['validity_path']) != context['validity_hash']):
            raise ValueError(tr('Measurements changed. Reload the tile before merging.'))
        updates = dict(results_dir=str(target),last_csv=str(target/source.name),measurement_signature=signature,
                       objects=len(new_rows),measured_at=run['time'],results_current=True,status='completed')
        commit_measurement(project, dataset, updates, action, dict(merge=operation),
                           staged=staged, target=filesystem_path(target))
    return summary
