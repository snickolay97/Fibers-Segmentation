"""Rebuildable SQLite index of project metadata, never of scientific pixels.

project.json is the authority. JSON is published before this derived index;
every query verifies its byte digest instead of trusting a second writer.
Connections are short-lived and never shared between Qt and worker processes.
"""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import uuid

from .i18n import register_translations, tr
from .storage_names import new_version


SCHEMA_VERSION = 1
APPLICATION_ID = 0x534F4C4F  # SOLO; refuse unrelated or newer databases.


@dataclass(frozen=True)
class _Table:
    fields: tuple[str, ...]
    count: str
    scan: str
    write: str
    trim: str
    pages: dict[tuple[str, ...], str]


# Keep identifiers out of runtime SQL. Separate exact-filter queries allow SQLite
# to use the existing indexes, including those covering history in saved order.
_TABLES = {
    'sources': _Table(
        fields=('id', 'name', 'path'),
        count='SELECT count(*) FROM sources',
        scan='SELECT * FROM sources ORDER BY position',
        write='INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?)',
        trim='DELETE FROM sources WHERE position >= ?',
        pages={
            (): 'SELECT * FROM sources ORDER BY position LIMIT :limit OFFSET :offset',
            ('source_id',): 'SELECT * FROM sources WHERE source_id = :source_id '
                            'ORDER BY position LIMIT :limit OFFSET :offset',
        },
    ),
    'datasets': _Table(
        fields=('id', 'source_id', 'name', 'status', 'path'),
        count='SELECT count(*) FROM datasets',
        scan='SELECT * FROM datasets ORDER BY position',
        write='INSERT OR REPLACE INTO datasets VALUES(?,?,?,?,?,?,?)',
        trim='DELETE FROM datasets WHERE position >= ?',
        pages={
            (): 'SELECT * FROM datasets ORDER BY position LIMIT :limit OFFSET :offset',
            ('status',): 'SELECT * FROM datasets WHERE status = :status '
                         'ORDER BY position LIMIT :limit OFFSET :offset',
            ('source_id',): 'SELECT * FROM datasets WHERE source_id = :source_id '
                            'ORDER BY position LIMIT :limit OFFSET :offset',
            ('dataset_id',): 'SELECT * FROM datasets WHERE dataset_id = :dataset_id '
                             'ORDER BY position LIMIT :limit OFFSET :offset',
            ('status', 'source_id'):
                'SELECT * FROM datasets WHERE status = :status AND source_id = :source_id '
                'ORDER BY position LIMIT :limit OFFSET :offset',
            ('status', 'dataset_id'):
                'SELECT * FROM datasets WHERE status = :status AND dataset_id = :dataset_id '
                'ORDER BY position LIMIT :limit OFFSET :offset',
            ('source_id', 'dataset_id'):
                'SELECT * FROM datasets WHERE source_id = :source_id AND dataset_id = :dataset_id '
                'ORDER BY position LIMIT :limit OFFSET :offset',
            ('status', 'source_id', 'dataset_id'):
                'SELECT * FROM datasets WHERE status = :status AND source_id = :source_id '
                'AND dataset_id = :dataset_id ORDER BY position LIMIT :limit OFFSET :offset',
        },
    ),
    'history': _Table(
        fields=('time', 'action', 'dataset_id'),
        count='SELECT count(*) FROM history',
        scan='SELECT * FROM history ORDER BY position',
        write='INSERT OR REPLACE INTO history VALUES(?,?,?,?,?)',
        trim='DELETE FROM history WHERE position >= ?',
        pages={
            (): 'SELECT * FROM history ORDER BY position LIMIT :limit OFFSET :offset',
            ('action',): 'SELECT * FROM history WHERE action = :action '
                         'ORDER BY position LIMIT :limit OFFSET :offset',
            ('dataset_id',): 'SELECT * FROM history WHERE dataset_id = :dataset_id '
                             'ORDER BY position LIMIT :limit OFFSET :offset',
            ('action', 'dataset_id'):
                'SELECT * FROM history WHERE action = :action AND dataset_id = :dataset_id '
                'ORDER BY position LIMIT :limit OFFSET :offset',
        },
    ),
}
_LINKS = {
    'sources': 'SELECT source_id AS id, position + 1 AS number, name, path FROM sources WHERE source_id = ?',
    'datasets': 'SELECT dataset_id AS id, position + 1 AS number, name, path FROM datasets WHERE dataset_id = ?',
}
_ROWS_CHANGED = 'Catalog rows differ from the saved project. Choose Rebuild catalog.'
register_translations({
    _ROWS_CHANGED: 'Записи каталога расходятся с сохранённым проектом. Выберите «Пересоздать каталог».',
}, hebrew={
    _ROWS_CHANGED: 'רשומות הקטלוג שונות מהפרויקט שנשמר. בחרו בבנייה מחדש של הקטלוג.',
})


