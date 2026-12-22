"""Manage local, versioned segmentation candidates without changing base weights."""
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

from src.default_settings import SEGMENTATION_TRAINING_DEFAULTS
from .project import atomic_json
from .sam_backend import SamModel, digest, file_hash, installed_model_files
from .segmentation_groups import check_current_groups
from .segmentation_lock import OperationLock, gpu_lease
from .storage_names import new_version

APP = Path(__file__).resolve().parents[2]
SAM1 = ('vit_b', 'vit_b_lm')
RUN = re.compile(r'Run_[0-9]{3,}\Z')
POLICY = {'task': 'interactive-single-instance', 'unit': 'independent source/experiment group',
          'minimum_validation_groups': 2, 'minimum_macro_dice_change': 0.0,
          'minimum_group_dice_change': -0.02, 'minimum_macro_boundary_f1_change': 0.0,
          'required_strata_review': ['thin fibers', 'branches', 'holes', 'dim signal', 'rare classes'],
          'activation': 'explicit human review; within-source and missing evidence are experimental'}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def moment():
    return datetime.now(timezone.utc).isoformat()


def model_root(workspace):
    return Path(workspace).resolve() / 'models' / 'segmentation'


def run_path(workspace, name):
    if not RUN.fullmatch(name):
        raise ValueError('Invalid segmentation run ID.')
    path = model_root(workspace) / 'Runs' / name
    if path.resolve().parent != (model_root(workspace) / 'Runs').resolve() or not path.is_dir():
        raise ValueError('Unknown segmentation run.')
    return path


def training_python():
    root = APP / '.seg-training-env'
    for rel in ('Scripts/python.exe', 'bin/python'):
        path = root / rel
        if path.is_file():
            return path
    raise FileNotFoundError('Install the isolated environment with tools/install_segmentation_training.ps1.')


def _code_identity():
    paths = ['src/desktop/' + name + '.py' for name in (
        'segmentation_trainer', 'segmentation_snapshot', 'segmentation_evaluation', 'segmentation_runs',
        'segmentation_groups', 'synthetic_training',
        'sam_worker', 'sam_backend')]
    return {name: file_hash(APP / name) for name in paths}


def _locator(workspace, path):
    path = Path(path).resolve()
    return path.relative_to(workspace).as_posix() if path.is_relative_to(workspace) else str(path)


def _spec(path):
    spec = read_json(path / 'run.json')
    if digest(spec) != (path / 'run.sha256').read_text(encoding='ascii'):
        raise ValueError('Segmentation run identity mismatch.')
    return spec


def _ancestors(root, name):
    seen = set()
    while name:
        if name in seen:
            raise ValueError('Cyclic model lineage.')
        seen.add(name)
        spec = _spec(run_path(root, name))
        yield spec
        name = spec.get('parent_run')


def verified_snapshot(root, spec, *, manifest_only=False):
    from .segmentation_snapshot import load_snapshot, load_snapshot_manifest
    directory = root / spec['snapshot']
    if file_hash(directory / 'manifest.json') != spec['snapshot_sha256']:
        raise ValueError('The snapshot differs from the recorded training snapshot.')
    return load_snapshot_manifest(directory) if manifest_only else load_snapshot(directory)


def split_keys(manifest, splits, *, by_region=False):
    rows = [s for s in manifest['samples'] if s['split'] in splits]
    if by_region:
        return {s['region_id'] for s in rows}
    ids = {s['group'] for s in rows}
    return ids | {alias for g in manifest['groups'] if g['id'] in ids for alias in g['aliases']}


