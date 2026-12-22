"""Public exports may create new names only in an eligible location."""
from pathlib import Path
import csv
import shutil
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from src.desktop import result_exports, service
from src.desktop.object_labels import export_label_snapshot
from src.desktop.project import Project


class ExportSafetyTests(unittest.TestCase):
    def setUp(self):
        from test_object_labels import ObjectLabelsTests
        fixture = ObjectLabelsTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.assign()
        self.root = fixture.root
        self.dataset = fixture.dataset
        self.foreign = Project.create(self.root / 'other' / 'project.json')

    def test_csv_cannot_replace_original_or_another_table(self):
        for folder, name in [('sources', 'original.tif'), ('other', 'measurements.csv'),
                             ('other', 'export.csv'), ('exports', 'previous.csv')]:
            with self.subTest(name=name):
                target = self.root / folder / name
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(b'untouched')
                with self.assertRaises(ValueError):
                    service.export_csv(self.dataset, target)
                self.assertEqual(target.read_bytes(), b'untouched')

    def test_fresh_name_inside_another_project_or_managed_tree_is_refused(self):
        for folder in ('other', 'sources', 'measurements', 'exports/../other'):
            with self.subTest(folder=folder):
                target = self.root / folder / 'new.csv'
                with self.assertRaises(ValueError):
                    service.export_csv(self.dataset, target)
                self.assertFalse(target.resolve().exists())

    def test_new_csv_is_readable_and_original_unchanged(self):
        source = Path(self.dataset['last_csv'])
        before = source.read_bytes()
        target = self.root / 'exports' / 'new.csv'
        service.export_csv(self.dataset, target)
        with target.open(encoding='utf-8-sig', newline='') as handle:
            self.assertEqual(list(csv.DictReader(handle)), service.read_results(self.dataset)[1])
        self.assertEqual(source.read_bytes(), before)

    def test_late_competitor_wins(self):
        target = self.root / 'late.csv'
        copy = shutil.copy2

        def intercept(source, staged):
            result = copy(source, staged)
            with target.open('xb') as handle:
                handle.write(b'independent')
            return result

        with patch.object(shutil, 'copy2', intercept):
            with self.assertRaises(ValueError):
                service.export_csv(self.dataset, target)
        self.assertEqual(target.read_bytes(), b'independent')
        self.assertFalse(list(self.root.glob('.export_*')))

    def test_all_table_writers_protect_existing_files_and_check_suffix(self):
        for fn, suffix in [(service.export_csv, 'csv'), (service.export_training_csv, 'csv'),
                           (result_exports.export_workbook, 'xlsx'),
                           (result_exports.export_training_workbook, 'xlsx'),
                           (result_exports.export_ml_bundle, 'zip'), (export_label_snapshot, 'json')]:
            for exists in (False, True):
                with self.subTest(writer=fn.__name__, exists=exists):
                    target = self.root / (fn.__name__ + ('.' + suffix if exists else '.tif'))
                    if exists:
                        target.write_bytes(b'previous')
                    with self.assertRaises(ValueError):
                        fn(self.dataset, target)
                    if exists:
                        self.assertEqual(target.read_bytes(), b'previous')
                    else:
                        self.assertFalse(target.exists())

    def test_existing_source_is_not_reported_as_a_successful_export(self):
        source = Path(self.dataset['last_csv'])
        original = source.read_bytes()
        with self.assertRaises(ValueError):
            service.export_csv(self.dataset, source)
        self.assertEqual(source.read_bytes(), original)

    def test_renamed_open_project_remains_protected(self):
        manifest = Path(self.foreign.path)
        renamed = manifest.with_name('legacy.json')
        manifest.rename(renamed)
        manifest.with_suffix('.sqlite3').rename(renamed.with_suffix('.sqlite3'))
        self.assertEqual(Project.load(renamed).workspace, str(renamed.parent))
        target = renamed.parent / 'foreign.csv'
        with self.assertRaises(ValueError):
            service.export_csv(self.dataset, target)
        self.assertFalse(target.exists())

    def test_export_folder_checks_owner_without_creating_directories(self):
        from src.desktop import export_safety
        check = export_safety.require_export_folder
        project = Project.load(self.root / 'project.json')
        source = Path(self.dataset['last_csv'])
        self.assertEqual(check(self.root, project=project), self.root)
        outside = self.root.parent / 'fresh_export_area'
        self.assertEqual(check(outside), outside)
        self.assertFalse(outside.exists())
        self.assertEqual(check(self.root, source=source), self.root)
        fresh = self.root / 'exports' / 'folder'
        self.assertEqual(check(fresh, project=project), fresh)
        self.assertFalse(fresh.exists())
        with self.assertRaises(ValueError):
            check(self.root)
        with patch.object(project, 'require_current', side_effect=ValueError('stale')):
            with self.assertRaisesRegex(ValueError, 'stale'):
                check(fresh, project=project)
        for name in ('models', 'model_evaluations', 'object_predictions', 'roi_sets', 'synthetic', 'mask_library',
                     'fiber_measurements', 'annotations', 'measurements', 'other'):
            folder = self.root / name / 'out'
            for context in ({'project': project}, {'source': source}, {}):
                with self.subTest(name=name, context=list(context)):
                    with self.assertRaises(ValueError):
                        check(folder, **context)
            self.assertFalse(folder.exists())

    def test_new_csv_cannot_enter_managed_result_subtrees(self):
        for name in ('model_evaluations', 'object_predictions', 'roi_sets', 'fiber_measurements',
                     'synthetic/Generation_001/Tile_001', 'mask_library/objects'):
            with self.subTest(name=name):
                target = self.root / name / 'new.csv'
                with self.assertRaises(ValueError):
                    service.export_csv(self.dataset, target)
                self.assertFalse(target.parent.exists())

    def test_new_zip_contains_readable_tables(self):
        target = self.root / 'bundle.zip'
        self.assertEqual(result_exports.export_ml_bundle(self.dataset, target), 1)
        with ZipFile(target) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn(b'fiber', archive.read('training.csv'))
