"""Explicit official checkpoint download, without opening a scientific image."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.desktop.sam_backend import SAM_PROFILES, OFFICIAL_WEIGHTS, download_official


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', choices=tuple(SAM_PROFILES))
    parser.add_argument('destination', type=Path)
    parser.add_argument('--decoder', action='store_true')
    args = parser.parse_args()
    if args.decoder and args.profile != 'vit_b_lm':
        parser.error('--decoder is available only for vit_b_lm')
    if args.profile == 'sam3':
        from tools.sam3_weights import main as install_sam3_weights
        return install_sam3_weights([str(args.destination / OFFICIAL_WEIGHTS['sam3']['filename'])])
    result = download_official(args.profile, args.destination, python=sys.executable, decoder=args.decoder,
                               progress=lambda done, total: print(f'{done}/{total} bytes', flush=True))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
