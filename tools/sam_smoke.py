"""Exercise installed local models on a simulated uint16 image, without scientific accuracy claims."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.desktop.sam_backend import SAM_PROFILES, OFFICIAL_WEIGHTS, SamJob, SamModel, SamRequest


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', required=True)
    parser.add_argument('--profile', choices=tuple(SAM_PROFILES), required=True)
    parser.add_argument('--weights', type=Path, default=Path('.sam-models'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--automatic', choices=('amg', 'ais'))
    parser.add_argument('--shape', nargs=2, type=int, default=(192, 288), metavar=('HEIGHT', 'WIDTH'))
    args = parser.parse_args()
    h, w = args.shape
    y, x = np.mgrid[:h, :w]
    image = np.full((h, w), 2048, np.uint16)
    image[((x - 128) ** 2 / 42**2 + (y - 90) ** 2 / 58**2) < 1] = 49152
    image[(x - 128) ** 2 + (y - 90) ** 2 < 14**2] = 2048
    image[20:45, 210:255] = 32768
    original = hashlib.sha256(image.tobytes()).hexdigest()
    valid = np.ones_like(image, bool)
    valid[:, :min(8, w // 12)] = False
    weights = args.weights.resolve()
    decoder = weights / OFFICIAL_WEIGHTS['vit_b_lm_decoder']['filename']
    model = SamModel(SAM_PROFILES[args.profile]['backend'], args.profile,
                     str(weights / OFFICIAL_WEIGHTS[args.profile]['filename']), args.device,
                     str(decoder) if args.profile == 'vit_b_lm' and decoder.exists() else None,
                     str(Path(args.python).resolve()))
    points = [(110, 80, 1), (128, 90, 0)]
    parameters = dict(points_per_side=4, points_per_batch=4) if args.automatic == 'amg' else {}
    request = SamRequest(image, valid, dict(source_id='simulated-smoke', channel=0, plane=0,
                                          bounds=[300, 200, 300+w, 200+h], image_version='simulated-v1'),
                         points if not args.automatic else [], [70, 25, 190, 155] if not args.automatic else None,
                         mode=args.automatic or 'interactive', parameters=parameters)
    start = time.monotonic()
    job = SamJob(model, request, args.output)
    previous = ''
    while True:
        result = job.poll()
        if result is not None:
            break
        current = job.progress
        if current != previous:
            print(current, flush=True)
            previous = current
        if time.monotonic() - start > 300:
            job.cancel()
            raise RuntimeError('Smoke request exceeded five minutes.')
        time.sleep(.1)
    if not result.is_current(model, request):
        raise ValueError('The result does not match the model and request.')
    for mask in result.masks:
        if mask.shape != image.shape or mask.dtype != bool:
            raise ValueError('Expected a boolean mask at the native image size.')
        if (mask & ~valid).any():
            raise ValueError('The mask includes invalid pixels.')
    if hashlib.sha256(image.tobytes()).hexdigest() != original:
        raise ValueError('The original uint16 pixels changed.')
    execution = result.provenance['execution']
    if execution['actual_device'].split(':')[0] != args.device:
        raise ValueError('The model ran on the wrong device.')
    if args.device == 'cuda':
        if not execution['gpu_name'] or not execution['peak_allocated_bytes'] > 0:
            raise ValueError('Missing GPU name or CUDA allocation.')
        if not execution['peak_reserved_bytes'] >= execution['peak_allocated_bytes']:
            raise ValueError('Peak CUDA reservation is smaller than peak allocation.')
    if result.provenance['reviewed'] is not False:
        raise ValueError('The simulated prediction must remain unreviewed.')
    summary = dict(simulated_image=True, profile=args.profile, backend=model.backend, device=args.device,
                   mode=request.mode, mask_count=len(result.masks), mask_areas=[int(m.sum()) for m in result.masks],
                   native_shape=list(image.shape), original_uint16_unchanged=True,
                   valid_pixels_respected=True, prompt_coordinates='local_native_XY',
                   elapsed_seconds=round(time.monotonic() - start, 3), provenance=result.provenance,
                   software_smoke_only=True, scientific_accuracy_validated=False)
    (args.output / 'smoke_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
