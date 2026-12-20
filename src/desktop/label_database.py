"""Authoritative per-measurement targets and transactional, append-only audit.

Legacy JSON is preserved as an import source. A storage marker makes a missing
database an error instead of silently reverting to an outdated JSON snapshot.
This database is scientific user data, unlike the rebuildable project catalog.
"""
from contextlib import closing
from datetime import datetime
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid

from .file_revision import file_revision
from .i18n import register_translations, tr
from .project import atomic_json, timestamp
from src.object_classes import OBJECT_CLASS_CATALOG, CLASS_CATALOG_VERSION


DATABASE_FILENAME = 'manual_object_labels.sqlite3'
STORAGE_FILENAME = 'manual_object_labels_storage.json'
APPLICATION_ID = 0x534C4C42
SCHEMA_VERSION = 1
_HASHES = {}
_CLASS_IDS = {item['key']: item['id'] for item in OBJECT_CLASS_CATALOG}
_CHECKED = {}
_BASELINE = 'The initial manual classes do not match the measurement and its label history. Restore the complete project backup.'
_BASELINE_DIGEST = 'initial_manual_labels_sha256'
_INCONSISTENT = 'Manual labels, object counts or audit events disagree. Restore the complete project backup.'
_CONFLICT = 'Manual label history conflicts with the database. Restore the entire project from one backup.'
register_translations({
    _BASELINE: 'Исходные ручные классы не согласуются с измерением и историей меток. Восстановите полную резервную копию проекта.',
    _INCONSISTENT: 'Метки, счётчики объектов или события не согласованы. Восстановите полную копию проекта.',
    _CONFLICT: 'История ручных меток расходится с базой. Восстановите весь проект из одной резервной копии.',
}, hebrew={
    _BASELINE: 'הסיווגים הידניים הראשוניים אינם תואמים למדידה ולהיסטוריית התוויות. שחזרו גיבוי מלא של הפרויקט.',
    _INCONSISTENT: 'יש אי־התאמה בין התוויות, ספירת העצמים או יומן השינויים. שחזרו גיבוי מלא של הפרויקט.',
    _CONFLICT: 'היסטוריית התוויות אינה תואמת למסד הנתונים. שחזרו את כל הפרויקט מגיבוי אחד.',
})


def _record(raw):
    try:
        value = json.loads(raw)
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError(tr(_INCONSISTENT)) from error
    if not isinstance(value, dict):
        raise ValueError(tr(_INCONSISTENT))
    return value


def _classes(labels):
    return {key: label['Manual_Class'] for key, label in labels.items()}


def bind_initial_labels(run, labels):
    """Include all initial object/class pairs in the immutable measurement signature."""
    from .service import fingerprint
    run[_BASELINE_DIGEST] = fingerprint(_classes(labels))


def _sqlite_publication(run):
    # Even before the explicit storage field, 0.2.0 published training
    # annotations directly to SQLite. Its mask corrections still used JSON.
    return run.get('manual_labels_storage') == 'sqlite' or run.get('operation') == 'publish_training_annotations'