def prepare_run(workspace, snapshot, profile, base, config=None, *, parent_run=None):
    from .segmentation_snapshot import load_snapshot
    root = Path(workspace).resolve()
    snapshot = Path(snapshot).resolve()
    if profile not in SAM1:
        raise ValueError('Training requires a SAM1 ViT-B checkpoint.')
    training_python()
    manifest = load_snapshot(snapshot)
    links = check_current_groups(root, manifest)
    config = {**SEGMENTATION_TRAINING_DEFAULTS, **(config or {})}
    if parent_run:
        parent = verified_candidate(root, parent_run)
        if parent['profile'] != profile:
            raise ValueError('Parent candidate and training profile differ.')
        base = parent['checkpoint']
        # A fresh generation replays the cumulative training split. Require inclusion
        # of the parent's sources; no held-out source may become a training source.
        parent_spec = _spec(run_path(root, parent_run))
        previous = verified_snapshot(root, parent_spec)
        old = {s['group'] for s in previous['samples'] if s['split'] == 'train'}
        new = {s['group'] for s in manifest['samples'] if s['split'] == 'train'}
        if not old or not old.issubset(new):
            raise ValueError('Continuation requires replay of all previous training groups.')
        demo = previous['split_mode'] == manifest['split_mode'] == 'within_source_demo'
        for old_splits, new_splits in ((('validation', 'test'), ('train',)),
                                       (('train',), ('validation', 'test')), (('validation',), ('test',)),
                                       (('test',), ('validation',))):
            if (links.expand(split_keys(previous, old_splits, by_region=demo))
                    & links.expand(split_keys(manifest, new_splits, by_region=demo))):
                raise ValueError('A previously assigned held-out group would change its role.')
    if not base:
        entry = installed_model_files(profile, root)
        if not entry:
            raise FileNotFoundError('Choose a local pretrained checkpoint.')
        base = entry['checkpoint']
    base = Path(base).resolve(strict=True)
    spec = dict(schema_version=1, task=POLICY['task'], created=moment(), snapshot=_locator(root,snapshot),
                snapshot_sha256=file_hash(snapshot/'manifest.json'), base=_locator(root,base),
                base_sha256=file_hash(base), profile=profile, config=config, parent_run=parent_run,
                starting_policy='continue-with-replay' if parent_run else 'fixed-base',
                code_sha256=_code_identity(), promotion_policy=POLICY)
    path = new_version(model_root(root)/'Runs', 'Run')
    atomic_json(path/'run.json', spec)
    (path/'run.sha256').write_text(digest(spec), encoding='ascii')
    atomic_json(path/'state.json', dict(state='prepared', time=moment()))
    return path


def status(path):
    info = read_json(path/'state.json')
    published = path / 'candidate.json'
    if info['state'] == 'completed' or (info['state'] not in ('running','starting') and not published.exists()):
        return info
    try:
        lock = OperationLock(path / '.execution.lock').acquire()
    except RuntimeError:
        return info
    with lock:
        info = read_json(path / 'state.json')
        if info['state'] != 'completed' and published.exists():
            # A crash after candidate publication may leave an earlier progress
            # marker. Restore it only after verifying the immutable weights.
            candidate = _verified_at(path)
            info = dict(state='completed', time=candidate['finished'])
            atomic_json(path / 'state.json', info)
        elif info['state'] in ('running','starting'):
            age = (datetime.now(timezone.utc)-datetime.fromisoformat(info['time'])).total_seconds()
            if info['state'] == 'running' or age > 60:
                info = {**info, 'state':'interrupted'}
    return info


