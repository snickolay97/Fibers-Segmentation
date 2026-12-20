"""Run a standalone SoLoData pipeline and write one JSON summary to stdout."""
import argparse
from contextlib import redirect_stdout
import json
import sys

from src.tile_selection import tile_ranges, valid_dataset_name


def _arguments(argv):
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog='Directories default to the pipeline configuration under data/ in the working directory.')
    parser.add_argument('--mode', default='filter_and_slice',
                        choices=('filter_and_slice', 'extract_features', 'end_to_end', 'manage_tiles'),
                        help='Workflow to run (default: filter_and_slice)')
    parser.add_argument('--input-dir', help='Source TIFF directory')
    parser.add_argument('--output-dir', help='Prepared tile datasets')
    parser.add_argument('--raw-output-dir', help='Matching raw tile datasets')
    parser.add_argument('--features-dir', help='Destination for measurement versions')
    parser.add_argument('--labels-dir', help='YOLO annotation directory')
    parser.add_argument('--dataset', action='append',
                        help='Dataset name. Repeat for extraction or omit to measure all prepared datasets.')
    parser.add_argument('--exclude', help='Tile IDs or ranges to exclude in manage_tiles, for example 4,12-18')
    parser.add_argument('--labels-mode', choices=('auto', 'annotations_only', 'require_annotations'))
    parser.add_argument('--polygon-profile', choices=('pixel_edges', 'pixel_indices'))
    args = parser.parse_args(argv)
    if any(not valid_dataset_name(name) for name in args.dataset or ()):
        parser.error('--dataset requires a nonempty directory name without a path')
    if args.mode == 'manage_tiles':
        if len(args.dataset or ()) != 1 or not (args.exclude or '').strip():
            parser.error('manage_tiles requires one --dataset and a nonempty --exclude list')
        try:
            tile_ranges(args.exclude)
        except ValueError as error:
            parser.error(str(error))
    elif args.exclude is not None:
        parser.error('--exclude requires --mode manage_tiles')
    elif args.dataset is not None and args.mode != 'extract_features':
        parser.error('--dataset requires --mode extract_features or --mode manage_tiles')
    if args.mode not in ('extract_features', 'end_to_end') and (args.labels_mode or args.polygon_profile):
        parser.error('Annotation options require --mode extract_features or --mode end_to_end')
    return args


def main(argv=None):
    """Parse before loading imaging dependencies or instantiating the manager."""
    args = _arguments(argv)

    paths = {key: value for key, value in vars(args).items() if key.endswith('_dir') and value is not None}
    options = {}
    if args.mode == 'manage_tiles':
        options.update(dataset_name=args.dataset[0], exclude_specs=args.exclude)
    elif args.mode in ('extract_features', 'end_to_end'):
        options.update(labels_mode=args.labels_mode or 'auto', polygon_profile=args.polygon_profile)
        if args.mode == 'extract_features':
            options['dataset_names'] = args.dataset

    def progress(event):
        if event.get('status') == 'warning':
            print(event['message'], file=sys.stderr)

    try:
        with redirect_stdout(sys.stderr):
            from src.pipeline_manager import BiomedicalPipelineManager
            result = BiomedicalPipelineManager(progress=progress, **paths).run(args.mode, **options)
    except KeyboardInterrupt:
        # An abrupt interrupt gives the CLI no reliable partial counts.
        result = dict(processed=0, skipped=0, failed=0, cancelled=True, datasets=[], incomplete=True)
    for item in result['datasets']:
        if item['status'] == 'failed':
            source = item.get('source') or item.get('name') or item.get('path')
            print(f"{source}: {item['error']}", file=sys.stderr)
    print(json.dumps(result))
    return 130 if result['cancelled'] else int(result['failed'] > 0)


if __name__ == '__main__':
    raise SystemExit(main())
