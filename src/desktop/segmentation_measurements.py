"""Verified links from immutable measurement masks to native-grid segmentation feedback."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil

import cv2
import numpy as np

from src.partition_geometry import checked_imwrite, dataset_path
from .i18n import register_translations, tr
from .object_labels import _measurement, _load_document, object_key
from .object_merging import exact_objects
from .project import atomic_json


_BAD = 'The measurement feedback reference no longer matches its saved pixels or version.'
_TILE = 'Open a current native tile region with saved measurements first.'
_SPLIT = 'Review and publish all children of the split together, preserving the original foreground.'
register_translations({
    _BAD: 'Ссылка на исправление не совпадает с сохранёнными пикселями или версией измерения.',
    _TILE: 'Сначала откройте актуальную область native-тайла с сохранёнными измерениями.',
    _SPLIT: 'Проверьте и опубликуйте все части разделения вместе, сохранив исходную маску.',
}, hebrew={
    _BAD: 'הקישור לתיקון אינו תואם עוד לפיקסלים השמורים או לגרסת המדידה.',
    _TILE: 'יש לפתוח תחילה אזור עדכני של אריח מקורי עם מדידות שמורות.',
    _SPLIT: 'יש לבדוק ולפרסם יחד את כל החלקים המפוצלים ולשמור על מסכת המקור.',
})


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def archive_measurement_input(staged, *, correction=None, session=None):
    """Save the exact acquisition used by this action, in its immutable version."""
    folder = staged/'measurement_feedback'
    folder.mkdir()
    if correction is not None:
        height, width = correction['tile_shape']
        archive = dict(bounds=[0, 0, width, height], variant='active', decoding='opencv_grayscale')
        for key, source, digest in [('image', correction['path'], correction['input_hash']),
                                    ('validity', correction['validity_path'], correction['validity_hash'])]:
            destination = folder/(key+'.png')
            shutil.copyfile(source, destination)
            if file_sha256(destination) != digest:
                raise ValueError(tr(_BAD))
            archive[key] = dict(path=destination.relative_to(staged).as_posix(), sha256=digest)
    else:
        h, w = session.image.shape
        archive = dict(bounds=session.context.get('local_bounds', [0, 0, w, h]),
                       variant=session.context.get('pixel_source', 'active'), decoding='native')
        import tifffile
        for key, pixels in [('image', session.image), ('validity', session.valid), ('ignore', session.ignore)]:
            if key == 'image':
                destination = folder/'image.tif'
                tifffile.imwrite(destination, pixels, metadata={'axes':'YX'})
            else:
                destination = folder/(key+'.png')
                checked_imwrite(destination, pixels.astype(np.uint8)*255)
            archive[key] = dict(path=destination.relative_to(staged).as_posix(), sha256=file_sha256(destination))
    return archive


def _replay_input(folder, archive):
    if archive is None:
        return None
    import tifffile
    x0, y0, x1, y1 = archive['bounds']
    result = {key:archive[key] for key in ('bounds', 'variant', 'decoding')}
    for key in ('image', 'validity', 'ignore'):
        if key not in archive:
            continue
        path = dataset_path(folder, archive[key]['path'])
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != archive[key]['sha256']:
            raise ValueError(tr(_BAD))
        if key == 'image' and archive['decoding'] == 'native':
            from io import BytesIO
            pixels = tifffile.imread(BytesIO(raw))
        else:
            pixels = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
        if pixels is None or pixels.shape != (y1-y0, x1-x0):
            raise ValueError(tr(_BAD))
        result[key] = pixels if key == 'image' else pixels > 0
    return result


def _load_run(project, folder, signature, dataset_id):
    from .service import fingerprint
    folder = Path(folder).resolve()
    if (Path(project.workspace)/'measurements').resolve() not in folder.parents:
        raise ValueError(tr(_BAD))
    doc = json.loads((folder/'measurement_run.json').read_text(encoding='utf8'))
    if doc.get('dataset_id') != dataset_id or fingerprint(doc) != signature:
        raise ValueError(tr(_BAD))
    if doc.get('object_locations_sha256') and file_sha256(
            folder/'verification_masks'/'object_locations.json') != doc['object_locations_sha256']:
        raise ValueError(tr(_BAD))
    return doc


def _reference(project, dataset, identity, obj, labels, run):
    entry, row = obj['entry'], obj['row']
    ident, tile = int(row['Object_ID']), row['Tile_Name']
    trusted = bool(run.get('object_locations_sha256'))
    if trusted and entry.get('mask_sha256') and obj['mask_sha256'] != entry['mask_sha256']:
        raise ValueError(tr(_BAD))
    label = labels.get(object_key(tile, ident), {})
    source_class = row.get('Class_ID')
    try:
        source_class = int(source_class)
    except (TypeError, ValueError):
        source_class = source_class or None
    return dict(schema_version=1, dataset_id=dataset['id'], tile_name=tile, object_id=ident,
                version=Path(dataset['results_dir']).resolve().relative_to(Path(project.workspace).resolve()).as_posix(),
                csv=Path(dataset['last_csv']).name, measurement_signature=dataset['measurement_signature'],
                csv_sha256=identity['csv_sha256'], mask=entry['mask'], mask_sha256=obj['mask_sha256'],
                origin_xy=list(entry['origin_xy']), tile_shape=list(entry['tile_shape']),
                measurement_space=entry['measurement_space'], source_class_id=source_class,
                source_class_name=row.get('Class_Name'),
                manual_class_id=label.get('Manual_Class_ID'), class_reviewed=label.get('Reviewed') is True,
                mask_origin=entry.get('mask_origin', 'unknown') if trusted else 'unknown',
                starting_mask_origins=entry.get('starting_mask_origins', [entry.get('mask_origin','unknown')])
                                      if trusted else ['unknown'],
                input_image_sha256=entry.get('input_image_sha256') if trusted else None,
                input_validity_sha256=entry.get('input_validity_sha256') if trusted else None,
                input_region_fingerprint=entry.get('input_region_fingerprint') if trusted else None,
                sam_proposal=entry.get('sam_proposal') if trusted else None,
                input_variant=entry.get('input_variant', 'active' if entry.get('input_image_sha256') else None) if trusted else None,
                source_shape_reviewed=entry.get('shape_reviewed') if trusted else None,
                source_ambiguous_crossing=entry.get('ambiguous_crossing') if trusted else None)


def _verified_crop(project, ref):
    folder = dataset_path(project.workspace, ref['version'])
    doc = _load_run(project, folder, ref['measurement_signature'], ref['dataset_id'])
    csv = dataset_path(folder, ref['csv'])
    if csv.parent != folder or file_sha256(csv) != ref['csv_sha256']:
        raise ValueError(tr(_BAD))
    if doc.get('csv_sha256') and doc['csv_sha256'] != ref['csv_sha256']:
        raise ValueError(tr(_BAD))
    locations = json.loads((folder/'verification_masks'/'object_locations.json').read_text(encoding='utf8'))
    matches = [entry for entry in locations['objects'] if
               entry['object_id'] == ref['object_id'] and entry['tile_name'] == ref['tile_name']]
    if len(matches) != 1 or any(matches[0][key] != ref[key] for key in
                                ('mask', 'origin_xy', 'tile_shape', 'measurement_space')):
        raise ValueError(tr(_BAD))
    entry = matches[0]
    trusted = bool(doc.get('object_locations_sha256'))
    if (ref['mask_origin'] != (entry.get('mask_origin', 'unknown') if trusted else 'unknown')
            or ref.get('starting_mask_origins') != (
                entry.get('starting_mask_origins', [entry.get('mask_origin', 'unknown')]) if trusted else ['unknown'])
            or ref.get('input_variant') != (entry.get('input_variant', 'active' if entry.get('input_image_sha256') else None)
                                            if trusted else None)
            or any(ref.get(k) != (entry.get(k) if trusted else None) for k in
                   ('input_image_sha256', 'input_validity_sha256', 'input_region_fingerprint', 'sam_proposal'))
            or (trusted and entry.get('mask_sha256') not in (None,ref['mask_sha256']))):
        raise ValueError(tr(_BAD))
    data = dataset_path(folder/'verification_masks', ref['mask']).read_bytes()
    if hashlib.sha256(data).hexdigest() != ref['mask_sha256']:
        raise ValueError(tr(_BAD))
    pixels = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if (pixels is None or pixels.dtype != np.uint8 or pixels.ndim != 2
            or not np.isin(pixels, [0, 255]).all() or not pixels.any()):
        raise ValueError(tr(_BAD))
    return pixels != 0


def _in_region(mask, origin, bounds):
    """Return full native instance pixels only if the entire object fits the ROI."""
    yy, xx = np.nonzero(mask)
    x0, y0, x1, y1 = bounds
    xx, yy = xx+origin[0]-x0, yy+origin[1]-y0
    if xx.min()<0 or yy.min()<0 or xx.max()>=x1-x0 or yy.max()>=y1-y0:
        return None
    result = np.zeros((y1-y0, x1-x0), bool)
    result[yy, xx] = True
    return result


def _refs(obj):
    source = obj.get('provenance', {})
    refs = list(source.get('measurement_parents') or [])
    if source.get('measurement_feedback') and source['measurement_feedback'] not in refs:
        refs.append(source['measurement_feedback'])
    return refs


def publication_inputs(project, session, obj, dataset, current, prior_links):
    """An exact imported parent can be replaced while its measured pixels remain active."""
    tile = session.context['tile_name']
    attached = {ident:link['object_id'] for ident,link in prior_links.items()
                if link['tile_name'] == tile and link['object_id'] in current}
    if obj['id'] in attached:
        return {attached[obj['id']]}
    linked = {attached[i] for i in obj.get('parent_object_ids', []) if i in attached}
    result = linked.copy()
    for ref in _refs(obj):
        ident = ref['object_id']
        if ref['dataset_id'] != dataset['id'] or ref['tile_name'] != tile:
            raise ValueError(tr(_BAD))
        _verified_crop(project, ref)
        if linked and _linked_ancestor(project, dataset, linked, ref):
            continue
        active = current.get(ident)
        if (active is None or active['mask_sha256'] != ref['mask_sha256']
                or list(active['origin']) != ref['origin_xy']):
            raise ValueError(tr(_BAD))
        # Identical numeric IDs and even identical masks can be reused on a new
        # extraction. Only allow direct links or untouched objects in its descendants.
        _check_ancestry(project, dataset, ref)
        result.add(ident)
    return result


def _linked_ancestor(project, dataset, linked, ref):
    """A published annotation parent can already represent an earlier transferred measurement."""
    from .project_relocation import resolve_project_path
    ids = set(linked)
    signature, folder = dataset['measurement_signature'], dataset['results_dir']
    visited = set()
    while ids and signature != ref['measurement_signature']:
        if signature in visited:
            raise ValueError(tr(_BAD))
        visited.add(signature)
        run = _load_run(project, folder, signature, dataset['id'])
        parent, lineage = run.get('parent_measurement'), run.get('segmentation_lineage')
        if not parent or not lineage:
            return False
        if lineage['tile_name'] == ref['tile_name']:
            outputs, inputs = set(), set()
            for event in lineage['relations']:
                matches = ids & {item['object_id'] for item in event['outputs']}
                if matches:
                    outputs.update(matches)
                    inputs.update(item['object_id'] for item in event['inputs'])
            ids = (ids - outputs) | inputs
        signature = parent['measurement_signature']
        folder = resolve_project_path(project, parent['results_dir'])
    return signature == ref['measurement_signature'] and ref['object_id'] in ids


def _check_ancestry(project, dataset, ref):
    from .project_relocation import resolve_project_path
    signature, folder = dataset['measurement_signature'], dataset['results_dir']
    visited = set()
    while signature != ref['measurement_signature']:
        if signature in visited:
            raise ValueError(tr(_BAD))
        visited.add(signature)
        run = _load_run(project, folder, signature, dataset['id'])
        lineage = run.get('segmentation_lineage', {})
        parent = run.get('parent_measurement')
        if not parent or not lineage:
            raise ValueError(tr(_BAD))
        for event in lineage['relations']:
            if (lineage['tile_name'] == ref['tile_name'] and
                    any(p['object_id'] == ref['object_id'] for p in event['inputs'])):
                raise ValueError(tr(_BAD))
        signature = parent['measurement_signature']
        folder = resolve_project_path(project, parent['results_dir'])


def publication_relations(input_sets):
    """Represent direct object revision, split, merge and many-to-many replacement."""
    groups = []
    for output, source_ids in input_sets.items():
        inputs, outputs = set(source_ids), {output}
        for group in groups.copy():
            if inputs & group[0]:
                inputs.update(group[0])
                outputs.update(group[1])
                groups.remove(group)
        groups.append((inputs, outputs))
    relations = []
    for inputs, outputs in groups:
        if not inputs:
            kind = 'published_annotation'
        elif len(outputs) == len(inputs) == 1:
            kind = 'revision'
        elif len(outputs) == 1:
            kind = 'merge'
        elif len(inputs) == 1:
            kind = 'split'
        else:
            kind = 'many_to_many'
        relations.append((kind, sorted(inputs), sorted(outputs)))
    return relations


def annotation_origin(session, obj):
    from .sam_backend import SAM_PROFILES
    source = obj['provenance']
    if _refs(obj):
        return 'measurement_import'
    if source.get('origin') == 'manual':
        return 'manual_annotation'
    if source.get('origin') == 'model':
        proposal = session.feedback.generated.get(obj.get('proposal_id'), {})
        attempt = session.feedback.by_id.get(proposal.get('attempt_id'), {})
        model = attempt.get('provenance', {})
        digest = model.get('checkpoint_sha256')
        if (model.get('profile') in SAM_PROFILES and model.get('backend') == SAM_PROFILES[model['profile']]['backend']
                and isinstance(digest, str) and len(digest) == 64 and all(c in '0123456789abcdef' for c in digest)
                and attempt['image_fingerprint'] == session.image_fingerprint):
            return 'sam_assisted_annotation'
    return 'imported' if source.get('origin') in ('import', 'tile_pair') else 'unknown'


def archive_sam_proposal(staged, session, obj):
    """Keep confirmed generation metadata and the mask originally returned on this native ROI."""
    from .segmentation_feedback import ContentStore
    source = session.feedback_for_object(obj['id'])
    store = ContentStore(staged/'verification_masks'/'_proposal_masks')
    key = store.put_mask(source['p0'])
    info = {field:source[field] for field in ('proposal_id', 'request_id', 'request_key', 'result_index',
                                              'score', 'mode', 'parameters', 'provenance')}
    info.update(mask_key=key, image_fingerprint=source['input_fingerprint'])
    return info


def publication_batches(session, selected):
    """Verified split siblings may touch each other while preserving exact native foreground."""
    batches, events = [], {}
    by_id = {o['id']:o for o in selected}
    for obj in selected:
        event_id = obj.get('replacement_event_id')
        event = session.feedback.by_id.get(event_id) if event_id else None
        if event_id and (not event or obj['id'] not in event['children']):
            raise ValueError(tr(_BAD))
        if event and event['kind'] == 'split':
            if event_id in events:
                continue
            ids = event['children']
            if not set(ids) <= by_id.keys():
                raise ValueError(tr(_SPLIT))
            union = np.zeros(session.image.shape, bool)
            for ident in ids:
                mask = by_id[ident]['mask']
                if np.any(union & mask) or by_id[ident].get('ambiguous_crossing'):
                    raise ValueError(tr(_SPLIT))
                union |= mask
            parent = session.feedback.read_mask(event['parent_masks'][0], session.image.shape)
            if not np.array_equal(union, parent):
                raise ValueError(tr(_SPLIT))
            batches.append(ids)
        else:
            batches.append([obj['id']])
        if event:
            events[event_id] = deepcopy(event)
    return batches, list(events.values())


def record_lineage(project, dataset, staged, run, tile, parent_objects, parent_labels,
                   parent_identity, links, new_metadata, csv_name):
    """Bind exact inputs and outputs into the new signed immutable measurement run."""
    parent_run = (_load_run(project, dataset['results_dir'], dataset['measurement_signature'], dataset['id'])
                  if parent_identity else None)
    if parent_run and parent_run.get('csv_sha256') not in (None, parent_identity['csv_sha256']):
        raise ValueError(tr(_BAD))
    parents = {int(obj['row']['Object_ID']):obj for obj in parent_objects}
    path = staged/'verification_masks'/'object_locations.json'
    manifest = json.loads(path.read_text(encoding='utf8'))
    if parent_run and not parent_run.get('object_locations_sha256'):
        # A new signature cannot retrospectively authenticate old model or review metadata.
        for entry in manifest['objects']:
            for field in ('mask_origin', 'starting_mask_origins', 'sam_proposal', 'input_image_sha256',
                          'input_validity_sha256', 'input_region_fingerprint', 'input_variant', 'mask_sha256',
                          'shape_reviewed', 'ambiguous_crossing', 'manual_class_id'):
                entry.pop(field, None)
    entries = {e['object_id']:e for e in manifest['objects'] if e['tile_name'] == tile}
    events = []
    for kind, input_ids, output_ids in links:
        before = [_reference(project, dataset, parent_identity, parents[i], parent_labels, parent_run) for i in input_ids]
        after = []
        for ident in output_ids:
            entry = entries[ident]
            entry.update(new_metadata[ident])
            if kind == 'revision' and len(before) == 1 and not entry.get('sam_proposal') and before[0].get('sam_proposal'):
                entry['sam_proposal'] = before[0]['sam_proposal']
            entry['starting_mask_origins'] = sorted({origin for item in before
                                            for origin in item['starting_mask_origins']}) or [entry['mask_origin']]
            entry['mask_sha256'] = file_sha256(dataset_path(staged/'verification_masks', entry['mask']))
            after.append(dict(object_id=ident, mask=entry['mask'], mask_sha256=entry['mask_sha256'],
                              origin_xy=entry['origin_xy'], tile_shape=entry['tile_shape'],
                              shape_reviewed=entry['shape_reviewed'], ambiguous_crossing=entry['ambiguous_crossing'],
                              manual_class_id=entry.get('manual_class_id'), mask_origin=entry['mask_origin']))
        events.append(dict(relation=kind, inputs=before, outputs=after))
    atomic_json(path, manifest)
    run.update(segmentation_lineage=dict(schema_version=1, tile_name=tile, relations=events),
               object_locations_sha256=file_sha256(path), csv_sha256=file_sha256(staged/csv_name))


def import_measurement_masks(project, session):
    """Transfer whole current measured instances to an open tile ROI for explicit review."""
    from . import service
    from .training_annotations import image_fingerprint
    from .training_editor import read_annotation_region
    context = session.context if session is not None else {}
    target = context.get('target', {})
    if target.get('kind') != 'tile':
        raise ValueError(tr(_TILE))
    dataset = project.get_dataset(target['id'])
    if not service.results_are_current(dataset):
        raise ValueError(tr(_TILE))
    bounds = context['local_bounds']
    pixels, valid, current = read_annotation_region(project, target, context['channel'], context['plane'], bounds)
    if image_fingerprint(pixels, valid, current) != session.image_fingerprint:
        raise ValueError(tr(_BAD))
    folder, _, _, rows, indexed, identity = _measurement(dataset, fresh=True)
    run = _load_run(project, folder, dataset['measurement_signature'], dataset['id'])
    if run.get('csv_sha256') not in (None, identity['csv_sha256']):
        raise ValueError(tr(_BAD))
    labels = _load_document(folder, indexed, identity)['labels']
    tile = context['tile_name']
    held = {(ref['measurement_signature'], ref['object_id']) for obj in session.objects.values()
            for ref in _refs(obj) if ref['tile_name']==tile and ref['dataset_id']==dataset['id']}
    existing, skipped, items = 0, 0, []
    for obj in exact_objects(dataset, tile, rows):
        ref = _reference(project, dataset, identity, obj, labels, run)
        if (ref['measurement_signature'], ref['object_id']) in held:
            existing += 1
            continue
        mask = _in_region(obj['mask'], obj['origin'], bounds)
        if ref['measurement_space'] != 'source_pixels' or mask is None or np.any(mask & (~session.valid | session.ignore)):
            skipped += 1
            continue
        source = dict(origin='measurement', measurement_feedback=ref,
                      transferred_to_variant=context.get('pixel_source','active'))
        items.append(dict(mask=mask, provenance=source, class_id=ref['manual_class_id'],
                          ambiguous_crossing=ref['source_ambiguous_crossing'] is True))
    ids = session.import_measured_objects(items) if items else []
    return dict(imported=len(ids), existing=existing, skipped=skipped, object_ids=ids)


def get_measurement_baseline(project, session, obj):
    """Recover the transferred starting mask, with no claim it was a SAM prediction."""
    refs = _refs(obj)
    if not refs:
        return None
    context = session.context
    items = []
    for ref in refs:
        if (ref['dataset_id'] != context.get('dataset_id') or ref['tile_name'] != context.get('tile_name')
                or ref['measurement_space'] != 'source_pixels'):
            raise ValueError(tr(_BAD))
        mask = _in_region(_verified_crop(project, ref), ref['origin_xy'], context['local_bounds'])
        if mask is None or np.any(mask & ~session.valid):
            raise ValueError(tr(_BAD))
        items.append(mask)
    cross_variant = any(r.get('input_variant') != context.get('pixel_source','active') for r in refs)
    comparable = (not cross_variant and len(refs)==1 and
                  (refs[0].get('input_region_fingerprint') == session.image_fingerprint
                   or refs[0].get('input_image_sha256') and refs[0].get('input_validity_sha256')
                   and file_sha256(context['image_path']) == refs[0]['input_image_sha256']
                   and file_sha256(context['validity_path']) == refs[0]['input_validity_sha256']))
    result = dict(baseline_kind='measurement_mask' if comparable else None, before_mask=items[0] if comparable else None,
                origin=refs[0]['mask_origin'] if len(refs)==1 else 'multiple_sources',
                input_masks=refs, cross_variant=cross_variant, measurement_signature=refs[0]['measurement_signature'])
    proposal = refs[0].get('sam_proposal') if len(refs) == 1 else None
    if proposal and not cross_variant and proposal['image_fingerprint'] == session.image_fingerprint:
        from .segmentation_feedback import ContentStore
        folder = dataset_path(project.workspace, refs[0]['version'])
        store = ContentStore(folder/'verification_masks'/'_proposal_masks')
        result['sam_p0'] = store.read_mask(proposal['mask_key'], session.image.shape)
        result['sam_proposal'] = deepcopy(proposal)
    return result


def replay_measurement_feedback(project, dataset_id, *, version=None, signature=None):
    """Read native before/after crops from an active or explicitly named immutable measurement.

    A group may have many inputs or outputs. A deletion has no target and
    records no background coverage. No operation implicitly certifies training.
    """
    dataset = project.get_dataset(dataset_id)
    folder = dataset_path(project.workspace, version) if version is not None else Path(dataset['results_dir'])
    sig = signature if version is not None else dataset['measurement_signature']
    run = _load_run(project, folder, sig, dataset_id)
    lineage = run.get('segmentation_lineage')
    if lineage is None:
        # Legacy correction records are useful when their saved parent input
        # hashes can be verified; explicitly distinguish newly observed outputs.
        return _legacy_replay(project, dataset, folder, sig, run)
    if lineage.get('schema_version') != 1:
        raise ValueError(tr(_BAD))
    tile = lineage['tile_name']
    csv_path = folder/Path(run['summary']['csv_path']).name
    view = dict(dataset, results_dir=str(folder), last_csv=str(csv_path), measurement_signature=sig)
    _, _, _, rows, indexed, identity = _measurement(view, fresh=True)
    if identity['csv_sha256'] != run['csv_sha256']:
        raise ValueError(tr(_BAD))
    labels = _load_document(folder, indexed, identity)['labels']
    objects = {int(o['row']['Object_ID']):o for o in exact_objects(view, tile, rows)}
    native_input = _replay_input(folder, lineage.get('native_input'))
    events = []
    for event in lineage['relations']:
        inputs = [dict(reference=ref, mask=_verified_crop(project, ref)) for ref in event['inputs']]
        outputs = []
        for after in event['outputs']:
            obj = objects[after['object_id']]
            ref = _reference(project, view, identity, obj, labels, run)
            if any(ref[k] != after[k] for k in ('mask_sha256','mask','origin_xy','tile_shape')):
                raise ValueError(tr(_BAD))
            outputs.append(dict(reference=ref, mask=obj['mask'], review_at_publication=after))
        events.append(dict(relation=event['relation'], inputs=inputs, outputs=outputs, tile_name=tile, native_input=native_input,
                           measurement_signature=sig, evidence='publication_hashes', complete=False))
    return events


def _legacy_replay(project, dataset, folder, sig, run):
    from .project_relocation import resolve_project_path
    parent, operation = run.get('parent_measurement'), run.get('merge')
    if not parent or not operation or run.get('operation') not in (
            'merge_objects', 'correct_objects', 'add_object', 'delete_objects'):
        return []
    if 'source_csv_sha256' not in operation or 'input_masks' not in operation:
        return []
    tile = operation['tile_name']
    old = dict(dataset, **parent)
    old.update(results_dir=resolve_project_path(project, parent['results_dir']),
               last_csv=resolve_project_path(project, parent['last_csv']))
    old_run = _load_run(project, old['results_dir'], old['measurement_signature'], dataset['id'])
    old_folder, _, _, old_rows, old_index, old_identity = _measurement(old, fresh=True)
    if old_identity['csv_sha256'] != operation['source_csv_sha256']:
        raise ValueError(tr(_BAD))
    old_labels = _load_document(old_folder, old_index, old_identity)['labels']
    orig = {int(o['row']['Object_ID']):o for o in exact_objects(old,tile,old_rows)}
    recorded = {}
    for item in operation['input_masks']:
        obj = orig[item['object_id']]
        if obj['mask_sha256'] != item['sha256']:
            raise ValueError(tr(_BAD))
        ref = _reference(project, old, old_identity, obj, old_labels, old_run)
        recorded[item['object_id']] = dict(reference=ref, mask=obj['mask'])
    csv_path = folder/Path(run['summary']['csv_path']).name
    view = dict(dataset, results_dir=str(folder), last_csv=str(csv_path), measurement_signature=sig)
    _, _, _, rows, index, identity = _measurement(view, fresh=True)
    # Historical class labels can have been updated since publication.
    labels = _load_document(folder, index, identity)['labels']
    now = {int(o['row']['Object_ID']):o for o in exact_objects(view,tile,rows)}
    if operation.get('method') == 'separate_mask_edits':
        groups = [('revision',[n],[n]) for n in operation['changed_object_ids']]
    else:
        after_id = operation.get('object_id')
        kind = ('deleted' if run['operation']=='delete_objects' else 'manual_addition' if not recorded
                else 'merge' if len(recorded)>1 else 'revision')
        groups = [(kind, list(recorded), [after_id] if after_id is not None else [])]
    events = []
    for kind, before, after in groups:
        outputs = [dict(reference=_reference(project, view, identity, now[i], labels, run),
                        mask=now[i]['mask'], review_at_publication=None) for i in after]
        events.append(dict(relation=kind, inputs=[recorded[i] for i in before], outputs=outputs, tile_name=tile, native_input=None,
                           measurement_signature=sig, evidence='legacy_input_hashes_output_captured_on_read', complete=False))
    return events


def commit_measurement(project, dataset, updates, action, details, *, staged=None, target=None):
    """Commit the new immutable folder and project pointer together, or restore both."""
    from .segmentation_lock import OperationLock
    with OperationLock(Path(project.workspace)/'measurements'/'.publication.lock'):
        saved = json.loads(Path(project.path).read_text(encoding='utf8'))
        latest = next((d for d in saved['datasets'] if d['id'] == dataset['id']), None)
        if latest is None or latest.get('measurement_signature') != dataset.get('measurement_signature'):
            raise ValueError(tr('Measurements changed. Reload the tile before merging.'))
        _publish_pointer(project, dataset, updates, action, details, staged, target)


def _publish_pointer(project, dataset, updates, action, details, staged, target):
    old, history_length = deepcopy(dataset), len(project.history)
    if staged is not None:
        staged.rename(target)
    try:
        dataset.update(updates)
        project.add_history(action, dataset_id=dataset['id'], **details)
    except Exception:
        # JSON is authoritative even if an auxiliary operation later failed.
        try:
            saved = json.loads(Path(project.path).read_text(encoding='utf8'))
        except (OSError, ValueError):
            saved = {'datasets': []}
        if any(item.get('id') == dataset['id'] and item.get('measurement_signature') == updates['measurement_signature']
               for item in saved['datasets']):
            return
        dataset.clear()
        dataset.update(old)
        del project.history[history_length:]
        if staged is not None:
            target.rename(staged)
        raise
