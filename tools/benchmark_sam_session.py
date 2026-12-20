"""Time interactive SAM requests on identical native TIFF crops and verify masks."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.desktop.sam_backend import SamJob, SamModel, SamRequest
from src.image_io import inspect_tiff, read_tiff_region


def file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def code_versions():
    return {name: file_digest(ROOT / 'src' / 'desktop' / name)
            for name in ('sam_backend.py', 'sam_worker.py')}


def build_requests(source, source_digest):
    info = inspect_tiff(source)
    x0, y0 = info['width'] // 2 - 512, info['height'] // 2 - 512
    if x0 < 0 or y0 < 0 or x0 + 1024 + 384 > info['width']:
        raise ValueError('The TIFF must contain four distinct 1024-pixel central crops.')
    # Distinct prompts on the central crop, followed by three different crops.
    for index, offset in enumerate((0, 0, 0, 0, 128, 256, 384)):
        bounds = [x0 + offset, y0, x0 + offset + 1024, y0 + 1024]
        image = read_tiff_region(source, 0, 0, bounds)
        if image.shape != (1024, 1024):
            raise ValueError('The requested native region is unavailable.')
        valid = np.ones(image.shape, dtype=bool)
        valid[:, :8] = False
        interior = image[80:-80, 80:-80]
        y, x = np.unravel_index(np.argmax(interior), interior.shape)
        x, y = int(x) + 80, int(y) + 80
        points = [[x, y, 1]]
        if index in (1, 2, 3):
            points.append([x + 12 * index, y + 12 * index, 0])
        context = dict(source_id=source.stem, channel=0, plane=0, bounds=bounds, image_version=source_digest)
        group = 'first' if index == 0 else 'repeat' if index < 4 else 'region'
        yield group, SamRequest(image, valid, context, points, [x - 64, y - 64, x + 64, y + 64])


def measure(job_factory, model, request, directory):
    pixels_before = hashlib.sha256(request.image.tobytes()).hexdigest()
    start = time.perf_counter()
    job = job_factory(model, request, directory)
    try:
        while True:
            result = job.poll()
            if result is not None:
                break
            if time.perf_counter() - start > 300:
                raise TimeoutError('SAM request exceeded five minutes.')
            time.sleep(.005)
        if not result.is_current(model, request):
            raise ValueError('The returned mask is stale.')
        elapsed = time.perf_counter() - start
    except BaseException:
        job.cancel()
        raise
    execution = result.provenance['execution']
    if (execution['actual_device'].split(':')[0] != model.device
            or execution['embedding_device'] != execution['actual_device']
            or execution['embedding_dtype'] != 'torch.float32'
            or execution['parameter_dtypes'] != ['torch.float32']
            or result.provenance['reviewed'] is not False or len(result.masks) != 1):
        raise ValueError('Unexpected placement, precision or output.')
    mask = result.masks[0]
    if (mask.shape != request.image.shape or mask.dtype != np.bool_
            or (mask & ~request.valid).any() or hashlib.sha256(request.image.tobytes()).hexdigest() != pixels_before):
        raise ValueError('Native mask, pixels or validity changed.')
    return dict(seconds=elapsed, native_sha256=pixels_before, bounds=request.context['bounds'],
                points=request.points, box=request.box, mask_sha256=hashlib.sha256(mask.tobytes()).hexdigest(),
                mask_area=int(mask.sum()), score=result.scores[0], torch_version=result.provenance['torch_version'],
                execution=execution, checkpoint_sha256=result.provenance['checkpoint_sha256'],
                cache=result.provenance.get('cache'), worker=result.provenance.get('worker'),
                timings_seconds=result.provenance.get('timings_seconds'),
                job=directory.name)


def compare(root):
    """Compare every production mask for the same source, prompts and weights."""
    runs = {}
    names = [f'{mode}_{device}' for mode in ('oneshot', 'session') for device in ('cpu', 'cuda')]
    if (root / 'session_cpu_cu128').is_dir():
        names.append('session_cpu_cu128')
    for name in names:
        summary = json.loads((root / name / 'benchmark.json').read_text(encoding='utf-8'))
        runs[name] = summary
    reference = runs['oneshot_cpu']
    for run in runs.values():
        if (run['source_sha256'] != reference['source_sha256']
                or run['code_sha256'] != reference['code_sha256']
                or len(run['rows']) != len(reference['rows'])):
            raise ValueError('The runs do not cover the same TIFF, code and prompts.')
        for row, ref in zip(run['rows'], reference['rows'], strict=True):
            for key in ('checkpoint_sha256', 'group', 'native_sha256', 'bounds', 'points', 'box'):
                if row[key] != ref[key]:
                    raise ValueError(f'Inconsistent benchmark inputs: {key}')
    checks = {}
    pairs_to_check = [('oneshot_cpu', 'session_cpu'), ('oneshot_cuda', 'session_cuda'),
                      ('session_cpu', 'session_cuda')]
    if 'session_cpu_cu128' in runs:
        pairs_to_check.append(('session_cpu_cu128', 'session_cuda'))
    for baseline, current in pairs_to_check:
        pairs = []
        for left, right in zip(runs[baseline]['rows'], runs[current]['rows'], strict=True):
            with (np.load(root / baseline / left['job'] / 'result.npz', allow_pickle=False) as a,
                  np.load(root / current / right['job'] / 'result.npz', allow_pickle=False) as b):
                before = a['mask_00000']
                after = b['mask_00000']
            union = int(np.count_nonzero(before | after))
            pairs.append(dict(job=left['job'], different_pixels=int(np.count_nonzero(before ^ after)),
                              iou=float(np.count_nonzero(before & after) / union) if union else 1.0))
        checks[f'{baseline}_vs_{current}'] = pairs
    result = dict(medians={key: run['median_seconds'] for key, run in runs.items()},
                  totals={key: run['seconds_total'] for key, run in runs.items()}, mask_comparisons=checks)
    output = root / 'comparison.json'
    with output.open('x', encoding='utf-8') as writer:
        json.dump(result, writer, indent=2)
    print(output)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'compare':
        parser = argparse.ArgumentParser(description='Compare the four completed runs.')
        parser.add_argument('root', type=Path, help='Parent of {oneshot,session}_{cpu,cuda}')
        compare(parser.parse_args(sys.argv[2:]).root)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path, help='New directory for this run')
    parser.add_argument('--worker', required=True, type=Path)
    parser.add_argument('--checkpoint', required=True, type=Path)
    parser.add_argument('--device', required=True, choices=('cpu', 'cuda'))
    parser.add_argument('--mode', required=True, choices=('oneshot', 'session'))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = args.source.resolve()
    code = code_versions()
    before = file_digest(source)
    requests = list(build_requests(source, before))
    model = SamModel('sam2', 'sam2.1_hiera_large', str(args.checkpoint.resolve()), args.device,
                     python=str(args.worker.resolve()))
    session = None
    start_job = SamJob
    if args.mode == 'session':
        from src.desktop.sam_backend import SamWorkerSession
        session = SamWorkerSession()
        start_job = session.start
    rows = []
    try:
        for index, (group, request) in enumerate(requests):
            row = measure(start_job, model, request, args.output / ('job_%02d' % index))
            row['group'] = group
            rows.append(row)
            print(args.mode, args.device, index, group, round(row['seconds'], 3), flush=True)
    finally:
        if session:
            session.close()
    if session is not None:
        if len({row['worker']['pid'] for row in rows}) != 1:
            raise ValueError('Persistent worker PID changed.')
        for row in rows:
            if (row['worker']['persistent'] is not True
                    or row['cache']['model_hit'] != (row['group'] != 'first')
                    or row['cache']['embedding_hit'] != (row['group'] == 'repeat')):
                raise ValueError(f"Unexpected cache state for {row['job']}")
    elif any(row['worker']['persistent'] or row['cache']['model_hit'] or row['cache']['embedding_hit']
             for row in rows):
        raise ValueError('One-shot worker reported persistent state.')
    if before != file_digest(source):
        raise ValueError('Source TIFF changed.')
    if code != code_versions():
        raise ValueError('Worker or controller changed during the benchmark.')
    medians = {group: median(r['seconds'] for r in rows if r['group'] == group)
               for group in ('first', 'repeat', 'region')}
    summary = dict(source=str(source), source_sha256=before, source_unchanged=True, code_sha256=code,
                   device=args.device,
                   mode=args.mode, worker=model.python, checkpoint=model.checkpoint, rows=rows,
                   median_seconds=medians, seconds_total=sum(r['seconds'] for r in rows))
    (args.output / 'benchmark.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
