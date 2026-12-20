"""Verified native samples and versioned, external draft layer bundles."""
import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tifffile

from src.classic_settings import CLASSIC_VERSION, MARGIN, MAX_PIXELS
from src.classic_settings import MAX_CROP_SIDE as MAX_CROP_SIDE  # Also used by classic_dialog.
from src.image_io import inspect_tiff, read_tiff_region, read_tiff_overview
from src.tile_edits import file_sha256, tile_edit_signature
from . import service
from .dataset_identity import tile_matches
from .export_safety import publish_new, require_export_folder
from .file_revision import file_revision
from .mask_measurement_inputs import _Files, _original, _tile
from .microscopy_import import _read_instance_map
from .project import timestamp
from .project_ownership import require_current, require_owned_dataset, require_owned_path
from .provenance import runtime_provenance
from .storage_names import version_path
from .tile_pixels import tile_origin


def _source_path(project, source):
    path = Path(source['path'])
    if project is not None:
        require_current(project)
        path = require_owned_path(project, path)
        if not any(item == source for item in project.sources):
            raise ValueError('classic_changed')
    return path


def source_overview(source, channel, plane, *, project=None, cancelled=None):
    """Use a bounded display plane. Only load_source supplies analysis pixels."""
    path = _source_path(project, source)
    before = file_revision(path)
    service._check_cancel(cancelled)
    image, size = read_tiff_overview(path, channel, plane, 2048)
    service._check_cancel(cancelled)
    if file_revision(path) != before or size != (source['width'], source['height']):
        raise ValueError('classic_changed')
    return image, before


def load_source(source, channel, plane, *, project=None, cancelled=None, bbox=None, overview_revision=None):
    """Read the original, refusing to rebind a saved identity to changed pixels."""
    path = _source_path(project, source)
    before = file_revision(path)
    if overview_revision is not None and overview_revision != before:
        raise ValueError('classic_changed')
    info = inspect_tiff(path)
    w, h = info['width'], info['height']
    if bbox is None:
        bbox = (0, 0, w, h)
    x0, y0, x1, y1 = bbox
    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        raise ValueError('classic_region')
    left, top = max(0, x0-MARGIN), max(0, y0-MARGIN)
    right, bottom = min(w, x1+MARGIN), min(h, y1+MARGIN)
    if (right-left)*(bottom-top) > MAX_PIXELS:
        raise ValueError('classic_limit')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            service._check_cancel(cancelled)
            digest.update(block)
    sha = digest.hexdigest()
    if any(source.get(k, info[k]) != info[k] for k in ('axes', 'shape', 'dtype')) or (
            source.get('sha256', sha) != sha):
        raise ValueError('classic_changed')
    pixels = read_tiff_region(path, channel, plane, (left, top, right, bottom))
    if file_revision(path) != before or (before[-1] is None and file_sha256(path) != sha):
        raise ValueError('classic_changed')
    service._check_cancel(cancelled)
    metadata = dict(source_id=source.get('id'), name=path.name, series=0, channel=channel, plane=plane,
                    image_sha256=sha, storage='source', plane_axis=info['plane_axis'], axes=info['axes'],
                    calibration=info['calibration'], intensity_uses_synthetic_signal=False)
    return dict(pixels=pixels, metadata=metadata, project=project, source_shape=(h, w),
                origin=(left, top), limits=(x0-left, y0-top, x1-left, y1-top))


def load_tile(project, dataset, record, *, cancelled=None):
    """Resolve current v3 validity, image origin and bit depth like mask measurements."""
    require_owned_dataset(project, dataset)
    if dataset not in project.datasets:
        raise ValueError('classic_changed')
    manifest = service.dataset_manifest(dataset)
    tile_id = record['id'] if isinstance(record, dict) else record
    saved = next((r for r in manifest['tiles'] if r['id'] == tile_id), None)
    if manifest.get('schema_version') != 3 or not saved or not tile_matches(dataset, saved):
        raise ValueError('classic_changed')
    active, = service.tile_records(dataset, filename=saved['filename'], manifest=manifest)
    if active.get('edit_reference'):
        tile_edit_signature(dataset['path'])
    shape = manifest['image_shape']
    height, width = active['transform']['native_crop_shape']
    if height*width > MAX_PIXELS:
        raise ValueError('classic_limit')
    files = _Files(project, None, cancelled)
    valid, metadata = _tile(files, dataset, active, shape)
    run = manifest.get('run_info') or {}
    settings = run.get('settings') or dataset.get('settings') or {}
    metadata.update(dataset_id=dataset['id'], name=saved['filename'], source_id=dataset.get('source_id'),
                    series=0, channel=settings.get('channel', 0), plane=settings.get('plane', 0),
                    plane_axis=run.get('source_image', {}).get('plane_axis'),
                    calibration=run.get('calibration') or dict(pixel_size_um=settings.get('pixel_size_um')))
    pixels = _original(files, project, dataset, manifest, active, valid, metadata)
    service._check_cancel(cancelled)
    return dict(pixels=pixels, valid=valid, origin=tile_origin(active), source_shape=shape,
                metadata=metadata, project=project)


def load_binary(path, valid):
    """One foreground value and zero background. No shape conversion or implicit resizing."""
    layer, sha = _read_instance_map(Path(path), valid.shape, allow_one_bit=True)
    if (layer.min() < 0 or (layer[~valid] != 0).any()
            or ((layer != 0) & (layer != layer.max())).any()):
        raise ValueError('classic_binary')
    return layer != 0, sha


def export_layers(destination, pixels, valid, roi, result, metadata, *, reference=None,
                  reference_info=None, binary_sha=None, project=None, cancelled=None):
    """Stage all full-grid layers together. An interrupted write leaves no published set."""
    folder = require_export_folder(destination, project=project)
    target = version_path(folder, 'Classic')
    with TemporaryDirectory(dir=folder, prefix='.layers_') as temporary:
        stage = Path(temporary) / 'export'
        stage.mkdir()
        layers = dict(valid=valid, roi=roi, background=result.background, filtered=result.filtered,
                      threshold=result.threshold, mask=result.mask, instances=result.labels.astype(np.uint32))
        if reference is not None:
            layers['reference'] = reference
        for name, layer in layers.items():
            service._check_cancel(cancelled)
            data = layer.astype(np.uint8)*255 if layer.dtype == bool else layer
            tifffile.imwrite(stage / (name + '.tif'), data, photometric='minisblack', metadata={'axes': 'YX'})
        with (stage / 'particles.csv').open('x', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(result.components.dtype.names)
            for i, row in enumerate(result.components):
                if i % 256 == 0:
                    service._check_cancel(cancelled)
                writer.writerow(row.tolist())
        manifest = dict(
            format='SoLoData-Classic', version=CLASSIC_VERSION, status='draft', timestamp=timestamp(),
            source=metadata, params=result.params, summary=result.summary, binary_sha256=binary_sha,
            reference=reference_info, pixel_sha256=hashlib.sha256(pixels.tobytes()).hexdigest(),
            files={p.name: file_sha256(p) for p in stage.iterdir()}, runtime=runtime_provenance(),
        )
        (stage / 'manifest.json').write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf8')
        service._check_cancel(cancelled)
        publish_new(stage, target, project=project)
    return target