def launch(workspace, name, *, resume=False):
    path = run_path(workspace, name)
    python = training_python()
    with OperationLock(path/'.launch.lock'):
        state = status(path)['state']
        if state in ('running','starting','completed') or (not resume and state != 'prepared'):
            raise ValueError('This run cannot start in its current state.')
        if resume and not (path / 'restart.pt').is_file():
            raise ValueError('Cannot resume without restart.pt. Start a new run.')
        (path/'cancel.request').unlink(missing_ok=True)
        atomic_json(path/'state.json', dict(state='starting',time=moment()))
        try:
            with (path/'worker.log').open('ab') as log:
                args = [str(python.absolute()), '-E', '-s', '-X', 'utf8', '-B', '-u',
                        '-m', 'tools.segmentation_training', 'worker',
                        '--project', str(Path(workspace).resolve() / 'project.json'), '--run', name]
                if resume:
                    args.append('--resume')
                process = subprocess.Popen(  # noqa: S603 - Fixed worker, absolute project path and validated run ID.
                    args, shell=False, cwd=APP, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as error:
            atomic_json(path/'state.json',dict(state='failed',detail=str(error),time=moment()))
            raise
    return dict(run=name, pid=process.pid)


def cancel(workspace, name):
    path = run_path(workspace,name)
    if status(path)['state'] in ('starting','running'):
        (path/'cancel.request').touch()
    return status(path)


def execute(workspace, name, *, resume=False):
    root = Path(workspace).resolve()
    path = run_path(root,name)
    with OperationLock(path/'.execution.lock'):
        def update(state, **values):
            atomic_json(path/'state.json',dict(state=state,time=moment(),pid=os.getpid(),**values))
        stop = (path/'cancel.request').exists
        if (path / 'candidate.json').exists():
            raise ValueError('A published candidate is immutable.')
        try:
            if resume and not (path / 'restart.pt').is_file():
                raise ValueError('Cannot resume without restart.pt. Start a new run.')
            from .segmentation_trainer import run_training
            spec = _spec(path)
            base, snapshot = root/spec['base'], root/spec['snapshot']
            if (_code_identity() != spec['code_sha256'] or file_hash(base) != spec['base_sha256']
                    or file_hash(snapshot/'manifest.json') != spec['snapshot_sha256']):
                raise ValueError('Training code, source weights or snapshot changed.')
            manifest = verified_snapshot(root, spec, manifest_only=True)
            check_current_groups(root, manifest)
            update('running')
            with gpu_lease() if spec['config']['device']=='cuda' else nullcontext():
                summary = run_training(snapshot,base,spec['profile'],path,spec['config'],
                    cancelled=stop,progress=lambda event:update('running',progress=event),
                    resume=resume)
            if stop():
                raise InterruptedError('Training cancelled.')
            checkpoint = path/'candidate.pth'
            if not checkpoint.is_file() or file_hash(base)!=spec['base_sha256']:
                raise ValueError('Missing candidate or changed base weights.')
            candidate_hash = file_hash(checkpoint)
            if summary.get('candidate_sha256') != candidate_hash:
                raise ValueError('Candidate checkpoint changed before publication.')
            metadata = dict(schema_version=1,run=name,checkpoint_sha256=candidate_hash,
                            profile=spec['profile'],snapshot_sha256=spec['snapshot_sha256'],
                            base_sha256=spec['base_sha256'],finished=moment(),summary=summary)
            with OperationLock(model_root(root)/'Groups'/'.write.lock'):
                check_current_groups(root, manifest)
                atomic_json(path/'candidate.json',metadata)
            update('completed')
            return metadata
        except Exception as error:
            update('cancelled' if stop() or isinstance(error,InterruptedError) else 'failed',detail=str(error))
            raise


def _verified_at(path):
    spec = _spec(path)
    meta = read_json(path/'candidate.json')
    checkpoint = path/'candidate.pth'
    if (meta.get('checkpoint_sha256')!=file_hash(checkpoint) or meta.get('profile')!=spec['profile']
            or meta.get('snapshot_sha256')!=spec['snapshot_sha256'] or meta.get('base_sha256')!=spec['base_sha256']):
        raise ValueError('Candidate weights or training identity changed.')
    return {**meta,'checkpoint':str(checkpoint)}


def verified_candidate(workspace, name):
    return _verified_at(run_path(workspace, name))


def selections(workspace):
    directory = model_root(workspace)/'Deployments'
    return sorted(directory.glob('Selection_*/selection.json'),key=lambda p:int(p.parent.name.split('_')[-1]))


def selected_model(workspace):
    files = selections(workspace)
    if not files:
        return None
    selection = read_json(files[-1])['selected']
    if selection.get('model_identity') and _baseline_identity(Path(workspace), selection) != selection['model_identity']:
        raise ValueError('The previously selected baseline weights changed.')
    return selection


def _previous_model(root, settings):
    previous = dict(kind='previous', settings=settings)
    if settings.get('checkpoint'):
        files = {key: _locator(root, root / settings[key])
                 for key in ('checkpoint', 'decoder') if settings.get(key)}
        if (root / files['checkpoint']).exists():
            previous['model_files'] = files
            previous['model_identity'] = _baseline_identity(root, previous)
    return previous


def _baseline_identity(root, selected):
    settings = selected['settings']
    files = selected['model_files']
    backend, profile = settings['profile']
    decoder = str(root / files['decoder']) if files.get('decoder') else None
    return SamModel(backend, profile, str(root / files['checkpoint']),
                    settings.get('device', 'cpu'), decoder).validate()


def passes_policy(result):
    """Apply the same thresholds during comparison and deployment."""
    macro = result['macro']
    return (result['split'] == 'validation' and result['split_mode'] == 'source_holdout'
            and result['independent_groups'] >= POLICY['minimum_validation_groups']
            and macro['dice']['delta'] >= POLICY['minimum_macro_dice_change']
            and macro.get('boundary_f1', {}).get('delta', -1) >= POLICY['minimum_macro_boundary_f1_change']
            and all(g['metrics']['dice']['delta'] >= POLICY['minimum_group_dice_change']
                    for g in result['groups'].values()))


def _consistent_scores(scores, sample):
    """Validate the pixel counts underlying each paired Dice and IoU score."""
    for metric in ('dice', 'iou', 'boundary_f1'):
        score = scores[metric]
        if score is None and metric == 'boundary_f1':
            continue
        if type(score) not in (float, int) or not 0 <= score <= 1:
            return False
    known, target, predicted, fp, fn = counts = [
        scores[k] for k in ('known_pixels', 'target_pixels', 'predicted_pixels',
                            'false_positive_pixels', 'false_negative_pixels')]
    if any(type(value) is not int or value < 0 for value in counts):
        return False
    if any(scores[k] != sample[k] for k in ('known_pixels', 'target_pixels') if k in sample):
        return False
    tp = target - fn
    if not known or tp < 0 or predicted != tp + fp or target + fp > known:
        return False
    return (scores['dice'] == (2 * tp / (target + predicted) if target + predicted else 1.0)
            and scores['iou'] == (tp / (target + fp) if target + fp else 1.0))


def _verified_comparison(root, path, candidate):
    """Validate evidence against the frozen index. No test image is opened here."""
    from .segmentation_evaluation import summarize_pairs
    from .segmentation_snapshot import load_snapshot_manifest

    try:
        report = read_json(path)
        run = path.parents[2]
        if (report.get('eligible_for_review') is not True or type(report['schema_version']) is not int
                or report['schema_version'] != 1 or report['run'] != run.name
                or report['candidate_sha256'] != candidate['checkpoint_sha256']
                or report['snapshot_sha256'] != candidate['snapshot_sha256']
                or report['split'] != 'validation' or report['split_mode'] != 'source_holdout'
                or report['reference_run'] is not None or digest(report['policy']) != digest(POLICY)):
            return False
        spec = _spec(run)
        base = list(_ancestors(root, run.name))[-1]
        directory = root / spec['snapshot']
        if (report['reference_sha256'] != base['base_sha256'] or report['reference_profile'] != base['profile']
                or file_hash(directory / 'manifest.json') != spec['snapshot_sha256']):
            return False
        manifest = load_snapshot_manifest(directory)
        if (report['dataset_sha256'] != manifest['dataset_sha256'] or report['split_mode'] != manifest['split_mode']
                or report['prompt_policy'] != manifest['prompt_policy']
                or report['test_lockbox'] != manifest['test_lockbox']
                or report['boundary_tolerance_native_px'] != 2
                or split_keys(manifest, ('train', 'test')) & split_keys(manifest, ('validation',))):
            return False
        expected = [s for s in manifest['samples'] if s['split'] == 'validation']
        rows = report['rows']
        if not isinstance(rows, list) or len(rows) != len(expected):
            return False
        for row, sample in zip(rows, expected):
            if any(row[key] != sample.get(key) for key in ('id', 'group', 'source_id', 'experiment_id',
                                                          'class_id', 'class_reviewed', 'pixel_variant')):
                return False
            if any(not _consistent_scores(row[side], sample) for side in ('baseline', 'candidate')):
                return False
            if any(row['baseline'][key] != row['candidate'][key] for key in ('known_pixels', 'target_pixels')):
                return False
        # Never trust the saved verdict or a summary without its paired rows.
        recomputed = summarize_pairs(rows, seed=manifest['seed'], independent=True)
        for key, expected_value in recomputed.items():
            if digest(report[key]) != digest(expected_value):
                return False
        return passes_policy(report)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError, OverflowError, RuntimeError):
        return False


