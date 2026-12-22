"""Compile explicitly selected synthetic scenes into a real, already split SAM snapshot."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import re

import numpy as np

from src.default_settings import ANNOTATION_DEFAULTS, SYNTHETIC_DEFAULTS as LIMITS
from .storage_names import filesystem_path


_INVALID = 'The synthetic generation or its source and pixel records failed verification.'
_SPLIT = 'Synthetic training requires independent real training and validation groups.'
_EMPTY = 'No usable synthetic examples. Check training sources, SAM size, prompts and the synthetic share limit.'


def _blob(path, expected=None):
    """Read only project-owned, bounded files. Verify the same bytes that are decoded."""
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(_INVALID)
    size = path.stat().st_size
    if size > 64 * 1024**2:
        raise ValueError(_INVALID)
    with path.open('rb') as stream:
        data = stream.read(size + 1)
    if len(data) != size or (expected is not None and sha256(data).hexdigest() != expected):
        raise ValueError(_INVALID)
    return data


def _tiff(tile, name, files, shape=None):
    # TIFF is only needed by the desktop snapshot compiler, never by the Torch worker.
    import tifffile
    if not isinstance(files[name], str):
        raise ValueError(_INVALID)
    data = _blob(tile/name, files[name])
    with tifffile.TiffFile(BytesIO(data)) as tif:
        page = tif.pages[0]
        if (len(tif.pages) != 1 or len(page.shape) != 2 or min(page.shape) < 1
                or max(page.shape) > LIMITS['max_side'] or page.dtype not in (np.uint8, np.uint16)):
            raise ValueError(_INVALID)
        if shape is None and page.shape[0]*page.shape[1] > ANNOTATION_DEFAULTS['max_sam_pixels']:
            return None
        if shape is not None and page.shape != shape:
            raise ValueError(_INVALID)
        array = page.asarray()
    if shape is None:
        return array
    if array.max() > 1:
        raise ValueError(_INVALID)
    return array.astype(bool)


def _train_sources(manifest):
    """Bind the exact ID/digest pair to an eligible real training region, not just a group alias."""
    if manifest['split_mode'] not in ('source_holdout', 'source_validation_only'):
        raise ValueError(_SPLIT)
    groups = {g['id']:g for g in manifest['groups'] if g['split'] == 'train'}
    trained = {s['region_id']:s['group'] for s in manifest['samples']
               if s['split'] == 'train' and not s.get('synthetic')}
    sources = {}
    for r in manifest['regions']:
        group = groups.get(trained.get(r['id']))
        if not group or r['experiment_status'] == 'conflicting':
            continue
        ident, binary = r['source_id'], r['source_sha256']
        if 'source:'+ident not in group['aliases'] or 'tiff-sha256:'+binary not in group['aliases']:
            raise ValueError(_INVALID)
        sources[ident,binary] = (group['id'], r['experiment_ids'])
    if not sources:
        raise ValueError(_SPLIT)
    return sources


def _identity(source):
    return (source['source_id'], source['source_sha256'], source.get('experiment_id'))


def _groups(sources, trained):
    result = set()
    for source in sources:
        ident, binary, experiment = _identity(source)
        match = trained.get((ident, binary))
        if (not match or (experiment and experiment not in match[1])
                or not set(source.get('experiment_ids') or ()).issubset(match[1])
                or source.get('requires_group_confirmation') or source.get('contains_synthetic_signal')):
            return []
        result.add(match[0])
    return sorted(result)


def validate_frozen(manifest):
    """Recheck train-only membership and all parents when consuming a frozen index offline."""
    info = manifest.get('synthetic')
    rows = [s for s in manifest['samples'] if s.get('synthetic') or 'shared' in s
            or s.get('supervision') == 'synthetic_full_instance']
    if not rows and info is None:
        return
    if not rows or not info or len(rows) != manifest['counts']['synthetic_samples']:
        raise ValueError(_INVALID)
    trained = _train_sources(manifest)
    tiles = {t['id']:t for t in info['tiles']}
    if len(tiles) != len(info['tiles']) or set(tiles) != {s['region_id'] for s in rows}:
        raise ValueError(_INVALID)
    for t in tiles.values():
        if not t['groups'] or _groups(t['sources'], trained) != t['groups']:
            raise ValueError(_INVALID)
    for row in rows:
        tile = tiles[row['region_id']]
        if (row.get('synthetic') is not True or row['split'] != 'train' or row['group'] not in tile['groups']
                or not any(s['source_id'] == row['source_id'] and trained[_identity(s)[:2]][0] == row['group']
                           for s in tile['sources'])
                or row['shared']['id'] != tile['id'] or row['shared']['sha256'] != tile['sha256']):
            raise ValueError(_INVALID)


def _bundle(staged, ident, **arrays):
    from .segmentation_snapshot import _file_hash
    item = dict(id=ident, path=f'samples/{ident}.npz')
    if staged is not None:
        path = staged/item['path']
        with path.open('xb') as out:
            np.savez_compressed(out, **arrays)
        item['sha256'] = _file_hash(path)
    return item


def _eligible(tile, recipe, seed, rid, cancelled):
    """Use full independent targets. Neither prompt can lie in an overlap or unknown area."""
    from .segmentation_snapshot import _digest, _prompts
    from .service import _check_cancel
    layers, files = recipe['layers'], recipe['files']
    image = _tiff(tile, 'image.tif', files)
    if image is None:
        return None, []
    if image.size * len(layers) > LIMITS['max_layer_pixels']:
        raise ValueError(_INVALID)
    valid = _tiff(tile, 'valid.tif', files, image.shape)
    unknown = _tiff(tile, 'unknown.tif', files, image.shape)
    known = valid & ~unknown
    count = np.zeros(image.shape, np.uint8)
    masks = []
    for index, layer in enumerate(layers, 1):
        _check_cancel(cancelled)
        mask = _tiff(tile, f'masks/{index:04d}.tif', files, image.shape)
        if (not mask.any() or (mask & ~valid).any() or type(layer['class_id']) is not int
                or layer['class_id'] not in range(6)):
            raise ValueError(_INVALID)
        masks.append(mask)
        count += mask
    tensors = dict(image=image, valid=valid, known=known, ignore=unknown)
    prompts = known & (count <= 1)
    exclusive = known & (count == 1)
    samples = []
    for index, (mask, layer) in enumerate(zip(masks, layers), 1):
        _check_cancel(cancelled)
        positive = exclusive & mask
        if (mask & ~known).any() or not positive.any() or not (prompts & ~mask).any():
            continue
        ident = 'sample_' + _digest([rid, index, layer['id']])[:32]
        points = _prompts(positive, prompts, None, exclusive & ~mask, ident, seed)
        samples.append((ident, layer, mask, points))
    return tensors, samples


def append_generation(project, manifest, generation, percent, staged, cancelled):
    """Augment only after all real groups, lockbox rows and real-data statistics are final."""
    from .segmentation_snapshot import _digest
    from .service import _check_cancel
    if (not isinstance(generation, str) or not re.fullmatch(r'Generation_[0-9]+', generation)
            or (percent is not None and (type(percent) is not int or not 1 <= percent <= 99))):
        raise ValueError(_INVALID)
    train = _train_sources(manifest)
    folder = filesystem_path(project.workspace).resolve()/'synthetic'/generation
    counts = manifest['counts']
    budget = None if percent is None else counts['split_train'] * percent // (100-percent)
    rows, tiles, skips = [], [], Counter()
    skipped_layers = 0
    seed = manifest['seed']
    raw = _blob(folder/'manifest.json')
    doc = json.loads(raw)
    entries = doc['samples']
    if (doc['format'] != 'solodata-synthetic-v1' or not isinstance(entries, list)
            or doc.get('count',len(entries)) != len(entries)
            or not 1 <= len(entries) <= LIMITS['max_count']):
        raise ValueError(_INVALID)
    seen = set()
    for entry in sorted(entries, key=lambda e: _digest([seed,e['id']])):
        _check_cancel(cancelled)
        name = entry['id']
        if (not isinstance(name, str) or not re.fullmatch(r'Tile_[0-9]+', name) or name in seen
                or entry['path'] != name or not isinstance(entry['sha256'], str)):
            raise ValueError(_INVALID)
        seen.add(name)
        if budget is not None and len(rows) >= budget:
            skips['share_limit'] += 1
            continue
        recipe = json.loads(_blob(folder/name/'recipe.json', entry['sha256']))
        layers, variant = recipe['layers'], recipe['pixel_source']
        if (recipe['format'] != 'solodata-synthetic-tile-v1' or variant not in ('original','active')
                or not isinstance(layers,list) or not 1 <= len(layers) <= LIMITS['max_layers']
                or any(not isinstance(layer['id'],str) or not layer['id'] for layer in layers)):
            raise ValueError(_INVALID)
        sources = [layer['source'] for layer in layers]
        if recipe['background_source'] is not None:
            sources.append(recipe['background_source'])
        if (any(s not in recipe['sources'] for s in sources) or any(s not in sources for s in recipe['sources'])
                or any('metadata' in layer and (_identity(layer['metadata']) != _identity(layer['source'])
                                                or layer['metadata'].get('contains_synthetic_signal')
                                                or layer['metadata'].get('requires_group_confirmation')
                                                   != layer['source'].get('requires_group_confirmation'))
                       for layer in layers)):
            raise ValueError(_INVALID)
        groups = _groups(sources, train)
        if not groups:
            skips['source_not_train'] += 1
            continue
        # The compiler records when orphan geometry survives a rendering that
        # contributed no unique signal. Do not teach that tile as foreground.
        if any(type(x.get('exclusive_signal_px')) is not int or x['exclusive_signal_px'] <= 0 for x in layers):
            skips['no_exclusive_signal'] += 1
            continue
        rid = 'synthetic_' + _digest([generation, name, entry['sha256']])[:32]
        tensors, eligible = _eligible(folder/name, recipe, seed, rid, cancelled)
        if tensors is None:
            skips['sam_size'] += 1
            continue
        skipped_layers += len(layers) - len(eligible)
        if not eligible:
            skips['no_unambiguous_prompts'] += 1
            continue
        if budget is not None and len(rows)+len(eligible) > budget:
            skips['share_limit'] += 1
            continue
        # Do not duplicate the entire image and coverage maps once per instance.
        shared = _bundle(staged, rid, **tensors)
        tiles.append(dict(id=rid, name=name, groups=groups, sources=recipe['sources'],
                          recipe_sha256=entry['sha256'], sha256=shared.get('sha256')))
        h,w = tensors['image'].shape
        known_count = int(tensors['known'].sum())
        for ident, layer, mask, points in eligible:
            _check_cancel(cancelled)
            group = train[_identity(layer['source'])[:2]][0]
            rows.append(dict(**_bundle(staged, ident, target=mask), shared=shared, region_id=rid,
                             synthetic=True, split='train', group=group, source_id=layer['source']['source_id'],
                             object_id=layer['id'], class_id=layer['class_id'], class_reviewed=False,
                             points=points, bounds=[0,0,w,h], pixel_variant=variant, baseline_kind=None,
                             supervision='synthetic_full_instance', known_pixels=known_count,
                             target_pixels=int(mask.sum())))
    if not rows:
        raise ValueError(_EMPTY)
    if raw != _blob(folder/'manifest.json'):
        raise ValueError(_INVALID)
    manifest['synthetic'] = dict(generation=generation, manifest_sha256=sha256(raw).hexdigest(), tiles=tiles,
                                 max_percent=percent, skipped=dict(skips),
                                 prompts='Exclusive positives and known non-overlapping negatives, other instances first.')
    counts.update(synthetic_tiles=len(tiles), synthetic_samples=len(rows),
                  synthetic_skipped_tiles=sum(skips.values()), synthetic_skipped_layers=skipped_layers)
    counts['positive_sample_pixels'] += sum(r['target_pixels'] for r in rows)
    counts['negative_sample_pixels'] += sum(r['known_pixels']-r['target_pixels'] for r in rows)
    counts['eligible_samples'] += len(rows)
    counts['split_train'] += len(rows)
    manifest['samples'].extend(rows)
    if staged is not None:
        validate_frozen(manifest)
