"""Run a checked recipe against registered sources, one atomic export per image."""
import csv
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from scipy import ndimage
import tifffile

from src import image_io
from src.app_settings import PipelineCancelled
from src.classic_layers import plan_region, run_classic
from src.image_io import inspect_tiff, read_tiff_region
from src.mask_metrics import METHODS, mask_metrics
from .export_safety import publish_new, require_export_folder
from .file_revision import file_revision
from .project import timestamp
from .project_ownership import require_current, require_owned_path
from .provenance import runtime_provenance
from .recipe_defaults import RECIPE_DEFAULTS as D
from .recipe_format import RESULT_FORMAT, Recipe, canonical, read_document
from .roi_sets import scales
from .service import _check_cancel
from .storage_names import version_path

_FILES = ('measurements.csv', 'instances.tif')


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    info: dict | None = None
    error: str = ''


@dataclass(frozen=True)
class Batch:
    recipe: Recipe
    runtime: dict
    sources: tuple


@dataclass(frozen=True)
class Draft:
    identity: dict
    folder: Path
    pixels: np.ndarray
    labels: np.ndarray
    slices: list
    summary: dict


def _sha256(path, cancelled):
    revision = file_revision(path)
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while True:
            _check_cancel(cancelled)
            chunk = stream.read(4 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    if file_revision(path) != revision:
        raise ValueError('recipe_changed')
    return digest.hexdigest()


def _inspect(project, item, recipe, cancelled):
    path = require_owned_path(project, item['path'])
    revision = file_revision(path)
    info = inspect_tiff(path)
    if any(item.get(k, info[k]) != info[k] for k in ('axes', 'shape', 'dtype')):
        raise ValueError('recipe_changed')
    if recipe.channel >= info['channels']:
        raise ValueError('recipe_channel')
    if recipe.plane >= info['plane_count']:
        raise ValueError('recipe_plane')
    h, w = info['height'], info['width']
    bounds = recipe.bounds or (0, 0, w, h)
    if bounds[2] > w or bounds[3] > h:
        raise ValueError('recipe_bounds')
    region = plan_region(dict(recipe.params), (h, w), bounds)
    # Only probe oversized inputs. The region reader can map these or refuse
    # them before decoding, even when the requested rectangle is tiny.
    limit = image_io.REGION_DECODE_BYTES
    if math.prod(info['shape']) * np.dtype(info['dtype']).itemsize > limit:
        try:
            owner = image_io.open_tiff_array(info, max_decode_bytes=limit)
        except BufferError as error:
            raise ValueError('recipe_decode') from error
        image_io._close_mapping(owner)
    sha = _sha256(path, cancelled)
    if sha != item.get('sha256', sha) or revision != file_revision(path):
        raise ValueError('recipe_changed')
    return dict(source_id=item['id'], name=path.name, sha256=sha, series=0, channel=recipe.channel,
                plane=recipe.plane, bbox=list(bounds), read_region=list(region),
                **{k: info[k] for k in ('axes', 'shape', 'width', 'height', 'plane_axis', 'dtype', 'calibration')})


def preflight(project, recipe, *, progress=None, cancelled=None):
    """Read headers and content hashes. Never create results or change a project here."""
    require_current(project)
    sources = []
    active = project.active_sources
    ids = [item['id'] for item in active]
    if len(set(ids)) != len(ids) or not isinstance(recipe, Recipe):
        raise ValueError('recipe_invalid')
    for index, item in enumerate(active):
        _check_cancel(cancelled)
        name = Path(item['path']).name
        if progress:
            progress(name, index, len(active))
        try:
            info = _inspect(project, item, recipe, cancelled)
            source = Source(item['id'], name, info)
        except PipelineCancelled:
            raise
        except (OSError, ValueError, KeyError, TypeError, OverflowError, BufferError,
                IndexError, RuntimeError, SyntaxError) as error:
            reason = 'recipe_missing' if isinstance(error, FileNotFoundError) else str(error)
            sources.append(Source(item['id'], name, error=reason or 'recipe_read'))
        else:
            sources.append(source)
    return Batch(recipe, runtime_provenance(), tuple(sources))


def _verify(project, info, cancelled):
    require_current(project)
    item = next((item for item in project.sources if item['id'] == info['source_id']), None)
    if not item:
        raise ValueError('recipe_changed')
    path = require_owned_path(project, item['path'])
    if (path.name != info['name'] or _sha256(path, cancelled) != info['sha256']
            or item.get('sha256', info['sha256']) != info['sha256']):
        raise ValueError('recipe_changed')
    return path


def _completed(folder, identity, cancelled):
    """Never trust paths from an external manifest. Recheck both fixed payloads."""
    for path in folder.glob('Recipe_*'):
        _check_cancel(cancelled)
        if not re.fullmatch(r'Recipe_\d{3,5}', path.name):
            continue
        try:
            manifest = path / 'manifest.json'
            if manifest.resolve() != manifest or not manifest.is_file():
                continue
            data = read_document(manifest)
            if data['format'] != RESULT_FORMAT or data['identity'] != identity:
                continue
            if all((path / name).resolve() == path / name and (path / name).is_file()
                   and _sha256(path / name, cancelled) == data['files'][name] for name in _FILES):
                return path
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            continue
    return None


def prepare(project, batch, source, destination, *, cancelled=None):
    """Return a verified existing directory or a read-only preview for review."""
    if source not in batch.sources or not source.info:
        raise ValueError('recipe_read')
    folder = require_export_folder(destination, project=project)
    if not folder.is_dir():
        raise ValueError('recipe_destination')
    info, recipe = source.info, batch.recipe
    path = _verify(project, info, cancelled)
    identity = dict(recipe=recipe.document(), source=info, runtime=batch.runtime)
    existing = _completed(folder, identity, cancelled)
    if existing is not None:
        return existing
    left, top, right, bottom = info['read_region']
    x0, y0, x1, y1 = info['bbox']
    roi = np.s_[y0-top:y1-top, x0-left:x1-left]
    revision = file_revision(path)
    pixels = read_tiff_region(path, recipe.channel, recipe.plane, (left, top, right, bottom))
    if file_revision(path) != revision:
        raise ValueError('recipe_changed')
    _verify(project, info, cancelled)
    selected = np.zeros(pixels.shape, bool)
    selected[roi] = True
    result = run_classic(pixels, dict(recipe.params), roi=selected, origin=(left, top),
                         source_shape=(info['height'], info['width']), cancelled=cancelled)
    _check_cancel(cancelled)
    labels = result.labels[roi].copy()
    if labels.max() > D['max_components']:
        raise ValueError('recipe_count')
    slices = ndimage.find_objects(labels)
    if any(s is None for s in slices):
        raise ValueError('recipe_labels')
    cropped = pixels[roi].copy()
    cropped.flags.writeable = labels.flags.writeable = False
    return Draft(identity, folder, cropped, labels, slices, result.summary)


def _write_rows(file, draft, ids, result_id, cancelled):
    info = draft.identity['source']
    x0, y0, _, _ = info['bbox']
    xy = scales(info['calibration'], None)
    with file.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['result_id', 'source_sha256', 'series', 'channel', 'plane',
                                                    'instance_id', *METHODS])
        writer.writeheader()
        for ident in ids:
            _check_cancel(cancelled)
            ys, xs = draft.slices[ident-1]
            mask = draft.labels[ys, xs] == ident
            metrics = mask_metrics(mask, origin_xy=(x0 + xs.start, y0 + ys.start),
                                   source_shape=(info['height'], info['width']), image=draft.pixels[ys, xs],
                                   pixel_size_xy_um=xy, manual_added=np.zeros_like(mask))
            writer.writerow(dict(result_id=result_id, source_sha256=info['sha256'], series=info['series'],
                                 channel=info['channel'], plane=info['plane'], instance_id=ident, **metrics))


