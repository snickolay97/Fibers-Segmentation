"""Immutable, native-grid single-instance supervision for interactive segmentation."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import chain
import json
import os
from pathlib import Path
import tempfile

import numpy as np
from src.default_settings import SEGMENTATION_TRAINING_DEFAULTS
from .storage_names import filesystem_path


FORMAT = 'solodata-interactive-instances-v1'
PROMPTS = ('One seeded simulated positive in reviewed Y (in certified P0 for a false positive), '
           'then one known negative, preferentially in a reviewed split sibling. XY is native region-local.')


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                             allow_nan=False).encode('utf8')).hexdigest()


def _file_hash(path, check=None):
    digest = sha256()
    with path.open('rb') as data:
        for block in iter(lambda: data.read(4*1024*1024), b''):
            if check is not None: check()
            digest.update(block)
    return digest.hexdigest()


def _sample_path(directory, record):
    root = filesystem_path(directory).resolve()
    path = (root / record['path']).resolve()
    if path.parent != root / 'samples' or path.name != record['id'] + '.npz':
        raise ValueError('Invalid snapshot sample path.')
    return path


def load_snapshot_manifest(directory):
    """Verify the frozen index without reading each sample's tensor bundle."""
    doc = json.loads((filesystem_path(directory) / 'manifest.json').read_bytes())
    if (not isinstance(doc,dict) or doc.get('format') != FORMAT or type(doc.get('schema_version')) is not int
            or doc['schema_version'] != 1 or not isinstance(doc.get('samples'),list)
            or not isinstance(doc.get('groups'),list) or not isinstance(doc.get('test_lockbox'),dict)
            or doc.get('dataset_sha256') != _digest({k:v for k,v in doc.items() if k != 'dataset_sha256'})):
        raise ValueError('Snapshot manifest verification failed.')
    from .synthetic_training import validate_frozen
    try:
        validate_frozen(doc)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError('Snapshot manifest verification failed.') from error
    return doc


def load_snapshot(directory):
    """Verify the manifest and each archived tensor bundle without importing the desktop application."""
    doc = load_snapshot_manifest(directory)
    ids = set()
    for record in doc['samples']:
        if record['id'] in ids or _file_hash(_sample_path(directory, record)) != record['sha256']:
            raise ValueError('Duplicate or changed snapshot sample.')
        ids.add(record['id'])
        shared = record.get('shared')
        if shared and shared['id'] not in ids:
            if _file_hash(_sample_path(directory, shared)) != shared['sha256']:
                raise ValueError('Duplicate or changed snapshot sample.')
            ids.add(shared['id'])
    return doc


def _load_arrays(directory, record):
    path = _sample_path(directory, record)
    # Read and authenticate the same bytes that are decoded, including on resumed runs.
    from io import BytesIO
    blob = path.read_bytes()
    if sha256(blob).hexdigest() != record['sha256']:
        raise ValueError('Snapshot sample checksum mismatch.')
    with np.load(BytesIO(blob), allow_pickle=False) as data:
        return {key:data[key] for key in data.files}


def load_sample(directory, record):
    arrays = _load_arrays(directory, record)
    if 'shared' in record:
        if record.get('synthetic') is not True or record['split'] != 'train' or set(arrays) != {'target'}:
            raise ValueError('Invalid native segmentation supervision.')
        common = _load_arrays(directory, record['shared'])
        if set(common) != {'image','known','valid','ignore'}:
            raise ValueError('Invalid native segmentation supervision.')
        arrays.update(common)
    if not {'image','target','known','valid','ignore'}.issubset(arrays):
        raise ValueError('Snapshot sample is missing native image, target, known, validity or ignore arrays. Rebuild the snapshot.')
    image = arrays['image']
    if (image.ndim != 2 or image.dtype not in (np.uint8, np.uint16)
            or any(a.dtype != np.bool_ or a.shape != image.shape for k,a in arrays.items() if k != 'image')
            or np.any(arrays['known'] & (~arrays['valid'] | arrays['ignore']))
            or np.any(arrays['target'] & ~arrays['known']) or not np.any(arrays['known'] & ~arrays['target'])):
        raise ValueError('Invalid native segmentation supervision.')
    target, known = arrays['target'], arrays['known']
    positive = target if target.any() else arrays.get('baseline')
    points = record['points']
    if positive is None or not isinstance(points,list) or not points:
        raise ValueError('Missing usable simulated positive prompt.')
    labels=[]
    h,w=image.shape
    for point in points:
        if not isinstance(point,list) or len(point)!=3 or not all(type(v) is int for v in point):
            raise ValueError('Invalid native point prompt.')
        x,y,label=point
        if (not (0<=x<w and 0<=y<h) or label not in (0,1) or not known[y,x]
                or (label==1 and not positive[y,x]) or (label==0 and target[y,x])):
            raise ValueError('Prompt disagrees with verified native supervision.')
        labels.append(label)
    if labels not in ([1],[1,0]) or len({(p[0],p[1]) for p in points})!=len(points):
        raise ValueError('Unexpected replay sequence.')
    return arrays


