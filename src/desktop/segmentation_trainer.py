"""Train the SAM1 interactive mask decoder in an isolated, explicitly started worker."""
from collections.abc import Mapping
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
from pickle import UnpicklingError
import platform
import random
import sys
import tempfile
import time

import numpy as np

from .sam_backend import SAM_PROFILES, SamError, file_hash, prepare_image
from .segmentation_lock import OperationLock


PROFILES = ('vit_b', 'vit_b_lm')
_FORMAT = 1


def load_predictor(checkpoint, profile, device, *, train_decoder=True):
    """Load tensor-only checkpoints into the selected SAM1 architecture."""
    import torch
    from segment_anything import SamPredictor, sam_model_registry

    architecture = SAM_PROFILES.get(profile, {}).get('sam1_architecture')
    if not architecture or (train_decoder and profile not in PROFILES) or device not in ('cpu', 'cuda'):
        raise ValueError('Unsupported SAM1 profile or device.')
    if device == 'cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA is unavailable in the segmentation training environment.')
    invalid_checkpoint = 'Select a tensor-only checkpoint matching the SAM1 profile.'
    try:
        with Path(checkpoint).open('rb') as stream:
            weights = torch.load(stream, map_location='cpu', weights_only=True)
    except (EOFError, OSError, RuntimeError, UnpicklingError, ValueError) as error:
        raise SamError(invalid_checkpoint, 'checkpoint') from error
    if isinstance(weights, Mapping) and 'model_state' in weights:
        # μSAM exports can wrap the encoder and decoder parameters under model_state.
        weights = weights['model_state']
        if not isinstance(weights, Mapping) or any(not isinstance(key, str) for key in weights):
            raise SamError(invalid_checkpoint, 'checkpoint')
        weights = {key.removeprefix('sam.'): value for key, value in weights.items()}
    if not isinstance(weights, Mapping):
        raise SamError(invalid_checkpoint, 'checkpoint')
    network = sam_model_registry[architecture]()
    try:
        network.load_state_dict(weights, strict=True)
    except (RuntimeError, TypeError) as error:
        raise SamError(invalid_checkpoint, 'checkpoint') from error
    del weights
    network.requires_grad_(False).eval()
    network.mask_decoder.requires_grad_(train_decoder)
    return SamPredictor(network.to(device))


def predict_sample(predictor, image, points):
    """Compute native SAM logits and quality for the worker's single-mask point policy."""
    import torch

    rgb, _ = prepare_image(image)
    model = predictor.model
    with torch.no_grad():
        predictor.set_image(rgb)
        coords = predictor.transform.apply_coords(
            np.asarray([p[:2] for p in points], dtype=np.float32), image.shape)
        xy = torch.as_tensor(coords, dtype=torch.float32, device=model.device)[None]
        labels = torch.as_tensor([p[2] for p in points], dtype=torch.int32, device=model.device)[None]
        sparse, dense = model.prompt_encoder(points=(xy, labels), boxes=None, masks=None)
        positional = model.prompt_encoder.get_dense_pe()
    low, quality = model.mask_decoder(image_embeddings=predictor.features, image_pe=positional,
                                      sparse_prompt_embeddings=sparse, dense_prompt_embeddings=dense,
                                      multimask_output=False)
    logits = model.postprocess_masks(low, predictor.input_size, predictor.original_size)
    return logits[0, 0], quality[0, 0]


def masked_loss(logits, target, known):
    """Mean BCE plus soft Dice on explicitly supervised native pixels only."""
    import torch
    import torch.nn.functional as functional

    if (tuple(logits.shape) != target.shape or target.shape != known.shape or target.dtype != np.bool_
            or known.dtype != np.bool_ or not known.any() or np.any(target & ~known)):
        raise ValueError('Invalid or empty native supervision.')
    indices = torch.as_tensor(known, device=logits.device)
    values = logits[indices]
    labels = torch.as_tensor(target[known], device=logits.device, dtype=values.dtype)
    probability = values.sigmoid()
    smooth = 1.0
    dice = (2 * (probability * labels).sum() + smooth) / (probability.sum() + labels.sum() + smooth)
    return functional.binary_cross_entropy_with_logits(values, labels) + (1 - dice)


