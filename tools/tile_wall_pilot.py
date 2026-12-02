"""Make read-only wall-based review suggestions for a saved adaptive tile dataset.

The guide JSON contains step_px, search_radius_preview_px, guard_preview_px,
and upper/lower objects with points ([[x, y], ...]) and min_contrast.
Guide points and offsets use the strided preview grid. Contrast uses 8-bit
digital numbers. The upper wall searches for brightening downward and the
lower wall for brightening upward. Guide points can extend off the image.
"""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys
import tempfile

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.black_tiles import STATE_FILE, exclusion_state
from src.image_io import inspect_tiff, open_tiff_array, tiff_plane
from src.partition_geometry import dataset_path, read_manifest
from src.tile_edits import (ACTIVE_EDITS_FILE, active_tile_edits, effective_tile_record,
                            file_sha256, tile_artifact_path)


STATUS = {
    'keep_inside': ('#55c9a4', 'Inside'),
    'review_wall': ('#ffc45d', 'Review near wall'),
    'review_glare': ('#f488cd', 'Review glare'),
    'review_signal_outside': ('#aab2ff', 'Review possible outside structure'),
    'candidate_outside': ('#ff5f53', 'Outside exclusion candidate'),
    'already_black': ('#627b94', 'Already excluded as empty'),
}


def read_guide(path):
    guide = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(guide, dict):
        raise ValueError('The guide JSON must contain an object')
    for key, minimum in (('step_px', 1), ('search_radius_preview_px', 4), ('guard_preview_px', 0)):
        value = guide.get(key)
        if type(value) is not int or value < minimum:
            raise ValueError(f'Guide {key} must be an integer of at least {minimum}')
    for name in ('upper', 'lower'):
        wall = guide.get(name)
        if not isinstance(wall, dict):
            raise ValueError(f'Guide must contain an object for the {name} wall')
        points = np.asarray(wall.get('points'), dtype=float)
        if (points.ndim != 2 or points.shape[0] < 2 or points.shape[1] != 2
                or not np.isfinite(points).all() or np.any(np.diff(points[:, 0]) <= 0)):
            raise ValueError(f'The {name} guide needs at least two finite x/y points with increasing x')
        contrast = wall.get('min_contrast')
        if type(contrast) not in (int, float) or not np.isfinite(contrast) or contrast <= 0:
            raise ValueError(f'The {name} guide needs a positive min_contrast')
    return guide


def wall_trace(image, guide, inward_sign, min_contrast, search):
    """Fit to inward transitions supported by a neighbourhood of columns."""
    smoothed = cv2.GaussianBlur(cv2.medianBlur(image, 5).astype('float32'), (0, 0), 2.3)
    width = image.shape[1]
    guide_x, guide_y = np.asarray(guide).T
    station_x = np.arange(0, width, 14)
    offsets = np.arange(-search, search + 1)
    candidates = []
    for x in station_x:
        cols = np.arange(max(0, x - 21), min(width, x + 22), 2)
        reference = np.interp(cols, guide_x, guide_y)
        ys = reference + offsets[:, None]
        xx = np.broadcast_to(cols, ys.shape)
        above = map_coordinates(smoothed, [ys - 6, xx], order=1, cval=0)
        below = map_coordinates(smoothed, [ys + 6, xx], order=1, cval=0)
        complete = (np.minimum(above, below) > 9) & (np.maximum(above, below) < 249)
        sufficient = np.flatnonzero(complete.mean(axis=1) >= 0.65)
        scores = np.full(len(offsets), -np.inf)
        profile = inward_sign * (below - above)
        for index in sufficient:
            scores[index] = np.median(profile[index, complete[index]])
        best = int(np.argmax(scores))
        if scores[best] >= min_contrast and abs(offsets[best]) < search - 3:
            candidates.append((int(x), int(offsets[best]), float(scores[best])))

    # Suppress isolated responses from stitching seams and individual objects.
    anchors = np.asarray(candidates)
    accepted = []
    for x, offset, contrast in anchors:
        nearby = anchors[(np.abs(anchors[:, 0] - x) <= 45) & (anchors[:, 0] != x)]
        if len(nearby) >= 2 and abs(offset - np.median(nearby[:, 1])) <= 12:
            accepted.append((int(x), int(offset), float(contrast)))
    if len(accepted) < 10:
        raise ValueError('Too few supported wall stations')

    anchor_x, anchor_offset, _ = np.asarray(accepted).T
    xs = np.arange(width)
    trend = np.interp(xs, guide_x, guide_y)
    traced = trend + gaussian_filter1d(np.interp(xs, anchor_x, anchor_offset), 10)
    support = np.zeros(width, dtype=bool)
    for left, right in zip(anchor_x[:-1].astype(int), anchor_x[1:].astype(int)):
        if right - left <= 42:
            support[left:right + 1] = True
    for endpoint in (0, width - 1):
        closest = int(anchor_x[np.argmin(np.abs(anchor_x - endpoint))])
        if abs(closest - endpoint) <= 22:
            support[min(closest, endpoint):max(closest, endpoint) + 1] = True
    return traced, support, accepted