def _prompts(target, known, p0, sibling, ident, seed):
    rng = np.random.default_rng(int(_digest([seed,ident])[:16], 16))
    positive = target if target.any() else p0 & known
    def point(mask):
        indices = np.flatnonzero(mask)
        y, x = divmod(int(indices[rng.integers(indices.size)]), target.shape[1])
        return [x, y]
    xy = point(positive)
    negative = sibling.copy() if sibling is not None and sibling.any() else known & ~target
    negative[xy[1], xy[0]] = False
    return [[*xy,1], [*point(negative),0]] if negative.any() else [[*xy,1]]


def _payloads(project, session, skip):
    objects = session.objects
    valid = session.valid & ~session.ignore
    reviewed = {i:o for i,o in objects.items() if o.get('shape_reviewed',o.get('reviewed',False))
                and not o.get('ambiguous_crossing',False)}
    ambiguous = np.zeros(valid.shape,bool)
    union = np.zeros(valid.shape,bool)
    for i,obj in objects.items():
        if i in reviewed:
            ambiguous |= union & obj['mask']
            union |= obj['mask']
        else:
            ambiguous |= obj['mask']
            skip('ambiguous_crossing' if obj.get('ambiguous_crossing') else 'unreviewed_shape', object_id=i)
    allowed = valid & ~ambiguous
    complete = getattr(session, 'shape_complete', session.complete)
    known = allowed if complete else allowed & union
    for i,obj in reviewed.items():
        target = obj['mask']
        if not target.any() or (target & ~allowed).any():
            skip('conflicting_or_invalid_ownership', object_id=i)
            continue
        if not np.any(known & ~target):
            skip('no_known_negative', object_id=i)
            continue
        feedback = session.feedback_for_object(i) if hasattr(session,'feedback_for_object') else {}
        p0 = feedback.get('p0')
        arrays = dict(image=session.image, target=target, known=known)
        if p0 is not None:
            arrays['baseline'] = p0
        meta = {k:feedback[k] for k in ('revision_id','proposal_id','request_id','request_key','feedback_id',
                'mode','score','parameters','result_index','disposition','provenance','split_lineage',
                'parent_object_ids','parent_proposal_ids','recorded_edit_effort') if feedback.get(k) is not None}
        meta.update(object_id=i, class_id=obj.get('class_id'), class_reviewed=bool(obj.get('reviewed')),
                    baseline_kind='sam_proposal' if p0 is not None else None,
                    marked_missed_object=bool(obj.get('missed_object')))
        operation = session.feedback.by_id.get(obj.get('replacement_event_id'), {})
        if operation.get('kind') in ('split', 'merge'):
            meta['recorded_replacement'] = dict(kind=operation['kind'], event_id=operation['id'])
        if p0 is not None:
            meta['baseline_provenance'] = {k:feedback[k] for k in ('proposal_id','request_id','request_key',
                'score','mode','parameters','result_index','provenance') if feedback.get(k) is not None}
        provenance = obj.get('provenance',{})
        if provenance.get('measurement_feedback') or provenance.get('measurement_parents'):
            from .segmentation_measurements import get_measurement_baseline
            try:
                measured = get_measurement_baseline(project,session,obj)
            except (OSError, ValueError, KeyError) as error:
                skip('measurement_link_unverified', object_id=i, detail=str(error))
                continue
            if measured:
                meta['measurement'] = {k:measured[k] for k in
                    ('baseline_kind','origin','measurement_signature','cross_variant','input_masks') if k in measured}
                if measured.get('before_mask') is not None:
                    arrays['measurement_before'] = measured['before_mask']
                if p0 is None and measured.get('sam_p0') is not None and measured.get('sam_proposal'):
                    arrays['baseline'] = measured['sam_p0']
                    meta['baseline_kind'] = 'sam_proposal'
                    meta['baseline_provenance'] = measured['sam_proposal']
        line = feedback.get('split_lineage') or {}
        siblings = [j for j in line.get('children',[]) if j != i and j in reviewed]
        if siblings:
            sibling = np.zeros(target.shape,bool)
            for j in siblings:
                sibling |= reviewed[j]['mask']
            arrays['sibling'] = sibling & known & ~target
            meta['reviewed_sibling_ids'] = siblings
        if feedback.get('parent_p0') is not None:
            arrays['parent_baseline'] = feedback['parent_p0']
        yield arrays, meta
    for f in session.false_positive_feedback() if hasattr(session,'false_positive_feedback') else ():
        p0 = f.get('p0')
        if f.get('coverage') is None or p0 is None or f.get('ambiguous_crossing'):
            skip('uncertified_false_positive')
            continue
        coverage = f['coverage'] & allowed & ~union
        if not (coverage & p0).any():
            skip('no_known_false_positive')
            continue
        meta = {k:f[k] for k in ('revision_id','proposal_id','request_id','request_key','feedback_id','mode',
                                  'score','parameters','result_index','disposition','provenance','recorded_edit_effort')
                if f.get(k) is not None}
        meta.update(object_id=None, class_id=None, class_reviewed=False, baseline_kind='sam_proposal')
        meta['baseline_provenance'] = {k:meta[k] for k in ('proposal_id','request_id','request_key',
            'score','mode','parameters','result_index','provenance') if k in meta}
        yield dict(image=session.image, target=np.zeros(coverage.shape,bool), known=coverage, baseline=p0), meta