class CatalogError(ValueError):
    """The index is unavailable, incompatible, or out of date."""


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _text(value):
    return None if value is None else str(value)


def _row(table, position, item):
    return (position, *(_text(item.get(key)) for key in table.fields), _json(item))


def _expected_page(kind, items, filters, limit, offset):
    """Reproduce saved order, including rows a damaged SQL filter might omit."""
    table = _TABLES[kind]
    if not filters:
        return [_row(table, i, item) for i, item in enumerate(items[offset:offset+limit], offset)]
    alias = {'sources': 'source_id', 'datasets': 'dataset_id'}.get(kind)
    fields = [('id' if key == alias else key, str(value)) for key, value in filters.items()]
    matches = ((i, item) for i, item in enumerate(items)
               if all(_text(item.get(key)) == value for key, value in fields))
    return [_row(table, i, item) for i, item in islice(matches, offset, offset + limit)]


def _check_rows(connection, document, *, full=True):
    """Check positions, filter columns and payloads against the same JSON generation."""
    counts = {}
    for kind, table in _TABLES.items():
        items = document.get(kind, [])
        counts[kind] = connection.execute(table.count).fetchone()[0]
        if counts[kind] != len(items):
            raise CatalogError(tr(_ROWS_CHANGED))
        if full:
            rows = connection.execute(table.scan)
            if any(tuple(row) != _row(table, i, items[i]) for i, row in enumerate(rows)):
                raise CatalogError(tr(_ROWS_CHANGED))
    return counts


def _changed():
    return CatalogError(tr('The project catalog changed or cannot be verified. Reopen the project before retrying.'))


def _catalog_files(path):
    """SQLite can write auxiliary files even when only the main path was selected."""
    members = []
    for suffix in ('', '-journal', '-wal', '-shm'):
        item = Path(str(path) + suffix)
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise _changed()
        members.append(item)
    if members and path not in members:
        raise _changed()
    return members


def _fingerprint(path):
    """Rebuild is infrequent. Compare complete generations without buffering an index."""
    result = {}
    for item in _catalog_files(path):
        digest = hashlib.sha256()
        with item.open('rb') as source:
            for block in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(block)
        result[item.name] = digest.digest()
    return result