def _config(config):
    from src.default_settings import SEGMENTATION_TRAINING_DEFAULTS

    if not isinstance(config, dict) or set(config) - set(SEGMENTATION_TRAINING_DEFAULTS):
        raise ValueError('Unknown segmentation training configuration.')
    cfg = {**SEGMENTATION_TRAINING_DEFAULTS, **config}
    if (cfg['device'] not in ('cpu', 'cuda')
            or any(type(cfg[k]) is not int or cfg[k] < 1 for k in ('epochs', 'patience'))
            or type(cfg['seed']) is not int or not 0 <= cfg['seed'] < 2**32
            or type(cfg['learning_rate']) not in (int, float) or not math.isfinite(cfg['learning_rate'])
            or not 0 < cfg['learning_rate'] <= 1):
        raise ValueError('Invalid segmentation training configuration.')
    return cfg


def _atomic(path, write):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name + '-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as stream:
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _rng_state(torch, device):
    algorithm, keys, position, has_gauss, gaussian = np.random.get_state()
    return dict(python=random.getstate(), numpy=(algorithm, keys.tolist(), position, has_gauss, gaussian),
                torch=torch.get_rng_state(), cuda=torch.cuda.get_rng_state() if device == 'cuda' else None)


def _restore_rng(torch, device, state):
    random.setstate(state['python'])
    algorithm, keys, position, has_gauss, gaussian = state['numpy']
    np.random.set_state((algorithm, np.asarray(keys, np.uint32), position, has_gauss, gaussian))
    torch.set_rng_state(state['torch'])
    if device == 'cuda':
        torch.cuda.set_rng_state(state['cuda'])