def activate(workspace, name, *, experimental=False, reviewed=False, previous=None):
    root = Path(workspace).resolve()
    candidate = verified_candidate(root,name)
    path = run_path(root,name)
    if reviewed is not True or type(experimental) is not bool:
        raise ValueError('Explicit review of the comparison and difficult structures is required.')
    group_lock = OperationLock(model_root(root)/'Groups'/'.write.lock') if not experimental else nullcontext()
    with OperationLock(model_root(root)/'.selection.lock'), group_lock:
        if not experimental:
            check_current_groups(root, verified_snapshot(root, _spec(path), manifest_only=True))
        reports = sorted(path.glob('Comparisons/Comparison_*/report.json'), reverse=True)
        if not experimental and not any(_verified_comparison(root, p, candidate) for p in reports):
            raise ValueError('A passing independent comparison is required. Experimental activation requires an explicit choice.')
        prior = selections(root)
        old = read_json(prior[-1])['selected'] if prior else None
        if old is None or (old['kind'] == 'previous' and previous is not None):
            settings = root/'models'/'sam_settings.json'
            old = _previous_model(root, previous if previous is not None else (read_json(settings) if settings.exists() else {}))
        selected = dict(kind='candidate',run=name,profile=candidate['profile'],sha256=candidate['checkpoint_sha256'],
                        snapshot_sha256=candidate['snapshot_sha256'],experimental=bool(experimental))
        back = prior[-1].parent.name if prior else None
        entry = new_version(model_root(root)/'Deployments','Selection')
        atomic_json(entry/'selection.json',dict(selected=selected,previous=old,previous_selection=back,time=moment(),action='activate'))
        return selected


