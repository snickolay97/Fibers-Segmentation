"""Score full fiber masks on a tile or synthetic generation. Read-only, JSON to stdout."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re

import numpy as np
import tifffile

from src.default_settings import ANNOTATION_DEFAULTS, SYNTHETIC_DEFAULTS
from src.desktop.storage_names import filesystem_path
from src.synthetic_evaluation import PROTOCOL, CrossingSummary, binary_mask, evaluate_crossings


def _read_bytes(path, checksum=None):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 80 * 1024**2:
        raise ValueError('Expected a bounded local input file.')
    data = path.read_bytes()
    if checksum is not None and sha256(data).hexdigest() != checksum:
        raise ValueError('The input differs from its manifest or recipe checksum.')
    return data


def _read(path, ordinal, digest, shape=None, checksum=None):
    # Decode the same bytes that were checked against the saved recipe.
    data = _read_bytes(path, checksum)
    with tifffile.TiffFile(io.BytesIO(data)) as tif:
        page = tif.pages.first
        if (len(tif.pages) != 1 or page is None or page.axes != 'YX' or page.dtype is None
                or page.dtype.kind not in 'bu' or page.dtype.itemsize > 2
                or max(page.shape) > ANNOTATION_DEFAULTS['max_region_side']
                or page.size * ordinal > ANNOTATION_DEFAULTS['max_proposal_pixels']
                or (shape is not None and page.shape != shape)):
            raise ValueError('Expected equally sized, bounded, single-plane YX mask TIFFs.')
        mask = binary_mask(page.asarray())
    digest.update(str(mask.shape).encode('ascii'))
    digest.update(np.packbits(mask))
    return mask


def _read_instances(folder, digest, shape=None, files=None, *, allow_empty=False):
    if folder.resolve(strict=True) != folder:
        raise ValueError('The mask folder must be local to the selected input.')
    entries = list(folder.iterdir())
    if not entries and allow_empty:
        return []
    paths = sorted((p for p in entries if p.suffix.lower() in ('.tif', '.tiff')), key=lambda p: p.name)
    if allow_empty and len(paths) != len(entries):
        raise ValueError('Provide only prediction TIFFs or leave the corresponding folder empty.')
    if not paths or len(paths) > ANNOTATION_DEFAULTS['max_proposals']:
        raise ValueError('Expected individual mask TIFFs. Use one zero plane for no detections.')
    if files is not None and {f'masks/{p.name}' for p in paths} != {k for k in files if k.startswith('masks/')}:
        raise ValueError('The reference mask inventory differs from the saved recipe.')
    masks = []
    for ordinal, path in enumerate(paths, 1):
        checksum = files['masks/' + path.name] if files is not None else None
        mask = _read(path, ordinal, digest, shape, checksum)
        if allow_empty and not mask.any():
            raise ValueError('Empty prediction mask. Use an empty folder for no detections.')
        masks.append(mask)
        shape = mask.shape
    return masks


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Repeated key in manifest or recipe.')
    return obj


def _recipe_files(root, sample=None):
    path = root / 'recipe.json'
    if sample is None and not path.exists():
        return None
    doc = json.loads(_read_bytes(path, sample['sha256'] if sample else None), object_pairs_hook=_unique)
    files = doc.get('files') if isinstance(doc, dict) else None
    if (not isinstance(files, dict) or doc.get('format') != 'solodata-synthetic-tile-v1'
            or any(not isinstance(digest, str) or len(digest) != 64 for digest in files.values())
            or not {'valid.tif', 'unknown.tif'} <= files.keys()):
        raise ValueError('Unsupported synthetic tile recipe.')
    if sample is not None:
        n = sample['instances']
        expected = {f'masks/{i:04d}.tif' for i in range(1, n+1)}
        if (doc.get('number') != int(sample['id'][5:]) or not isinstance(doc.get('layers'), list)
                or len(doc['layers']) != n or {k for k in files if k.startswith('masks/')} != expected):
            raise ValueError('The mask inventory does not match its manifest.')
        # Validate the rendered outputs even when only the full masks are scored.
        outputs = {'image.tif', 'foreground.tif', 'overlaps.tif'} | {
            f'visible/{i:04d}.tif' for i in range(1, n+1)}
        if set(files) != outputs | expected | {'valid.tif', 'unknown.tif'}:
            raise ValueError('Incomplete synthetic tile recipe.')
        for name in outputs:
            _read_bytes(root/name, files[name])
    return files


def evaluate_tile(reference, predictions, *, baseline=None, complete_reference=False, _sample=None):
    """Load reference coverage once and compare both methods against that copy."""
    root = filesystem_path(reference).resolve(strict=True)
    digest = sha256()
    files = _recipe_files(root, _sample)
    refs = _read_instances(root / 'masks', digest, files=files)
    shape = refs[0].shape
    valid, unknown = root / 'valid.tif', root / 'unknown.tif'
    if valid.is_file() and unknown.is_file():
        known = _read(valid, 1, digest, shape, (files or {}).get(valid.name)).copy()
        known &= ~_read(unknown, 1, digest, shape, (files or {}).get(unknown.name))
    elif complete_reference and not valid.exists() and not unknown.exists() and files is None:
        known = np.ones(shape, bool)
        digest.update(b'complete-reference')
    else:
        raise ValueError('Expected valid.tif and unknown.tif or an explicitly certified full reference.')
    if (root/'ignore.tif').exists() and files is None:
        known &= ~_read(root/'ignore.tif', 1, digest, shape)
    if any(not mask.any() for mask in refs):
        raise ValueError('Full reference masks must be nonempty.')

    def score(path):
        folder = filesystem_path(path).resolve(strict=True)
        if (folder / 'masks').is_dir():
            folder = folder / 'masks'
        pred_digest = sha256()
        masks = _read_instances(folder, pred_digest, shape, allow_empty=_sample is not None)
        return dict(input_sha256=pred_digest.hexdigest(), **evaluate_crossings(refs, masks, known=known))

    result = dict(reference_sha256=digest.hexdigest(), shape_yx=list(shape),
                  reference_kind='synthetic' if files is not None else 'external',
                  candidate=score(predictions))
    if baseline is not None:
        result['baseline'] = score(baseline)
        result['candidate_minus_baseline'] = {
            key: result['candidate'][key] - result['baseline'][key]
            for key in ('crossing_recall', 'mean_reference_dice', 'mean_reference_iou',
                        'foreground_dice', 'foreground_iou', 'false_positives', 'missed',
                        'fragmented_matches', 'merged_predictions')
            if result['candidate'][key] is not None
        }
    return result


def _tile_inventory(folder, names):
    root = filesystem_path(folder).resolve(strict=True)
    tiles = {p.name for p in root.iterdir() if p.name.casefold().startswith('tile_')}
    if tiles != names or any(not (root/t).is_dir() or (root/t).resolve() != root/t for t in names):
        raise ValueError('Missing, extra or redirected Tile_NNN folders. Use an empty folder for no detections.')
    return root


def evaluate_generation(reference, predictions, *, baseline=None, manifest_sha256=None):
    """Read only the explicit generation. Pool eligible pairs, never infer independence."""
    root = filesystem_path(reference).resolve(strict=True)
    raw = _read_bytes(root/'manifest.json', manifest_sha256)
    checksum = sha256(raw).hexdigest()
    doc = json.loads(raw, object_pairs_hook=_unique)
    samples = doc.get('samples') if isinstance(doc, dict) else None
    if (not isinstance(samples, list) or doc.get('format') != 'solodata-synthetic-v1'
            or not 1 <= len(samples) <= SYNTHETIC_DEFAULTS['max_count']
            or type(doc.get('count')) is not int or doc['count'] != len(samples)):
        raise ValueError('Expected a complete synthetic generation manifest.')
    names = set()
    for n, sample in enumerate(samples, 1):
        name = f'Tile_{n:03d}'
        if (not isinstance(sample, dict) or sample.get('id') != name or sample.get('path') != name
                or type(sample.get('instances')) is not int
                or not 1 <= sample['instances'] <= SYNTHETIC_DEFAULTS['max_layers']
                or not isinstance(sample.get('sha256'), str) or not re.fullmatch('[a-f0-9]{64}', sample['sha256'])):
            raise ValueError('Invalid tile name, count or recipe hash in manifest.')
        names.add(name)
    _tile_inventory(root, names)
    folders = {'candidate': _tile_inventory(predictions, names)}
    if baseline is not None:
        folders['baseline'] = _tile_inventory(baseline, names)
    summaries = {key: CrossingSummary() for key in folders}
    inputs = {key: sha256() for key in folders}
    improved = regressed = 0
    for sample in samples:
        name = sample['id']
        try:
            tile = evaluate_tile(root/name, folders['candidate']/name, _sample=sample,
                                 baseline=folders['baseline']/name if baseline is not None else None)
        except (OSError, ValueError) as error:
            raise ValueError(f'Cannot evaluate {name}. {error}') from error
        for key, summary in summaries.items():
            summary.add(tile[key])
            inputs[key].update(bytes.fromhex(tile[key]['input_sha256']))
        if baseline is not None:
            for a, b in zip(tile['candidate']['pairs'], tile['baseline']['pairs'], strict=True):
                improved += a['correct'] is True and b['correct'] is False
                regressed += a['correct'] is False and b['correct'] is True
    _read_bytes(root/'manifest.json', checksum)
    result = dict(protocol=PROTOCOL, reference_kind='synthetic_generation', descriptive_only=True,
                  manifest_sha256=checksum)
    for key, summary in summaries.items():
        result[key] = dict(input_sha256=inputs[key].hexdigest(), **summary.report())
    if baseline is not None:
        result['improved_pairs'], result['regressed_pairs'] = improved, regressed
        result['candidate_minus_baseline'] = {
            key: result['candidate'][key] - result['baseline'][key]
            for key in ('crossing_recall', 'correct_pairs', 'mean_reference_dice', 'mean_reference_iou',
                        'mean_tile_foreground_dice', 'mean_tile_foreground_iou', 'missed', 'false_positives',
                        'fragmented_matches', 'merged_predictions', 'one_to_many')
            if result['candidate'][key] is not None
        }
    return result


def self_check():
    """Two 101 x 5 bars share 25 pixels. All three unions are identical."""
    a = np.zeros((151, 151), bool)
    a[73:78, 25:126] = True
    b = a.T.copy()
    full = evaluate_crossings([a, b], [b, a])
    visible = evaluate_crossings([a, b], [a, b & ~a])
    merged = evaluate_crossings([a, b], [a | b])
    if (full['correct_pairs'] != 1 or full['pairs'][0]['shared_px'] != 25
            or visible['crossing_recall'] != 0 or visible['fragmented_matches'] != 1
            or merged['merged_predictions'] != 1 or merged['crossing_recall'] != 0
            or any(row['foreground_dice'] != 1 for row in (full, visible, merged))):
        raise RuntimeError('The controlled crossing fixture failed.')
    return dict(fixture_only=True, full=full, visible=visible, merged=merged)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-check', action='store_true', help='Check analytical synthetic fixtures only.')
    parser.add_argument('--reference', type=Path, help='One reference tile or a Generation_NNN folder.')
    parser.add_argument('--predictions', type=Path, help='Mask TIFFs, or Tile_NNN/masks/*.tif for a generation.')
    parser.add_argument('--baseline', type=Path, help='Optional second folder for a paired comparison.')
    parser.add_argument('--manifest-sha256', help='Require an exact SHA-256 for the generation manifest.')
    parser.add_argument('--complete-reference', action='store_true',
                        help='Certify all pixels only when external reference coverage files are absent.')
    args = parser.parse_args(argv)
    if args.self_check:
        if args.reference or args.predictions or args.baseline or args.complete_reference or args.manifest_sha256:
            parser.error('Use --self-check alone.')
        result = self_check()
    else:
        if not args.reference or not args.predictions:
            parser.error('Provide --reference and --predictions, or --self-check.')
        try:
            root = filesystem_path(args.reference)
            if args.manifest_sha256 is not None or ((root/'manifest.json').is_file() and not (root/'masks').is_dir()):
                if args.complete_reference:
                    parser.error('Synthetic generations must use their saved coverage masks.')
                result = evaluate_generation(root, args.predictions, baseline=args.baseline,
                                             manifest_sha256=args.manifest_sha256)
            else:
                result = evaluate_tile(root, args.predictions, baseline=args.baseline,
                                       complete_reference=args.complete_reference)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
