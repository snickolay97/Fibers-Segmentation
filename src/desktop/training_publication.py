"""Publish reviewed training masks as exact immutable measurements, without Otsu."""
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import cv2
import numpy as np

from src.block3_feature_extractor import FEATURE_COLUMNS
from src.measurement_row import child_rows, native_contexts
from src.object_classes import OBJECT_CLASS_CATALOG, CLASS_CATALOG_VERSION
from src.partition_geometry import checked_imwrite, png_shape
from src.tile_edits import tile_artifact_path, tile_edit_signature
from .i18n import tr, register_translations
from .label_database import LabelDatabase, bind_initial_labels
from .mask_connection import component_count
from .object_corrections import _check_child_masks, _replacement, write_manual_layer
from .object_labels import _measurement, _load_document, object_key
from .object_merging import exact_objects, verified_locations
from .project import atomic_json, timestamp
from .source_options import measurement_matches_preparation, source_options
from .storage_names import filesystem_path, next_measurement_path

_DISPUTED = 'A reviewed mask overlaps an unresolved crossing. Resolve the crossing before publishing.'
register_translations({
    _DISPUTED: 'Проверенная маска перекрывает спорное пересечение. Устраните пересечение перед публикацией.',
    'Publish training masks from an active native tile. Source TIFF annotations can be exported for training.':
        'Публикуйте маски активного native-тайла. Разметку исходного TIFF можно экспортировать для обучения.',
    'Confirm at least one training object before publication.': 'Перед публикацией подтвердите хотя бы один обучающий объект.',
    'The training region no longer matches active native pixels. Save the draft and reopen the active version.':
        'Область разметки не совпадает с активными native-пикселями. Сохраните черновик и откройте активную версию.',
    'Existing measurements are stale. Recalculate or restore the matching active tile version before publication.':
        'Существующие измерения устарели. Пересчитайте их или восстановите соответствующую версию тайла перед публикацией.',
    'Measurement publication is limited to 32 MP native tiles. Region training export remains available.':
        'Публикация измерений ограничена native-тайлами до 32 Мп. Экспорт области для обучения доступен.',
    'Mask {name} must be a single connected region inside the valid area and outside ignored pixels.':
        'Маска «{name}» должна быть одной связной областью в допустимых границах и вне исключённых пикселей.',
    'Mask {name} touches or overlaps another object. Leave at least one pixel between objects, including diagonally.':
        'Маска «{name}» касается другого объекта или перекрывает его. Оставьте зазор хотя бы в один пиксель, в том числе по диагонали.',
}, hebrew={
    _DISPUTED: 'מסכה שנבדקה חופפת להצטלבות שלא נפתרה. יש לפתור את ההצטלבות לפני הפרסום.',
})


def _read(path, flag):
    result = cv2.imdecode(np.frombuffer(filesystem_path(path).read_bytes(), np.uint8), flag)
    if result is None:
        raise ValueError(tr('Mask and tile dimensions do not match.'))
    return result


def measurement_ready(obj):
    """Both reviews are required, including after a change to a confirmed mask."""
    return (obj['reviewed'] and obj['shape_reviewed'] and obj['class_id'] is not None
            and not obj.get('ambiguous_crossing'))


def validate_publication(project, dataset_id, tile_name, session, expected_signature=None):
    """Run the worker's checks without producing or changing measurement data."""
    return _process_publication(project, dataset_id, tile_name, session, expected_signature, None, None, check_only=True)


def publish_annotations(project, dataset_id, tile_name, session, expected_signature=None, progress=None, cancelled=None):
    """Append confirmed masks, preserving unchanged IDs and authoritative targets.

    Training identities remain separate. A subsequent publication of an unchanged
    linked object reuses its measured ID; changing its pixels creates a new ID.
    All checks happen before publishing the new version or changing the project.
    """
    return _process_publication(project, dataset_id, tile_name, session, expected_signature,
                                progress, cancelled, check_only=False)


def _verify_dataset(dataset):
    if dataset.get('content_revision') is not None:
        from .dataset_identity import dataset_matches
        if not dataset_matches(dataset):
            raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))


