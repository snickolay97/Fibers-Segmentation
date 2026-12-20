"""Only the owner of the current manifest may publish through Project."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.desktop import service
from src.desktop.project import Project, atomic_json
from src.desktop.project_catalog import CatalogError, ProjectCatalog


class ProjectRevisionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'A' / 'project.json'
        self.p = Project.create(self.path, name='First')
        self.sources = [self.root / 'one.tif', self.root / 'two.tif']
        for i, source in enumerate(self.sources):
            tifffile.imwrite(source, np.arange(120, dtype=np.uint16).reshape(10, 12) + i)

    def test_stale_save_cannot_erase_worker_import_or_its_index(self):
        worker = Project.load(self.path)
        service.add_sources(worker, self.sources)
        manifest = self.path.read_bytes()
        sql = worker.catalog().path.read_bytes()
        with patch.object(Path, 'read_bytes', side_effect=PermissionError('transient')):
            with self.assertRaises(PermissionError):
                Project.load(self.path)
        with self.assertRaises(ValueError):
            self.p.save()
        self.assertEqual(self.path.read_bytes(), manifest)
        self.assertEqual(worker.catalog().path.read_bytes(), sql)
        fresh = Project.load(self.path)
        fresh.name = 'Recovered'
        fresh.save()
        reloaded = Project.load(self.path)
        self.assertEqual([s['action'] for s in reloaded.history], ['add_sources'])
        self.assertEqual(reloaded.catalog().records('sources'), reloaded.sources)
        self.assertEqual([Path(x['path']).read_bytes() for x in reloaded.sources],
                         [x.read_bytes() for x in self.sources])

    def test_equal_length_external_change_blocks_history_without_mutating_memory(self):
        original = self.path.read_bytes()
        changed = original.replace(b'First', b'Other')
        self.assertNotEqual(original, changed)
        self.assertEqual(len(changed), len(original))
        self.path.write_bytes(changed)
        with self.assertRaises(ValueError):
            self.p.add_history('obsolete')
        self.assertEqual(self.p.history, [])
        self.assertEqual(self.path.read_bytes(), changed)

    def test_future_json_and_missing_manifest_are_not_replaced(self):
        future = dict(self.p.to_dict(), schema_version=2, extension='future')
        atomic_json(self.path, future)
        raw = self.path.read_bytes()
        with self.assertRaises(ValueError):
            Project.load(self.path)
        with self.assertRaises(ValueError):
            self.p.save()
        self.assertEqual(self.path.read_bytes(), raw)
        self.path.unlink()
        with self.assertRaises(ValueError):
            self.p.save()
        self.assertFalse(self.path.exists())

    def test_retargeting_loaded_object_is_refused_even_with_equal_bytes(self):
        other = self.root / 'B' / 'project.json'
        other.parent.mkdir()
        other.write_bytes(self.path.read_bytes())
        self.p.path = str(other)
        self.p.workspace = str(other.parent)
        self.p.name = 'Wrong project'
        with self.assertRaises(ValueError):
            self.p.save()
        self.assertEqual(other.read_bytes(), self.path.read_bytes())
        self.assertEqual(list(other.parent.iterdir()), [other])

    def test_second_publication_cannot_interleave_at_replace(self):
        other = Project.load(self.path)
        other.name = 'Other'
        self.p.name = 'Winner'
        replace = os.replace
        attempts = []

        def nested(source, target):
            if Path(target) == self.path and not attempts:
                attempts.append(True)
                with self.assertRaises(ValueError):
                    other.save()
            replace(source, target)

        with patch('src.desktop.project.os.replace', nested):
            self.p.save()
        self.assertEqual(attempts, [True])
        self.assertEqual(Project.load(self.path).name, 'Winner')

    def test_change_during_staging_is_not_overwritten(self):
        raw = self.path.read_bytes() + b'\n'
        write = Path.write_text

        def racing_write(path, *args, **kwargs):
            result = write(path, *args, **kwargs)
            if path.name.startswith('project.json.tmp-'):
                self.path.write_bytes(raw)
            return result

        with patch.object(Path, 'write_text', racing_write):
            with self.assertRaises(ValueError):
                self.p.save()
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertFalse(list(self.path.parent.glob('*.tmp-*')))

    def test_failure_before_replace_is_retryable_without_duplicate_events(self):
        raw = self.path.read_bytes()
        with patch('src.desktop.project.os.replace', side_effect=OSError('write failed')):
            with self.assertRaises(OSError):
                self.p.add_history('one')
        self.assertEqual(self.path.read_bytes(), raw)
        self.p.add_history('one')
        self.assertEqual([x['action'] for x in Project.load(self.path).history], ['one'])

    def test_lost_replace_acknowledgment_does_not_duplicate_publication(self):
        replace = os.replace

        def committed(source, target):
            replace(source, target)
            raise OSError('lost acknowledgment')

        with patch('src.desktop.project.os.replace', committed):
            self.p.add_history('once')
        self.p.save()
        self.assertEqual([x['action'] for x in Project.load(self.path).history], ['once'])
        self.assertEqual(self.p.catalog().status()['state'], 'current')

    def test_worker_refuses_obsolete_request_before_copying(self):
        def dispatch(revision):
            request = self.root / 'request.json'
            atomic_json(request, dict(action='add_sources', project_path=str(self.path),
                                      paths=list(map(str, self.sources)), expected_revision=revision))
            result = subprocess.run(  # noqa: S603 - The worker command is fixed and the test writes the revision request.
                [sys.executable, '-B', '-m', 'src.desktop.worker', '--request', str(request)],
                cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=30)
            events = json.loads(Path(str(request) + '.events.json').read_bytes())
            return result.returncode, events[-1]

        old = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.p.name = 'Later'
        self.p.save()
        code, event = dispatch(old)
        self.assertEqual((code, event['type']), (1, 'error'))
        self.assertFalse((self.path.parent / 'sources').exists())
        code, event = dispatch(hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual((code, event['type'], event['summary']['added']), (0, 'result', 2))
        self.assertEqual(event['revision'], hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_index_failure_does_not_revert_revision_or_create_extra_imports(self):
        with patch.object(ProjectCatalog, 'synchronize', side_effect=sqlite3.OperationalError('busy')):
            with self.assertLogs('src.desktop.project', level='WARNING'):
                service.add_sources(self.p, self.sources)
        self.assertEqual(self.p._catalog_error, 'busy')
        with self.assertRaises(CatalogError):
            self.p.catalog().records('sources')
        self.assertTrue(self.p.catalog().synchronize())
        self.p.save()
        self.assertIsNone(self.p._catalog_error)
        self.assertEqual(len(self.p.catalog().records('sources')), 2)
        self.assertEqual(len(self.p.catalog().records('history')), 1)

    def test_rebuild_refuses_unreadable_schema_before_attempting_replacement(self):
        cat = self.p.catalog()
        with closing(sqlite3.connect(cat.path)) as db:
            db.execute('PRAGMA user_version = 999')
            db.commit()
        raw = cat.path.read_bytes()
        with patch.object(cat, '_validate', side_effect=sqlite3.OperationalError('busy')):
            with self.assertRaises((sqlite3.OperationalError, CatalogError)):
                cat.rebuild()
        self.assertEqual(cat.path.read_bytes(), raw)

    def test_manifest_read_error_blocks_the_instance_until_reopened(self):
        original = self.path.read_bytes()
        self.p.name = 'Not authorized'
        with patch.object(Path, 'read_bytes', side_effect=PermissionError('transient')):
            with self.assertRaises(ValueError):
                self.p.save()
        with self.assertRaises(ValueError):
            self.p.save()
        self.assertEqual(self.path.read_bytes(), original)
        Project.load(self.path).save()

    def test_create_never_clobbers_a_file_appearing_during_staging(self):
        target = self.root / 'B' / 'project.json'
        write = Path.write_text

        def competing_create(path, *args, **kwargs):
            result = write(path, *args, **kwargs)
            if path.name.startswith('project.json.tmp-'):
                target.write_bytes(b'other project')
            return result

        with patch.object(Path, 'write_text', competing_create):
            with self.assertRaises(FileExistsError):
                Project.create(target)
        self.assertEqual(target.read_bytes(), b'other project')

    def test_rebuild_cannot_replace_newer_catalog_arriving_during_backup(self):
        cat = self.p.catalog()
        copy = shutil.copy2
        newer = []

        def update_schema(source, target):
            result = copy(source, target)
            if Path(source) == cat.path:
                with closing(sqlite3.connect(cat.path)) as db:
                    db.execute('PRAGMA user_version = 999')
                    db.commit()
                newer.append(cat.path.read_bytes())
            return result

        with patch('src.desktop.project_catalog.shutil.copy2', update_schema):
            with self.assertRaises(CatalogError):
                cat.rebuild()
        self.assertEqual(cat.path.read_bytes(), newer[0])

    def test_rebuild_refuses_json_changed_during_backup(self):
        cat = self.p.catalog()
        raw = cat.path.read_bytes()
        copy = shutil.copy2

        def update_json(source, target):
            result = copy(source, target)
            self.path.write_bytes(self.path.read_bytes() + b' ')
            return result

        with patch('src.desktop.project_catalog.shutil.copy2', update_json):
            with self.assertRaises(CatalogError):
                cat.rebuild()
        self.assertEqual(cat.path.read_bytes(), raw)

    def test_refuse_linked_sqlite_before_opening_a_write_connection(self):
        cat = self.p.catalog()
        before = cat.path.read_bytes()
        self.p.name = 'After'
        original = Path.lstat

        def linked(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path == cat.path:
                from types import SimpleNamespace
                return SimpleNamespace(st_nlink=2, st_mode=result.st_mode)
            return result

        with patch.object(Path, 'lstat', linked):
            with self.assertLogs('src.desktop.project', level='WARNING'):
                self.p.save()
            with self.assertRaises(CatalogError):
                cat.rebuild()
        self.assertEqual(cat.path.read_bytes(), before)
        self.assertEqual(Project.load(self.path).name, 'After')

    def test_reject_newer_schema_even_if_one_table_is_unreadable(self):
        cat = self.p.catalog()
        with closing(sqlite3.connect(cat.path)) as db:
            db.execute('PRAGMA user_version = 999')
            db.execute('PRAGMA writable_schema = ON')
            db.execute("UPDATE sqlite_master SET sql='malformed SQL' WHERE name='history'")
            db.commit()
        before = cat.path.read_bytes()
        with self.assertRaises((CatalogError, sqlite3.DatabaseError)):
            cat.rebuild()
        self.assertEqual(cat.path.read_bytes(), before)

    def test_worker_refresh_accepts_only_the_same_full_document(self):
        saved = Project.load(self.path)
        saved.add_history('measured')
        self.p.history = list(saved.history)
        self.p.accept_saved(saved)
        self.assertEqual(self.p.revision, hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.p.save()
        self.p.name = 'Unconfirmed'
        with self.assertRaises(ValueError):
            self.p.accept_saved(saved)
        with self.assertRaises(ValueError):
            self.p.save()

    def test_detached_session_does_not_revive_when_digest_matches(self):
        self.p.block_writes()
        with self.assertRaises(ValueError):
            self.p.save()
        with self.assertRaises(ValueError):
            self.p.accept_saved(Project.load(self.path))
        Project.load(self.path).save()

    def test_error_after_atomic_json_is_reconciled_before_retry(self):
        def lost(*args, **kwargs):
            atomic_json(*args, **kwargs)
            raise PermissionError('interrupted after publication')

        with patch('src.desktop.project.atomic_json', lost):
            self.p.add_history('reported')
        self.assertEqual(self.p.require_current(), hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.p.save()
        self.assertEqual([e['action'] for e in Project.load(self.path).history], ['reported'])

    def test_unverified_staging_bytes_cannot_replace_json(self):
        before = self.path.read_bytes()
        write = Path.write_text

        def damaged_stage(path, *args, **kwargs):
            result = write(path, *args, **kwargs)
            if path.name.startswith('project.json.tmp-'):
                path.write_bytes(b'{}')
            return result

        self.p.name = 'Changed'
        with patch.object(Path, 'write_text', damaged_stage):
            with self.assertRaises(ValueError):
                self.p.save()
        self.assertEqual(self.path.read_bytes(), before)

    def test_corrupt_snapshot_cannot_erase_published_history_on_next_save(self):
        cat = self.p.catalog()
        with closing(sqlite3.connect(cat.path)) as db:
            db.execute('UPDATE snapshot SET json_bytes=?', (b'[]',))
            db.commit()
        with self.assertLogs('src.desktop.project', level='WARNING'):
            self.p.add_history('confirmed')
            published = self.path.read_bytes()
            self.assertEqual(self.p.history, json.loads(published)['history'])
            self.p.save()
        self.assertTrue(self.p._catalog_error)
        self.assertEqual(self.path.read_bytes(), published)
        self.assertEqual([e['action'] for e in Project.load(self.path).history], ['confirmed'])
        with self.assertRaises(CatalogError):
            cat.records('history')
        cat.rebuild()
        self.assertEqual(cat.records('history'), self.p.history)
        self.assertEqual(self.path.read_bytes(), published)

    def test_snapshot_digest_and_document_are_validated_before_incremental_sync(self):
        cat = self.p.catalog()
        for damaged in (b'[]', b'{"schema_version":1,"history":null}', b'{"schema_version":2}',
                        b'{"schema_version":1,"sources":[1]}', b'broken'):
            with self.subTest(damaged=damaged):
                with closing(sqlite3.connect(cat.path)) as db:
                    db.execute('UPDATE snapshot SET json_bytes=?', (damaged,))
                    db.commit()
                self.assertEqual(cat.status()['state'], 'unavailable')
                with self.assertRaises(CatalogError):
                    cat.synchronize()
                with closing(sqlite3.connect(cat.path)) as db:
                    db.execute('UPDATE snapshot SET json_sha256=?', (hashlib.sha256(damaged).hexdigest(),))
                    db.commit()
                with self.assertRaises(CatalogError):
                    cat.synchronize()
                cat.rebuild()
                self.assertFalse(cat.synchronize())

    def test_unexpected_index_failure_preserves_history_and_fresh_revision(self):
        with patch.object(ProjectCatalog, 'synchronize', side_effect=RuntimeError('index fault')):
            with self.assertLogs('src.desktop.project', level='WARNING'):
                self.p.add_history('once')
        self.assertEqual(self.p._catalog_error, 'index fault')
        self.assertEqual(self.p.require_current(), hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(self.p.history, Project.load(self.path).history)
        self.p.save()
        self.assertIsNone(self.p._catalog_error)
        self.assertEqual([e['action'] for e in Project.load(self.path).history], ['once'])
        self.assertEqual(self.p.catalog().records('history'), self.p.history)

    def test_post_commit_exception_does_not_undo_already_published_event(self):
        save = self.p.save

        def interrupted():
            save()
            raise RuntimeError('after commit')

        with patch.object(self.p, 'save', interrupted):
            with self.assertRaises(RuntimeError):
                self.p.add_history('published')
        self.p.save()
        self.assertEqual([e['action'] for e in Project.load(self.path).history], ['published'])