def _dependencies(torch, device):
    versions = dict(python=platform.python_version(), torch=str(torch.__version__), numpy=np.__version__,
                    cuda=torch.version.cuda, python_build=sys.version, implementation=platform.python_implementation(),
                    platform=platform.platform(), machine=platform.machine(), cuda_device=None)
    if device == 'cuda':
        index = torch.cuda.current_device()
        properties = torch.cuda.get_device_properties(index)
        versions['cuda_device'] = dict(index=index, name=properties.name, total_memory_bytes=properties.total_memory,
                                      compute_capability=list(torch.cuda.get_device_capability(index)),
                                      cudnn_version=torch.backends.cudnn.version())
    packages = []
    for dist in importlib.metadata.distributions():
        package = dict(name=dist.metadata['Name'], version=dist.version)
        origin = dist.read_text('direct_url.json')
        if origin:
            source = json.loads(origin)
            if source.get('vcs_info', {}).get('commit_id'):
                package['vcs_commit'] = source['vcs_info']['commit_id']
            if source.get('archive_info', {}).get('hashes'):
                package['archive_hashes'] = source['archive_info']['hashes']
        packages.append(package)
    versions['packages'] = sorted(packages, key=lambda row: (row['name'].casefold(), row['version'],
                                                             json.dumps(row, sort_keys=True)))
    encoded = json.dumps(versions['packages'], ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')
    versions['packages_sha256'] = hashlib.sha256(encoded).hexdigest()
    if os.name == 'nt' and sys.version_info[:2] == (3, 11):
        build = 'cuda' if torch.version.cuda else 'cpu'
        relative = f'tools/sam-tested-lock-{build}-win-py311.txt'
        reference = Path(__file__).resolve().parents[2]/relative
        if reference.is_file():
            versions['installer_constraints_reference'] = dict(path=relative, sha256=file_hash(reference))
    for name in ('segment-anything-py', 'micro-sam', 'torchvision', 'Pillow'):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def _sample_loss(predictor, sample, record):
    target, known = sample['target'], sample['known']
    points = record['points']
    if not points or not any(p[2] == 1 for p in points):
        raise ValueError('A supervised interactive sample requires a positive prompt.')
    for x, y, label in points:
        if (label not in (0, 1) or not 0 <= x < known.shape[1] or not 0 <= y < known.shape[0]
                or not known[int(y), int(x)] or label == 0 and target[int(y), int(x)]
                or label == 1 and target.any() and not target[int(y), int(x)]):
            raise ValueError('Invalid native training prompt or supervision.')
    logits, _ = predict_sample(predictor, sample['image'], points)
    loss = masked_loss(logits, target, known)
    if not math.isfinite(loss.item()):
        raise FloatingPointError('Non-finite segmentation loss. The previous restart is available.')
    return loss


def _cpu_copy(module):
    return {key: value.detach().to(device='cpu', copy=True) for key, value in module.state_dict().items()}


def run_training(snapshot_dir, base_checkpoint, profile, run_dir, config, *, cancelled=None, progress=None,
                 resume=False):
    """Train on an immutable snapshot; resume only an identical explicitly selected run."""
    import torch
    from .segmentation_snapshot import load_sample, load_snapshot

    cfg = _config(config)
    if profile not in PROFILES:
        raise ValueError('Only SAM1 ViT-B interactive mask decoder training is supported.')
    base, folder = Path(base_checkpoint).resolve(strict=True), Path(run_dir).resolve()
    if base in (folder / 'candidate.pth', folder / 'restart.pt'):
        raise ValueError('The base checkpoint cannot be a training output.')
    snapshot_dir = Path(snapshot_dir).resolve(strict=True)
    manifest = load_snapshot(snapshot_dir)
    train = [r for r in manifest['samples'] if r['split'] == 'train']
    validation = [r for r in manifest['samples'] if r['split'] == 'validation']
    if not train or not validation or manifest['split_mode'] == 'insufficient':
        raise ValueError('Training requires both training and validation supervision.')
    device = cfg['device']
    if device == 'cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA is unavailable in the segmentation training environment.')
    identity = dict(format_version=_FORMAT, dataset_sha256=manifest['dataset_sha256'], profile=profile,
                    base_sha256=file_hash(base), config=cfg, dependencies=_dependencies(torch, device),
                    trainer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    with OperationLock(folder / '.trainer.lock'):
        initial_rng = _rng_state(torch, device)
        initial_threads = torch.get_num_threads()
        try:
            torch.set_num_threads(min(4, initial_threads))
            random.seed(cfg['seed'])
            np.random.seed(cfg['seed'])
            torch.random.default_generator.manual_seed(cfg['seed'])
            if device == 'cuda':
                torch.cuda.manual_seed(cfg['seed'])
            return _train(torch, folder, base, snapshot_dir, manifest, train, validation, identity,
                          load_sample, cancelled, progress, resume)
        except torch.OutOfMemoryError as error:
            raise RuntimeError('Segmentation training ran out of memory. The previous restart, if available, is retained.') from error
        finally:
            _restore_rng(torch, device, initial_rng)
            torch.set_num_threads(initial_threads)


def _train(torch, folder, base, snapshot, manifest, train, validation, identity, load, cancelled, progress, resume):
    from src.app_settings import PipelineCancelled
    from .segmentation_snapshot import load_snapshot

    started = time.perf_counter()
    cfg = identity['config']
    device = cfg['device']
    restart, candidate, report = (folder / name for name in ('restart.pt', 'candidate.pth', 'training_summary.json'))
    if resume:
        state = torch.load(restart, map_location='cpu', weights_only=True)
        if state['identity'] != identity:
            raise ValueError('Cannot resume: training snapshot, configuration, code, environment or base changed.')
    else:
        if any(path.exists() for path in (restart, candidate, report)):
            raise FileExistsError('Training outputs already exist. Resume or choose a new run.')
        state = dict(identity=identity, epoch=0, order=[], position=0, train_loss_sum=0.0,
                     history=[], best_epoch=None, best_loss=None, best_decoder=None, bad_epochs=0)
    if report.exists():
        summary = json.loads(report.read_text(encoding='utf-8'))
        if (summary != state.get('completed') or not candidate.is_file()
                or file_hash(candidate) != summary['candidate_sha256']):
            raise ValueError('Completed candidate or summary does not match the saved run.')
        return summary
    previous_elapsed = state.get('training_elapsed_seconds', 0.0)
    predictor = load_predictor(base, identity['profile'], device)
    if file_hash(base) != identity['base_sha256']:
        raise ValueError('The base checkpoint changed while loading.')
    model = predictor.model
    decoder = model.mask_decoder
    optimizer = torch.optim.AdamW(decoder.parameters(), lr=cfg['learning_rate'], weight_decay=0.01)
    if resume:
        decoder.load_state_dict(state.pop('decoder'), strict=True)
        optimizer.load_state_dict(state.pop('optimizer'))
        _restore_rng(torch, device, state.pop('rng'))
    if device == 'cuda':
        torch.cuda.reset_peak_memory_stats()

    def save():
        payload = dict(state, decoder=decoder.state_dict(), optimizer=optimizer.state_dict(),
                       rng=_rng_state(torch, device),
                       training_elapsed_seconds=previous_elapsed + (time.perf_counter() - started))
        _atomic(restart, lambda stream: torch.save(payload, stream))

    def check_cancel():
        if cancelled and cancelled():
            save()
            raise PipelineCancelled('Segmentation training cancelled. The last completed step can be resumed.')

    def event(phase, step, total, loss):
        if progress:
            progress(dict(phase=phase, epoch=state['epoch'] + 1, epochs=cfg['epochs'],
                          step=step, total=total, loss=loss))

    if not resume:
        save()
    while state['epoch'] < cfg['epochs'] and state['bad_epochs'] < cfg['patience']:
        check_cancel()
        if not state['order']:
            state['order'] = list(range(len(train)))
            random.shuffle(state['order'])
        decoder.train()
        while state['position'] < len(train):
            check_cancel()
            record = train[state['order'][state['position']]]
            optimizer.zero_grad(set_to_none=True)
            loss = _sample_loss(predictor, load(snapshot, record), record)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(decoder.parameters(), math.inf, error_if_nonfinite=True)
            optimizer.step()
            state['position'] += 1
            state['train_loss_sum'] += loss.item()
            event('train', state['position'], len(train), loss.item())
        decoder.eval()
        validation_loss = 0.0
        with torch.no_grad():
            for index, record in enumerate(validation, 1):
                check_cancel()
                value = _sample_loss(predictor, load(snapshot, record), record).item()
                validation_loss += value
                event('validation', index, len(validation), value)
        validation_loss /= len(validation)
        state['epoch'] += 1
        state['history'].append(dict(epoch=state['epoch'], train_loss=state['train_loss_sum']/len(train),
                                     validation_loss=validation_loss))
        if state['best_loss'] is None or validation_loss < state['best_loss']:
            state.update(best_loss=validation_loss, best_epoch=state['epoch'],
                         best_decoder=_cpu_copy(decoder), bad_epochs=0)
        else:
            state['bad_epochs'] += 1
        state.update(order=[], position=0, train_loss_sum=0.0)
        save()
    check_cancel()
    if (file_hash(base) != identity['base_sha256']
            or load_snapshot(snapshot)['dataset_sha256'] != identity['dataset_sha256']):
        raise ValueError('The training base or snapshot changed before candidate publication.')
    # Publish only the selected decoder, with the original encoders in a plain
    # SAM state_dict. Save the publication digest before the atomic rename so a
    # crash between checkpoint and JSON publication can be recovered.
    if 'completed' in state and candidate.exists():
        summary = state['completed']
        if file_hash(candidate) != summary['candidate_sha256']:
            raise ValueError('Candidate checkpoint changed after training.')
    else:
        if candidate.exists():
            raise FileExistsError('A candidate already exists in this run.')
        invocation_elapsed = time.perf_counter() - started
        summary = dict(identity, candidate_path=str(candidate), best_epoch=state['best_epoch'],
                       epochs_completed=state['epoch'], history=state['history'], best_validation_loss=state['best_loss'],
                       split_mode=manifest['split_mode'], train_samples=len(train), validation_samples=len(validation),
                       trainable_parameters=sum(p.numel() for p in decoder.parameters() if p.requires_grad),
                       frozen_parameters=sum(p.numel() for p in model.parameters() if not p.requires_grad),
                       device=device, hardware=torch.cuda.get_device_name() if device == 'cuda' else platform.machine(),
                       peak_allocated_bytes=torch.cuda.max_memory_allocated() if device == 'cuda' else None,
                       training_elapsed_seconds=previous_elapsed + invocation_elapsed,
                       training_invocation_elapsed_seconds=invocation_elapsed,
                       timing_scope='Active wall time from run-state/model setup through training, validation and final input verification; '
                                    'includes prior work through saved restart points, excludes paused time and final candidate publication.',
                       trainable='SAM1 mask decoder', optimizer='AdamW, weight_decay=0.01',
                       loss='mean BCE + soft Dice on native known pixels, Dice smoothing=1',
                       preprocessing='uint16 >> 8; grayscale RGB; SAM ResizeLongestSide, normalization and padding',
                       prompts='fixed simulated native XY point prompts from the snapshot; multimask_output=False')
        if 'synthetic' in manifest:
            summary['synthetic_train_samples'] = manifest['counts']['synthetic_samples']
            summary['synthetic_manifest_sha256'] = manifest['synthetic']['manifest_sha256']
        weights = {key: tensor.detach().cpu() for key, tensor in model.state_dict().items()}
        weights.update({'mask_decoder.' + key: tensor for key, tensor in state['best_decoder'].items()})
        fd, name = tempfile.mkstemp(dir=folder, prefix='.candidate-', suffix='.tmp')
        try:
            with os.fdopen(fd, 'wb') as stream:
                torch.save(weights, stream)
                stream.flush()
                os.fsync(stream.fileno())
            summary['candidate_sha256'] = file_hash(name)
            state['completed'] = summary
            save()
            os.replace(name, candidate)
        finally:
            Path(name).unlink(missing_ok=True)
    _atomic(report, lambda stream: stream.write(json.dumps(summary, indent=2, allow_nan=False).encode('utf-8')))
    return summary
