"""Moving an incomplete project must leave its metadata inspectable and recoverable."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.widgets import image_pool


class IncompleteProjectUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.original = Project.create(self.root / 'original' / 'project.json', 'Test')
        self.tiles = Path('runs/Preparation_001/tiles/synthetic_sample_01')
        self.original.datasets = [
            dict(id='dataset', name=self.tiles.name, path=str(Path(self.original.workspace) / self.tiles)),
        ]
        self.original.active_dataset_id = 'dataset'
        self.original.save()
        self.copy = self.root / 'copy'
        self.copy.mkdir()
        self.json = self.copy / 'project.json'
        shutil.copyfile(self.original.path, self.json)
        preferences = QtCore.QSettings(str(self.root / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        empty = Project.create(self.root / 'other' / 'project.json')
        self.window = MainWindow(empty, preferences=preferences, language='en')
        self.window.show()
        self.addCleanup(self.close_window)

    def close_window(self):
        self.window.close()
        image_pool().waitForDone(5000)
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def open_copy(self):
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(self.json), '')):
            self.window.open_project()
        self.app.processEvents()

    def prepare_tiles(self, directory):
        signal = np.ones((60, 60), dtype=np.uint8)
        SmartSlicer(settings=PipelineSettings(target_size=64, overview_size=128)).slice(
            signal, signal, signal, directory.name, directory)

    def test_open_and_close_incomplete_copy_preserves_metadata_and_skips_auto_scan(self):
        raw = self.json.read_bytes()
        self.open_copy()
        self.assertEqual(self.window.project.name, 'Test')
        self.assertTrue(self.window.database_action.isEnabled())
        self.assertEqual(self.json.read_bytes(), raw)
        path = str(self.copy / self.tiles)
        self.assertIn(path, self.window.dataset_status.text())
        self.assertIn(path, self.window.tile_summary.text())
        self.assertIn(path, self.window.results_summary.text())
        with patch.object(self.window, '_error') as report:
            self.window.detect_objects_button.click()
        self.assertIn(path, report.call_args.args[0])
        with patch('src.black_tiles.black_scan_needed') as scan, patch.object(self.window, 'start_job') as start:
            for page in (2, 3, 2):
                self.window.sidebar.setCurrentRow(page)
                self.app.processEvents()
            scan.assert_not_called()
            self.assertFalse(self.window.check_black_button.isEnabled())
            with patch.object(self.window, '_error') as report:
                self.window.finish_review()
            report.assert_called_once()
            start.assert_not_called()
            self.assertFalse(self.window.selected_dataset().get('reviewed'))
        self.window.close()
        self.assertEqual(self.json.read_bytes(), raw)
        self.assertFalse((self.copy / 'backups').exists())
        self.assertFalse((self.copy / 'project.sqlite3').exists())

    def test_restoring_files_while_open_rechecks_tiles_and_resumes_normal_audit(self):
        self.open_copy()
        self.window.sidebar.setCurrentRow(2)
        self.app.processEvents()
        self.prepare_tiles(self.copy / self.tiles)
        with patch.object(self.window, 'start_job') as start:
            self.window.sidebar.setCurrentRow(0)
            self.window.sidebar.setCurrentRow(2)
            self.app.processEvents()
            start.assert_called_once_with('exclude_black', dataset_id='dataset')
        self.assertTrue(self.window.check_black_button.isEnabled())
        self.assertGreater(self.window.tile_list.count(), 0)
        self.assertNotIn(str(self.copy / self.tiles), self.window.dataset_status.text())

    def test_selecting_missing_dataset_clears_previous_dataset_then_allows_switch_back(self):
        second = Path('datasets/available')
        self.prepare_tiles(self.copy / second)
        self.original.datasets.append(dict(id='good', name='available', path=str(Path(self.original.workspace) / second)))
        self.original.active_dataset_id = 'good'
        self.original.save()
        shutil.copyfile(self.original.path, self.json)
        self.open_copy()
        self.assertGreater(self.window.tile_list.count(), 0)
        self.window.tile_list.setCurrentRow(0)
        self.window.dataset_combo.setCurrentIndex(self.window.dataset_combo.findData('dataset'))
        self.assertEqual(self.window.tile_list.count(), 0)
        self.assertEqual(self.window.segmentation_review.tiles.count(), 0)
        self.assertFalse(self.window.model_view.filename)
        self.assertFalse(self.window.results_table.source_path)
        self.assertIn(str(self.copy / self.tiles), self.window.dataset_status.text())
        self.window.dataset_combo.setCurrentIndex(self.window.dataset_combo.findData('good'))
        self.assertGreater(self.window.tile_list.count(), 0)
        self.assertTrue(self.window.check_black_button.isEnabled())
        self.assertEqual(Project.load(self.json).active_dataset_id, 'good')
