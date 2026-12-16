"""Read original tile intensities using the saved partition and active validity."""
from pathlib import Path

import cv2
import numpy as np

from src.image_io import inspect_tiff, read_tiff_region
from src.partition_geometry import png_shape
from src.tile_edits import tile_artifact_path
from .dataset_identity import file_sha256, tile_matches
from .file_revision import file_revision
from .i18n import tr


def source_storage(info):
    """Name the verified source format, independently of the saved crop format."""
    return 'source_' + info.get('still_format', 'TIFF').lower()


def tile_origin(record):
    """Resolve the source origin independently of the model canvas transform."""
    crop = record.get('transform', {}).get('crop_bounds', record.get('crop_bounds'))
    if crop is None:
        crop = record.get('source_bbox')
    return crop[:2] if crop is not None else [record['x1'], record['y1']]


def tile_source_settings(dataset):
    """Use recorded preparation indices when a legacy project omits settings."""
    from .service import dataset_manifest
    return dataset.get('settings') or dataset_manifest(dataset).get('run_info', {}).get('settings', {})


def read_original_tile_region(project, dataset, record, bounds, valid):
    """Keep source bit depth and apply the existing, possibly edited ownership.

    Prefer an explicitly associated raw export for large compressed TIFFs. Never
    infer a source from a similarly named file or an imported manifest's path.
    """
    from .service import dataset_manifest
    manifest = dataset_manifest(dataset)
    x0, y0, x1, y1 = bounds
    raw_base = dataset.get('raw_path')
    raw_path = None
    if raw_base and Path(raw_base).is_dir():
        saved_record = next(r for r in manifest['tiles'] if r['id'] == record['id'])
        raw_path = tile_artifact_path(raw_base, saved_record, 'native_filename')
    if raw_path is not None and raw_path.is_file():
        raw_manifest = dataset_manifest(dict(path=raw_base))
        if (raw_manifest['tiles'] != manifest['tiles']
                or raw_manifest['image_shape'] != manifest['image_shape']
                or raw_manifest.get('run_info') != manifest.get('run_info')):
            raise ValueError(tr('Original tiles do not match the saved partition.'))
        path = raw_path
        before = file_revision(path)
        if 'raw_revision' in dataset and not tile_matches(
                dict(path=raw_base, content_revision=dataset['raw_revision']), saved_record, cached=True):
            raise ValueError(tr('Original tiles do not match the saved partition.'))
        shape = png_shape(path)
        active_shape = png_shape(tile_artifact_path(dataset['path'], record, 'native_filename'))
        if shape != active_shape or shape[0] * shape[1] > 32_000_000:
            raise ValueError(tr('Original tiles do not match the saved partition.'))
        image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
        if image is None or image.ndim != 2 or image.shape != shape:
            raise ValueError(tr('Original tiles do not match the saved partition.'))
        image = image[y0:y1, x0:x1].copy()
        storage = 'prepared_raw'
    else:
        source = next((s for s in project.sources if s['id'] == dataset.get('source_id')), None)
        source_path = source['path'] if source else dataset.get('source_path')
        if not source_path or not Path(source_path).is_file():
            raise ValueError(tr('Original pixels are unavailable. Restore the project source image or its saved raw tiles.'))
        path = Path(source_path)
        before = file_revision(path)
        recorded = manifest.get('run_info', {}).get('source', {})
        stat = path.stat()
        expected = recorded.get('sha256') or (dataset.get('source_signature') or {}).get('sha256')
        if (recorded.get('size_bytes', stat.st_size) != stat.st_size
                or (expected and file_sha256(path, cached=True) != expected)
                or recorded.get('mtime_ns', stat.st_mtime_ns) != stat.st_mtime_ns):
            raise ValueError(tr('The source image changed since preparation. Restore the matching source or prepare a new dataset.'))
        info = inspect_tiff(path)
        if [info['height'], info['width']] != manifest['image_shape']:
            raise ValueError(tr('Original tiles do not match the saved partition.'))
        settings = manifest.get('run_info', {}).get('settings') or tile_source_settings(dataset)
        ox, oy = tile_origin(record)
        try:
            image = read_tiff_region(path, settings.get('channel', 0), settings.get('plane', 0),
                                     [ox+x0, oy+y0, ox+x1, oy+y1])
        except BufferError as error:
            raise ValueError(tr('This image needs a full decode larger than 64 MiB. Use an uncompressed TIFF or a prepared native tile.')) from error
        storage = source_storage(info)
    if (image.shape != valid.shape or image.dtype not in (np.uint8, np.uint16)
            or file_revision(path) != before):
        raise ValueError(tr('The image changed. Reopen the region.'))
    image[~valid] = 0
    return image, path, before, storage
