"""Readable Windows-safe names; internal identities remain in project JSON."""
from pathlib import Path
import os
import re

from .dataset_trash import all_datasets


def filesystem_path(path):
    """Use the extended Windows namespace for I/O in nested project directories."""
    path = Path(path)
    if os.name != 'nt':
        return path
    name = Path(os.path.abspath(path)).as_posix()
    if name.startswith('//?/'):
        return Path(name)
    return Path('//?/UNC/' + name[2:] if name.startswith('//') else '//?/' + name)


def readable_name(value):
    """Sanitize a display name for Windows, including reserved device stems."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(value)).strip(' .')[:100] or 'Image'
    if name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}:
        name = '_' + name
    return name


def unused_file(parent, name, occupied=()):
    """Choose a filename, accounting for paths reserved by a pending migration."""
    parent, name = Path(parent), Path(name)
    for index in range(1, 100000):
        candidate = parent / (name.name if index == 1 else f'{name.stem}_{index:03d}{name.suffix}')
        if not candidate.exists() and str(candidate).casefold() not in occupied:
            return candidate
    raise OSError('No unused project filename is available')


def reserved_dataset_folders(project, parent):
    """Keep recorded imports and preparation runs reserved even when missing.

    A partial restore or an interrupted purge can leave the dataset record
    without files. Several tile and raw folders may share one preparation run.
    """
    parent = Path(parent)
    occupied = set()
    for record in all_datasets(project):
        for key in ('path', 'raw_path'):
            if record.get(key):
                path = Path(project.workspace) / record[key]
                if parent in path.parents:
                    occupied.add(parent / path.relative_to(parent).parts[0])
    return occupied


def version_path(parent, prefix, *, occupied=()):
    """Skip existing directories and any paths reserved by project metadata."""
    parent = Path(parent)
    for index in range(1, 100000):
        path = parent / f'{readable_name(prefix)}_{index:03d}'
        if path not in occupied and not path.exists():
            return path
    raise OSError('No unused project version is available')


def version_file(parent, prefix, suffix='.json'):
    """Plan a readable versioned file under the caller's project writer lock."""
    parent = Path(parent)
    for index in range(1, 100000):
        path = parent / f'{readable_name(prefix)}_{index:03d}{suffix}'
        if not path.exists():
            return path
    raise OSError('No unused project filename is available')


def next_measurement_path(project, dataset):
    """Plan a new measurement under the writer lock, allowing for a partial restore."""
    parent = Path(project.workspace) / 'measurements' / readable_name(dataset['name'])
    try:
        names = [entry.name for entry in parent.iterdir()]
    except FileNotFoundError:
        names = []
    # Multiple preparations of one image share a measurement directory. Their
    # active versions can still be recorded even when the folders are missing.
    for record in all_datasets(project):
        if record.get('results_dir'):
            active = Path(record['results_dir'])
            if record is dataset or active.parent == parent:
                names.append(active.name)
    highest = 0
    for name in names:
        match = re.fullmatch(r'Measurement_([0-9]{3}|[1-9][0-9]{3,})', name, re.IGNORECASE)
        if match:
            highest = max(highest, int(match[1]))
    return parent / f'Measurement_{highest + 1:03d}'


def new_version(parent, prefix, *, occupied=()):
    """Reserve a version atomically when the caller writes directly into it."""
    parent = Path(parent)
    parent.mkdir(parents=True, exist_ok=True)
    for index in range(1, 100000):
        path = parent / f'{readable_name(prefix)}_{index:03d}'
        if path in occupied:
            continue
        try:
            path.mkdir()
            return path
        except FileExistsError:
            continue
    raise OSError('No unused project version is available')