def _overlap(bounds, valid, previous):
    x,y,x1,y1 = bounds
    for old_region, (ox,oy,ox1,oy1), packed in previous:
        a,b,c,d = max(x,ox), max(y,oy), min(x1,ox1), min(y1,oy1)
        if c<=a or d<=b:
            continue
        old = np.unpackbits(packed, axis=1, count=ox1-ox).view(bool)
        if np.any(valid[b-y:d-y,a-x:c-x] & old[b-oy:d-oy,a-ox:c-ox]):
            return old_region
    return None


def _previous(project):
    base = filesystem_path(project.workspace)/'models'/'segmentation'/'Snapshots'
    for folder in sorted(base.glob('Snapshot_*')):
        if folder.is_dir() and (folder/'manifest.json').is_file():
            yield load_snapshot_manifest(folder)


def _split(project, samples, regions, seed, demo):
    """Pin source/experiment equivalence classes across published snapshot cycles."""
    from .segmentation_groups import GroupConnections
    connections = GroupConnections()
    for r in regions:
        connections.connect(r['aliases'])
    old_groups, demo_regions, demo_history = [], {}, []
    retired, retired_aliases = set(), set()
    for record in (filesystem_path(project.workspace)/'models'/'segmentation'/'Lockbox').glob('Final_*/consumed.json'):
        consumed = json.loads(record.read_bytes())
        retired.update(consumed['groups'])
        retired_aliases.update(consumed.get('aliases',[]))
    for prior in _previous(project):
        for g in prior['groups']:
            connections.connect(g['aliases'])
            if g['split'] in ('train','validation','test','demo','retired_test'):
                old_groups.append(g)
        if prior['split_mode'] == 'within_source_demo':
            demo_regions.update((s['region_id'],s['split']) for s in prior['samples'])
            for r in prior['regions']:
                c = r['context']
                demo_history.append((r['source_sha256'],c['channel'],c['plane'],c['bounds'],demo_regions[r['id']]))
    buckets = defaultdict(list)
    components = connections.components()
    for r in regions:
        buckets[connections.root(r['aliases'][0])].append(r)
    groups = []
    by_region = {}
    occupied = Counter()
    for component, members in sorted(buckets.items()):
        historical = [g for g in old_groups if connections.root(g['aliases'][0]) == component]
        pins = {{'demo':'train','retired_test':'test'}.get(g['split'],g['split']) for g in historical}
        if len(pins)>1:
            raise ValueError('Previously held-out and training groups now share a source or experiment.')
        aliases = sorted(components[component])
        historical_ids = sorted({g['id'] for g in historical})
        if len(historical_ids)>1:
            raise ValueError('Two previously separate experimental groups now share identity. Resolve grouping before reuse.')
        ident = historical_ids[0] if historical_ids else 'group_'+_digest(aliases)[:24]
        split = next(iter(pins), None)
        if ident in retired or retired_aliases.intersection(aliases) or any(g['split']=='retired_test' for g in historical):
            if split not in ('test',None):
                raise ValueError('A consumed final test group is also assigned to training or validation.')
            split='retired_test'
        if split: occupied[split] += 1
        g = dict(id=ident, aliases=aliases, split=split,
                 source_ids=[k.removeprefix('source:') for k in aliases if k.startswith('source:')],
                 experiment_ids=sorted({key.removeprefix('experiment:') for r in members
                                        for key in r['aliases'] if key.startswith('experiment:')}))
        groups.append(g)
        for r in members: by_region[r['id']] = g
    mode = 'insufficient'
    free = sorted((g for g in groups if g['split'] is None), key=lambda g:_digest([seed,g['id']]))
    if len(groups)>=3:
        # Fill missing roles first, then approximate 60/20/20 with whole independent groups.
        for role in ('validation','test','train'):
            if not occupied[role] and free:
                free.pop()['split'] = role
                occupied[role] += 1
        weights = {'train':.6, 'validation':.2, 'test':.2}
        for g in free:
            role = min(weights,key=lambda k:occupied[k]/weights[k])
            g['split']=role
            occupied[role]+=1
        if all(occupied[k] for k in weights): mode='source_holdout'
        elif occupied['retired_test'] and occupied['train'] and occupied['validation']:
            mode='source_validation_only'
    elif demo and len(regions)>=2 and not any(g['split'] in ('validation','test','retired_test') for g in groups):
        mode = 'within_source_demo'
        ids = sorted([r['id'] for r in regions],key=lambda i:_digest([seed,i]))
        current = {}
        for r in regions:
            c=r['context']
            x,y,x1,y1=c['bounds']
            pins = {role for binary,ch,plane,(a,b,a1,b1),role in demo_history
                    if binary==r['source_sha256'] and (ch,plane)==(c['channel'],c['plane'])
                    and max(a,x)<min(a1,x1) and max(b,y)<min(b1,y1)}
            if len(pins)>1:
                raise ValueError('A new region overlaps both sides of an earlier within-source demonstration.')
            if pins:
                current[r['id']] = pins.pop()
        for i in ids:
            if i not in current:
                current[i]='validation' if 'validation' not in current.values() else 'train'
        if len(set(current.values()))<2: mode='insufficient'
        else:
            demo_regions = current
            for g in groups: g['split']='demo'
    for row in samples:
        g = by_region[row['region_id']]
        row['group'] = g['id']
        row['split'] = demo_regions[row['region_id']] if mode=='within_source_demo' else (g['split'] or 'unassigned')
    for g in groups:
        g['split'] = g['split'] or 'unassigned'
    return mode, sorted(groups,key=lambda g:g['id'])


