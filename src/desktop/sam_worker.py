"""Optional torch process. Scientific arrays cross the boundary as local NPZ files."""
import importlib.metadata
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import time
import traceback
from zipfile import BadZipFile

import numpy as np

from src.default_settings import ANNOTATION_DEFAULTS
from .sam_backend import (EFFICIENT_SAM_POINT_LIMIT, EFFICIENT_SAM_REVISION, OFFICIAL_WEIGHTS, SAM_PROFILES,
                          SamError, SamModel, SamRequest, SamResult, array_hash, digest,
                          prepare_image, read_protocol_json, supported_modes)


_PROTOCOL_STREAM = None
_JOB_DIRECTORY = None


def progress(message, **details):
    event = dict(type='progress', message=message, **details)
    if _JOB_DIRECTORY is not None:
        event['job_directory'] = str(_JOB_DIRECTORY)
    encoded = json.dumps(event)
    print(encoded, flush=True)
    if _PROTOCOL_STREAM is not None and sys.stdout is not _PROTOCOL_STREAM:
        print(encoded, file=_PROTOCOL_STREAM, flush=True)


class Sam2Cache:
    """At most one model and one image embedding, private to one worker process."""

    def __init__(self):
        self.device_lease = None
        self.clear()

    def clear(self):
        self.model_key = None
        self.image_key = None
        self.predictor = None
        self.processor = None
        self.embeddings = None


def _synchronize(torch, device):
    if torch is not None and device == 'cuda':
        torch.cuda.synchronize()


def _prompts(request):
    points = np.asarray([(x, y) for x, y, _ in request.points], np.float32) if request.points else None
    labels = np.asarray([label for _, _, label in request.points], np.int32) if request.points else None
    box = np.asarray(request.box, np.float32) if request.box else None
    return points, labels, box


def _execution_provenance(network, requested_device, embedding=None):
    """Measure model placement; a requested CUDA flag is not execution evidence."""
    parameters = list(network.parameters())
    if not parameters or any(parameter.device.type != requested_device for parameter in parameters):
        raise SamError('SAM model did not run on the selected device.', 'device')
    devices = {str(parameter.device) for parameter in parameters}
    if len(devices) != 1:
        raise SamError('SAM model did not run on the selected device.', 'device')
    execution = dict(requested_device=requested_device, actual_device=devices.pop(),
                     parameter_dtypes=sorted({str(parameter.dtype) for parameter in parameters}),
                     parameter_count=sum(parameter.numel() for parameter in parameters),
                     autocast_enabled=False)
    if embedding is not None:
        if str(embedding.device) != execution['actual_device']:
            raise SamError('SAM model did not run on the selected device.', 'device')
        execution.update(embedding_device=str(embedding.device), embedding_dtype=str(embedding.dtype))
    return execution


def _finish_execution(execution, torch):
    """Collect synchronized allocator peaks from the device that held the model."""
    if execution['requested_device'] != 'cuda':
        return execution
    device = torch.device(execution['actual_device'])
    torch.cuda.synchronize(device)
    properties = torch.cuda.get_device_properties(device)
    return dict(execution, gpu_name=properties.name,
                gpu_compute_capability=[properties.major, properties.minor],
                gpu_total_memory_bytes=properties.total_memory,
                peak_allocated_bytes=torch.cuda.max_memory_allocated(device),
                peak_reserved_bytes=torch.cuda.max_memory_reserved(device),
                torch_cuda_version=torch.version.cuda)


