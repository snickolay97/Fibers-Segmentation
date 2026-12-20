"""Compare fixed local predictors on the same frozen, prompted objects."""
from contextlib import nullcontext
from pathlib import Path

from .project import atomic_json
from .sam_backend import SamModel, SamRequest, file_hash, prepare_image, installed_model_files
from .segmentation_groups import check_current_groups
from .segmentation_lock import OperationLock, gpu_lease
from .segmentation_runs import (SAM1, POLICY, model_root, moment, read_json, run_path, split_keys,
                                passes_policy, verified_candidate, verified_snapshot, _ancestors, _spec)
from .storage_names import new_version


def _predictor(profile, checkpoint, device):
    import numpy as np
    import torch
    if profile in SAM1:
        from .segmentation_trainer import load_predictor, predict_sample
        predictor = load_predictor(checkpoint,profile,device)
        def infer(row,image,points):
            with torch.inference_mode():
                logits, _ = predict_sample(predictor,image,points)
                return (logits > predictor.model.mask_threshold).cpu().numpy().reshape(image.shape)
        return infer
    if profile != 'sam2.1_hiera_small':
        raise ValueError('Unsupported comparison profile.')
    from .sam_worker import Sam2Cache, _sam2
    cache = Sam2Cache()
    model = SamModel('sam2',profile,str(checkpoint),device)
    def infer(row,image,points):
        request = SamRequest(image,np.ones(image.shape,bool),context={'sample':row['id']},points=points)
        with torch.inference_mode():
            masks, _, _ = _sam2(model,request,prepare_image(image)[0],cache=cache,torch=torch)
        return masks[0]
    return infer


def _reserve_test(workspace, manifest, run_id, comparison, links):
    directory = model_root(workspace)/'Lockbox'
    groups = {s['group'] for s in manifest['samples'] if s['split'] == 'test'}
    keys = links.expand(split_keys(manifest, ('test',)))
    with OperationLock(directory/'.write.lock'):
        for file in directory.glob('Final_*/consumed.json'):
            consumed = read_json(file)
            prior = set(consumed['groups']) | set(consumed.get('aliases', []))
            if keys & links.expand(prior):
                raise ValueError('This test group has already been opened. Reserve new independent groups.')
        record = new_version(directory,'Final')
        atomic_json(record/'consumed.json',dict(time=moment(),groups=sorted(groups), aliases=sorted(keys - groups),
                                                dataset_sha256=manifest['dataset_sha256'],run=run_id,comparison=comparison))


def compare(workspace, name, *, split='validation', reference=None, reference_run=None, device='cpu'):
    from .segmentation_evaluation import evaluate_snapshot
    if split not in ('validation', 'test') or device not in ('cuda', 'cpu'):
        raise ValueError('Unsupported evaluation split or device.')
    if reference and reference_run:
        raise ValueError('Select one comparison reference.')
    root = Path(workspace).resolve()
    path = run_path(root,name)
    spec = _spec(path)
    candidate = verified_candidate(root,name)
    snapshot = root/spec['snapshot']
    manifest = verified_snapshot(root, spec, manifest_only=True)
    references = []

    def validate_groups():
        links = check_current_groups(root, manifest)
        for seen, held_out in references:
            if links.expand(seen) & links.expand(held_out):
                raise ValueError('The reference run previously used a selected held-out group.')
        return links

    validate_groups()
    manifest = verified_snapshot(root, spec)
    base_profile = reference or spec['profile']
    if reference_run:
        if reference_run == name:
            raise ValueError('Select a different run as the comparison reference.')
        other = verified_candidate(root, reference_run)
        base_profile, base = other['profile'], Path(other['checkpoint'])
        expected_base = other['checkpoint_sha256']
        # Validation may tune a model through early stopping. A final-test
        # group must be unseen in both decoder training and model selection.
        seen_splits = ('train', 'validation') if split == 'test' else ('train',)
        for parent in _ancestors(root, reference_run):
            trained = verified_snapshot(root, parent)
            demo = trained['split_mode'] == manifest['split_mode'] == 'within_source_demo'
            references.append((split_keys(trained, seen_splits, by_region=demo),
                               split_keys(manifest, (split,), by_region=demo)))
        validate_groups()
    elif reference:
        files = installed_model_files(reference,root)
        if not files:
            raise FileNotFoundError('The selected baseline is not installed.')
        base = Path(files['checkpoint'])
        expected_base = file_hash(base)
    else:
        # Always compare a continued generation with the family's original fixed base.
        ancestor = list(_ancestors(root, name))[-1]
        base = root/ancestor['base']
        expected_base = ancestor['base_sha256']
        if file_hash(base) != expected_base:
            raise ValueError('Original baseline weights changed.')
    if not any(s['split']==split for s in manifest['samples']):
        raise ValueError('No examples in the selected evaluation split.')
    dest = new_version(path/'Comparisons','Comparison')
    group_lock = model_root(root)/'Groups'/'.write.lock'
    with gpu_lease() if device=='cuda' else nullcontext():
        baseline = _predictor(base_profile,base,device)
        challenger = _predictor(spec['profile'],candidate['checkpoint'],device)
        if split=='test':
            if manifest['split_mode']!='source_holdout':
                raise ValueError('Only an independent test split can be opened.')
            with OperationLock(group_lock):
                _reserve_test(root, manifest, name, dest.name, validate_groups())
        result = evaluate_snapshot(snapshot,baseline,challenger,split=split)
    macro = result['macro']
    if file_hash(base) != expected_base or file_hash(candidate['checkpoint']) != candidate['checkpoint_sha256']:
        raise ValueError('Comparison weights changed during evaluation.')
    eligible = not (reference or reference_run) and passes_policy(result)
    result.update(snapshot_sha256=spec['snapshot_sha256'],candidate_sha256=candidate['checkpoint_sha256'],
                  reference_sha256=expected_base,reference_profile=base_profile,reference_run=reference_run,
                  device=device,run=name,
                  eligible_for_review=bool(eligible),policy=POLICY,created=moment())
    # A long evaluation must not publish a verdict based on stale independence.
    with OperationLock(group_lock):
        validate_groups()
        atomic_json(dest/'report.json',result)
    return dict(report=str(dest/'report.json'),macro=macro,groups=result['independent_groups'],
                eligible_for_review=bool(eligible),split=split)