def _compile(project, staged, seed, demo, progress, cancelled, synthetic_generation=None, synthetic_percent=None):
    from .service import _check_cancel
    from .training_annotations import reopen_active
    from .training_dataset_export import _catalog, _latest
    from .training_versions import require_recorded_heads
    from .segmentation_groups import SourceGroups

    if type(seed) is not int or not 0<=seed<2**32 or type(demo) is not bool:
        raise ValueError('Expected a 32-bit unsigned seed and an explicit boolean demonstration option.')
    workspace = filesystem_path(project.workspace).resolve()
    source_groups = SourceGroups(project, cancelled)
    grouping = source_groups.grouping
    entries = _catalog(workspace)
    require_recorded_heads(project)
    selected = _latest(project, entries, cancelled)
    def priority(version):
        doc = json.loads((version/'annotation.json').read_bytes())
        return doc.get('shape_complete',doc.get('complete')) is True, doc['time'], str(version)
    selected.sort(key=priority,reverse=True)
    exclusions, regions, samples = [], [], []
    counts = Counter(saved_versions=len(entries), latest_regions=len(selected),
                     superseded_versions=len(entries)-len(selected))
    occupancy = defaultdict(list)
    source_aliases = defaultdict(set)
    for index, version in enumerate(selected):
        _check_cancel(cancelled)
        if progress: progress(index, len(selected))
        version_name = version.relative_to(workspace).as_posix()
        def skip(reason, *, saved_version=version_name, **detail):
            exclusions.append(dict(reason=reason, saved_version=saved_version, **detail))
        try:
            session = reopen_active(project, version)
        except (OSError, ValueError, KeyError, StopIteration) as e:
            skip('unavailable_or_stale', detail=str(e))
            continue
        c = session.context
        source = c.get('source_id')
        counts['current_reviewed_shapes'] += sum(bool(o.get('shape_reviewed',o.get('reviewed')))
                                                 and not o.get('ambiguous_crossing') for o in session.objects.values())
        if getattr(session,'shape_complete',session.complete):
            counts['current_complete_regions'] += 1
        if c.get('contains_synthetic_signal'):
            skip('synthetic_intensities')
            continue
        if not source or c.get('source_identity',{}).get('requires_group_confirmation'):
            skip('unresolved_source_group')
            continue
        payloads = _payloads(project,session,skip)
        first = next(payloads,None)
        if first is None:
            skip('no_eligible_instance')
            continue
        try:
            binary, linked_experiments = source_groups.identify(c)
        except (OSError, ValueError) as e:
            skip('unresolved_source_group', detail=str(e))
            continue
        if not binary:
            skip('unresolved_source_group')
            continue
        experiments = source_groups.experiments(c)
        experiment = experiments[0] if len(experiments)==1 else None
        experiment_status = 'recorded' if len(experiments)==1 else 'conflicting' if experiments else 'unknown'
        source_aliases[binary].update([f'source:{source}', f'tiff-sha256:{binary}'])
        source_aliases[binary].update('experiment:'+value for value in linked_experiments)
        bounds = list(c['bounds'])
        coordinate = [binary, c.get('channel',0), c.get('plane',0)]
        valid_bytes = np.packbits(session.valid,axis=1)
        rid = 'region_'+_digest([coordinate,bounds,sha256(valid_bytes.tobytes()).hexdigest()])[:24]
        old = _overlap(bounds, session.valid, occupancy[tuple(coordinate)])
        if old is not None:
            skip('overlapping_native_view', retained_region=old, bounds=bounds)
            continue
        region_known = np.zeros(session.valid.shape,bool)
        for tensors, meta in chain([first],payloads):
            tensors.update(valid=session.valid, ignore=session.ignore)
            id_parts = [rid,meta['object_id'] or meta.get('feedback_id') or meta.get('proposal_id')]
            ident = 'sample_'+_digest(id_parts)[:32]
            known, target = tensors['known'], tensors['target']
            points = _prompts(target,known,tensors.get('baseline'),tensors.get('sibling'),ident,seed)
            variant = c.get('pixel_source','original' if c['target']['kind']=='source' else 'active')
            rec = dict(id=ident, region_id=rid, path=f'samples/{ident}.npz', points=points,
                       source_id=source, experiment_id=experiment, experiment_ids=experiments,
                       experiment_status=experiment_status,pixel_variant=variant, bounds=bounds,
                       known_pixels=int(known.sum()), target_pixels=int(target.sum()),
                       supervision='full_region' if getattr(session,'shape_complete',session.complete)
                       else 'reviewed_pixels_only', **meta)
            if 'baseline' in tensors:
                p0 = tensors['baseline']
                added = int((known & target & ~p0).sum())
                removed = int((known & ~target & p0).sum())
                intersection = int((known & target & p0).sum())
                union = intersection+added+removed
                rec['review_delta'] = dict(added_pixels=added,removed_pixels=removed,
                                           p0_iou_with_target=intersection/union if union else 1.)
            if staged is not None:
                destination = staged / rec['path']
                with destination.open('xb') as data:
                    np.savez_compressed(data, **tensors)
                rec['sha256'] = _file_hash(destination)
            samples.append(rec)
            region_known |= known
        occupancy[tuple(coordinate)].append((rid,bounds,valid_bytes))
        complete = bool(getattr(session,'shape_complete',session.complete))
        counts['complete_regions' if complete else 'partial_regions'] += 1
        valid_pixels = int(session.valid.sum())
        known_pixels = int(region_known.sum())
        ignored = int((session.valid & session.ignore).sum())
        coverage = dict(known_pixels=known_pixels,unknown_pixels=region_known.size-known_pixels,
                        valid_pixels=valid_pixels, invalid_pixels=region_known.size-valid_pixels,
                        ignored_valid_pixels=ignored, unreviewed_valid_pixels=valid_pixels-known_pixels-ignored)
        counts.update(coverage)
        regions.append(dict(id=rid, saved_version=version_name, source_id=source, experiment_id=experiment,
                            experiment_ids=experiments, experiment_status=experiment_status,
                            source_sha256=binary, context=c,
                            session_id=session.id, image_fingerprint=session.image_fingerprint,
                            shape_complete=complete, coverage=coverage))
    if len({s['id'] for s in samples}) != len(samples):
        raise ValueError('Duplicate supervision identity. Resolve the repeated instance before training.')
    for region in regions:
        region['aliases'] = sorted(source_aliases[region['source_sha256']])
    mode, groups = _split(project,samples,regions,seed,demo)
    samples.sort(key=lambda s:s['id'])
    regions.sort(key=lambda r:r['id'])
    counts.update(eligible_samples=len(samples), regions=len(regions), sources=len({r['source_id'] for r in regions}),
        experiments=len({e for g in groups for e in g['experiment_ids']}), groups=len(groups),
        unknown_experiment_sources=len({r['source_id'] for r in regions if r['experiment_status']=='unknown'}),
        conflicting_experiment_sources=len({r['source_id'] for r in regions if r['experiment_status']=='conflicting'}),
        distinct_objects=len({s['object_id'] for s in samples if s['object_id']}),
        certified_proposals=sum(s['baseline_kind']=='sam_proposal' for s in samples),
        marked_missed_objects=sum(s.get('marked_missed_object', False) for s in samples),
        recorded_split_events=len({s['recorded_replacement']['event_id'] for s in samples
                                   if s.get('recorded_replacement', {}).get('kind') == 'split'}),
        recorded_merge_events=len({s['recorded_replacement']['event_id'] for s in samples
                                   if s.get('recorded_replacement', {}).get('kind') == 'merge'}),
        positive_sample_pixels=sum(s['target_pixels'] for s in samples),
        negative_sample_pixels=sum(s['known_pixels']-s['target_pixels'] for s in samples),
        corrected_proposals=sum(any(s['review_delta'][k] for k in ('added_pixels','removed_pixels'))
                                for s in samples if 'review_delta' in s),
        false_positives=sum(s['target_pixels']==0 for s in samples))
    counts.update({'split_'+k:sum(s['split']==k for s in samples) for k in ('train','validation','test','retired_test')})
    for k in ('complete_regions','partial_regions','known_pixels','unknown_pixels','valid_pixels','invalid_pixels',
              'ignored_valid_pixels','unreviewed_valid_pixels','current_complete_regions','current_reviewed_shapes'):
        counts.setdefault(k,0)
    locked = [s for s in samples if s['split']=='test']
    lock = dict(sample_ids=[s['id'] for s in locked],groups=sorted({s['group'] for s in locked}))
    lock['digest']=_digest([(s['id'],s.get('sha256'),s['points'],s['group']) for s in locked])
    manifest = dict(format=FORMAT,schema_version=1,seed=seed,split_mode=mode,prompt_policy=PROMPTS,
                    experiment_grouping=dict(version=grouping['version'],sha256=grouping['sha256']),
                    ready_for_training=mode!='insufficient', ready_for_independent_test=mode=='source_holdout',
                    review_policy='Use explicit shape review in the latest current annotation. Omit an edited '
                                  'object until its shape is reviewed again. Unknown pixels do not enter loss or metrics.',
                    overlap_policy='Keep one eligible view of overlapping owned native pixels on each TIFF/channel/plane. '
                                   'Prefer a complete review, then the most recent matching annotation.',
                    counts=dict(counts), disposition_counts=dict(Counter(s.get('disposition','unknown') for s in samples)),
                    exclusion_counts=dict(Counter(x['reason'] for x in exclusions)),
                    exclusions=exclusions, regions=regions, groups=groups, samples=samples,test_lockbox=lock)
    if synthetic_generation is not None or synthetic_percent is not None:
        from .synthetic_training import append_generation
        try:
            append_generation(project,manifest,synthetic_generation,synthetic_percent,staged,cancelled)
        except (KeyError, TypeError, IndexError, AttributeError) as error:
            raise ValueError('The synthetic generation or its source and pixel records failed verification.') from error
    _check_cancel(cancelled)
    if staged is not None:
        for r in regions:
            _check_cancel(cancelled)
            reopened = reopen_active(project, workspace/r['saved_version'])
            if reopened.image_fingerprint != r['image_fingerprint']:
                raise ValueError('Native pixels changed while building the snapshot.')
        require_recorded_heads(project)
        if not source_groups.unchanged(project) or entries != _catalog(workspace):
            raise ValueError('Source data or annotation versions changed while building the snapshot.')
    if progress: progress(len(selected),len(selected))
    return manifest


