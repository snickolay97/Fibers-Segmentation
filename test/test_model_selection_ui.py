"""Exercise classifier selection, worker reports and historical results through Qt."""

import csv
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.object_labels import RF_PREDICTORS
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class ModelSelectionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.table = root / 'reviewed.csv'
        with self.table.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['Large_Image', 'Manual_Class_ID', *RF_PREDICTORS])
            for source in range(5):
                # Both targets share features so every fitted model has inspectable errors.
                for target in (0, 1):
                    writer.writerow([f'source-{source}.tif', target, 20, 1, .9, 1, 2, 0])
        settings = QtCore.QSettings(str(root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(Project.create(root / 'project.json'), language='en', preferences=settings)
        self.addCleanup(self.close_window)
        self.window.resize(1050, 710)
        self.window.show()
        self.window.sidebar.setCurrentRow(5)
        self.page = self.window.model_evaluation
        self.page.set_training_file(str(self.table))
        self.page.forest_tree_count.setValue(3)
        self.app.processEvents()

    def close_window(self):
        if self.window.process is not None:
            self.window.process.kill()
            self.window.process.waitForFinished(5000)
        self.window.close()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def run_action(self, button, model_ids):
        self.assertTrue(button.isEnabled(), self.page.status.text())
        button.click()
        self.assertIsNotNone(self.window.process)
        request = json.loads(self.window.request_path.read_text(encoding='utf-8'))
        self.assertEqual(request['action'], 'model_evaluation')
        self.assertEqual(request['model_ids'], model_ids)
        self.assertEqual(request['preview'], button is self.page.preview)
        deadline = time.monotonic() + 60
        while self.window.process is not None:
            self.assertLess(time.monotonic(), deadline, self.window.log.toPlainText())
            self.app.processEvents()
            time.sleep(.01)
        self.assertIsNone(self.window._job_error, self.window.log.toPlainText())
        self.assertEqual(self.window._job_result['status'], 'completed')
        self.app.processEvents()

    def test_choice_invalidates_plan_and_empty_selection_cannot_start_worker(self):
        page = self.page
        self.assertTrue(all(page.model_checks[key].isChecked() for key in ('tree', 'forest')))
        self.assertTrue(page.forest_tree_count.isVisible())
        self.run_action(page.preview, ['tree', 'forest'])
        self.assertTrue(page.signature)
        self.assertTrue(page.train.isEnabled())
        page.tabs.setCurrentWidget(page.inputs)
        page.model_checks['forest'].click()
        self.assertFalse(page.forest_tree_count.isVisible())
        self.assertIsNone(page.signature)
        self.assertIsNone(page.payload)
        self.assertFalse(page.plan_text.toPlainText())
        self.assertEqual(page.coverage.rowCount(), 0)
        self.assertFalse(page.train.isEnabled())
        self.assertTrue(page.preview.isEnabled())
        page.model_checks['tree'].click()
        self.assertFalse(page.preview.isEnabled())
        with patch.object(self.window, 'start_job') as start:
            page.start(True)
            page.start(False)
            start.assert_not_called()
        page.model_checks['forest'].click()
        self.assertTrue(page.forest_tree_count.isVisible())
        self.assertTrue(page.preview.isEnabled())

    def make_legacy_report(self):
        # Reports created before classifier selection have no model_ids.
        options = dict(action='model_evaluation', training_file=str(self.table), dataset_ids=[],
                       groups={}, area='Area', seed=42, folds=0, forest_tree_count=3)
        preview = service.execute_action(self.window.project, dict(options, preview=True))
        plan = json.loads(Path(preview['path']).read_text(encoding='utf-8'))
        self.assertNotIn('model_ids', plan['training_options'])
        legacy = service.execute_action(self.window.project, dict(options, planned_signature=plan['signature']))
        self.page.refresh_history()
        return legacy['path']

    def test_opening_history_invalidates_a_different_preview(self):
        page = self.page
        legacy = self.make_legacy_report()
        page.model_checks['forest'].click()
        self.run_action(page.preview, ['tree'])
        self.assertTrue(page.train.isEnabled())
        self.assertNotIn(page.model_checks['forest'].text(), page.plan_text.toPlainText())
        page.history.setCurrentIndex(page.history.findData(legacy))
        self.assertEqual(str(page.current_result_path), legacy)
        self.assertIn(page.model_checks['forest'].text(), page.plan_text.toPlainText())
        self.assertIsNone(page.signature)
        self.assertFalse(page.train.isEnabled())
        self.assertEqual(page.selected_models(), ['tree'])

    def test_single_models_reopen_with_their_own_errors_after_a_legacy_pair(self):
        page = self.page
        legacy = self.make_legacy_report()
        reports = {}
        for key in ('tree', 'forest'):
            page.tabs.setCurrentWidget(page.inputs)
            for name, check in page.model_checks.items():
                check.setChecked(name == key)
            self.run_action(page.preview, [key])
            self.run_action(page.train, [key])
            self.assertEqual(page.current_result['training_options']['model_ids'], [key])
            self.assertEqual(set(page.current_result['report']['models']), {'dummy', key})
            self.assertEqual(page.metrics.rowCount(), 2)
            reports[key] = str(page.current_result_path)

        for key, path in reports.items():
            with self.subTest(model=key):
                page.history.setCurrentIndex(page.history.findData(legacy))
                page.details.setCurrentWidget(page.errors)
                self.assertTrue(page.error_filter.isVisible())
                self.assertTrue(page.error_filter.isEnabled())
                page.error_filter.setCurrentIndex(page.error_filter.findData('forest'))
                self.assertEqual(page.error_filter.currentData(), 'forest')
                page.history.setCurrentIndex(page.history.findData(path))
                self.assertEqual(str(page.current_result_path), path)
                self.assertEqual(page.models.currentData(), key)
                self.assertTrue(page.save_model.isEnabled())
                self.assertEqual(page.error_filter.currentData(), 'all')
                self.assertFalse(page.error_filter.isVisible())
                self.assertFalse(page.error_filter.isEnabled())
                self.assertEqual(page.errors.columnCount(), 5)
                self.assertEqual(page.errors.horizontalHeaderItem(4).text(), page.models.currentText())
                self.assertGreater(page.errors.rowCount(), 0)
                self.assertEqual(page.errors.rowCount(), len(page.error_rows))
                page.open_error(0, 0)
                dialogs = [d for d in page.findChildren(QtWidgets.QDialog) if d.isVisible()]
                self.assertEqual(len(dialogs), 1)
                dialogs[0].close()
                self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
