"""Verify a closed project's complete byte backup and independent restored reads.

This diagnostic never rewrites project metadata or relocates scientific identities.
The backup and restored folders are kept for inspection in a new output directory.
"""
import argparse
import builtins
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, closing
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import time
from unittest.mock import patch
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def digest(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def files(root):
    """Reject links/reparse points and omit only the temporary desktop lock."""
    root = Path(root)
    result = []
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if entry.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                    raise ValueError('Linked/reparse artifact cannot be verified: ' + entry.path)
                if stat.S_ISDIR(info.st_mode):
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    relative = Path(entry.path).relative_to(root).as_posix()
                    if relative != 'project.json.lock':
                        result.append((relative, info.st_size))
                else:
                    raise ValueError('Unsupported filesystem artifact: ' + entry.path)
    return sorted(result)


def manifest(root):
    entries = files(root)
    def record(item):
        name, size = item
        return dict(path=name, bytes=size, sha256=digest(Path(root) / name))
    with ThreadPoolExecutor(max_workers=8) as executor:
        return list(executor.map(record, entries))


def directories(root):
    root = Path(root)
    return sorted(Path(parent).relative_to(root).as_posix() for parent, _, _ in os.walk(root))


def copy_tree(source, target, expected):
    target.mkdir(parents=True, exist_ok=False)
    # Empty directories are part of the copied folder too.
    for parent, _, _ in os.walk(source):
        (target / Path(parent).relative_to(source)).mkdir(parents=True, exist_ok=True)
    def transfer(item):
        relative = item['path']
        shutil.copy2(source / relative, target / relative)
        if digest(target / relative) != item['sha256']:
            raise ValueError('Copied bytes differ: ' + relative)
    with ThreadPoolExecutor(max_workers=8) as executor:
        for index, _ in enumerate(executor.map(transfer, expected), 1):
            if index % 10000 == 0:
                print(f'{target.name}: {index}/{len(expected)} files', flush=True)


def mapped_path(value, old_roots, new_root):
    if not isinstance(value, str) or not value:
        return value
    candidate = Path(value)
    for old_root in old_roots:
        try:
            relative = candidate.relative_to(old_root)
        except ValueError:
            continue
        return str(new_root / relative)
    return value


def mapped_document(document, old_roots, new_root):
    """Only remap active locators in memory; provenance and files stay intact."""
    result = copy.deepcopy(document)
    result.update(path=str(new_root / 'project.json'), workspace=str(new_root))
    for source in result.get('sources', []):
        source['path'] = mapped_path(source.get('path'), old_roots, new_root)
    for dataset in result.get('datasets', []):
        for key in ('path', 'raw_path', 'source_path', 'labels_dir', 'results_dir', 'last_csv'):
            if key in dataset:
                dataset[key] = mapped_path(dataset[key], old_roots, new_root)
    return result


def active_locations(document):
    """Enumerate active image and dataset locators, excluding historical provenance."""
    from src.desktop.project import is_unfinished_preparation
    for index, source in enumerate(document.get('sources', [])):
        if source.get('path'):
            yield f'sources[{index}].path', source['path']
    for index, dataset in enumerate(document.get('datasets', [])):
        for key in ('path', 'raw_path', 'source_path', 'labels_dir', 'results_dir', 'last_csv'):
            if key in ('path', 'raw_path') and is_unfinished_preparation(dataset):
                continue
            if dataset.get(key):
                yield f'datasets[{index}].{key}', dataset[key]


def external_active_locations(document, root):
    result = []
    for key, value in active_locations(document):
        path = Path(value).resolve()
        if not path.is_relative_to(root) or not path.exists():
            result.append(dict(key=key, path=value))
    return result


@contextmanager
def forbid_roots(roots):
    """Block Python file/SQLite access to originals, including metadata reads."""
    normalized = [os.path.normcase(os.path.abspath(root)) for root in roots]
    attempts = []
    def checked(value):
        if isinstance(value, int) or value is None:
            return
        raw = os.fsdecode(value)
        if raw.startswith('file:'):
            raw = unquote(urlparse(raw).path)
            if os.name == 'nt' and len(raw) > 2 and raw[0] == '/' and raw[2] == ':':
                raw = raw[1:]
        path = os.path.normcase(os.path.abspath(raw))
        if any(path == root or path.startswith(root + os.sep) for root in normalized):
            attempts.append(path)
            raise PermissionError('Restore probe forbids original project: ' + path)
    def wrap(function):
        def guarded(path, *args, **kwargs):
            checked(path)
            return function(path, *args, **kwargs)
        return guarded
    with (patch.object(builtins, 'open', wrap(builtins.open)),
          patch.object(io, 'open', wrap(io.open)),
          patch.object(os, 'open', wrap(os.open)),
          patch.object(os, 'stat', wrap(os.stat)),
          patch.object(os, 'scandir', wrap(os.scandir)),
          patch.object(os, 'listdir', wrap(os.listdir)),
          patch.object(sqlite3, 'connect', wrap(sqlite3.connect))):
        yield attempts


def verify_content(restored, document, old_roots):
    from src.desktop.project import Project, is_unfinished_preparation
    from src.desktop import service
    from src.desktop.object_labels import load_object_labels
    from src.desktop.object_merging import exact_objects
    from src.desktop.project_catalog import ProjectCatalog
    from src.desktop.project_archive import verify_segmentation_files
    from src.partition_geometry import validate_dataset
    import numpy as np
    import cv2
    import tifffile

    result = dict(catalog=ProjectCatalog(restored / 'project.json').status())
    # Locators must point into the copy even if ordinary Project.load does not
    # eagerly open them (for example, a project containing TIFFs but no dataset).
    stored_external = external_active_locations(document, restored)
    ordinary_document = None
    with forbid_roots(old_roots) as attempts:
        try:
            ordinary = Project.load(restored / 'project.json')
            ordinary_document = ordinary.to_dict()
            try:
                result['segmentation'] = verify_segmentation_files(ordinary)
            except (OSError, ValueError, KeyError, RuntimeError) as error:
                result['segmentation'] = dict(error=str(error))
            result['ordinary_load'] = dict(
                returned=True, history_error=getattr(ordinary, '_label_history_error', None),
                current_datasets=[service.results_are_current(d) for d in ordinary.datasets
                                  if d.get('results_current') and d.get('last_csv')])
        except (OSError, ValueError, sqlite3.Error) as error:
            result['ordinary_load'] = dict(returned=False, error=str(error))
    result['ordinary_load']['blocked_original_accesses'] = list(dict.fromkeys(attempts))
    ordinary_external = external_active_locations(ordinary_document or document, restored)
    result['ordinary_load']['external_or_missing_active_locations'] = ordinary_external
    result['ordinary_load']['stored_external_active_locations'] = stored_external

    diagnostic_remap = ordinary_document is None or bool(ordinary_external)
    remapped = (mapped_document(document, old_roots, restored) if diagnostic_remap
                else ordinary_document)
    unresolved = external_active_locations(remapped, restored)
    dataset_artifacts = []
    with forbid_roots(old_roots):
        for dataset in remapped.get('datasets', []):
            if is_unfinished_preparation(dataset):
                continue
            path = dataset.get('path')
            entry = dict(id=dataset.get('id'), path=path)
            try:
                if not path or not Path(path).is_absolute() or not Path(path).resolve().is_relative_to(restored):
                    raise ValueError('Dataset has no absolute path inside the restored project')
                # Opening metadata alone does not read tiles for unmeasured datasets.
                # Check both supported generations, including every referenced PNG header.
                checked = validate_dataset(path, require_v3=False)
                entry.update(schema_version=checked['schema_version'], tiles=len(checked['tiles']))
            except (OSError, ValueError) as error:
                entry['error'] = str(error)
            dataset_artifacts.append(entry)
    result['dataset_artifacts'] = dataset_artifacts
    if unresolved or any('error' in item for item in dataset_artifacts):
        result.update(diagnostic_in_memory_remap=diagnostic_remap, remap_written_to_disk=False,
                      unresolved_active_locations=unresolved, portable_reopening_passed=False)
        return result
    dataset_reports = []
    with forbid_roots(old_roots) as attempts:
        for dataset in remapped.get('datasets', []):
            if not dataset.get('last_csv'):
                continue
            current = service.results_are_current(dataset)
            fields, rows = service.read_results(dataset)
            labels = load_object_labels(dataset, current=current)
            masks = []
            if rows:
                tile = rows[0]['Tile_Name']
                objects = exact_objects(dataset, tile, rows)
                masks = [dict(object_id=item['entry']['object_id'],
                              area=int(np.count_nonzero(item['mask'])),
                              sha256=item['mask_sha256']) for item in objects]
            dataset_reports.append(dict(id=dataset['id'], current=current, rows=len(rows),
                fields=fields, assigned=labels['assigned'], class_counts=labels['class_counts'],
                measurement_reference=labels['measurement_reference'],
                labels_sha256=hashlib.sha256(json.dumps(labels['labels'], sort_keys=True).encode()).hexdigest(),
                exact_masks_checked=masks))
        tiffs = []
        for source in remapped.get('sources', []):
            path = Path(source['path'])
            if not path.is_relative_to(restored):
                raise ValueError('External TIFF is not in the backup: ' + str(path))
            with tifffile.TiffFile(path) as handle:
                series = handle.series[0]
                details = dict(path=str(path.relative_to(restored)), shape=list(series.shape),
                               dtype=str(series.dtype), axes=series.axes)
            # Reading a small window verifies pixel access without decoding giant TIFFs.
            array = tifffile.memmap(path, mode='r')
            sample = np.asarray(array[:64, :64]).copy()
            details['sample_pixels_sha256'] = hashlib.sha256(sample.tobytes()).hexdigest()
            del array
            tiffs.append(details)
        native_files = sorted((restored / 'runs').glob('*/tiles/*/native/*.png'))
        native = []
        for path in native_files[:3]:
            pixels = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
            if pixels is None:
                raise ValueError('Native tile cannot be decoded: ' + str(path))
            native.append(dict(path=str(path.relative_to(restored)), shape=list(pixels.shape), dtype=str(pixels.dtype)))
    result.update(diagnostic_in_memory_remap=diagnostic_remap, remap_written_to_disk=False,
                  remapped_datasets=dataset_reports, tiffs=tiffs, native_tiles=native,
                  remapped_blocked_accesses=attempts)

    databases = []
    for path in sorted(restored / relative for relative, _ in files(restored)
                       if Path(relative).name == 'manual_object_labels.sqlite3'):
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as connection:
            integrity = [row[0] for row in connection.execute('PRAGMA integrity_check')]
            foreign_keys = list(connection.execute('PRAGMA foreign_key_check'))
            targets = list(connection.execute('SELECT object_key,payload FROM targets ORDER BY object_key'))
            events = list(connection.execute('SELECT sequence,event_json FROM events ORDER BY sequence'))
            databases.append(dict(path=str(path.relative_to(restored)), integrity=integrity,
                foreign_key_errors=foreign_keys, targets=len(targets), events=len(events),
                targets_sha256=hashlib.sha256(json.dumps(targets).encode()).hexdigest(),
                events_sha256=hashlib.sha256(json.dumps(events).encode()).hexdigest()))
            if integrity != ['ok'] or foreign_keys:
                raise ValueError('Restored label database failed validation: ' + str(path))
    result['label_databases'] = databases
    result['portable_reopening_passed'] = bool(
        result['ordinary_load'].get('returned') and result['catalog'].get('state') == 'current'
        and not ordinary_external and not result['ordinary_load'].get('history_error')
        and 'error' not in result.get('segmentation', {})
        and not result['ordinary_load']['blocked_original_accesses']
        and all(result['ordinary_load'].get('current_datasets', [False])))
    return result


def run(source, output):
    from src.desktop.qt import QtCore
    source, output = Path(source).resolve(strict=True), Path(output).resolve()
    if output == source or output.is_relative_to(source):
        raise ValueError('Output must be outside the original project')
    if output.exists():
        raise FileExistsError('Choose a new output directory')
    project_path = source / 'project.json'
    lock = QtCore.QLockFile(str(project_path) + '.lock')
    if not lock.tryLock(0):
        raise ValueError('Close the source project in SoLoData before testing a backup')
    started = time.perf_counter()
    try:
        document = json.loads(project_path.read_bytes())
        if any(d.get('status') == 'running' for d in document.get('datasets', [])):
            raise ValueError('Finish or stop running project jobs before testing a backup')
        total = sum(size for _, size in files(source))
        if shutil.disk_usage(output.parent).free < total * 2 + 512 * 1024 ** 2:
            raise OSError('Not enough free space for independent backup and restored copies')
        output.mkdir(parents=True, exist_ok=False)
        print('Hashing every original artifact', flush=True)
        before = manifest(source)
        original_directories = directories(source)
        (output / 'source_manifest.json').write_text(json.dumps(before, indent=2), encoding='utf8')
        backup, restored = output / 'Backup_001', output / 'Restored_001'
        copy_tree(source, backup, before)
        copy_tree(backup, restored, before)
        old_roots = {source, Path(document['workspace']), Path(document['path']).parent}
        print('Checking restored artifacts and application reads', flush=True)
        try:
            content = verify_content(restored, document, old_roots)
        except Exception as error:
            # A content/portability failure must not skip final byte comparisons.
            content = dict(portable_reopening_passed=False,
                           validation_error=type(error).__name__ + ': ' + str(error))
        print('Rechecking every original and copied artifact', flush=True)
        for candidate in (source, backup, restored):
            if manifest(candidate) != before:
                raise ValueError('Final artifact manifest differs: ' + str(candidate))
            if directories(candidate) != original_directories:
                raise ValueError('Final directory layout differs: ' + str(candidate))
        report = dict(source=str(source), backup=str(backup), restored=str(restored),
            files=len(before), bytes=total, source_unchanged=True,
            backup_byte_equal=True, restored_byte_equal=True,
            directory_layout_equal=True, directories=len(original_directories),
            source_locked_during_copy=True, free_bytes=shutil.disk_usage(output).free,
            content=content, elapsed_seconds=round(time.perf_counter() - started, 3))
        (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
        print(json.dumps(report, ensure_ascii=True, indent=2), flush=True)
        return report
    finally:
        lock.unlock()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, help='Closed project folder containing project.json')
    parser.add_argument('--output', required=True, help='New diagnostic output folder outside the project')
    args = parser.parse_args()
    report = run(args.source, args.output)
    return 0 if report['content']['portable_reopening_passed'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