def inspect_readiness(project, *, seed=SEGMENTATION_TRAINING_DEFAULTS['seed'], allow_within_source_demo=False,
                      progress=None, cancelled=None, synthetic_generation=None, synthetic_percent=None):
    """Inspect current review coverage and split feasibility without publishing files."""
    return _compile(project,None,seed,allow_within_source_demo,progress,cancelled,synthetic_generation,synthetic_percent)


def build_snapshot(project, destination, *, seed=SEGMENTATION_TRAINING_DEFAULTS['seed'], allow_within_source_demo=False,
                   progress=None, cancelled=None, synthetic_generation=None, synthetic_percent=None):
    """Atomically publish a new immutable dataset below an unused destination."""
    from .service import _check_cancel
    from .segmentation_groups import read_groups
    from .segmentation_lock import OperationLock
    dest = filesystem_path(Path(destination).resolve())
    if os.path.lexists(dest):
        raise FileExistsError(str(destination))
    dest.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.snapshot_',dir=dest.parent) as temp:
        staged = Path(temp)/'new'
        (staged/'samples').mkdir(parents=True)
        doc = _compile(project,staged,seed,allow_within_source_demo,progress,cancelled,
                       synthetic_generation,synthetic_percent)
        doc['dataset_sha256']=_digest(doc)
        (staged/'manifest.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
        group_lock = filesystem_path(project.workspace) / 'models' / 'segmentation' / 'Groups' / '.write.lock'
        with OperationLock(group_lock):
            _check_cancel(cancelled)
            current = read_groups(project.workspace)
            if any(current[k] != v for k,v in doc['experiment_grouping'].items()):
                raise ValueError('Source data or annotation versions changed while building the snapshot.')
            if os.path.lexists(dest):
                raise FileExistsError(str(destination))
            staged.rename(dest)
    return doc