def _process_publication(project, dataset_id, tile_name, session, expected_signature, progress, cancelled, *, check_only):
    session.require_current_draft()
    from . import service
    from .training_annotations import excluded_crossings
    from .segmentation_measurements import (
        annotation_origin, archive_measurement_input, archive_sam_proposal, commit_measurement, file_sha256,
        publication_batches, publication_inputs, publication_relations, record_lineage)
    dataset = project.get_dataset(dataset_id)
    service._check_cancel(cancelled)
    _verify_dataset(dataset)
    managed = Path(project.workspace).resolve()
    base = Path(dataset['path']).resolve()
    if managed not in base.parents:
        raise ValueError(tr('Publish training masks from an active native tile. Source TIFF annotations can be exported for training.'))
    if session.context.get('dataset_id') != dataset_id or session.context.get('tile_name') != tile_name:
        raise ValueError(tr('Publish training masks from an active native tile. Source TIFF annotations can be exported for training.'))
    records = service.tile_records(dataset)
    record = next((r for r in records if Path(r['filename']).stem == tile_name), None)
    if record is None or record['excluded']:
        raise ValueError(tr('Publish training masks from an active native tile. Source TIFF annotations can be exported for training.'))
    native_path = tile_artifact_path(base, record, 'native_filename')
    recorded_path = session.context.get('image_path')
    original = session.context.get('pixel_source') == 'original'
    if (not original and recorded_path and Path(recorded_path).resolve() != native_path.resolve()
            or session.context.get('active_edit', record.get('edit_reference')) != record.get('edit_reference')):
        raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
    shape = png_shape(native_path)
    if shape[0]*shape[1] > 32_000_000:
        raise ValueError(tr('Measurement publication is limited to 32 MP native tiles. Region training export remains available.'))
    native_hash = file_sha256(native_path)
    image = _read(native_path, cv2.IMREAD_UNCHANGED)
    validity_path = tile_artifact_path(base, record, 'valid_mask')
    validity_hash = file_sha256(validity_path)
    valid = _read(validity_path, cv2.IMREAD_GRAYSCALE) > 0
    bounds = session.context.get('local_bounds', [0, 0, image.shape[1], image.shape[0]])
    if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4 or any(type(v) is not int for v in bounds)):
        raise ValueError(tr('Training masks must use the native region grid.'))
    x0, y0, x1, y1 = bounds
    annotation_image = image[y0:y1, x0:x1]
    if original:
        from .training_editor import read_annotation_region
        from .training_annotations import image_fingerprint
        context = session.context
        if context.get('target') != dict(kind='tile', id=dataset_id,
                                         tile_name=record['filename'], pixel_source='original'):
            raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
        annotation_image, annotation_valid, active_context = read_annotation_region(
            project, context['target'], context['channel'], context['plane'], bounds)
        if image_fingerprint(annotation_image, annotation_valid, active_context) != session.image_fingerprint:
            raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
    if (not 0 <= x0 < x1 <= image.shape[1] or not 0 <= y0 < y1 <= image.shape[0]
            or session.image.shape != (y1-y0, x1-x0)
            or session.image.dtype != annotation_image.dtype
            or not np.array_equal(session.image, annotation_image)
            or not np.array_equal(session.valid, valid[y0:y1, x0:x1])):
        raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
    selected = [obj for obj in session.objects.values() if measurement_ready(obj)]
    if not selected:
        raise ValueError(tr('Confirm at least one training object before publication.'))
    if expected_signature is not None and dataset.get('measurement_signature') != expected_signature:
        raise ValueError(tr('Measurements changed. Reload the tile before merging.'))
    previous = None
    labels = {}
    old_objects = []
    old_links = {}
    if dataset.get('results_dir'):
        if not service.results_are_current(dataset):
            raise ValueError(tr('Existing measurements are stale. Recalculate or restore the matching active tile version before publication.'))
        output, source, fields, rows, indexed, identity = _measurement(dataset)
        labels = _load_document(output, indexed, identity, project=project)['labels']
        old_run = json.loads(filesystem_path(output/'measurement_run.json').read_text(encoding='utf8'))
        if not measurement_matches_preparation(dataset, old_run):
            raise ValueError(tr('Existing measurements are stale. Recalculate or restore the matching active tile version before publication.'))
        previous = {k:deepcopy(dataset.get(k)) for k in ('results_dir','last_csv','measurement_signature','objects','measured_at')}
        old_objects = exact_objects(dataset, tile_name, rows)
        old_links = old_run.get('training_annotation_links', {})
        csv_name = source.name
    else:
        options, calibration = source_options(project, project.settings or dataset.get('settings'), dataset=dataset)
        fields = FEATURE_COLUMNS + (['Area_um2'] if options.pixel_size_um else [])
        rows = []
        csv_name = 'features.csv'
        old_run = dict(dataset_id=dataset_id, dataset_path=dataset['path'], calibration=calibration,
                       manifest_signature=service.fingerprint(service.dataset_manifest(dataset)), settings=options.to_dict(),
                       annotation_signature=service.content_signature(dataset.get('labels_dir')),
                       labels_mode='exact_training_masks', tile_edit_signature=tile_edit_signature(base),
                       active_tile_ids=[r['id'] for r in service.tile_records(dataset) if not r['excluded']])
        if dataset.get('content_revision') is not None:
            old_run['content_revision'] = dataset['content_revision']
    expected_state = (service.fingerprint(service.dataset_manifest(dataset)), tile_edit_signature(base),
                      dataset.get('measurement_signature'), service.content_signature(dataset.get('labels_dir')))
    contexts = native_contexts(dataset['name'], records, {tile_name, *(row['Tile_Name'] for row in rows)})
    if list(shape) != record['transform']['native_crop_shape']:
        raise ValueError(tr('Mask and tile dimensions do not match.'))
    old_by_id = {int(obj['row']['Object_ID']):obj for obj in old_objects}
    source_ids = {obj['id']: publication_inputs(project, session, obj, dataset, old_by_id, old_links)
                  for obj in selected}
    replaced_ids = set().union(*source_ids.values())
    local_masks = {}
    disputed = excluded_crossings(session)
    for obj in selected:
        mask = np.asarray(obj['mask'], dtype=bool)
        if type(obj['class_id']) is not int or obj['class_id'] not in range(6):
            raise ValueError(tr('Choose one of the six classes before confirming the object.'))
        if (mask.shape != session.image.shape or component_count(mask) != 1
                or np.any(mask & (~session.valid | session.ignore))):
            raise ValueError(tr('Mask {name} must be a single connected region inside the valid area and outside ignored pixels.',
                                name=session.object_display_name(obj['id'])))
        if np.any(mask & disputed):
            raise ValueError(tr(_DISPUTED))
        local_masks[obj['id']] = mask
    occupancy = np.zeros(image.shape, np.uint8)
    for old in old_objects:
        if int(old['row']['Object_ID']) in replaced_ids:
            continue
        yy, xx = np.nonzero(old['mask']); ox, oy = old['origin']
        occupancy[yy+oy, xx+ox] = 1
    batches, replacement_events = publication_batches(session, selected)
    # Dilate on the native tile so neighbours outside the crop still count.
    # Check split siblings against the same prior occupancy before adding them.
    region = occupancy[y0:y1, x0:x1]
    for ids in batches:
        service._check_cancel(cancelled)
        blocked = cv2.dilate(occupancy, np.ones((3, 3), np.uint8))[y0:y1, x0:x1] > 0
        for ident in ids:
            if np.any(local_masks[ident] & blocked):
                raise ValueError(tr('Mask {name} touches or overlaps another object. Leave at least one pixel between objects, including diagonally.',
                                    name=session.object_display_name(ident)))
            region[local_masks[ident]] = 1
    retained = [row for row in rows if not (row['Tile_Name'] == tile_name and int(row['Object_ID']) in replaced_ids)]
    new_rows = child_rows(retained, contexts)
    if check_only:
        return [(session.object_display_name(obj['id']), sorted(source_ids[obj['id']])) for obj in selected]
    max_id = max((int(obj['row']['Object_ID']) for obj in old_objects), default=0)
    replacements, mapping = [], {}
    new_labels = {key:deepcopy(value) for key,value in labels.items()
                  if key not in {object_key(tile_name, ident) for ident in replaced_ids}}
    for obj in selected:
        service._check_cancel(cancelled)
        mask = np.zeros(image.shape, bool)
        mask[y0:y1, x0:x1] = local_masks[obj['id']]
        parents = source_ids[obj['id']]
        old_id = next(iter(parents)) if len(parents)==1 else None
        old = old_by_id.get(old_id)
        old_full = np.zeros(image.shape, bool)
        if old is not None:
            yy, xx = np.nonzero(old['mask']); ox, oy = old['origin']; old_full[yy+oy, xx+ox] = True
        if old is not None and np.array_equal(old_full, mask):
            ident = old_id
        else:
            max_id += 1; ident = max_id
        mapping[obj['id']] = ident
        yy, xx = np.nonzero(mask)
        left, top, right, bottom = int(xx.min()), int(yy.min()), int(xx.max())+1, int(yy.max())+1
        crop = mask[top:bottom, left:right]
        row = {field:'' for field in fields}
        row.update(contexts[tile_name], Object_ID=ident, Class_ID=-1, Class_Name='Unknown')
        gray = image[top:bottom, left:right]
        # The review image uses the established high-byte representation. Exact
        # masks drive geometry; native intensities never enter thresholding here.
        if gray.dtype == np.uint16:
            gray = (gray >> 8).astype(np.uint8)
        replacement = _replacement(row, crop, crop, gray, left, top, fields, old_run)
        replacements.append(replacement)
        new_rows.append(replacement['row'])
        definition = OBJECT_CLASS_CATALOG[obj['class_id']]
        new_labels[object_key(tile_name, ident)] = dict(Tile_Name=tile_name, Object_ID=ident,
            Manual_Class_ID=definition['id'], Manual_Class=definition['key'], Reviewed=True,
            updated_at=timestamp(), training_annotation_id=obj['id'])
    target = next_measurement_path(project, dataset)
    # Keep the version reference portable. Only physical I/O needs the Win32 prefix.
    filesystem_path(target.parent).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.training_measurement_', dir=filesystem_path(target.parent)) as temporary:
        staged = Path(temporary)/'measurement'; staged.mkdir()
        verification = staged/'verification_masks'
        if previous:
            def copy_checked(source_file, target_file):
                service._check_cancel(cancelled)
                return shutil.copy2(source_file, target_file)
            shutil.copytree(filesystem_path(output/'verification_masks'), verification, copy_function=copy_checked)
            locations = verified_locations(dataset, base=verification)
            locations['objects'] = [entry for entry in locations['objects']
                                    if not (entry['tile_name'] == tile_name and entry['object_id'] in replaced_ids)]
        else:
            verification.mkdir()
            locations = dict(schema_version=1, objects=[])
        for replacement in replacements:
            ident = int(replacement['row']['Object_ID'])
            relative = Path('object_locations')/tile_name/f'obj_{ident:03d}.png'
            (verification/relative).parent.mkdir(parents=True, exist_ok=True)
            checked_imwrite(verification/relative, replacement['mask'])
            entry = dict(tile_name=tile_name, object_id=ident, origin_xy=replacement['origin'],
                         tile_shape=list(image.shape), mask=relative.as_posix(), measurement_space='source_pixels')
            write_manual_layer(verification, entry, replacement['manual'])
            locations['objects'].append(entry)
            review = verification/tile_name; review.mkdir(exist_ok=True)
            checked_imwrite(review/f'obj_{ident:03d}_Unknown.png', replacement['gray'])
        _check_child_masks(new_rows, locations, records, verification, cancelled)
        atomic_json(verification/'object_locations.json', locations)
        with (staged/csv_name).open('w', encoding='utf8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(new_rows)
        links = {k:deepcopy(v) for k,v in old_links.items()
                 if v['tile_name']!=tile_name or v['object_id'] not in replaced_ids}
        for ident, object_id in mapping.items():
            links[ident] = dict(tile_name=tile_name, object_id=object_id, annotation_id=session.id)
        run = dict(old_run, operation='publish_training_annotations', time=timestamp(), parent_measurement=previous,
                   training_annotation_links=links, contains_manual_mask_edits=True, manual_labels_storage='sqlite',
                   training_annotation=dict(id=session.id, image_fingerprint=session.image_fingerprint, context=deepcopy(session.context),
                       replacement_events=replacement_events,
                       objects=[{k:deepcopy(v) for k,v in obj.items() if k != 'mask'} for obj in selected]))
        summary = dict(status='completed', objects=len(new_rows), tile_name=tile_name, annotation_ids=mapping,
                       csv_path=str(target/csv_name), mask_operation='publish_training_annotations')
        summary.update({k: run[k] for k in ('polygon_profile', 'annotation_signature') if k in run})
        run['summary'] = summary
        metadata = {mapping[obj['id']]:dict(mask_origin=annotation_origin(session, obj),
                    input_variant='original' if original else 'active', input_image_sha256=None if original else native_hash,
                    input_validity_sha256=validity_hash,
                    input_region_fingerprint=session.image_fingerprint, annotation_object_id=obj['id'],
                    manual_class_id=obj['class_id'],
                    shape_reviewed=obj.get('shape_reviewed', obj['reviewed']),
                    ambiguous_crossing=obj.get('ambiguous_crossing'), annotation_revision_id=obj.get('revision_id'))
                    for obj in selected}
        for obj in selected:
            item = metadata[mapping[obj['id']]]
            if item['mask_origin'] == 'sam_assisted_annotation':
                item['sam_proposal'] = archive_sam_proposal(staged, session, obj)
        groups = publication_relations({mapping[ident]: ids for ident,ids in source_ids.items()})
        record_lineage(project, dataset, staged, run, tile_name, old_objects, labels, identity if previous else None,
                       groups, metadata, csv_name)
        run['segmentation_lineage']['native_input'] = archive_measurement_input(staged, session=session)
        run['segmentation_lineage']['measurement_features_input'] = dict(
            variant='active', image_sha256=native_hash, validity_sha256=validity_hash)
        from .provenance import runtime_provenance
        run['runtime'] = runtime_provenance()
        bind_initial_labels(run, new_labels)
        signature = service.fingerprint(run)
        atomic_json(staged/'measurement_run.json', run)
        identity = dict(dataset_id=dataset_id, measurement_signature=signature, measurement_reference=dataset_id+':'+signature,
                        csv_sha256=hashlib.sha256((staged/csv_name).read_bytes()).hexdigest())
        document = dict(schema_version=1, class_catalog_version=CLASS_CATALOG_VERSION, **identity, labels=new_labels)
        indexed = {object_key(row['Tile_Name'], row['Object_ID']):row for row in new_rows}
        LabelDatabase(staged).initialize(document, indexed, legacy_revision=None)
        service._check_cancel(cancelled)
        actual_state = (service.fingerprint(service.dataset_manifest(dataset)), tile_edit_signature(base),
                        dataset.get('measurement_signature'), service.content_signature(dataset.get('labels_dir')))
        if actual_state != expected_state:
            raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
        if original:
            current_image, current_valid, current_context = read_annotation_region(
                project, context['target'], context['channel'], context['plane'], bounds)
            if image_fingerprint(current_image, current_valid, current_context) != session.image_fingerprint:
                raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
        if file_sha256(native_path) != native_hash or file_sha256(validity_path) != validity_hash:
            raise ValueError(tr('The training region no longer matches active native pixels. Save the draft and reopen the active version.'))
        _verify_dataset(dataset)
        updates = dict(results_dir=str(target), last_csv=str(target/csv_name), measurement_signature=signature,
                       objects=len(new_rows), measured_at=run['time'], results_current=True, status='completed')
        session.require_current_draft()
        commit_measurement(project, dataset, updates, 'publish_training_annotations',
                           dict(annotation_id=session.id, tile_name=tile_name, objects=mapping),
                           staged=staged, target=filesystem_path(target))
    return summary
