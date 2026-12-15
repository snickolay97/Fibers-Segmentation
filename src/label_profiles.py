"""Versioned interpretation of normalized contour TXT files, independent of GUI state."""
import hashlib
import json
from pathlib import Path

from src.contour_messages import message


PROFILE_FILENAME = 'polygon_profile.json'
PROFILES = ('pixel_edges', 'pixel_indices', 'legacy')
INVALID = 'The contour profile is invalid or does not match this set. Import the original files again.'
CHANGED = 'The annotations changed. Preview them again before measuring.'


def content_signature(folder):
    """Preserve pre-D3 hashes exactly. Bind the profile and file boundaries for new sets."""
    return _signature(folder, None)


def annotation_snapshot(folder):
    """Bind the set signature and individual file hashes to the same reads."""
    hashes = {}
    return _signature(folder, hashes), hashes


def _signature(folder, hashes):
    digest = hashlib.sha256()
    if not folder or not Path(folder).is_dir():
        return digest.hexdigest()
    base = Path(folder)
    profile = base / PROFILE_FILENAME
    signed = profile.is_file()
    if signed:
        digest.update(b'contour-set-v1\0')
        digest.update(hashlib.sha256(profile.read_bytes()).digest())
    for path in sorted(base.glob('*.txt')):
        name = path.name.encode('utf-8')
        data = path.read_bytes()
        if signed or hashes is not None:
            checksum = hashlib.sha256(data)
            if hashes is not None:
                hashes[path.name] = checksum.hexdigest()
        if signed:
            digest.update(len(name).to_bytes(4, 'big'))
            digest.update(name)
            digest.update(checksum.digest())
        else:
            digest.update(name)
            digest.update(data)
        del data
    return digest.hexdigest()


def read_annotation(path, expected_hash):
    """Read one expected file. Missing input must never switch the extraction mode."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ValueError(message(CHANGED)) from error
    if hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(message(CHANGED))
    return data


def label_files(folder, records):
    """Reject spelling aliases before an annotated tile could fall back to automatic detection."""
    names = [Path(record['filename']).stem + '.txt' for record in records]
    expected = {name.casefold(): name for name in names}
    if len(expected) != len(names):
        raise ValueError(message(INVALID))
    files = {}
    for path in Path(folder).iterdir():
        if path.suffix.casefold() != '.txt' or not path.is_file():
            continue
        name = expected.get(path.name.casefold())
        if name is not None and name != path.name:
            raise ValueError(message('Rename {actual} to {expected} to match the tile, then import again.',
                                     actual=path.name, expected=name))
        files[path.name] = path
    return files


def _definition(profile):
    return dict(schema_version=1, polygon_profile=profile, normalization='x/width,y/height',
                grid='model_canvas', rasterizer={'pixel_edges': 'half-open-centres-v1',
                                                'pixel_indices': 'opencv-index-cells-v1',
                                                'legacy': 'truncate-and-fill-v1'}[profile])


def _read(base):
    try:
        info = json.loads((base / PROFILE_FILENAME).read_bytes())
        profile = info['polygon_profile']
        if (profile not in PROFILES or type(info['schema_version']) is not int
                or any(info[k] != v for k, v in _definition(profile).items())
                or not isinstance(info['tiles'], dict)):
            raise ValueError
        return info
    except (KeyError, TypeError, ValueError, OSError) as error:
        raise ValueError(message(INVALID)) from error


def resolve_profile(labels_dir, polygon_profile=None, *, matched=None):
    """Use an explicit contract or a recorded one. No inference from numeric values."""
    base = Path(labels_dir or '.')
    if polygon_profile is not None and polygon_profile not in PROFILES:
        raise ValueError(message(INVALID))
    if labels_dir and (base / PROFILE_FILENAME).exists():
        stored = _read(base)['polygon_profile']
        if polygon_profile is not None and polygon_profile != stored:
            raise ValueError(message(INVALID))
        return stored
    if polygon_profile is not None:
        return polygon_profile
    files = matched if matched is not None else (base.glob('*.txt') if labels_dir else ())
    if any(Path(f).read_text(encoding='utf-8-sig').strip() for f in files):
        raise ValueError(message('Select pixel edges or pixel indices before importing non-empty contours.'))
    return 'pixel_edges'


def _tiles(folder, records):
    result = {}
    for record in records:
        name = Path(record['filename']).stem + '.txt'
        path = Path(folder) / name
        if path.is_file():
            if any(type(record.get(key)) is not int for key in ('x1', 'y1', 'id')) or not record.get('transform'):
                raise ValueError(message(INVALID))
            result[name] = dict(id=record['id'], transform=record['transform'],
                                origin_xy=[record['x1'], record['y1']],
                                txt_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    return result


def write_profile(folder, profile, records):
    """Bind a new immutable annotation set to the grids used for its import."""
    if profile not in PROFILES[:2]:
        raise ValueError(message(INVALID))
    info = dict(_definition(profile), tiles=_tiles(folder, records))
    with (Path(folder) / PROFILE_FILENAME).open('x', encoding='utf-8') as stream:
        json.dump(info, stream, ensure_ascii=False, indent=2, sort_keys=True)


def verify_profile(folder, records):
    info = _read(Path(folder))
    if info['tiles'] != _tiles(folder, records):
        raise ValueError(message(INVALID))
    return info['polygon_profile']
