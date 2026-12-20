"""Storage integrity, independent history recovery and version publication."""
from contextlib import closing
from importlib import import_module
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from src.desktop import service
from src.desktop.database_dialog import _project_file_report
from src.desktop.i18n import get_language, set_language
from src.desktop.label_database import LabelDatabase
from src.desktop.object_merging import merge_objects, undo_merge
from src.desktop.project import Project
from src.desktop.project_archive import save_project_archive


class LabelIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        fixture = import_module('test_segmentation_review').SegmentationReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.temp.cleanup)
        self.project, self.dataset, self.tile = fixture.project, fixture.dataset, fixture.tile
        self.store = LabelDatabase(fixture.old_dir)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.zip = Path(directory.name) / 'study.zip'

    def assign(self, ident=1, key='fiber'):
        return service.assign_object_class(self.project, 'one', self.tile, ident, key, compact=True)

    def damage(self, sql, *values):
        with closing(sqlite3.connect(self.store.path)) as db, db:
            self.assertEqual(db.execute(sql, values).rowcount, 1)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertIsNone(db.execute('PRAGMA foreign_key_check').fetchone())

    def test_merge_inherits_unchanged_class_in_protected_child_database(self):
        for ident in (1, 2, 3):
            self.assign(ident)
        parent = self.store.path.read_bytes()
        merge_objects(self.project, 'one', self.tile, [1, 2], self.dataset['measurement_signature'])
        report = service.get_object_labels(self.dataset)
        self.assertEqual(report['storage'], 'sqlite')
        self.assertEqual(set(report['labels']), {self.tile+'/3'})
        child = LabelDatabase(self.dataset['results_dir'])
        self.assertTrue(child.marker.exists())
        self.assertFalse((child.output/'manual_object_labels.json').exists())
        self.assertEqual(child.events(), [])
        child.path.rename(child.output/'unavailable')
        with self.assertRaises(ValueError):
            service.get_object_labels(self.dataset)
        with self.assertRaises(ValueError):
            save_project_archive(self.project.path, self.zip)
        (child.output/'unavailable').rename(child.path)
        undo_merge(self.project, 'one', self.dataset['measurement_signature'])
        self.assertEqual(parent, self.store.path.read_bytes())
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 3)

    def test_missing_target_blocks_reads_edits_and_backup_without_repair(self):
        self.assign()
        self.damage('DELETE FROM targets')
        damaged = self.store.path.read_bytes()
        with self.assertRaises(ValueError):
            service.get_object_labels(self.dataset)
        with self.assertRaises(ValueError):
            self.assign(2)
        with self.assertRaises(ValueError):
            save_project_archive(self.project.path, self.zip)
        self.assertFalse(self.zip.exists())
        self.assertIn(self.store.path.name, _project_file_report(self.project))
        self.assertIn('Issues: 1', _project_file_report(self.project))
        self.assertEqual(self.store.path.read_bytes(), damaged)

    def test_every_object_key_and_per_class_count_are_checked(self):
        self.assign()
        self.damage("UPDATE class_counts SET assigned=2 WHERE class_key='fiber'")
        with self.assertRaises(ValueError):
            service.get_object_labels(self.dataset)
        self.damage("UPDATE class_counts SET assigned=1 WHERE class_key='fiber'")
        self.damage("UPDATE objects SET object_key='another/1' WHERE object_key=?", self.tile+'/2')
        with self.assertRaises(ValueError):
            service.get_object_labels(self.dataset)

    def test_broken_old_ledger_does_not_hide_healthy_active_event(self):
        self.assign()
        service.extract(self.project, 'one', labels_mode='auto')
        active = self.assign()['audit_event']
        for damaged in ('[]', 'broken', '{}', 'null'):
            with self.subTest(damaged=damaged):
                self.damage('UPDATE events SET event_json=?', damaged)
                reopened = Project.load(self.project.path)
                self.assertIn(active, reopened.history)
                self.assertEqual(service.get_object_labels(reopened.datasets[0])['assigned'], 1)
                self.assertIn(self.store.output.name, reopened._label_history_error)
                with self.assertRaises(ValueError):
                    save_project_archive(self.project.path, self.zip)
        self.damage('DELETE FROM metadata')
        self.assertIn(active, Project.load(self.project.path).history)

    def test_ledger_must_match_current_target_and_measurement(self):
        event = self.assign()['audit_event']
        for changes in (dict(class_key='particle'), dict(dataset_id='another'), dict(tile_name='wrong'),
                        dict(object_id=True), dict(previous_class=[]), dict(action='other')):
            with self.subTest(changes=changes):
                self.damage('UPDATE events SET event_json=?', json.dumps(dict(event, **changes)))
                with self.assertRaises(ValueError):
                    service.get_object_labels(self.dataset)

    def test_warm_assignment_uses_only_target_and_small_counters(self):
        self.assign()
        with patch.object(LabelDatabase, 'checked_contents', side_effect=AssertionError('full scan')):
            self.assertEqual(self.assign(2)['assigned'], 2)
            self.assertEqual(self.assign(3)['assigned'], 3)
            self.assertEqual(self.assign(3, None)['assigned'], 2)
            self.assertFalse(self.assign(1)['changed'])

    def test_partial_database_restore_refuses_a_conflicting_new_assignment(self):
        self.assign()
        older = self.store.path.read_bytes()
        self.assign(key='particle')
        self.project.save()
        self.store.path.write_bytes(older)
        self.project = Project.load(self.project.path)
        self.assertIn('conflicts', self.project._label_history_error)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            self.assign(key='crossed_tubes')
        self.assertEqual(self.store.path.read_bytes(), older)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            save_project_archive(self.project.path, self.zip)

    def test_legacy_event_collision_is_visible_and_preserves_both_records_once(self):
        original = self.assign()['audit_event']
        original['event_id'] = original['measurement_reference'] + ':label:1'
        self.project.save()
        different = dict(original, time='2026-01-01T00:00:00+00:00')
        self.damage('UPDATE events SET event_json=?', json.dumps(different))
        for _ in range(2):
            reopened = Project.load(self.project.path)
            self.assertIn('conflicts', reopened._label_history_error)
            self.assertEqual([e for e in reopened.history if e.get('event_id') == original['event_id']],
                             [original, different])
            reopened.save()
