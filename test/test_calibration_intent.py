"""A source import must not commit a calibration draft, even if the worker fails."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.source_options import calibration_mode, source_options


class CalibrationIntentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'sample' / 'project.json'
        self.pref = QtCore.QSettings(str(self.root / 'test.ini'), QtCore.QSettings.Format.IniFormat)
        self.first = self.root / 'first.tif'
        self.second = self.root / 'second.tif'
        for path, dtype in [(self.first, np.uint8), (self.second, np.uint16)]:
            tifffile.imwrite(path, np.zeros((24, 36), dtype), ome=True, photometric='minisblack',
                             metadata=dict(axes='YX', PhysicalSizeX=0.5, PhysicalSizeY=0.5))
        self.window = None
        self.addCleanup(self.close_window)

    def open_window(self, mode='auto', size=None, mixed=False):
        project = Project.create(self.path, calibration_mode=mode, settings=dict(pixel_size_um=size))
        service.add_sources(project, [self.first, self.second] if mixed else [self.first])
        self.window = MainWindow(project, language='en', preferences=self.pref)
        return self.window

    def close_window(self):
        if self.window is not None:
            self.assertTrue(self.window.close())
            self.window.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)
            self.window = None
            self.app.processEvents()

    def form(self):
        return (self.window.calibration_mode_combo.currentData(),
                self.window.collect_settings()['pixel_size_um'])

    def manual(self, value):
        combo = self.window.calibration_mode_combo
        combo.setCurrentIndex(combo.findData('manual'))
        self.window._settings_fields['pixel_size_um'].setValue(value)

    def import_source(self, failed_start=False):
        window = self.window
        original = window.build_request
        seen = []

        def observe(*args, **kwargs):
            # Read the saved revision before handing the job to the actual worker.
            saved = Project.load(self.path)
            seen.append((calibration_mode(saved), saved.settings['pixel_size_um']))
            return original(*args, **kwargs)

        program = str(self.root / 'missing-worker') if failed_start else sys.executable
        with patch.object(sys, 'executable', program), patch.object(window, 'build_request', observe), \
                patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=([str(self.second)], 'TIFF')):
            window.add_sources()
        deadline = time.monotonic() + 20
        while window.process is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(window.process)
        self.assertFalse(window._reload_required)
        if failed_start:
            self.assertTrue(window._job_error)
        else:
            self.assertIsNone(window._job_error)
            self.assertEqual(window._job_result['status'], 'completed')
        saved = Project.load(self.path)
        self.assertEqual(len(saved.sources), 1 if failed_start else 2)
        return seen, saved

    def check_import(self, expected, resolved, failed_start=False):
        draft = self.form()
        seen, saved = self.import_source(failed_start)
        self.assertEqual(seen, [expected])
        self.assertEqual((calibration_mode(saved), saved.settings['pixel_size_um']), expected)
        options, _ = source_options(saved, saved.settings, source=saved.sources[0])
        self.assertEqual(options.pixel_size_um, resolved)
        self.assertEqual(self.form(), draft)
        self.window.restore_saved_settings()
        self.assertEqual(self.form(), expected)
        self.close_window()
        self.window = MainWindow(Project.load(self.path), language='en', preferences=self.pref)
        self.assertEqual(self.form(), expected)

    def test_manual_draft_preserves_saved_metadata_mode(self):
        self.open_window()
        self.manual(0.4)
        self.check_import(('auto', None), 0.5)

    def test_metadata_draft_preserves_saved_override(self):
        combo = self.open_window('manual', 0.4).calibration_mode_combo
        combo.setCurrentIndex(combo.findData('auto'))
        self.check_import(('manual', 0.4), 0.4)

    def test_remembered_manual_value_survives_import_in_metadata_mode(self):
        combo = self.open_window().calibration_mode_combo
        self.manual(0.75)
        combo.setCurrentIndex(combo.findData('auto'))
        self.import_source()
        combo.setCurrentIndex(combo.findData('manual'))
        self.assertEqual(self.form(), ('manual', 0.75))

    def test_explicit_source_pixel_units_survive_import(self):
        self.open_window()
        self.manual(0)
        self.window.save_project()
        self.check_import(('manual', None), None)

    def test_legacy_project_keeps_inferred_mode_on_worker_start_failure(self):
        self.open_window(mode=None)
        self.manual(0.4)
        self.check_import(('auto', None), 0.5, failed_start=True)

    def test_failed_save_leaves_the_previous_pair_in_memory_and_on_disk(self):
        window = self.open_window()
        self.manual(0.4)
        with patch.object(window.project, 'save', side_effect=OSError('no space')), \
                patch.object(window, '_error') as error:
            window.save_project()
        error.assert_called_once()
        for project in [window.project, Project.load(self.path)]:
            self.assertEqual((calibration_mode(project), project.settings['pixel_size_um']), ('auto', None))
        self.assertEqual(self.form(), ('manual', 0.4))
        window.restore_saved_settings()
        self.assertEqual(self.form(), ('auto', None))

    def test_uint16_notice_follows_preview_batch_and_language(self):
        window = self.open_window(mixed=True)
        window.resize(1200, 800)
        window.show()
        window.sidebar.setCurrentRow(1)
        self.app.processEvents()
        self.assertTrue(window.uint16_notice.isVisible())
        window.source_table.item(1, 0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertFalse(window.uint16_notice.isVisible())
        window.preview_source_combo.setCurrentIndex(1)
        for language, phrase in [('en', 'high byte'), ('ru', 'старший байт'), ('he', 'הבית העליון')]:
            window.set_language(language)
            self.app.processEvents()
            notice = window.uint16_notice
            self.assertTrue(notice.isVisible())
            self.assertIn(phrase, notice.text())
            self.assertIn('256', notice.text())
            self.assertGreaterEqual(notice.height(), notice.heightForWidth(notice.width()))
            self.assertEqual(notice.visibleRegion().boundingRect(), notice.rect())
        window.preview_source_combo.setCurrentIndex(0)
        self.assertFalse(window.uint16_notice.isVisible())
