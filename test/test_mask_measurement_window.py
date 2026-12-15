"""Exercise the real Qt worker protocol and the shared selection in a private project."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.object_workspace import FEATURES, OBJECTS, RESULTS
from src.desktop.qt import BINDING, QtCore, QtWidgets
from src.desktop.widgets import image_pool
from test.test_mask_measurement_flow import measured_project

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


class MaskMeasurementWindowTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.addCleanup(set_language, get_language())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        project, self.dataset = measured_project(self.root)
        prefs = QtCore.QSettings(str(self.root/'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        prefs.setValue('appearance/scale', '100')
        self.window = MainWindow(project, language='ru', preferences=prefs)
        self.addCleanup(self._close)
        self.window.resize(1120, 730)
        self.window.show()
        self.window.objects_page.masks.select_mode('auto')
        self.window.sidebar.setCurrentRow(OBJECTS)
        self._wait(lambda: len(self.window.objects_page.available) == 2 and
                   self.window.segmentation_review.objects_view._pixmap_item is not None)

    def _close(self):
        if self.window.process is not None:
            self.window.cancel_job()
            self._wait(lambda: self.window.process is None)
        self.window.close()
        image_pool().waitForDone(10000)
        self.app.processEvents()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def _wait(self, predicate):
        deadline = time.monotonic() + 40
        while not predicate():
            self.assertLess(time.monotonic(), deadline, self.window.log.toPlainText()[-900:])
            QTest.qWait(15)
        QTest.qWait(20)

    def test_measure_queue_open_exact_mask_export_and_change_language(self):
        w = self.window
        review, tab = w.segmentation_review, w.measurements
        review.select_ids([1, 2])
        w.object_modes.setCurrentIndex(FEATURES)
        self._wait(lambda: w.objects_page.features.measure_button.isEnabled())
        with patch('src.desktop.mask_measurement_tab.choose_fields', return_value=('area_px2', 'feret_min_px')) as pick:
            w.objects_page.features.measure_button.click()
        self.assertEqual(pick.call_args.kwargs['count'], 2)
        self.assertTrue(w._busy)
        self._wait(lambda: w.process is None)
        self.assertEqual(w.sidebar.currentRow(), RESULTS, w.log.toPlainText()[-900:])
        self.assertIs(w.analytics.tabs.currentWidget(), tab)
        self.assertEqual(tab.panel.table.model().rowCount(), 2)
        self.assertGreaterEqual(tab.panel.table.model().columnCount(), 5)
        self.assertEqual([r['status'] for r in tab.panel.visible_rows()], ['ok', 'ok'])
        self.assertFalse(w.analytics.actions.itemAt(0).widget().isVisible())
        selected = tab.panel.visible_rows()[1]
        tab.panel.table.selectRow(1)
        from src.desktop.mask_measurement_feret import FeretPreview
        shown = []

        def inspect(dialog):
            dialog.show()
            self.app.processEvents()
            shown.append((dialog.windowTitle(), dialog.grab().isNull()))
            dialog.accept()
        self.assertTrue(tab.panel.feret_button.isEnabled())
        with patch.object(FeretPreview, 'exec', inspect):
            tab.panel.feret_button.click()
        self.assertEqual(shown, [(f"Диаметры Фере · {selected['Tile_Name']} #{selected['Object_ID']}", False)])
        tab.panel.open_button.click()
        self.assertEqual(w.sidebar.currentRow(), OBJECTS)
        self.assertEqual(w.object_modes.currentIndex(), FEATURES)
        self.assertEqual(review.selected_ids(), [selected['Object_ID']])
        w.sidebar.setCurrentRow(RESULTS)
        with patch('src.desktop.mask_measurement_tab.choose_fields', return_value=('area_px2',)):
            tab.panel.run_button.click()
        self._wait(lambda: w.process is None)
        self.assertEqual(len(tab.panel.visible_rows()), 4)
        tab.panel.table.selectRow(0)
        self.assertFalse(tab.panel.feret_button.isEnabled())
        self.assertEqual(tab.versions.count(), 2)
        tab.versions.setCurrentIndex(1)
        self.assertEqual(len(tab.panel.visible_rows()), 2)
        tab.panel.search.setText(selected['Tile_Name'])
        report_id = tab.report['id']
        w.set_language('he', persist=False)
        QTest.qWait(100)
        tab = w.measurements
        self.assertEqual(tab.report['id'], report_id)
        self.assertEqual(tab.panel.search.text(), selected['Tile_Name'])
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            tab.panel.export_button.click()
        self._wait(lambda: w.process is None)
        self.assertTrue((self.root / 'MaskMeasurements_001' / 'measurements.xlsx').is_file(),
                        w.log.toPlainText()[-900:])
        w.analytics.tabs.setCurrentIndex(1)
        self.assertTrue(w.analytics.actions.itemAt(0).widget().isVisible())
