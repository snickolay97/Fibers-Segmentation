"""The local Otsu revision separates historical measurements from current results."""
import importlib
import json
import tempfile
import unittest
from pathlib import Path

from src.desktop import service
from src.desktop.project import Project, atomic_json


class OtsuHistoryTests(unittest.TestCase):
    def setUp(self):
        fixture = importlib.import_module('test_project_service').ProjectServiceTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.project, self.root = fixture.project, fixture.root
        self.dataset = fixture.prepared()
        self.ident = self.dataset['id']
        self.summary = service.extract(self.project, self.ident, 'auto')
        self.output = Path(self.dataset['results_dir'])
        self.csv = Path(self.dataset['last_csv'])
        self.run = self.output / 'measurement_run.json'
        self.rows = service.read_results(self.dataset)[1]
        self.assertTrue(self.rows)

    def set_method(self, method=None):
        run = json.loads(self.run.read_bytes())
        for item in (run, run['summary']):
            item.pop('local_otsu_method', None)
            if method:
                item['local_otsu_method'] = method
        atomic_json(self.run, run)
        self.dataset['measurement_signature'] = service.fingerprint(run)
        self.project.save()

    def test_new_extraction_records_the_method_and_binds_it_to_the_run(self):
        run = json.loads(self.run.read_bytes())
        index = json.loads((self.output / 'verification_masks' / 'object_locations.json').read_bytes())
        for record in (self.summary, run, index):
            self.assertEqual(record.get('local_otsu_method'), 'native-valid-v2')
        self.assertEqual(service.fingerprint(run), self.dataset['measurement_signature'])
        self.assertTrue(service.results_are_current(self.dataset))
        self.set_method()
        run = json.loads(self.run.read_bytes())
        run['local_otsu_method'] = 'native-valid-v2'
        atomic_json(self.run, run)
        self.assertFalse(service.results_are_current(self.dataset))

    def test_unversioned_and_unknown_runs_cannot_be_used_as_current(self):
        for method in (None, 'unknown-method'):
            with self.subTest(method=method):
                self.set_method(method)
                self.assertFalse(service.results_are_current(self.dataset))
                self.assertEqual(service.read_results(self.dataset), ([], []))
                row = self.rows[0]
                with self.assertRaises(ValueError):
                    service.assign_object_class(self.project, self.ident, row['Tile_Name'],
                                                int(row['Object_ID']), 'fiber')
                target = self.root / 'refused.csv'
                for export in (service.export_training_csv, service.export_csv):
                    with self.assertRaises(ValueError):
                        export(self.dataset, target, project=self.project)
                    self.assertFalse(target.exists())
                self.assertFalse((self.output / 'manual_object_labels.sqlite3').exists())

    def test_label_and_training_helpers_reject_unverified_runs(self):
        from src.desktop import object_labels
        self.set_method()
        row = self.rows[0]
        self.assertFalse(object_labels.load_object_labels(self.dataset)['current'])
        self.assertFalse(service.get_object_labels(self.dataset, current=True)['current'])
        with self.assertRaises(ValueError):
            object_labels.save_object_class(self.dataset, row['Tile_Name'], int(row['Object_ID']), 'fiber')
        with self.assertRaises(ValueError):
            object_labels.write_training_csv(self.dataset, self.root / 'unverified.csv', only_labeled=False)
        self.assertFalse((self.root / 'unverified.csv').exists())

    def test_recalculation_creates_a_new_version_and_preserves_history(self):
        self.set_method()
        previous = {p: p.read_bytes() for p in self.output.rglob('*') if p.is_file()}
        self.assertFalse(service.results_are_current(self.dataset))
        service.extract(self.project, self.ident, 'auto')
        self.assertTrue(service.results_are_current(self.dataset))
        self.assertNotEqual(Path(self.dataset['last_csv']), self.csv)
        self.assertEqual(previous, {p: p.read_bytes() for p in self.output.rglob('*') if p.is_file()})

    def test_previous_archive_stays_readable_but_is_not_certified(self):
        from src.desktop.project_archive import restore_project_archive, save_project_archive
        self.set_method()
        with tempfile.TemporaryDirectory(dir=self.root.parent) as folder:
            archive, destination = Path(folder) / 'saved.zip', Path(folder) / 'restored'
            save_project_archive(self.project.path, archive)
            restored = Project.load(restore_project_archive(archive, destination)).get_dataset(self.ident)
            self.assertEqual(Path(restored['last_csv']).read_bytes(), self.csv.read_bytes())
            self.assertFalse(service.results_are_current(restored))
            self.assertEqual(service.measurement_status(restored), 'historical')

    def test_historical_table_warns_in_three_languages_without_enabling_active_views(self):
        from src.desktop.qt import QtCore, QtWidgets
        from src.desktop.i18n import get_language, set_language
        from src.desktop.main_window import MainWindow
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.addCleanup(set_language, get_language())
        self.set_method()
        original = (self.run.read_bytes(), self.csv.read_bytes())
        prefs = QtCore.QSettings(str(self.root / 'history.ini'), QtCore.QSettings.Format.IniFormat)
        for lang, phrase in [('en', 'read-only'), ('ru', 'только для чтения'), ('he', 'לקריאה בלבד')]:
            with self.subTest(language=lang):
                window = MainWindow(self.project, language=lang, preferences=prefs)
                try:
                    window.refresh_results(quiet=True)
                    self.assertIn(phrase, window.analytics.summary.text().lower())
                    self.assertIn('Otsu', window.results_summary.text())
                    self.assertEqual(window.analytics.table.rows, self.rows)
                    self.assertFalse(window.results_table.source_path)
                    self.assertFalse(window.analytics.open_charts.isEnabled())
                    self.assertFalse(window.segmentation_review._current)
                    window.analytics.table.table.selectRow(0)
                    self.assertFalse(window.open_analysis_object.isEnabled())
                    window.selected_dataset()['results_current'] = False
                    window.refresh_results(quiet=True)
                    self.assertFalse(window.analytics.table.rows)
                finally:
                    window.selected_dataset()['results_current'] = True
                    window.close()
                    window.deleteLater()
                    QtCore.QCoreApplication.sendPostedEvents(window, QtCore.QEvent.Type.DeferredDelete)
                    app.processEvents()
        self.assertEqual(original, (self.run.read_bytes(), self.csv.read_bytes()))