def signal_in_raw(raw, box, valid):
    """Flag coherent departures from local background as possible objects."""
    x1, y1, x2, y2 = box
    halo = 32
    left, top = max(0, x1 - halo), max(0, y1 - halo)
    patch = np.asarray(raw[top:min(raw.shape[0], y2 + halo), left:min(raw.shape[1], x2 + halo)])
    pixels = raw[y1:y2, x1:x2]
    local = cv2.blur(patch.astype('float32'), (31, 31))
    local = local[y1 - top:y2 - top, x1 - left:x2 - left]
    difference = pixels.astype('float32') - local
    exposed = valid & (pixels > 0)
    if not np.any(exposed):
        return False, 0, 0.0
    low, high = np.quantile(difference[exposed], [0.16, 0.84])
    threshold = max(7.0, 4.5 * float((high - low) / 2))
    strongest_count = 0
    for polarity in (1, -1):
        contrast = polarity * difference
        mask = np.uint8(exposed & (contrast >= threshold))
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        strong_labels = np.unique(labels[contrast >= max(15.0, 1.8 * threshold)])
        for index, (_, _, width, height, area) in enumerate(stats[1:], start=1):
            if area >= 8 or (area >= 4 and max(width, height) >= 4) or (area >= 3 and index in strong_labels):
                strongest_count += 1
    return strongest_count > 0, strongest_count, threshold


