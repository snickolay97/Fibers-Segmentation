"""Identify prepared pixels independently of their location and review state."""
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import time

from src.partition_geometry import dataset_path, find_dataset_manifest
from src.tile_edits import file_sha256 as _hash_file
from .file_revision import file_revision
from .i18n import register_translations, tr


REVISION_FILE = 'overview/preparation_revision.json'
INVALID_REVISION = 'Cannot verify the prepared tiles. Restore the complete dataset or prepare a new version.'
CHANGED_FILE = 'The file changed during verification. Try again when writing has finished.'

register_translations({
    INVALID_REVISION: 'Не удалось проверить готовые тайлы. Восстановите полный набор или подготовьте новую версию.',
    CHANGED_FILE: 'Файл изменился при проверке. Повторите попытку после завершения записи.',
}, hebrew={
    INVALID_REVISION: 'לא ניתן לאמת את האריחים המוכנים. יש לשחזר את המערך המלא או להכין גרסה חדשה.',
    CHANGED_FILE: 'הקובץ השתנה במהלך האימות. יש לנסות שוב לאחר סיום הכתיבה.',
})


def _checked_digest(path, revision):
    value = _hash_file(path)
    if file_revision(path) != revision:
        raise ValueError(tr(CHANGED_FILE))
    return value


_cached_digest = lru_cache(maxsize=16384)(_checked_digest)


def _stable_change_time(revision):
    """Never cache a file within its timestamp tick, even with a change-time token."""
    changed = revision[-1]
    if not changed:
        return False
    if os.name == 'nt':
        # Windows FILE_BASIC_INFO.ChangeTime uses 100 ns ticks since 1601.
        changed = (changed - 116444736000000000) * 100
    # Several fast edits can share a tick. Wait beyond a coarse two-second tick.
    return 0 < changed < time.time_ns() - 2_000_000_000


def file_sha256(path, *, cached=False):
    """Hash in bounded blocks. Only interactive checks may reuse a reliable change token."""
    path = Path(path).resolve()
    revision = file_revision(path)
    if cached and _stable_change_time(revision):
        return _cached_digest(path, revision)
    return _checked_digest(path, revision)


def _tile_digest(base, record, cached, measurement_inputs=None):
    """Bind the original record (including geometry) to its immutable assets."""
    encoded = json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf8')
    digest = hashlib.sha256(hashlib.sha256(encoded).digest())
    model = dataset_path(base, record.get('filename'))
    excluded = dataset_path(base, 'excluded_tiles/' + record['filename'])
    active = model.is_file()
    if active == excluded.is_file():
        raise ValueError(tr(INVALID_REVISION))
    files = [model if active else excluded, dataset_path(base, record.get('native_filename')),
             dataset_path(base, record.get('valid_mask'))]
    if record.get('coverage_mask'):
        files.append(dataset_path(base, record['coverage_mask']))
    checksums = [file_sha256(artifact, cached=cached) for artifact in files]
    for checksum in checksums:
        digest.update(bytes.fromhex(checksum))
    if measurement_inputs is not None and active:
        measurement_inputs[str(record['id'])] = dict(filename=record['filename'],
            image_sha256=checksums[1], validity_sha256=checksums[2])
    return digest.hexdigest()


def tile_matches(dataset, record, *, cached=False):
    """Check one original manifest record without certifying any other tile."""
    revision = dataset.get('content_revision')
    if (not isinstance(revision, dict) or type(revision.get('version')) is not int
            or revision['version'] != 1 or not isinstance(revision.get('tiles'), dict)
            or not isinstance(record, dict) or not dataset.get('path')):
        return False
    try:
        expected = revision['tiles'][str(record['id'])]
        return expected == _tile_digest(dataset['path'], record, cached)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def active_tile_ids(base, manifest):
    """Snapshot the external selection separately from immutable pixel identity."""
    active_ids = []
    for record in manifest['tiles']:
        name = record['filename']
        active = dataset_path(base, name).is_file()
        if active == dataset_path(base, 'excluded_tiles/' + name).is_file():
            raise ValueError(tr(INVALID_REVISION))
        if active:
            active_ids.append(record['id'])
    return active_ids


def dataset_revision(base, *, cached=False, measurement_inputs=None):
    """Hash the exact manifest, followed by fixed-width tile digests in manifest order.

    Only original artifacts participate. Exclusions move the original model, and
    manual edits have a separate signature. The revision file never hashes itself.
    A fresh measurement can retain the exact input hashes from this same pass
    without extending persisted revisions or reading the prepared files twice.
    """
    base = Path(base).resolve()
    content = find_dataset_manifest(base).read_bytes()
    manifest = json.loads(content)
    if (not isinstance(manifest, dict) or manifest.get('schema_version') != 3
            or not isinstance(manifest.get('tiles'), list) or not manifest['tiles']):
        raise ValueError(tr(INVALID_REVISION))
    digest = hashlib.sha256(hashlib.sha256(content).digest())
    tiles = {}
    for record in manifest['tiles']:
        if not isinstance(record, dict) or type(record.get('id')) is not int or str(record['id']) in tiles:
            raise ValueError(tr(INVALID_REVISION))
        value = _tile_digest(base, record, cached, measurement_inputs)
        tiles[str(record['id'])] = value
        digest.update(bytes.fromhex(value))
    return {'version': 1, 'sha256': digest.hexdigest(), 'tiles': tiles}


def dataset_matches(dataset, *, cached=False):
    """Unverified historical datasets must never inherit the current disk contents."""
    expected = dataset.get('content_revision')
    if not isinstance(expected, dict) or type(expected.get('version')) is not int or not dataset.get('path'):
        return False
    try:
        return expected == dataset_revision(dataset['path'], cached=cached)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def write_preparation_revision(stage):
    """Seal a new, unpublished preparation. Never write to an existing dataset."""
    revision = dataset_revision(stage)
    with dataset_path(stage, REVISION_FILE).open('x', encoding='utf8') as handle:
        json.dump(revision, handle)


def published_revision_matches(base, *, revision=None, cached=False):
    """Check a preparation against its own record. None denotes an unsealed legacy input.

    A caller that just computed a fresh revision may pass it to avoid another
    full scan. This is independent of comparing with the project's trusted copy.
    """
    try:
        base = Path(base).resolve()
        marker = dataset_path(base, REVISION_FILE)
        if not marker.exists():
            if (not (base / 'native').exists()
                    and not any(dataset_path(base, 'overview').glob('*_tiles_coords.json'))):
                return None  # A pre-v3 CLI input may have no manifest at all.
            manifest = json.loads(find_dataset_manifest(base).read_bytes())
            if not isinstance(manifest, dict):
                return False
            info = manifest.get('run_info', {})
            return None if isinstance(info, dict) and 'preparation_revision' not in info else False
        expected = json.loads(marker.read_bytes())
        if not isinstance(expected, dict) or type(expected.get('version')) is not int:
            return False
        if revision is None:
            revision = dataset_revision(base, cached=cached)
        return expected == revision
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False
