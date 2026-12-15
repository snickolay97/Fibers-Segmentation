"""Exercise TIFF viewing and layer selection through their Qt controls."""

import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import set_language
from src.desktop.image_comparison import ImageComparisonWindow, add_comparison
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.source_viewer import SourceViewer
from src.desktop.widgets import ImageViewer, image_pool

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class PreparationViewingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        set_language('en')

    def wait_for(self, predicate):
        for _ in range(250):
            if predicate():
                return
            QTest.qWait(20)
        self.fail('The viewer did not finish updating')

    def test_preview_layers_follow_the_selected_tiff_channel_and_plane(self):
        from src.desktop import service
        from src.desktop.main_window import MainWindow
        from src.desktop.project import Project

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = Project.create(root / 'project.json')
            for name in ('bilateral', 'tophat', 'closing', 'dilation'):
                project.settings[f'enable_{name}'] = False
            project.settings['gamma'] = 2.0
            project.save()
            path_a, path_b = root / 'first.tif', root / 'second.tif'
            stack = np.zeros((2, 2, 32, 48), np.uint8)
            stack[0, 0, 4:12, 4:12] = 64
            stack[1, 1, 20:28, 30:38] = 100
            tifffile.imwrite(path_a, stack, metadata={'axes': 'ZCYX'}, photometric='minisblack')
            tifffile.imwrite(path_b, np.flip(stack, axis=-1), metadata={'axes': 'ZCYX'}, photometric='minisblack')
            first, second = service.add_sources(project, [path_a, path_b])
            preferences = QtCore.QSettings(str(root / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
            window = MainWindow(project, language='en', preferences=preferences)
            try:
                window.show()
                window.sidebar.setCurrentRow(1)
                panel = window._workspaces['preparation'].panels['images'].widget()
                calculate = next(button for button in panel.findChildren(QtWidgets.QPushButton)
                                 if button.text() == 'Preview selected image')

                def calculate_preview():
                    calculate.click()
                    self.assertIsNotNone(window.process)
                    self.wait_for(lambda: window.process is None and all(
                        view._base_image is not None and not view._loading for view in window.preparation_views))
                    self.assertIsNone(window._job_error)

                def check_layers(x, y, gray):
                    for index, view, expected in ((1, window.filtered_preview, gray),
                                                  (2, window.protective_preview, 255)):
                        window.preview_tabs.setCurrentIndex(index)
                        self.assertTrue(view.isVisible())
                        self.assertEqual(view._base_image.pixelColor(x, y).red(), expected)
                        self.assertEqual(view._base_image.pixelColor(0, 0).red(), 0)

                calculate_preview()
                self.assertEqual(window.preview_tabs.currentIndex(), 1)
                check_layers(7, 7, 127)
                channel, plane = (window._settings_fields[key] for key in ('channel', 'plane'))
                channel.setValue(1)
                plane.setValue(1)
                self.assertFalse(window.filtered_preview.filename)
                self.assertFalse(window.protective_preview.filename)
                self.wait_for(lambda: window.input_preview._base_image is not None
                              and window.input_preview._base_image.pixelColor(32, 22).red() == 100)

                channel.setValue(0)
                plane.setValue(0)
                self.wait_for(lambda: all(view._base_image is not None and not view._loading
                                          for view in window.preparation_views))
                self.assertIsNone(window.process)
                check_layers(7, 7, 127)

                channel.setValue(1)
                plane.setValue(1)
                calculate_preview()
                check_layers(32, 22, 159)

                picker = window.preview_source_combo
                picker.setCurrentIndex(picker.findData(second['id']))
                calculate_preview()
                check_layers(15, 22, 159)
                picker.setCurrentIndex(picker.findData(first['id']))
                self.wait_for(lambda: all(view._base_image is not None and not view._loading
                                          for view in window.preparation_views))
                check_layers(32, 22, 159)
            finally:
                window.close()
                image_pool().waitForDone(5000)

    def test_preparation_resolution_control_updates_all_layers_without_saving_the_draft(self):
        from src.desktop import service
        from src.desktop.main_window import MainWindow
        from src.desktop.project import Project

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = Project.create(root / 'project.json')
            for name in ('bilateral', 'tophat', 'gamma', 'closing', 'dilation'):
                project.settings[f'enable_{name}'] = False
            project.save()
            path = root / 'capture.tif'
            tifffile.imwrite(path, np.full((83, 2830), 140, np.uint8))
            source, = service.add_sources(project, [path])
            before = service.preview(project, source_id=source['id'])
            preferences = QtCore.QSettings(str(root / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
            window = MainWindow(project, language='en', preferences=preferences)
            try:
                window.show()
                window.sidebar.setCurrentRow(1)
                window._settings_fields['gamma'].setValue(1.7)
                window.preparation_quality.setCurrentIndex(window.preparation_quality.findData(4000))
                self.assertIsNotNone(window.process)
                self.wait_for(lambda: window.process is None and all(not view._loading for view in window.preparation_views))
                self.assertIsNone(window._job_error)
                for view in window.preparation_views:
                    self.assertEqual(view.original_size, (2830, 83))
                saved = Project.load(project.path)
                self.assertEqual(saved.settings['gamma'], project.settings['gamma'])
                self.assertEqual(saved.sources[0]['last_preview']['settings'], before['settings'])
                self.assertAlmostEqual(window._settings_fields['gamma'].value(), 1.7)
            finally:
                window.close()
                image_pool().waitForDone(5000)

    def test_fit_keeps_native_pixels_when_the_whole_image_fits_the_memory_limit(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'whole.tif'
            pixels = np.zeros((2900, 3300), np.uint16)
            pixels[100, 200] = 30277
            tifffile.imwrite(path, pixels)
            dialog = SourceViewer(None, path, 0, 0)
            try:
                dialog.show()
                self.wait_for(lambda: dialog.detail._pixmap_item is not None)
                dialog.detail.fit_button.click()
                self.wait_for(lambda: dialog._task is None and not dialog._viewport_timer.isActive())
                self.assertEqual(dialog._patch_bounds, (0, 0, 3300, 2900))
                self.assertEqual((dialog._patch_image.width(), dialog._patch_image.height()), (3300, 2900))
                self.assertEqual(dialog._patch_image.pixelColor(200, 100).rgba64().red(), 30277)
                self.assertIn('Original pixels', dialog.status.text())
                dialog.quality_combo.setCurrentIndex(dialog.quality_combo.findData(2400))
                self.wait_for(lambda: dialog._patch_image.width() == 2400)
                self.assertIn('2400', dialog.status.text())
                dialog.detail.original_button.click()
                self.wait_for(lambda: dialog._task is None and not dialog._viewport_timer.isActive())
                x0, y0, x1, y1 = dialog._patch_bounds
                self.assertEqual((dialog._patch_image.width(), dialog._patch_image.height()), (x1 - x0, y1 - y0))
            finally:
                dialog.close()
                image_pool().waitForDone(5000)

    def test_comparison_can_select_mask_in_each_pane_and_preserves_selection_on_close(self):
        tabs = QtWidgets.QTabWidget()
        self.addCleanup(tabs.close)
        views = [ImageViewer() for _ in range(3)]
        for index, (title, view) in enumerate(zip(('Source', 'Filtering', 'Protective mask'), views)):
            tabs.addTab(view, title)
            image = QtGui.QImage(40, 30, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor.fromHsv(index * 100, 255, 255))
            view.set_image_frame(image, title)
        comparison = add_comparison(tabs, 0, 1, 'preparation', selectable_indices=(0, 1, 2))
        tabs.setCurrentWidget(comparison)
        tabs.show()
        selectors = [comparison.widget(side).findChild(QtWidgets.QComboBox, 'comparisonLayer') for side in (0, 1)]
        self.assertTrue(all(selectors))
        selectors[1].setCurrentIndex(selectors[1].findData(2))
        self.assertTrue(comparison.widget(1).isAncestorOf(views[2]))
        self.assertTrue(tabs.widget(1).isAncestorOf(views[1]))

        tabs.cornerWidget().click()
        dialog = tabs.findChild(ImageComparisonWindow)
        self.assertIsNotNone(dialog)
        try:
            self.assertEqual(tuple(dialog.viewers), (views[0], views[2]))
            dialog.overlay_button.click()
            popup_selectors = {picker.accessibleName(): picker for picker in
                               dialog.findChildren(QtWidgets.QComboBox, 'comparisonLayer')}
            self.assertTrue(popup_selectors['Left image'].isVisible())
            self.assertTrue(popup_selectors['Right image'].isVisible())
            left = popup_selectors['Left image']
            left.setCurrentIndex(left.findData(2))
            self.assertEqual(tuple(dialog.viewers), (views[2], views[0]))
            self.assertTrue(dialog.overlay_button.isChecked())
            self.assertEqual(dialog.overlay_view._base_image.pixelColor(3, 3),
                             views[2]._base_image.pixelColor(3, 3))
        finally:
            dialog.close()
        self.assertTrue(comparison.widget(0).isAncestorOf(views[2]))
        self.assertEqual(selectors[0].currentData(), 2)
        tabs.setCurrentIndex(2)
        self.assertTrue(tabs.widget(2).isAncestorOf(views[2]))
        self.assertIsNone(views[2]._host_window)