def score_tiles(raw, view, walls, wall_support, records, dataset, step, guard, search, occupancy):
    """Intersect both traces with the effective native validity masks."""
    height, width = raw.shape
    x_pixels = np.arange(width)
    x_preview = np.arange(view.shape[1]) * step
    native_walls = [np.interp(x_pixels, x_preview, wall * step) for wall in walls]
    observed = [support[np.minimum(x_pixels // step, len(support) - 1)] for support in wall_support]
    edits = active_tile_edits(dataset)
    existing = exclusion_state(dataset)['tiles']
    results = []
    outline_view = np.zeros(view.shape, dtype=np.uint32)
    ids = set()
    for index, record in enumerate(records, start=1):
        tile_id = record['id']
        if type(tile_id) is not int or tile_id <= 0 or tile_id in ids:
            raise ValueError('Manifest tile IDs must be unique positive integers')
        ids.add(tile_id)
        x1, y1, x2, y2 = box = tuple(record[key] for key in ('x1', 'y1', 'x2', 'y2'))
        if any(type(value) is not int for value in box) or not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f'Tile bounds lie outside the TIFF: {tile_id}')
        tile = effective_tile_record(dataset, record, edits)
        mask_path = tile_artifact_path(dataset, tile, 'valid_mask')
        mask = cv2.imdecode(np.fromfile(mask_path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if mask is None or mask.shape != (y2 - y1, x2 - x1) or np.any((mask != 0) & (mask != 255)):
            raise ValueError(f'Invalid native validity mask: {tile_id}')
        valid = mask > 0
        total = int(np.count_nonzero(valid))
        if not total or total != tile['valid_pixels']:
            raise ValueError(f'Invalid valid pixel count: {tile_id}')
        occupied = occupancy[y1:y2, x1:x2]
        if np.any(occupied & valid):
            raise ValueError(f'Overlapping native tile ownership: {tile_id}')
        occupied |= valid

        y = np.arange(y1, y2)[:, None]
        upper, lower = [wall[x1:x2] for wall in native_walls]
        upper_delta, lower_delta = y - upper, lower - y
        inside = int(np.count_nonzero(valid & (upper_delta > 0) & (lower_delta > 0)))
        near = int(np.count_nonzero(valid & ((np.abs(upper_delta) <= guard * step)
                                            | (np.abs(lower_delta) <= guard * step))))
        uncertain = int(np.count_nonzero(valid & (
            ((np.abs(upper_delta) <= search * step) & ~observed[0][x1:x2])
            | ((np.abs(lower_delta) <= search * step) & ~observed[1][x1:x2]))))
        pixels = raw[y1:y2, x1:x2]
        lit = int(np.count_nonzero(valid & (pixels > 0)))
        bright = int(np.count_nonzero(valid & (pixels >= 250)))
        already = dataset_path(dataset, 'excluded_tiles/' + record['filename']).is_file()
        state = existing.get(str(tile_id), {})
        number, threshold = None, None
        if already and state.get('kind') == 'black' and state.get('all_zero') is True and lit == 0:
            action = 'already_black'
        elif bright / total > .01:
            action = 'review_glare'
        elif 0 < inside < total or near or uncertain:
            action = 'review_wall'
        elif inside == total:
            action = 'keep_inside'
        else:
            signal, number, threshold = signal_in_raw(raw, box, valid)
            action = 'review_signal_outside' if signal else 'candidate_outside'

        results.append(dict(tile_id=tile_id, action=action, currently_excluded=already,
                            x1=x1, y1=y1, x2=x2, y2=y2,
                            valid_pixels=total, inside_pixels=inside, guard_pixels=near,
                            uncertain_pixels=uncertain, raw_nonzero_pixels=lit, raw_ge_250_pixels=bright,
                            inside_pct=round(100 * inside / total, 4), raw_ge_250_pct=round(100 * bright / total, 4),
                            possible_signal_components=number, residual_threshold_dn=threshold))

        vx1, vy1 = (x1 + step - 1) // step, (y1 + step - 1) // step
        vx2, vy2 = (x2 + step - 1) // step, (y2 + step - 1) // step
        owned = valid[np.ix_(np.arange(vy1, vy2) * step - y1, np.arange(vx1, vx2) * step - x1)]
        outline_view[vy1:vy2, vx1:vx2][owned] = index
    if sum(row['valid_pixels'] for row in results) != raw.size:
        raise ValueError('Native tile ownership does not cover the TIFF')
    return results, outline_view


def render_overview(view, walls, supports, results, owners, raw_shape, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import to_rgb
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    fig, axes = plt.subplots(1, 2, figsize=(14, 8.9), facecolor='#141c26')
    try:
        fig.subplots_adjust(left=.035, right=.965, top=.87, bottom=.18, wspace=.035)
        background = np.repeat(view[:, :, None], 3, axis=2).astype(np.float32) / 255
        lookup = np.zeros((len(results) + 1, 3), dtype=np.float32)
        alpha = np.zeros(len(lookup), dtype=np.float32)
        counts = Counter(row['action'] for row in results)
        for index, row in enumerate(results, start=1):
            action = row['action']
            lookup[index] = to_rgb(STATUS[action][0])
            alpha[index] = {'keep_inside': .22, 'already_black': .25, 'candidate_outside': .67}.get(action, .45)
        blend = alpha[owners, None]
        tint = background * (1 - blend) + lookup[owners] * blend
        edges = (owners != np.roll(owners, 1, axis=0)) | (owners != np.roll(owners, 1, axis=1))
        edges[0, :] = edges[:, 0] = False
        tint[edges] = .52 * tint[edges] + .48 * np.asarray([.11, .15, .19])
        for ax, image, title in zip(axes, (background, tint), ('Traced walls', 'Native tile ownership and suggestions')):
            ax.set_title(title, color='white', fontsize=14, pad=10, loc='left')
            ax.imshow(image, interpolation='nearest')
            for wall, support in zip(walls, supports):
                ax.plot(np.where(support, np.nan, wall), color='#7de3ff', lw=1.1, ls='--', alpha=.88)
                ax.plot(np.where(support, wall, np.nan), color='#26dcff', lw=1.25)
            ax.set(xlim=(-.5, view.shape[1] - .5), ylim=(view.shape[0] - .5, -.5))
            ax.axis('off')
        fig.text(.04, .955, 'Wall-based tile review', fontsize=23, color='white', weight='bold')
        height, width = raw_shape
        fig.text(.04, .913, f'{width:,} × {height:,} source pixels   •   {len(results)} adaptive tiles',
                 fontsize=11.5, color='#c2d2dd')
        handles = [Patch(facecolor=color, label=f'{label} · {counts[key]}') for key, (color, label) in STATUS.items()]
        fig.legend(handles=handles, ncol=3, loc='lower center', bbox_to_anchor=(.5, .042),
                   borderaxespad=0, frameon=False, labelcolor='white', fontsize=10, columnspacing=2)
        lines = [Line2D([0], [0], color='#26dcff', label='Wall supported by intensity transition'),
                 Line2D([0], [0], color='#7de3ff', ls='--', label='Interpolation or extrapolation')]
        fig.legend(handles=lines, ncol=2, loc='lower center', bbox_to_anchor=(.5, .125),
                   borderaxespad=0, frameon=False, labelcolor='#c2d2dd', fontsize=11)
        with output.open('xb') as stream:
            fig.savefig(stream, format='jpg', dpi=144, pil_kwargs={'quality': 93},
                        facecolor=fig.get_facecolor())
    finally:
        plt.close(fig)


def input_checksums(paths):
    return {key: file_sha256(path) if path.is_file() else None for key, path in paths.items()}


def file_revision(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def analyze(args):
    dataset = (args.dataset or args.manifest.parent.parent).resolve()
    output = args.output.resolve()
    if dataset == output or dataset in output.parents:
        raise ValueError('Output must be outside the prepared dataset')
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError('Output must be a new or empty directory')
    metadata = dict(tile_manifest=args.manifest, guide=args.guide,
                    exclusions=dataset / STATE_FILE, active_edits=dataset / ACTIVE_EDITS_FILE)
    checksums = input_checksums(metadata)
    tiff_revision = file_revision(args.tiff)
    tiff_checksum = file_sha256(args.tiff)
    manifest = read_manifest(args.manifest)
    guide = read_guide(args.guide)
    step = guide['step_px']
    search = guide['search_radius_preview_px']
    guard = guide['guard_preview_px']

    info = inspect_tiff(args.tiff)
    if info['dtype'] != 'uint8':
        raise ValueError('This pilot uses 8-bit intensity thresholds and requires a uint8 TIFF')
    if [info['height'], info['width']] != manifest.get('image_shape'):
        raise ValueError('The TIFF spatial dimensions differ from the manifest')
    if not manifest.get('tiles'):
        raise ValueError('Manifest must contain native tile records')
    backing = open_tiff_array(info)
    raw = tiff_plane(backing, info, args.channel, args.plane)
    view = raw[::step, ::step].copy()
    names = ('upper', 'lower')
    traces = [wall_trace(view, guide[name]['points'], sign, guide[name]['min_contrast'], search)
              for name, sign in zip(names, (1, -1))]
    walls, supports, evidence = zip(*traces)
    if not np.all(walls[0] < walls[1]):
        raise ValueError('Wall traces cross')

    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=output) as scratch:
        occupancy = np.memmap(scratch, dtype=bool, mode='w+', shape=raw.shape)
        try:
            occupancy[:] = False
            results, owners = score_tiles(raw, view, walls, supports, manifest['tiles'], dataset,
                                         step, guard, search, occupancy)
        finally:
            occupancy._mmap.close()

    if input_checksums(metadata) != checksums or file_revision(args.tiff) != tiff_revision:
        raise ValueError('The source or dataset metadata changed during the analysis')
    counts = Counter(row['action'] for row in results)
    payload = dict(
        schema_version=1, tiff=args.tiff.name, tiff_sha256=tiff_checksum, channel=args.channel, plane=args.plane,
        tile_manifest=args.manifest.name, guide=args.guide.name,
        resolution_px=list(raw.shape[::-1]), step_px=step,
        guide_search_radius_px=search * step, guard_y_px=guard * step,
        counts=counts, current_exclusions=sum(row['currently_excluded'] for row in results),
        candidate_tile_ids=[row['tile_id'] for row in results if row['action'] == 'candidate_outside'],
        traces={name: dict(rough_guide_preview_xy=guide[name]['points'],
                           min_contrast_dn=guide[name]['min_contrast'],
                           preview_stations_x_offset_contrast=evidence[index],
                           y_px=np.rint(walls[index] * step).astype(int).tolist(),
                           observed=supports[index].astype(int).tolist())
                for index, name in enumerate(names)},
    )
    payload.update({f'{key}_sha256': digest for key, digest in checksums.items()})
    with (output / 'tiles.csv').open('x', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    with (output / 'contour.json').open('x', encoding='utf-8') as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    render_overview(view, walls, supports, results, owners, raw.shape, output / 'wall_map.jpg')
    return dict(counts=counts, wall_stations=dict(zip(names, map(len, evidence))), valid_pixels=raw.size)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Suggest adaptive tile review actions from two guided walls on a uint8 TIFF.',
        epilog='Writes tiles.csv, contour.json and wall_map.jpg. Source files and exclusions are read-only.',
    )
    parser.add_argument('--tiff', type=Path, required=True, help='Original source TIFF')
    parser.add_argument('--manifest', type=Path, required=True, help='Saved v2/v3 tile-coordinate manifest')
    parser.add_argument('--guide', type=Path, required=True, help='JSON with strided-preview guide points and parameters')
    parser.add_argument('--channel', type=int, required=True, help='Zero-based TIFF channel index')
    parser.add_argument('--plane', type=int, default=0, help='Zero-based TIFF plane index (default: 0)')
    parser.add_argument('--dataset', type=Path, help='Dataset root (default: parent of the manifest overview folder)')
    parser.add_argument('--output', type=Path, required=True, help='New or empty directory for review files')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(analyze(args), indent=2))
    except (OSError, TypeError, ValueError, KeyError, cv2.error) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