def _events(connection, meta, objects, labels):
    """Replay the transaction log backwards, including each object's first change."""
    from .object_labels import object_key
    events, seen = [], set()
    prefix = meta['measurement_reference'] + ':label:'
    for sequence, raw in connection.execute('SELECT sequence,event_json FROM events ORDER BY sequence'):
        item = _record(raw)
        ident = item.get('event_id')
        before, after = item.get('previous_class'), item.get('class_key')
        if (sequence != len(events) + 1 or not isinstance(ident, str) or ident in seen
                or not ident.startswith(prefix)
                or item.get('action') != 'assign_object_class'
                or item.get('dataset_id') != meta['dataset_id']
                or item.get('measurement_reference') != meta['measurement_reference']
                or type(item.get('object_id')) is not int
                or not isinstance(item.get('time'), str) or not item['time']
                or 'previous_class' not in item or 'class_key' not in item or before == after
                or any(v is not None and (not isinstance(v, str) or v not in _CLASS_IDS) for v in (before, after))):
            raise ValueError(tr(_INCONSISTENT))
        suffix = ident[len(prefix):]
        try:
            datetime.fromisoformat(item['time'])
            if suffix != str(sequence) and uuid.UUID(hex=suffix).hex != suffix:
                raise ValueError
        except ValueError as error:
            raise ValueError(tr(_INCONSISTENT)) from error
        seen.add(ident)
        events.append(item)
    last = connection.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
    if (last[0] if last else 0) != len(events):
        raise ValueError(tr(_INCONSISTENT))
    initial = _classes(labels)
    for item in reversed(events):
        key = object_key(item.get('tile_name'), item['object_id'])
        if key not in objects or initial.get(key) != item['class_key']:
            raise ValueError(tr(_INCONSISTENT))
        if item['previous_class'] is None:
            del initial[key]  # The checked transition necessarily assigned a class.
        else:
            initial[key] = item['previous_class']
    return events, initial


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _label_events(history):
    for item in history:
        if (isinstance(item, dict) and item.get('action') == 'assign_object_class'
                and isinstance(item.get('event_id'), str)
                and isinstance(item.get('measurement_reference'), str)):
            yield item


@lru_cache(maxsize=1)
def _saved_events(path, revision):
    """Read the saved checkpoint for APIs that receive only a dataset."""
    document = _record(path.read_bytes())
    history = document.get('history', [])
    if not isinstance(history, list) or file_revision(path) != revision:
        raise ValueError(tr(_CONFLICT))
    return tuple(_label_events(history))


def _inherited_classes(run, dataset_id, history):
    """Use the parent's recorded classes at publication, not its mutable state after Undo."""
    from .object_labels import object_key

    parent = run.get('parent_measurement')
    operation = run.get('operation')
    if operation == 'publish_training_annotations':
        expected = dict(annotation_id=run['training_annotation']['id'], tile_name=run['summary']['tile_name'],
                        objects=run['summary']['annotation_ids'])
    else:
        expected = dict(merge=run['merge'])
    matches = [i for i, row in enumerate(history) if isinstance(row, dict)
               and row.get('dataset_id') == dataset_id and row.get('action') == operation
               and all(row.get(k) == v for k, v in expected.items())]
    if len(matches) != 1:
        # A repeated training publication can have the same annotation and ID
        # mapping. Never guess which later edits belong to this earlier version.
        return None
    reference = dataset_id + ':' + parent['measurement_signature']
    return {object_key(item['tile_name'], item['object_id']): item['class_key']
            for item in _label_events(history[:matches[0]]) if item['measurement_reference'] == reference}