def _sam1_interactive(model, request, rgb):
    from .segmentation_trainer import load_predictor

    progress('Loading SAM1 checkpoint')
    predictor = load_predictor(model.checkpoint, model.profile, model.device, train_decoder=False)
    _execution_provenance(predictor.model, model.device)
    progress('Computing SAM1 image embedding')
    predictor.set_image(rgb)
    points, labels, box = _prompts(request)
    progress('Predicting SAM1 mask')
    masks, scores, _ = predictor.predict(point_coords=points, point_labels=labels, box=box,
                                         multimask_output=False, return_logits=False)
    execution = _execution_provenance(predictor.model, model.device, predictor.get_image_embedding())
    return list(masks), [float(score) for score in scores], dict(
        _sam1_library(), mode='interactive',
        model_input_normalization='SAM official predictor RGB normalization',
        internal_resize='SAM ResizeLongestSide 1024, padded model canvas',
        parameters=dict(multimask_output=False, return_logits=False), execution=execution)


def _sam1_library():
    library = 'segment-anything-py'
    try:
        version = importlib.metadata.version(library)
    except importlib.metadata.PackageNotFoundError:
        library = 'segment-anything'
        version = importlib.metadata.version(library)
    return dict(library=library, library_version=version)


def _automatic_rgb(rgb):
    """Retain the μSAM automatic modes' model-only min–max input."""
    image = rgb.astype(np.float32)
    image -= image.min(axis=(0, 1), keepdims=True)
    image /= image.max(axis=(0, 1), keepdims=True) + 1.e-7
    return (image * 255).astype(np.uint8)


