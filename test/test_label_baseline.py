"""A label ledger must account for every initial target, including inherited ones."""
from contextlib import closing
from importlib import import_module
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from src.desktop import service
from src.desktop.database_dialog import _project_file_report
from src.desktop.i18n import get_language, set_language
from src.desktop.label_database import LabelDatabase
from src.desktop.object_labels import export_label_snapshot
from src.desktop.object_merging import merge_objects, undo_merge
from src.desktop.project import Project
from src.desktop.project_archive import restore_project_archive, save_project_archive
from src.desktop.training_publication import publish_annotations
from tools.verify_project_restore import forbid_roots


class LabelBaselineTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        fixture = import_module('test_archive_evidence').ArchiveEvidenceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.project, self.root, self.zip = fixture.project, fixture.root, fixture.zip
        self.dataset, self.tile = fixture.measured()

    def assign(self, ident, key):
        return service.assign_object_class(self.project, 'sim', self.tile, ident, key, compact=True)

    def merge(self, *, with_target=True):
        if with_target:
            self.assign(3, 'fiber')
        merge_objects(self.project, 'sim', self.tile, [1, 2], self.dataset['measurement_signature'])
        self.store = LabelDatabase(self.dataset['results_dir'])
        self.assertEqual(len(self.store.events()), 0)
        self.assertEqual(self.report()['assigned'], int(with_target))

    def report(self):
        return service.get_object_labels(self.dataset, project=self.project)

    def check_blocked(self):
        before = self.store.path.read_bytes()
        with self.subTest(action='read'), self.assertRaises(ValueError):
            self.report()
        with self.subTest(action='archive'), self.assertRaises(ValueError):
            save_project_archive(self.project.path, self.zip)
        with self.subTest(action='assign'), self.assertRaises(ValueError):
            self.assign(4, 'particle')
        self.assertFalse(self.zip.exists())
        self.assertIn('Issues: 1', _project_file_report(self.project))
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertTrue(Project.load(self.project.path)._label_history_error)

    def test_lost_inherited_target_and_matching_counter_block_read_edit_and_zip(self):
        self.merge()
        with closing(self.store.connect()) as db, db:
            db.execute('DELETE FROM targets')
            db.execute('UPDATE class_counts SET assigned=0')
        self.check_blocked()

    def test_same_counts_cannot_move_an_inherited_target_to_another_object(self):
        self.merge()
        with closing(self.store.connect()) as db, db:
            label = json.loads(db.execute('SELECT payload FROM targets').fetchone()[0])
            label['Object_ID'] = 4
            db.execute('UPDATE targets SET object_key=?,payload=?', (self.tile+'/4', json.dumps(label)))
        self.check_blocked()

    def test_old_merges_use_parent_classes_at_publication_even_after_undo(self):
        with patch('src.desktop.label_database.bind_initial_labels'):
            self.merge()
        self.assign(3, 'particle')
        child = dict(self.dataset)
        run_path = self.store.output / 'measurement_run.json'
        original = run_path.read_bytes()
        self.assertNotIn('initial_manual_labels_sha256', json.loads(original))
        undo_merge(self.project, 'sim', self.dataset['measurement_signature'])
        self.assign(3, 'crossed_tubes')
        self.project.save()
        reopened = Project.load(self.project.path)
        self.assertFalse(getattr(reopened, '_label_history_error', None))
        self.assertEqual(service.get_object_labels(child, project=reopened)['class_counts']['particle'], 1)
        self.assertEqual(self.report()['class_counts']['crossed_tubes'], 1)
        save_project_archive(self.project.path, self.zip)
        self.assertEqual(run_path.read_bytes(), original)

    def test_old_merge_rejects_substituted_class_with_matching_total(self):
        self.check_old_merge_substitution()

    def check_old_merge_substitution(self):
        with patch('src.desktop.label_database.bind_initial_labels'):
            self.merge()
        with closing(self.store.connect()) as db, db:
            label = json.loads(db.execute('SELECT payload FROM targets').fetchone()[0])
            label.update(Manual_Class='particle', Manual_Class_ID=0)
            db.execute('UPDATE targets SET payload=?', (json.dumps(label),))
            db.execute("UPDATE class_counts SET assigned=(class_key='particle')")
        self.check_blocked()

    def test_old_merge_preserves_class_from_parent_json_before_first_event(self):
        snapshot = self.root / 'snapshot.json'
        export_label_snapshot(self.dataset, snapshot, project=self.project)
        document = json.loads(snapshot.read_bytes())
        document['labels'][self.tile+'/3'] = dict(Tile_Name=self.tile, Object_ID=3,
            Manual_Class='fiber', Manual_Class_ID=1, Reviewed=True)
        path = Path(self.dataset['results_dir']) / 'manual_object_labels.json'
        original = json.dumps(document).encode()
        path.write_bytes(original)
        self.assertFalse(self.assign(3, 'fiber')['changed'])
        self.check_old_merge_substitution()
        self.assertEqual(path.read_bytes(), original)

    def test_empty_initial_state_and_first_previous_class_are_verified(self):
        self.merge(with_target=False)
        self.assign(3, 'particle')
        self.assertEqual(self.report()['assigned'], 1)
        with closing(self.store.connect()) as db, db:
            event = json.loads(db.execute('SELECT event_json FROM events').fetchone()[0])
            event['previous_class'] = 'fiber'
            db.execute('UPDATE events SET event_json=?', (json.dumps(event),))
        with self.assertRaises(ValueError):
            self.store.events()

    def test_relabel_clear_reassign_and_recover_without_checkpoint_after_move(self):
        self.merge()
        self.assign(3, 'particle')
        self.assign(3, None)
        self.assign(3, 'fiber')
        self.assign(4, 'particle')
        expected = self.report()['labels']
        save_project_archive(self.project.path, self.zip)
        with forbid_roots([Path(self.project.workspace)]) as attempts:
            copied = Project.load(restore_project_archive(self.zip, self.root / 'moved'))
            current = copied.get_dataset('sim')
            report = service.get_object_labels(current, project=copied)
            self.assertEqual(report['labels'], expected)
            self.assertEqual(len(LabelDatabase(current['results_dir']).events()), 4)
            self.assertFalse(attempts)