def _check_legacy_publication(run, dataset_id, project, objects, initial):
    """Walk older publication records from newest to oldest, never using current parent targets."""
    from .object_labels import LABELS_FILENAME, _load_legacy_document, _measurement, object_key
    from .project_ownership import require_owned_path
    from .project_relocation import resolve_project_path
    from .service import fingerprint

    known, visited = {}, set()
    try:
        while run.get('segmentation_lineage'):
            lineage = run['segmentation_lineage']
            for relation in lineage['relations']:
                for output in relation['outputs']:
                    key = object_key(lineage['tile_name'], output['object_id'])
                    ident = output['manual_class_id']
                    if ident is not None and (type(ident) is not int or ident not in _CLASS_IDS.values()):
                        raise ValueError(tr(_BASELINE))
                    # A newer revision or manual reassignment takes precedence.
                    known.setdefault(key, OBJECT_CLASS_CATALOG[ident]['key'] if ident is not None else None)
            parent = run.get('parent_measurement')
            if not parent:
                if not initial.keys() <= known.keys():
                    raise ValueError(tr(_BASELINE))
                break
            if project is None:
                break
            changed = _inherited_classes(run, dataset_id, project.history)
            if changed is None:
                break  # This publication cannot be located unambiguously.
            for key, value in changed.items():
                known.setdefault(key, value)
            if objects <= known.keys():
                break
            folder = Path(resolve_project_path(project, parent['results_dir']))
            if folder in visited or Path(project.workspace) / 'measurements' not in folder.parents:
                raise ValueError(tr(_BASELINE))
            visited.add(folder)
            path = require_owned_path(project, folder / 'measurement_run.json')
            if not path.is_file():
                break  # Missing parents are reported separately when verifying Undo.
            run = _record(path.read_bytes())
            if (run.get('dataset_id', dataset_id) != dataset_id
                    or fingerprint(run) != parent['measurement_signature']):
                raise ValueError(tr(_BASELINE))
            if require_owned_path(project, folder / LABELS_FILENAME).is_file():
                # A preserved JSON import predates even the first parent event.
                # Use only the original assignments, never its live SQLite targets.
                csv = Path(resolve_project_path(project, parent['last_csv']))
                if csv.parent != folder:
                    raise ValueError(tr(_BASELINE))
                view = dict(id=dataset_id, results_dir=str(folder), last_csv=str(require_owned_path(project, csv)),
                            measurement_signature=parent['measurement_signature'])
                indexed, identity = _measurement(view, fresh=True)[-2:]
                imported = _load_legacy_document(folder, indexed, identity)
                for key, value in _classes(imported['labels']).items():
                    known.setdefault(key, value)
                break
        if any(initial.get(key) != value for key, value in known.items() if key in objects):
            raise ValueError(tr(_BASELINE))
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError(tr(_BASELINE)) from error


def _sha(path):
    path = Path(path)
    if not path.exists():
        return None
    revision = file_revision(path)
    key = (str(path.resolve()), revision)
    cached = _HASHES.get(key) if revision[-1] is not None else None
    if cached is not None:
        return cached
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if file_revision(path) != revision:
        raise ValueError(tr('Manual labels changed while being read. Reload the measurement.'))
    if len(_HASHES) >= 8:
        _HASHES.clear()
    if revision[-1] is not None:
        _HASHES[key] = digest
    return digest