def rollback(workspace):
    root = Path(workspace).resolve()
    with (OperationLock(model_root(root)/'.selection.lock'),
          OperationLock(model_root(root)/'Groups'/'.write.lock')):
        files = selections(root)
        if not files:
            raise ValueError('No previous deployment.')
        last = read_json(files[-1])
        old = last.get('previous')
        if old is None:
            raise ValueError('No previous deployment.')
        if old['kind']=='candidate':
            candidate = verified_candidate(root, old['run'])
            if (old['sha256'] != candidate['checkpoint_sha256'] or old['profile'] != candidate['profile']
                    or old['snapshot_sha256'] != candidate['snapshot_sha256']):
                raise ValueError('The previously selected candidate changed.')
            if old.get('experimental') is not True:
                spec = _spec(run_path(root, old['run']))
                check_current_groups(root, verified_snapshot(root, spec, manifest_only=True))
        elif old.get('model_identity') and _baseline_identity(root, old) != old['model_identity']:
            raise ValueError('The previously selected baseline weights changed.')
        prior = last.get('previous_selection')
        parent = read_json(model_root(root)/'Deployments'/prior/'selection.json') if prior else {}
        entry = new_version(model_root(root)/'Deployments','Selection')
        atomic_json(entry/'selection.json',dict(selected=old,previous=parent.get('previous'),
                    previous_selection=parent.get('previous_selection'),action='rollback',time=moment()))
        return old