class LegacyPublicationTests(unittest.TestCase):
    def test_old_second_publication_needs_unchanged_class_from_first_publication(self):
        self.check_old_publications(declared_storage=True)

    def test_v020_publications_verify_inherited_classes_without_storage_field(self):
        self.check_old_publications(declared_storage=False)

    def check_old_publications(self, *, declared_storage):
        fixture = import_module('test_training_publication').TrainingPublicationTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        project, dataset, tile = fixture.project, fixture.dataset, fixture.tile

        def publish(objects):
            session = fixture.session()
            for x, y, ident in objects:
                session.create_object(points=[[x, y], [x+8, y], [x+8, y+7], [x, y+7]])
                session.set_class(ident)
                session.confirm()
            def historical_record(run, labels):
                if not declared_storage:
                    run.pop('manual_labels_storage')

            with patch('src.desktop.training_publication.bind_initial_labels', side_effect=historical_record):
                publish_annotations(project, 'one', tile, session)
            store = LabelDatabase(dataset['results_dir'])
            with closing(store.connect()) as db, db:
                meta = json.loads(db.execute('SELECT document FROM metadata').fetchone()[0])
                meta.pop('assigned_count', None)  # Historical publishers omitted this count.
                db.execute('UPDATE metadata SET document=?', (json.dumps(meta),))

        publish([(3, 3, 1), (18, 3, 0)])
        report = service.get_object_labels(dataset, project=project)
        first = next(v['Object_ID'] for v in report['labels'].values() if v['Manual_Class'] == 'particle')
        service.assign_object_class(project, 'one', tile, first, 'agglomeration', compact=True)
        publish([(4, 17, 2)])
        report = service.get_object_labels(dataset)
        self.assertEqual(report['assigned'], 3)
        self.assertEqual(report['class_counts']['agglomeration'], 1)
        self.assertFalse(getattr(Project.load(project.path), '_label_history_error', None))
        target = next(k for k, v in report['labels'].items() if v['Manual_Class'] == 'fiber')
        store = LabelDatabase(dataset['results_dir'])
        with closing(store.connect()) as db, db:
            db.execute('DELETE FROM targets WHERE object_key=?', (target,))
            db.execute("UPDATE class_counts SET assigned=0 WHERE class_key='fiber'")
        with self.assertRaises(ValueError):
            service.get_object_labels(dataset)
        with self.assertRaises(ValueError):
            service.get_object_labels(dataset, project=project)

    def test_v020_publication_missing_ledger_and_marker_cannot_fall_back_to_empty_labels(self):
        fixture = import_module('test_training_publication').TrainingPublicationTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        session = fixture.session()
        session.create_object(points=[[3, 3], [11, 3], [11, 10], [3, 10]])
        session.set_class(1)
        session.confirm()
        with patch('src.desktop.training_publication.bind_initial_labels',
                   side_effect=lambda run, labels: run.pop('manual_labels_storage')):
            publish_annotations(fixture.project, 'one', fixture.tile, session)
        store = LabelDatabase(fixture.dataset['results_dir'])
        store.path.unlink()
        store.marker.unlink()
        with self.assertRaises(ValueError):
            service.get_object_labels(fixture.dataset, project=fixture.project)
        self.assertTrue(Project.load(fixture.project.path)._label_history_error)
        self.assertFalse(store.path.exists())