class LabelDatabase:
    def __init__(self, output):
        self.output = Path(output)
        self.path = self.output / DATABASE_FILENAME
        self.marker = self.output / STORAGE_FILENAME

    @property
    def present(self):
        if self.path.is_symlink() or self.marker.is_symlink():
            raise ValueError(tr('Manual label output must not be a symlink'))
        if self.marker.exists() and not self.path.exists():
            raise ValueError(tr('The manual-label database is missing. Restore it from a full project backup.'))
        return self.path.exists()

    def connect(self, *, readonly=False, path=None, recover_journal=True):
        target = Path(path or self.path)
        if target.is_symlink():
            raise ValueError(tr('Manual label output must not be a symlink'))
        mode = 'ro' if readonly else 'rw'
        if readonly and recover_journal and self.marker.exists() and Path(str(target)+'-journal').is_file():
            # SQLite needs write access to roll back a hot journal after a crash.
            # Restrict recovery to our known header; never recreate the database.
            with target.open('rb') as handle:
                header = handle.read(100)
            if (header[:16] == b'SQLite format 3\x00'
                    and int.from_bytes(header[68:72], 'big') == APPLICATION_ID
                    and int.from_bytes(header[60:64], 'big') == SCHEMA_VERSION):
                mode = 'rw'
        connection = sqlite3.connect(target.resolve().as_uri() + '?mode='+mode,
                                     uri=True, timeout=2)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA trusted_schema=OFF')
            if not readonly:
                connection.execute('PRAGMA synchronous=FULL')
        except BaseException:
            # The caller cannot close a connection that was never returned.
            connection.close()
            raise
        return connection

    def validate(self, connection, identity=None):
        if (connection.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                or connection.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION):
            raise ValueError(tr('Unsupported manual object labels format'))
        row = connection.execute('SELECT document FROM metadata WHERE singleton=1').fetchone()
        if row is None:
            raise ValueError(tr(_INCONSISTENT))
        meta = _record(row[0])
        if (type(meta.get('schema_version')) is not int
                or meta['schema_version'] != 1 or type(meta.get('class_catalog_version')) is not int
                or meta['class_catalog_version'] != CLASS_CATALOG_VERSION
                or any(not isinstance(meta.get(k), str) or not meta[k]
                       for k in ('dataset_id', 'measurement_signature', 'csv_sha256'))
                or meta.get('measurement_reference') != meta['dataset_id'] + ':' + meta['measurement_signature']
                or type(meta.get('object_count')) is not int or meta['object_count'] < 0):
            raise ValueError(tr('Unsupported manual object labels format'))
        if identity and any(meta.get(key) != value for key, value in identity.items()):
            raise ValueError(tr('Manual labels belong to a different measurement version or CSV'))
        if _sha(self.output / 'manual_object_labels.json') != meta.get('legacy_json_sha256'):
            raise ValueError(tr('The legacy label JSON changed after conversion. Resolve the two copies before editing.'))
        return meta

    def initialize(self, document, indexed, *, legacy_revision):
        """Publish a complete validated import without rewriting the legacy file."""
        if self.present:
            return
        raw_path = self.output / 'manual_object_labels.json'
        if raw_path.is_symlink():
            raise ValueError(tr('Manual label output must not be a symlink'))
        if (file_revision(raw_path) if raw_path.exists() else None) != legacy_revision:
            raise ValueError(tr('Manual labels changed while being read. Reload the measurement.'))
        legacy_sha = _sha(raw_path)
        meta = {key: value for key, value in document.items() if key != 'labels'}
        meta.update(legacy_json_sha256=legacy_sha, object_count=len(indexed), assigned_count=len(document['labels']),
                    class_catalog_version=CLASS_CATALOG_VERSION)
        handle, name = tempfile.mkstemp(prefix='.Label_database_', suffix='.sqlite3', dir=self.output)
        os.close(handle)
        staged = Path(name)
        try:
            with closing(sqlite3.connect(staged)) as connection, connection:
                connection.execute('PRAGMA foreign_keys=ON')
                connection.execute('PRAGMA synchronous=FULL')
                connection.execute('BEGIN IMMEDIATE')
                connection.execute('CREATE TABLE metadata(singleton INTEGER PRIMARY KEY CHECK(singleton=1), document TEXT NOT NULL)')
                connection.execute('CREATE TABLE objects(object_key TEXT PRIMARY KEY)')
                connection.execute('CREATE TABLE targets(object_key TEXT PRIMARY KEY REFERENCES objects(object_key), payload TEXT NOT NULL)')
                connection.execute('CREATE TABLE class_counts(class_key TEXT PRIMARY KEY, assigned INTEGER NOT NULL CHECK(assigned>=0))')
                connection.execute('CREATE TABLE events(sequence INTEGER PRIMARY KEY AUTOINCREMENT, event_json TEXT NOT NULL)')
                connection.execute('INSERT INTO metadata VALUES(1,?)', (_json(meta),))
                connection.executemany('INSERT INTO objects VALUES(?)', ((key,) for key in indexed))
                connection.executemany('INSERT INTO targets VALUES(?,?)',
                                       ((key, _json(label)) for key, label in document['labels'].items()))
                counts = {item['key']: 0 for item in OBJECT_CLASS_CATALOG}
                for label in document['labels'].values():
                    counts[label['Manual_Class']] += 1
                connection.executemany('INSERT INTO class_counts VALUES(?,?)', counts.items())
                connection.execute(f'PRAGMA application_id={APPLICATION_ID}')
                connection.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
            if _sha(raw_path) != legacy_sha:
                raise ValueError(tr('Manual labels changed while being read. Reload the measurement.'))
            # Writers use the project lock. Never replace an existing authority.
            staged.rename(self.path)
            self.ensure_marker()
        finally:
            staged.unlink(missing_ok=True)

    def ensure_marker(self):
        if not self.marker.exists():
            atomic_json(self.marker, dict(schema_version=1, database=DATABASE_FILENAME,
                                         purpose='authoritative_manual_targets'))

    def _check_initial(self, document, objects, initial, project):
        """Compare the replayed state with independent evidence, never repair it."""
        from .object_labels import _load_legacy_document
        from .service import fingerprint

        path = self.output / 'measurement_run.json'
        if path.is_symlink() or not path.is_file():
            raise ValueError(tr(_BASELINE))
        run = _record(path.read_bytes())
        if fingerprint(run) != document['measurement_signature']:
            raise ValueError(tr(_BASELINE))
        if 'assigned_count' in document and _sqlite_publication(run):
            count = document['assigned_count']
            if type(count) is not int or count != len(initial):
                raise ValueError(tr(_BASELINE))
        if _BASELINE_DIGEST in run:
            if fingerprint(initial) != run[_BASELINE_DIGEST]:
                raise ValueError(tr(_BASELINE))
        elif _sqlite_publication(run):
            if not run.get('segmentation_lineage'):
                raise ValueError(tr(_BASELINE))
            if project is None and run.get('parent_measurement'):
                from .project import Project
                root = self.output.parent.parent
                manifest = root.parent / 'project.json'
                if root.name == 'measurements' and manifest.is_file() and not manifest.is_symlink():
                    project = Project.load(manifest, recover_labels=False)
            _check_legacy_publication(run, document['dataset_id'], project, objects, initial)
        elif document.get('legacy_json_sha256') is not None:
            keys = ('dataset_id', 'measurement_signature', 'measurement_reference', 'csv_sha256')
            identity = {key: document[key] for key in keys}
            legacy = _load_legacy_document(self.output, objects, identity)
            if initial != _classes(legacy['labels']):
                raise ValueError(tr(_BASELINE))
        elif initial:
            # A regular extraction starts empty before the first label event.
            raise ValueError(tr(_BASELINE))

    def checked_contents(self, connection, identity=None, *, indexed=None, project=None):
        """Verify the scientific contents inside the caller's SQLite snapshot."""
        from .object_labels import _validate_document
        document = self.validate(connection, identity)
        objects = {row[0] for row in connection.execute('SELECT object_key FROM objects')}
        if (len(objects) != document['object_count']
                or any(not isinstance(key, str) or not key for key in objects)
                or (indexed is not None and objects != indexed.keys())):
            raise ValueError(tr(_INCONSISTENT))
        labels = document['labels'] = {key: _record(raw) for key, raw in
                                        connection.execute('SELECT object_key,payload FROM targets')}
        _validate_document(document, objects, identity or {})
        expected = dict.fromkeys(_CLASS_IDS, 0)
        for label in labels.values():
            expected[label['Manual_Class']] += 1
        counts = dict(connection.execute('SELECT class_key,assigned FROM class_counts'))
        if counts != expected or any(type(value) is not int for value in counts.values()):
            raise ValueError(tr(_INCONSISTENT))
        events, initial = _events(connection, document, objects, labels)
        self._check_initial(document, objects, initial, project)
        document.pop('legacy_json_sha256', None)
        document['assigned_count'] = len(labels)
        if events:
            document['updated_at'] = events[-1]['time']
        return document, events

    def check_checkpoint(self, reference, events, *, project=None):
        """The ledger can be ahead of the manifest, but cannot contradict it."""
        if project is not None:
            if reference in getattr(project, '_label_conflicts', ()):
                raise ValueError(tr(_CONFLICT))
            checkpoint = _label_events(getattr(project, 'history', ()))
        else:
            # Standalone readers of managed measurements also need to reject
            # partial restores, including loss of both the marker and SQLite.
            root = self.output.parent.parent
            manifest = root.parent / 'project.json'
            if root.name != 'measurements' or not manifest.is_file():
                return
            if manifest.is_symlink():
                raise ValueError(tr(_CONFLICT))
            revision = file_revision(manifest)
            read = _saved_events if revision[-1] is not None else _saved_events.__wrapped__
            checkpoint = read(manifest, revision)
        by_id = {event['event_id']: event for event in events}
        if any(item['measurement_reference'] == reference and by_id.get(item['event_id']) != item
               for item in checkpoint):
            raise ValueError(tr(_CONFLICT))

    def check_legacy_allowed(self):
        """A published child can inherit targets before its first ledger event."""
        run = self.output / 'measurement_run.json'
        if run.is_symlink():
            raise ValueError(tr('Manual label output must not be a symlink'))
        if run.is_file() and _sqlite_publication(_record(run.read_bytes())):
            raise ValueError(tr('The manual-label database is missing. Restore it from a full project backup.'))

    def document(self, identity, *, indexed=None, project=None):
        with closing(self.connect(readonly=True)) as connection, connection:
            connection.execute('BEGIN')
            document, events = self.checked_contents(connection, identity, indexed=indexed, project=project)
            self.check_checkpoint(document['measurement_reference'], events, project=project)
            return document

    def _revision(self):
        """Only reuse an integrity check for an unchanged standalone database."""
        try:
            revision = file_revision(self.path)
            if revision[-1] is not None and not any(
                    Path(str(self.path) + suffix).exists() for suffix in ('-journal', '-wal', '-shm')):
                # Closing a second descriptor on POSIX can drop the process's
                # SQLite record locks. Its stat token already includes ctime.
                if os.name != 'nt':
                    return revision
                # A fast external commit can share the last timestamp tick.
                # The SQLite header also carries the transaction change counter.
                with self.path.open('rb') as stream:
                    stream.seek(24)
                    counter = stream.read(4)
                if len(counter) == 4:
                    return revision, counter
        except OSError:
            pass
        return None

    def assign(self, identity, key, label, *, csv_path, csv_revision, indexed=None, project=None):
        """One target and its audit are committed together; JSON is never rewritten."""
        if identity['measurement_reference'] in getattr(project, '_label_conflicts', ()):
            raise ValueError(tr(_CONFLICT))
        event = None
        path = self.path.resolve()
        with closing(self.connect()) as connection, connection:
            connection.execute('BEGIN IMMEDIATE')
            meta = self.validate(connection, identity)
            revision = self._revision()
            if revision is None or _CHECKED.get(path) != revision:
                _, events = self.checked_contents(connection, identity, indexed=indexed, project=project)
                self.check_checkpoint(identity['measurement_reference'], events, project=project)
            self.ensure_marker()
            if not connection.execute('SELECT 1 FROM objects WHERE object_key=?', (key,)).fetchone():
                raise ValueError(tr('The selected object does not exist in this measurement version'))
            row = connection.execute('SELECT payload FROM targets WHERE object_key=?', (key,)).fetchone()
            previous = json.loads(row[0]) if row else None
            if previous is not None:
                previous_key = previous.get('Manual_Class') if isinstance(previous, dict) else None
                if (previous_key not in _CLASS_IDS or type(previous.get('Manual_Class_ID')) is not int
                        or previous['Manual_Class_ID'] != _CLASS_IDS[previous_key]
                        or previous.get('Reviewed') is not True):
                    raise ValueError(tr('Invalid manual class or review state'))
            previous_class = previous['Manual_Class'] if previous else None
            next_class = label['Manual_Class'] if label else None
            if previous_class != next_class:
                if previous_class:
                    connection.execute('UPDATE class_counts SET assigned=assigned-1 WHERE class_key=?', (previous_class,))
                if next_class:
                    connection.execute('UPDATE class_counts SET assigned=assigned+1 WHERE class_key=?', (next_class,))
                    connection.execute('INSERT INTO targets VALUES(?,?) ON CONFLICT(object_key) DO UPDATE SET payload=excluded.payload',
                                       (key, _json(label)))
                else:
                    connection.execute('DELETE FROM targets WHERE object_key=?', (key,))
                event = dict(time=timestamp(), action='assign_object_class', dataset_id=identity['dataset_id'],
                    measurement_reference=identity['measurement_reference'], tile_name=key.rsplit('/',1)[0],
                    object_id=int(key.rsplit('/',1)[1]), class_key=next_class, previous_class=previous_class)
                event['event_id'] = identity['measurement_reference'] + ':label:' + uuid.uuid4().hex
                connection.execute('INSERT INTO events(event_json) VALUES(?)', (_json(event),))
            counts = dict(connection.execute('SELECT class_key,assigned FROM class_counts'))
            if set(counts) != set(_CLASS_IDS) or sum(counts.values()) > meta['object_count']:
                raise ValueError(tr('Invalid manual object labels'))
            if file_revision(csv_path) != csv_revision:
                raise ValueError(tr('Measurement CSV changed while being read. Reload measurements.'))
            if csv_revision[-1] is None and hashlib.sha256(Path(csv_path).read_bytes()).hexdigest() != identity['csv_sha256']:
                raise ValueError(tr('Measurement CSV changed while being read. Reload measurements.'))
        if len(_CHECKED) >= 16:
            _CHECKED.clear()
        _CHECKED[path] = self._revision()
        return dict(object_key=key, label=label if previous_class != next_class else previous,
                    previous_class=previous_class, manual_class=next_class, audit_event=event,
                    changed=previous_class != next_class, class_counts=counts,
                    assigned=sum(counts.values()), total=meta['object_count'])

    def events(self):
        with closing(self.connect(readonly=True)) as connection, connection:
            connection.execute('BEGIN')
            return self.checked_contents(connection)[1]