class ProjectCatalog:
    """Query saved project sources, datasets and history without loading images."""

    def __init__(self, project_path):
        self.project_path = Path(project_path).resolve()
        self.path = self.project_path.with_name(self.project_path.stem + '.sqlite3')
        if self.path == self.project_path:
            raise CatalogError('Project JSON and catalog paths must differ')

    def _connect(self, *, readonly=False, path=None):
        target = Path(path or self.path)
        _catalog_files(target)
        uri = target.as_uri() + ('?mode=ro' if readonly else '?mode=rwc')
        connection = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA trusted_schema=OFF')
            if not readonly:
                # One application writer already owns the project QLockFile.
                # DELETE avoids persistent WAL/SHM companions in portable projects.
                connection.execute('PRAGMA synchronous=FULL')
        except BaseException:
            # Initialization can fail before the caller acquires the handle.
            connection.close()
            raise
        return connection

    @staticmethod
    def _validate(connection, *, allow_empty=False):
        version = connection.execute('PRAGMA user_version').fetchone()[0]
        app_id = connection.execute('PRAGMA application_id').fetchone()[0]
        if allow_empty and version == 0 and app_id == 0:
            if not connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone():
                return False
        if version != SCHEMA_VERSION or app_id != APPLICATION_ID:
            raise CatalogError('Unsupported or unrelated project catalog; file preserved')
        return True

    @staticmethod
    def _create(connection):
        # Each record retains its full JSON so optional legacy fields survive.
        # Ordinals preserve ordering and allow legacy records without UUIDs.
        statements = (
            'CREATE TABLE snapshot (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
            'json_sha256 TEXT NOT NULL, json_bytes BLOB NOT NULL, indexed_at TEXT NOT NULL)',
            'CREATE TABLE sources (position INTEGER PRIMARY KEY, source_id TEXT, name TEXT, '
            'path TEXT, payload_json TEXT NOT NULL)',
            'CREATE INDEX sources_id ON sources(source_id)',
            'CREATE TABLE datasets (position INTEGER PRIMARY KEY, dataset_id TEXT, source_id TEXT, '
            'name TEXT, status TEXT, path TEXT, payload_json TEXT NOT NULL)',
            'CREATE INDEX datasets_id ON datasets(dataset_id)',
            'CREATE INDEX datasets_status ON datasets(status)',
            'CREATE INDEX datasets_source ON datasets(source_id)',
            'CREATE TABLE history (position INTEGER PRIMARY KEY, time TEXT, action TEXT, '
            'dataset_id TEXT, payload_json TEXT NOT NULL)',
            'CREATE INDEX history_action ON history(action, position)',
            'CREATE INDEX history_dataset ON history(dataset_id, position)',
        )
        for statement in statements:
            connection.execute(statement)
        connection.execute(f'PRAGMA application_id={APPLICATION_ID}')
        connection.execute(f'PRAGMA user_version={SCHEMA_VERSION}')

    @staticmethod
    def _document(raw):
        """Validate both the current manifest and the prior incremental baseline."""
        try:
            document = json.loads(raw)
        except (ValueError, TypeError, RecursionError) as error:
            raise _changed() from error
        if (not isinstance(document, dict) or type(document.get('schema_version')) is not int
                or document['schema_version'] != 1):
            raise CatalogError('Unsupported project JSON')
        for key in _TABLES:
            items = document.get(key, [])
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise CatalogError('Invalid project metadata list: ' + key)
        return document

    def synchronize(self):
        """Index the saved bytes in one transaction; never publish in-memory drafts."""
        raw = self.project_path.read_bytes()
        document = self._document(raw)
        with closing(self._connect()) as connection, connection:
            connection.execute('BEGIN IMMEDIATE')
            if not self._validate(connection, allow_empty=True):
                self._create(connection)
            previous = connection.execute('SELECT json_sha256, json_bytes FROM snapshot').fetchone()
            previous_document = {}
            if previous:
                digest, payload = previous
                if not isinstance(payload, bytes) or _digest(payload) != digest:
                    raise _changed()
                previous_document = self._document(payload)
            _check_rows(connection, previous_document)
            if previous and payload == raw:
                return False
            for kind, table in _TABLES.items():
                items = document.get(kind, [])
                old = previous_document.get(kind, [])
                # Labeling typically appends one history entry. Keep unchanged
                # SQL rows and indexes instead of rewriting the growing history.
                changed = [_row(table, i, item) for i, item in enumerate(items)
                           if i >= len(old) or _json(item) != _json(old[i])]
                if changed:
                    connection.executemany(table.write, changed)
                if len(items) < len(old):
                    connection.execute(table.trim, (len(items),))
            connection.execute('INSERT OR REPLACE INTO snapshot VALUES(1,?,?,?)',
                               (_digest(raw), raw, datetime.now(timezone.utc).isoformat()))
            if self.project_path.read_bytes() != raw:
                raise CatalogError('Project changed while indexing; retry after the writer finishes')
        return True

    def _fresh(self, connection):
        self._validate(connection)
        row = connection.execute('SELECT json_sha256, json_bytes FROM snapshot').fetchone()
        raw = self.project_path.read_bytes()
        if row is None or row[1] != raw or row[0] != _digest(raw):
            raise CatalogError('Project catalog is out of date; synchronize or rebuild it')
        return raw

    def status(self, *, check_integrity=True):
        """Check freshness, optionally scanning all SQLite pages for integrity.

        Browsing may skip the full scan after a successful explicit check, but
        always revalidates the schema and saved JSON digest in a transaction.
        """
        result = dict(path=str(self.path), schema_version=SCHEMA_VERSION,
                      authoritative=False, state='missing')
        if not self.path.exists():
            return result
        try:
            with closing(self._connect(readonly=True)) as connection, connection:
                connection.execute('BEGIN')
                self._validate(connection)
                if check_integrity:
                    integrity = [row[0] for row in connection.execute('PRAGMA integrity_check')]
                    result['integrity'] = integrity
                    if integrity != ['ok']:
                        raise CatalogError('Catalog integrity check failed')
                document = self._document(self._fresh(connection))
                counts = _check_rows(connection, document, full=check_integrity)
                result.update(state='current', counts=counts)
        except (OSError, ValueError, sqlite3.Error) as error:
            result.update(state='unavailable', error=str(error))
        return result

    def records(self, kind, *, status=None, source_id=None, action=None, dataset_id=None,
                limit=100, offset=0):
        """Return a bounded page in saved order with parameterized exact filters."""
        if kind not in _TABLES:
            raise ValueError('Unknown catalog record kind')
        if type(limit) is not int or not 1 <= limit <= 10000 or type(offset) is not int or offset < 0:
            raise ValueError('Limit must be 1..10000 and offset must be nonnegative')
        filters = dict(status=status, source_id=source_id, action=action, dataset_id=dataset_id)
        queries = _TABLES[kind].pages
        parameters = {key: value for key, value in filters.items() if value is not None}
        for key in parameters:
            if (key,) not in queries:
                raise ValueError('Unsupported catalog filter: ' + key)
        query = queries[tuple(parameters)]
        with closing(self._connect(readonly=True)) as connection, connection:
            connection.execute('BEGIN')
            document = self._document(self._fresh(connection))
            _check_rows(connection, document, full=False)
            items = document.get(kind, [])
            expected = _expected_page(kind, items, parameters, limit, offset)
            rows = connection.execute(query, dict(parameters, limit=limit, offset=offset))
            if [tuple(row) for row in rows] != expected:
                raise CatalogError(tr(_ROWS_CHANGED))
            return [items[row[0]] for row in expected]

    def linked_records(self, kind, identifiers):
        """Resolve the names and one-based positions referenced by a browser page."""
        query = _LINKS[kind]
        keys = {str(item) for item in identifiers if item}
        if not keys:
            return {}
        with closing(self._connect(readonly=True)) as connection, connection:
            connection.execute('BEGIN')
            document = self._document(self._fresh(connection))
            _check_rows(connection, document, full=False)
            expected = {}
            for number, item in enumerate(document.get(kind, []), start=1):
                ident = _text(item.get('id'))
                if ident in keys:
                    expected[ident] = dict(id=ident, number=number, name=_text(item.get('name')),
                                           path=_text(item.get('path')))
            # Reuse one indexed lookup per distinct page ID in the same snapshot.
            links = {row['id']: dict(row) for key in keys for row in connection.execute(query, (key,))}
            if links != expected:
                raise CatalogError(tr(_ROWS_CHANGED))
            return links

    def backup(self, destination):
        """Create a new metadata-only backup with matching JSON and SQLite bytes.

        This is not a project backup: images, labels, masks, CSVs and models
        must be copied separately with the application closed.
        """
        destination = Path(destination).resolve()
        destination.mkdir(parents=True, exist_ok=False)
        target = destination / self.path.name
        try:
            with closing(self._connect(readonly=True)) as source:
                self._fresh(source)
                with closing(sqlite3.connect(str(target))) as output:
                    source.backup(output)
                    raw = output.execute('SELECT json_bytes FROM snapshot').fetchone()[0]
                    if raw != self.project_path.read_bytes():
                        raise CatalogError('Project changed during backup; retry after the writer finishes')
                    if output.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise CatalogError('Backup integrity check failed')
                    _check_rows(output, self._document(raw))
            (destination / self.project_path.name).write_bytes(raw)
            (destination / 'METADATA_ONLY.txt').write_text(
                'Metadata only. Images, masks, labels, CSVs and models are NOT included.\n', encoding='utf-8')
        except Exception:
            # Retain a failed destination for diagnosis; never present it as complete.
            (destination / 'INCOMPLETE.txt').write_text('Backup did not finish.\n', encoding='utf-8')
            raise
        return dict(path=str(destination), scope='project_metadata_only', json_sha256=_digest(raw))

    def rebuild(self):
        """Replace only the derived index, preserving exact old files first.

        The caller must hold the same project lock as the desktop. Unknown
        application IDs/schema versions are preserved for a newer application.
        """
        original = _fingerprint(self.path)
        if original:
            try:
                with closing(self._connect(readonly=True)) as old:
                    self._validate(old)
            except sqlite3.DatabaseError as error:
                # Busy, unreadable and unrecognized databases must survive.
                # Only a positively identified non-database may be replaced.
                if getattr(error, 'sqlite_errorname', '') != 'SQLITE_NOTADB':
                    raise
        temporary = self.path.with_name('.catalog-' + uuid.uuid4().hex + '.sqlite3')
        staged = ProjectCatalog(self.project_path)
        staged.path = temporary
        backup = None
        try:
            staged.synchronize()
            if staged.status()['state'] != 'current':
                raise CatalogError('Project changed during rebuild; retry')
            if original:
                parent = self.project_path.parent / 'backups'
                if parent.resolve() != parent:
                    raise _changed()
                backup = new_version(parent, 'Database_catalog')
                for member in _catalog_files(self.path):
                    shutil.copy2(member, backup / member.name)
                if _fingerprint(backup / self.path.name) != original:
                    raise _changed()
            if staged.status()['state'] != 'current' or _fingerprint(self.path) != original:
                raise _changed()
            if original:
                # Only remove companions that were actually backed up.
                for suffix in ('-journal', '-wal', '-shm'):
                    if self.path.name + suffix in original:
                        Path(str(self.path) + suffix).unlink()
                os.replace(temporary, self.path)
            elif os.name == 'nt':
                os.rename(temporary, self.path)
            else:
                os.link(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        return dict(path=str(self.path), preserved_catalog=str(backup) if backup else None)
