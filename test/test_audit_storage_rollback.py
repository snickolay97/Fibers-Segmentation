"""A partial restore cannot silently roll back reviewed targets."""
from importlib import import_module
from pathlib import Path
import tempfile
import unittest

from src.desktop import service
from src.desktop.database_dialog import _project_file_report
from src.desktop.i18n import get_language, set_language
from src.desktop.label_database import LabelDatabase
from src.desktop.model_evaluation_data import assemble_snapshot
from src.desktop.object_labels import export_label_snapshot
from src.desktop.object_merging import merge_objects
from src.desktop.project import Project
from src.desktop.project_archive import save_project_archive


class LabelRollbackTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        fixture = import_module('test_segmentation_review').SegmentationReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.temp.cleanup)
        self.project, self.tile = fixture.project, fixture.tile
        self.store = LabelDatabase(fixture.old_dir)
        output = tempfile.TemporaryDirectory()
        self.addCleanup(output.cleanup)
        self.output = Path(output.name)
        self.assign('fiber')
        self.old = self.store.path.read_bytes()
        snapshot = fixture.root/'old.json'
        export_label_snapshot(fixture.dataset, snapshot, project=self.project)
        self.legacy = snapshot.read_bytes()
        self.assign('particle')
        self.project.save()

    def assign(self, key):
        return service.assign_object_class(self.project, 'one', self.tile, 3, key, compact=True)

    def check_blocked(self):
        dataset = self.project.get_dataset('one')
        signature = dataset['measurement_signature']
        manifest = Path(self.project.path).read_bytes()
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            service.get_object_labels(dataset)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            service.export_training_csv(dataset, self.output/'training.csv', project=self.project)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            export_label_snapshot(dataset, self.output/'labels.json', project=self.project)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            assemble_snapshot(self.project, ['one'], {'one':'A'}, 'Area')
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            merge_objects(self.project, 'one', self.tile, [1, 2], signature)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            self.assign('crossed_tubes')
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            save_project_archive(self.project.path, self.output/'backup.zip')
        self.assertIn('conflicts', _project_file_report(self.project))
        self.assertEqual(signature, dataset['measurement_signature'])
        self.assertEqual(manifest, Path(self.project.path).read_bytes())
        self.assertEqual(list(self.output.iterdir()), [])

    def test_older_sqlite_blocks_export_inheritance_and_model(self):
        self.store.path.write_bytes(self.old)
        self.check_blocked()
        self.project = Project.load(self.project.path)
        self.check_blocked()
        self.assertEqual(self.store.path.read_bytes(), self.old)

    def test_lost_database_and_marker_cannot_be_reinitialized(self):
        self.store.path.unlink()
        self.store.marker.unlink()
        self.check_blocked()
        legacy = self.store.output/'manual_object_labels.json'
        legacy.write_bytes(self.legacy)
        self.project = Project.load(self.project.path)
        self.assertIn('conflicts', self.project._label_history_error)
        self.check_blocked()
        self.assertFalse(self.store.path.exists())
        self.assertFalse(self.store.marker.exists())
        self.assertEqual(legacy.read_bytes(), self.legacy)

    def test_old_conflict_does_not_block_a_new_version(self):
        service.extract(self.project, 'one', labels_mode='auto')
        self.assign('fiber')
        self.project.save()
        self.store.path.write_bytes(self.old)
        opened = Project.load(self.project.path)
        self.assertIn('conflicts', opened._label_history_error)
        current = opened.get_dataset('one')
        self.assertEqual(service.get_object_labels(current)['assigned'], 1)
        saved = service.export_training_csv(current, self.output/'training.csv', project=opened)
        self.assertEqual(saved['rows'], 1)

    def test_child_with_inherited_labels_requires_sqlite_before_first_assignment(self):
        dataset = self.project.get_dataset('one')
        merge_objects(self.project, 'one', self.tile, [1, 2], dataset['measurement_signature'])
        child = LabelDatabase(dataset['results_dir'])
        self.assertEqual(child.events(), [])
        self.assertEqual(service.get_object_labels(dataset)['assigned'], 1)
        child.path.unlink()
        child.marker.unlink()
        self.project = Project.load(self.project.path)
        self.assertIn('database is missing', self.project._label_history_error)
        with self.assertRaisesRegex(ValueError, 'database is missing'):
            service.export_training_csv(dataset, self.output/'training.csv', project=self.project)
        with self.assertRaisesRegex(ValueError, 'database is missing'):
            self.assign('fiber')
        with self.assertRaisesRegex(ValueError, 'database is missing'):
            save_project_archive(self.project.path, self.output/'backup.zip')
        self.assertFalse(child.path.exists())
        self.assertFalse(child.marker.exists())
        self.assertEqual(list(self.output.iterdir()), [])