def publish(project, draft, approved=None, *, cancelled=None):
    """Keep candidate IDs after review. An interrupted source never gets a partial version."""
    info = draft.identity['source']
    _verify(project, info, cancelled)
    folder = require_export_folder(draft.folder, project=project)
    manual = any(step['action'] == 'review' for step in draft.identity['recipe']['actions'])
    count = len(draft.slices)
    if manual != (approved is not None):
        raise ValueError('recipe_review')
    ids = list(approved) if manual else list(range(1, count+1))
    if any(type(n) is not int or not 1 <= n <= count for n in ids) or len(set(ids)) != len(ids):
        raise ValueError('recipe_review')
    ids.sort()
    existing = _completed(folder, draft.identity, cancelled)
    if existing is not None:
        return existing
    with TemporaryDirectory(dir=folder) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        _check_cancel(cancelled)
        lookup = np.zeros(count+1, dtype=np.uint32)
        lookup[ids] = ids
        tifffile.imwrite(staged / _FILES[1], lookup[draft.labels], photometric='minisblack',
                         metadata={'axes': 'YX'})
        files = {_FILES[1]: _sha256(staged / _FILES[1], cancelled)}
        result_id = hashlib.sha256(canonical([draft.identity, files[_FILES[1]]])).hexdigest()
        _write_rows(staged / _FILES[0], draft, ids, result_id, cancelled)
        files[_FILES[0]] = _sha256(staged / _FILES[0], cancelled)
        data = dict(format=RESULT_FORMAT, result_id=result_id, identity=draft.identity,
                    created_at=timestamp(), methods=METHODS,
                    classic_summary=draft.summary, candidate_count=count, manual_review=manual,
                    kept_ids=ids, roi_origin_xy=info['bbox'][:2], manual_added_fraction=0,
                    synthetic_signal_added=False, files=files)
        data['manifest_sha256'] = hashlib.sha256(canonical(data)).hexdigest()
        (staged / 'manifest.json').write_bytes(canonical(data))
        target = version_path(folder, 'Recipe')
        _verify(project, info, cancelled)
        _check_cancel(cancelled)
        publish_new(staged, target, project=project)
    return target