def _automatic_limit(maximum, image_size):
    return min(maximum, max(1, ANNOTATION_DEFAULTS['max_proposal_pixels'] // image_size))


def _sam1_amg(model, request, rgb):
    from .sam1_automatic import generate_automatic_masks
    from .segmentation_trainer import load_predictor

    parameters = dict(request.parameters)
    initialize = dict(points_per_side=int(parameters.pop('points_per_side', 32)),
                      points_per_batch=int(parameters.pop('points_per_batch', 16)))
    if not all(1 <= value <= 64 for value in initialize.values()):
        raise SamError('AMG grid and batch size must be between 1 and 64.')
    generate = dict(pred_iou_thresh=float(parameters.pop('pred_iou_thresh', .88)),
                    stability_score_thresh=float(parameters.pop('stability_score_thresh', .95)))
    maximum = int(parameters.pop('max_proposals', 256))
    if not 1 <= maximum <= 1000 or parameters:
        raise SamError('Unsupported or excessive automatic segmentation parameters.')
    limit = _automatic_limit(maximum, request.image.size)

    progress('Loading SAM1 checkpoint')
    predictor = load_predictor(model.checkpoint, model.profile, model.device, train_decoder=False)
    execution = _execution_provenance(predictor.model, model.device)
    progress('Computing SAM1 automatic proposals')
    masks, scores, total = generate_automatic_masks(
        predictor.model, _automatic_rgb(rgb), **initialize, **generate, limit=limit,
        progress=lambda current, count: progress('Computing SAM1 automatic proposals', current=current, total=count),
    )
    return masks, scores, dict(
        _sam1_library(), mode='amg', model_input_normalization='per-channel minmax on model-only uint8 RGB',
        internal_resize='SAM ResizeLongestSide 1024, padded model canvas', spatial_ndim=2,
        parameters=dict(initialize=dict(initialize, crop_n_layers=0),
                        generate=dict(generate, min_mask_region_area=0),
                        box_nms=dict(iou_threshold=.7, implementation='numpy'),
                        max_proposals=maximum, transfer_limit=limit),
        total_proposals=total, omitted_proposals=max(0, total - len(masks)), execution=execution)


def _sam1_ais(model, request, rgb):
    from .sam1_ais import generate_instance_masks
    from .segmentation_trainer import load_predictor

    if not model.decoder:
        raise SamError('The selected μSAM checkpoint has no instance decoder.', 'decoder')
    parameters = dict(request.parameters)
    generate = {key: parameters.pop(key, default) for key, default in (
        ('center_distance_threshold', .5), ('boundary_distance_threshold', .5),
        ('foreground_threshold', .5), ('foreground_smoothing', 1.),
        ('distance_smoothing', 1.6), ('min_size', 0))}
    maximum = int(parameters.pop('max_proposals', 256))
    if not 1 <= maximum <= 1000 or parameters:
        raise SamError('Unsupported or excessive automatic segmentation parameters.')
    limit = _automatic_limit(maximum, request.image.size)

    progress('Loading SAM1 checkpoint')
    predictor = load_predictor(model.checkpoint, model.profile, model.device, train_decoder=False)
    progress('Computing SAM1 image embedding')
    predictor.set_image(_automatic_rgb(rgb))
    execution = _execution_provenance(predictor.model, model.device, predictor.get_image_embedding())
    progress('Computing SAM1 automatic proposals')
    masks, total = generate_instance_masks(predictor, model.decoder, limit=limit, **generate)
    return masks, [0.] * len(masks), dict(
        _sam1_library(), mode='ais', model_input_normalization='per-channel minmax on model-only uint8 RGB',
        internal_resize='SAM ResizeLongestSide 1024, padded model canvas',
        spatial_ndim=2,
        parameters=dict(initialize={}, generate=generate, max_proposals=maximum, transfer_limit=limit),
        total_proposals=total, omitted_proposals=max(0, total - len(masks)),
        instance_decoder=model.decoder, instance_decoder_architecture='μSAM 2D SAM UNETR',
        instance_postprocessing='SoLoData NumPy 2D marker watershed', execution=execution)


def _prepared_embedding_key(request, rgb, model_key):
    # Legacy embeddings can be reused when changed native pixels/validity give
    # identical RGB. Opt-in contrast also binds the resolved native cutoffs.
    identity = dict(rgb=array_hash(rgb), context=request.context, model=model_key)
    if request.input_normalization is not None:
        identity['preparation'] = request.image_preparation()
    return digest(identity)


def _sam2(model, request, rgb, *, cache=None, model_identity=None, torch=None, image_key=None):
    reusable = cache is not None
    cache = cache if reusable else Sam2Cache()
    try:
        return _sam2_cached(model, request, rgb, cache, reusable, model_identity, torch, image_key)
    except Exception:
        # set_image and predict may leave partial CUDA tensors or predictor
        # state behind. No failed request may seed the following request.
        cache.clear()
        raise


def _sam2_cached(model, request, rgb, cache, reusable, model_identity, torch, image_key):
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    config = SAM_PROFILES[model.profile]['config']
    # The worker validated this identity against local checkpoint bytes before
    # accepting the request. One-shot callers do not need a cache identity.
    model_key = digest(model_identity or model.identity()) if reusable else None
    model_hit = reusable and cache.predictor is not None and cache.model_key == model_key
    timings = dict(model_load=0., embedding=0., predict=0.)
    if not model_hit:
        cache.clear()
        progress('Loading SAM 2.1 checkpoint')
        started = time.perf_counter()
        # The image API needs neither the video predictor nor the optional
        # CUDA connected-components extension. Never fill holes implicitly.
        network = build_sam2(config, model.checkpoint, device=model.device,
                             apply_postprocessing=False)
        _execution_provenance(network, model.device)
        predictor = SAM2ImagePredictor(network, max_hole_area=0., max_sprinkle_area=0.)
        _synchronize(torch, model.device)
        timings['model_load'] = time.perf_counter() - started
        cache.predictor, cache.model_key = predictor, model_key
    else:
        predictor = cache.predictor
        network = predictor.model
    image_key = image_key or _prepared_embedding_key(request, rgb, model_key)
    embedding_hit = model_hit and cache.image_key == image_key
    if not embedding_hit:
        cache.image_key = None
        progress('Computing SAM 2.1 image embedding')
        _synchronize(torch, model.device)
        started = time.perf_counter()
        predictor.set_image(rgb)
        _synchronize(torch, model.device)
        timings['embedding'] = time.perf_counter() - started
        cache.image_key = image_key
    points, labels, box = _prompts(request)
    progress('Predicting SAM 2.1 mask')
    _synchronize(torch, model.device)
    started = time.perf_counter()
    masks, scores, _ = predictor.predict(point_coords=points, point_labels=labels, box=box,
                                         multimask_output=False, return_logits=False)
    _synchronize(torch, model.device)
    timings['predict'] = time.perf_counter() - started
    execution = _execution_provenance(network, model.device, predictor.get_image_embedding())
    if (not isinstance(masks, np.ndarray) or masks.ndim != 3
            or masks.shape[1:] != request.image.shape):
        raise SamError('SAM returned an invalid response.', 'protocol')
    input_dtype = str(masks.dtype)
    if masks.dtype == np.dtype(bool):
        binary = masks
        conversion = 'identity_bool'
    elif np.issubdtype(masks.dtype, np.floating):
        # The pinned official image API thresholds when return_logits=False,
        # then casts its binary tensors to float32 on NumPy export. Validate
        # exact 0/1 values before conversion; never threshold arbitrary logits.
        if not np.isfinite(masks).all() or not ((masks == 0) | (masks == 1)).all():
            raise SamError('SAM returned an invalid response.', 'protocol')
        binary = masks == 1
        conversion = 'finite_binary_0_or_1_to_bool'
    else:
        raise SamError('SAM returned an invalid response.', 'protocol')
    return list(binary), [float(score) for score in scores], dict(
        library='SAM-2', library_version=importlib.metadata.version('SAM-2'),
        config=config, mode='interactive', model_input_normalization='SAM2 RGB normalization',
        internal_resize='SAM2 official image transform to 1024x1024 model input',
        adapter_mask_conversion=dict(input_dtype=input_dtype, output_dtype='bool', operation=conversion),
        execution=execution,
        cache=dict(model_hit=bool(model_hit), embedding_hit=bool(embedding_hit)),
        timings_seconds=timings,
        parameters=dict(multimask_output=False, return_logits=False, max_hole_area=0., max_sprinkle_area=0.,
                        apply_postprocessing=False))


def _efficient_sam(model, request, rgb, *, torch, cache=None, model_identity=None, image_key=None):
    """Predict one object with the author's scripted ViT-Tiny model."""
    cache = cache if cache is not None else Sam2Cache()
    model_key = digest(model_identity or model.identity())
    model_hit = cache.predictor is not None and cache.model_key == model_key
    if not model_hit:
        cache.clear()
        progress('Loading EfficientSAM checkpoint')
        # A TorchScript archive contains executable operations. Verify the exact
        # serialized bytes passed to jit.load, even for a manually chosen file.
        asset = OFFICIAL_WEIGHTS[model.profile]
        with Path(model.checkpoint).open('rb') as stream:
            data = stream.read(asset['size_bytes'] + 1)
        checkpoint_digest = hashlib.sha256(data).hexdigest()
        if 'sha256:' + checkpoint_digest != asset['checksum']:
            raise SamError('Select the official EfficientSAM ViT-Tiny TorchScript checkpoint.', 'checkpoint')
        if model_identity is not None and checkpoint_digest != model_identity['checkpoint_sha256']:
            raise SamError('SAM checkpoint changed during the request.', 'stale')
        cache.predictor = torch.jit.load(BytesIO(data), map_location=model.device).eval()
        cache.model_key = model_key
    network = cache.predictor
    if image_key is None:
        if rgb is None:
            rgb, _ = prepare_image(request.image, valid=request.valid, normalization=request.input_normalization)
        image_key = _prepared_embedding_key(request, rgb, model_key)
    embedding_hit = model_hit and image_key == cache.image_key
    if not embedding_hit:
        if rgb is None:
            rgb, _ = prepare_image(request.image, valid=request.valid, normalization=request.input_normalization)
        image = torch.from_numpy(rgb).permute(2, 0, 1).unsqueeze(0).to(model.device, torch.float32) / 255.
        cache.embeddings = network.get_image_embeddings(image)
        cache.image_key = image_key

    points = [[x, y] for x, y, _ in request.points]
    labels = [label for _, _, label in request.points]
    if request.box:
        x0, y0, x1, y1 = request.box
        points.extend(([x0, y0], [x1, y1]))
        labels.extend((2, 3))
    coords = torch.tensor([[points]], device=model.device, dtype=torch.float32)
    tags = torch.tensor([[labels]], device=model.device, dtype=torch.int64)
    height, width = request.image.shape
    progress('Predicting EfficientSAM mask')
    logits, scores = network.predict_masks(cache.embeddings, coords, tags, True, height, width, height, width)
    if (tuple(logits.shape) != (1, 1, 3, height, width) or tuple(scores.shape) != (1, 1, 3)
            or not torch.isfinite(logits).all().item() or not torch.isfinite(scores).all().item()):
        raise SamError('SAM returned an invalid response.', 'protocol')
    best = int(scores[0, 0].argmax().item())
    mask = (logits[0, 0, best] >= 0.).cpu().numpy()
    return [mask], [scores[0, 0, best].item()], dict(
        library='EfficientSAM', library_version=EFFICIENT_SAM_REVISION, mode='interactive',
        architecture='EfficientSAM ViT-Tiny', internal_resize='EfficientSAM native XY to 1024x1024',
        model_input_normalization='RGB / 255 followed by EfficientSAM channel mean and standard deviation',
        parameters=dict(multimask_output=True, selection='highest_predicted_iou', candidate=best,
                        mask_threshold=0., threshold_inclusive=True, max_prompt_coordinates=EFFICIENT_SAM_POINT_LIMIT),
        execution=_execution_provenance(network, model.device, cache.embeddings),
        cache=dict(model_hit=model_hit, embedding_hit=embedding_hit))


def _sam3(model, request, rgb, *, cache=None, model_identity=None, image_key=None):
    """Use the local Transformers image tracker for one native-grid object."""
    from PIL import Image
    import torch
    from transformers import Sam3TrackerModel, Sam3TrackerProcessor

    cache = cache if cache is not None else Sam2Cache()
    model_key = digest(model_identity or model.identity())
    model_hit = cache.predictor is not None and cache.model_key == model_key
    if not model_hit:
        cache.clear()
        progress('Loading SAM 3 checkpoint')
        network, info = Sam3TrackerModel.from_pretrained(
            model.checkpoint, local_files_only=True, use_safetensors=True,
            dtype=torch.float32, output_loading_info=True)
        if info['missing_keys'] or info['mismatched_keys']:
            # Loading a detector-only checkpoint must never produce proposals
            # from a randomly initialized prompt encoder or mask decoder.
            raise SamError('SAM 3 checkpoint is missing required tracker parameters.', 'checkpoint')
        cache.processor = Sam3TrackerProcessor.from_pretrained(model.checkpoint, local_files_only=True)
        cache.predictor = network.eval().to(model.device)
        cache.model_key = model_key

    network, processor = cache.predictor, cache.processor
    image_key = image_key or _prepared_embedding_key(request, rgb, model_key)
    embedding_hit = model_hit and image_key == cache.image_key
    options = {}
    if request.points:
        options['input_points'] = [[[[x, y] for x, y, _ in request.points]]]
        options['input_labels'] = [[[label for _, _, label in request.points]]]
    if request.box:
        options['input_boxes'] = [[list(request.box)]]
    # Preserve (height, width) independently of the resized image and XY prompts.
    native_size = [list(request.image.shape)]
    if embedding_hit:
        inputs = processor(original_sizes=native_size, return_tensors='pt', **options).to(model.device)
        inputs['image_embeddings'] = cache.embeddings
    else:
        cache.image_key, cache.embeddings = None, None
        inputs = processor(images=Image.fromarray(rgb), return_tensors='pt', **options).to(model.device)
    progress('Predicting SAM 3 mask')
    outputs = network(**inputs, multimask_output=False)
    if (outputs.iou_scores.shape != (1, 1, 1) or outputs.pred_masks.shape[:3] != (1, 1, 1)
            or not torch.isfinite(outputs.pred_masks).all().item()):
        raise SamError('SAM returned an invalid response.', 'protocol')
    masks = processor.post_process_masks(outputs.pred_masks.cpu(), native_size)
    if len(masks) != 1 or tuple(masks[0].shape) != (1, 1, *request.image.shape):
        raise SamError('SAM returned an unexpected mask size.', 'protocol')
    mask = masks[0][0, 0].numpy()
    if mask.dtype != np.dtype(bool):
        raise SamError('SAM returned an invalid response.', 'protocol')
    cache.embeddings, cache.image_key = outputs.image_embeddings, image_key
    return [mask], [outputs.iou_scores.item()], dict(
        library='transformers', library_version=importlib.metadata.version('transformers'),
        architecture='Sam3TrackerModel', mode='interactive',
        internal_resize=dict(processor.image_processor.size),
        model_input_normalization='Sam3TrackerProcessor from local processor_config.json',
        parameters=dict(multimask_output=False, mask_threshold=0., max_hole_area=0., max_sprinkle_area=0.),
        execution=_execution_provenance(network, model.device, cache.embeddings[-1]),
        cache=dict(model_hit=model_hit, embedding_hit=embedding_hit))


def _read_request(directory):
    """Validate local wire data before importing any optional model library."""
    try:
        document = read_protocol_json(directory / 'request.json')
        required = {'schema_version', 'key', 'image_key', 'model', 'model_identity',
                    'context', 'points', 'box', 'mode', 'parameters'}
        if (not isinstance(document, dict) or not required.issubset(document)
                or type(document['schema_version']) is not int or document['schema_version'] != 1
                or not isinstance(document['key'], str) or not document['key']
                or not isinstance(document['image_key'], str) or not document['image_key']
                or not isinstance(document['model'], dict) or not isinstance(document['model_identity'], dict)):
            raise SamError('SAM request has an invalid structure.', 'protocol')
        model = SamModel(**document['model'])
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise SamError('SAM request has an invalid structure.', 'protocol') from error
    model_identity = model.validate()
    if model_identity != document['model_identity']:
        raise SamError('SAM checkpoint changed during the request.', 'stale')
    try:
        with (directory / 'input.npz').open('rb') as stream:
            loaded = np.load(stream, allow_pickle=False)
            if not isinstance(loaded, np.lib.npyio.NpzFile):
                raise SamError('SAM request has an invalid structure.', 'protocol')
            with loaded as archive:
                if sorted(archive.files) != ['image', 'valid']:
                    raise SamError('SAM request has an invalid structure.', 'protocol')
                request = SamRequest(archive['image'], archive['valid'], document['context'], document['points'],
                                     document['box'], document['mode'], document['parameters'])
    except (OSError, ValueError, TypeError, KeyError, EOFError, BadZipFile) as error:
        raise SamError('SAM request has an invalid structure.', 'protocol') from error
    if model.identity() != model_identity:
        raise SamError('SAM checkpoint changed during the request.', 'stale')
    key, image_key = request.keys(model_identity)
    if request.mode not in supported_modes(model):
        raise SamError('This model does not support the selected automatic mode or its instance decoder is missing.')
    if key != document['key'] or image_key != document['image_key']:
        raise SamError('SAM request pixels or parameters changed.', 'stale')
    return document, model, request


def _run_request(directory, *, cache=None):
    started = time.perf_counter()
    response = dict(schema_version=1, key='')
    model = None
    one_shot_lease = None
    try:
        # Preserve a valid echo key even if later payload validation fails.
        try:
            incoming = read_protocol_json(directory / 'request.json')
            if isinstance(incoming, dict) and isinstance(incoming.get('key'), str):
                response['key'] = incoming['key']
        except (OSError, ValueError, TypeError):
            pass
        document, model, request = _read_request(directory)
        if model.device == 'cuda':
            from .segmentation_lock import gpu_lease
            if cache is None:
                one_shot_lease = gpu_lease().acquire()
            elif cache.device_lease is None:
                cache.device_lease = gpu_lease().acquire()
        progress('Loading optional local SAM dependencies')
        import torch
        torch.set_num_threads(min(4, os.cpu_count() or 1))
        if model.device == 'cuda' and not torch.cuda.is_available():
            raise SamError('CUDA is unavailable in the optional SAM environment. Select CPU or install a compatible CUDA build.', 'device')
        if model.device == 'cuda':
            # Reset per request. Retained model/embedding tensors remain in the
            # current allocation and are therefore included in warm peaks.
            torch.cuda.reset_peak_memory_stats()
        if model.backend == 'efficient_sam':
            # Its warm decoder only needs the embedding. _read_request already
            # verified the native pixels, validity, model and preparation.
            rgb, preparation = None, request.image_preparation()
        else:
            rgb, preparation = prepare_image(request.image, valid=request.valid,
                                             normalization=request.input_normalization)
        contrast_image_key = document['image_key'] if request.input_normalization is not None else None
        with torch.inference_mode():
            if model.backend == 'micro_sam':
                if cache is not None:
                    cache.clear()
                predict = {'interactive': _sam1_interactive, 'amg': _sam1_amg, 'ais': _sam1_ais}[request.mode]
                masks, scores, provenance = predict(model, request, rgb)
            elif model.backend == 'sam2':
                masks, scores, provenance = _sam2(model, request, rgb, cache=cache,
                                                  model_identity=document['model_identity'], torch=torch,
                                                  image_key=contrast_image_key)
            elif model.backend == 'sam3':
                masks, scores, provenance = _sam3(model, request, rgb, cache=cache,
                                                  model_identity=document['model_identity'], image_key=contrast_image_key)
            elif model.backend == 'efficient_sam':
                masks, scores, provenance = _efficient_sam(model, request, rgb, torch=torch, cache=cache,
                                                           model_identity=document['model_identity'],
                                                           image_key=document['image_key'])
            else:
                raise SamError('Unsupported SAM model profile.')
        provenance['execution'] = _finish_execution(provenance['execution'], torch)
        checked = SamResult.from_arrays(document['key'], request, masks, scores, provenance)
        mask_arrays = {f'mask_{index:05d}': mask for index, mask in enumerate(masks)}
        with (directory / 'result.tmp').open('xb') as result_file:
            np.savez_compressed(result_file, **mask_arrays)
        os.replace(directory / 'result.tmp', directory / 'result.npz')
        provenance = checked.provenance
        provenance.update(document['model_identity'], preparation=preparation, context=request.context,
                          points=request.points, box=request.box, image_key=document['image_key'],
                          source='model_proposal', reviewed=False, device=model.device,
                          torch_version=torch.__version__, checkpoint_path=str(Path(model.checkpoint).resolve()))
        provenance['worker'] = dict(persistent=cache is not None, pid=os.getpid())
        provenance.setdefault('cache', dict(model_hit=False, embedding_hit=False))
        provenance.setdefault('timings_seconds', {})['request_total'] = time.perf_counter() - started
        response.update(mask_keys=list(mask_arrays), mask_domain='native_before_validity',
                        scores=checked.scores, provenance=provenance)
        progress('Local SAM proposal ready for review')
    except (ModuleNotFoundError, ImportError) as error:
        if cache is not None:
            cache.clear()
        message = 'Optional SAM dependencies are unavailable. Run tools/install_sam.ps1; manual annotation remains available.'
        if model is not None and model.backend == 'sam3':
            message = 'SAM 3 dependencies are unavailable. Run tools/install_sam3.ps1 and choose the SAM 3 worker.'
        response = dict(schema_version=1, key=response['key'], error=message,
                        details=str(error), code='dependencies')
        traceback.print_exc()
    except Exception as error:
        if cache is not None:
            cache.clear()
        code = getattr(error, 'code', 'backend')
        message = str(error) or type(error).__name__
        if 'out of memory' in message.lower():
            code = 'memory'
            message = 'SAM ran out of memory. The draft is retained. Use a smaller region, CPU, or a smaller AMG batch.'
        response = dict(schema_version=1, key=response['key'], error=message, code=code)
        traceback.print_exc()
    finally:
        if one_shot_lease is not None:
            one_shot_lease.close()
    temporary = directory / 'response.tmp'
    temporary.write_text(json.dumps(response, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    os.replace(temporary, directory / 'response.json')
    return 1 if response.get('error') else 0


def _session_main(anchor, *, input_stream=None, output_stream=None):
    """Consume private stdin commands; job files remain the scientific protocol."""
    global _PROTOCOL_STREAM, _JOB_DIRECTORY
    input_stream = input_stream if input_stream is not None else sys.stdin
    output_stream = output_stream if output_stream is not None else sys.stdout
    anchor = Path(anchor).resolve(strict=True)
    if not anchor.is_dir():
        raise SamError('SAM request has an invalid structure.', 'protocol')
    cache = Sam2Cache()
    original_protocol, original_job = _PROTOCOL_STREAM, _JOB_DIRECTORY
    _PROTOCOL_STREAM = output_stream
    print(json.dumps(dict(type='ready', schema_version=1)), file=output_stream, flush=True)
    try:
        while True:
            line = input_stream.readline(65537)
            if not line:
                return 0
            if len(line) > 65536 or not line.endswith('\n'):
                raise SamError('SAM request has an invalid structure.', 'protocol')
            command = json.loads(line)
            if (not isinstance(command, dict) or set(command) != {'job_directory'}
                    or not isinstance(command['job_directory'], str)):
                raise SamError('SAM request has an invalid structure.', 'protocol')
            supplied = Path(command['job_directory'])
            if not supplied.is_absolute():
                raise SamError('SAM request has an invalid structure.', 'protocol')
            directory = supplied.resolve(strict=True)
            # The controller anchors a session in its first job. All later
            # jobs must be siblings; no command selects another project tree.
            if (directory.parent != anchor.parent or not directory.is_dir()
                    or not (directory / 'request.json').is_file()
                    or not (directory / 'input.npz').is_file()
                    or any((directory / name).exists() for name in ('response.json', 'result.npz', 'result.tmp'))):
                raise SamError('SAM request has an invalid structure.', 'protocol')
            _JOB_DIRECTORY = directory
            with (directory / 'worker.log').open('a', encoding='utf-8', buffering=1) as log:
                # Model libraries may print arbitrary diagnostics. Keep stdout
                # reserved for JSON transport and retain diagnostics per job.
                with redirect_stdout(log), redirect_stderr(log):
                    exit_code = _run_request(directory, cache=cache)
            print(json.dumps(dict(type='complete', job_directory=str(directory), ok=exit_code == 0)),
                  file=output_stream, flush=True)
            _JOB_DIRECTORY = None
    finally:
        cache.clear()
        if cache.device_lease is not None:
            cache.device_lease.close()
        _PROTOCOL_STREAM, _JOB_DIRECTORY = original_protocol, original_job


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) == 2 and arguments[0] == '--session':
        return _session_main(arguments[1])
    if len(arguments) != 1:
        raise SamError('SAM request has an invalid structure.', 'protocol')
    return _run_request(Path(arguments[0]).resolve())


if __name__ == '__main__':
    raise SystemExit(main())