def recover_project_label_history(project):
    """Recover committed audit events missing from the last JSON checkpoint."""
    if not isinstance(project.history, list):
        return
    root = Path(project.workspace) / 'measurements'
    paths = set(root.glob('*/*/' + DATABASE_FILENAME))
    paths.update(marker.with_name(DATABASE_FILENAME) for marker in root.glob('*/*/' + STORAGE_FILENAME))
    active = {Path(d['results_dir']) / DATABASE_FILENAME: f"{d.get('id')}:{d.get('measurement_signature')}"
              for d in project.datasets if d.get('results_dir')}
    paths.update(active)
    known, checkpoint = {}, {}
    conflicts = project._label_conflicts = set()
    for item in _label_events(project.history):
        ident, reference = item['event_id'], item['measurement_reference']
        previous = known.setdefault(ident, [])
        if previous and item not in previous:
            conflicts.add(reference)
        previous.append(item)
        checkpoint.setdefault(reference, set()).add(ident)
    dataset_ids = {item.get('id') for item in project.datasets}
    recovered, errors = [], []
    for path in sorted(paths):
        store = LabelDatabase(path.parent)
        try:
            if not store.present:
                if path in active and checkpoint.get(active[path]):
                    conflicts.add(active[path])
                store.check_legacy_allowed()
                continue
            with closing(store.connect(readonly=True)) as db, db:
                db.execute('BEGIN')
                meta, events = store.checked_contents(db, project=project)
        except (OSError, ValueError, sqlite3.Error) as error:
            errors.append(f'{path.parent.name}/{path.name} — {error}')
            continue
        if meta['dataset_id'] not in dataset_ids:
            continue
        reference = meta['measurement_reference']
        if checkpoint.get(reference, set()).difference(event['event_id'] for event in events):
            conflicts.add(reference)
        for event in events:
            previous = known.setdefault(event['event_id'], [])
            if event in previous:
                continue
            if previous:
                conflicts.add(reference)
            previous.append(event)
            recovered.append(event)
    project.history.extend(sorted(recovered, key=lambda event: event['time']))
    if conflicts:
        errors.append(tr(_CONFLICT))
    if errors:
        raise ValueError('\n'.join(errors))
