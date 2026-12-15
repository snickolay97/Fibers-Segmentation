"""Zoom and displayed frame dimensions for the reusable Qt image viewer."""

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.widgets import ImageViewer, image_pool

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class ImageViewReadoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.viewer = ImageViewer()
        self.viewer.retranslate('en')
        self.viewer.resize(560, 410)
        self.viewer.show()
        self.app.processEvents()
        self.addCleanup(self.viewer.close)
        self.frame = QtGui.QImage(900, 450, QtGui.QImage.Format.Format_RGB32)
        self.frame.fill(QtGui.QColor('#3d515a'))

    def readout(self, window):
        label = window.findChild(QtWidgets.QLabel, 'imageViewReadout')
        self.assertIsNotNone(label)
        return label

    def test_fit_zoom_and_actual_size_describe_the_displayed_frame(self):
        readout = self.readout(self.viewer)
        self.assertFalse(readout.isVisible())
        self.viewer.set_image_frame(self.frame, 'Specimen', original_size=(1800, 900))
        QTest.qWait(35)
        self.assertTrue(readout.isVisible())
        self.assertIn('Preview', readout.text())
        self.assertIn('900 × 450', readout.text())
        fitted = readout.text()
        self.viewer.original_button.click()
        self.assertIn('100%', readout.text())
        self.viewer.zoom_in_button.click()
        self.assertIn('130%', readout.text())
        self.viewer.fit_button.click()
        QTest.qWait(35)
        self.assertEqual(readout.text(), fitted)
        self.viewer.clear()
        self.assertFalse(readout.isVisible())

    def test_wrapped_overview_caption_cannot_alternate_between_nine_and_ten_percent(self):
        viewer = self.viewer
        viewer.retranslate('ru')
        viewer.setStyleSheet('QWidget { font-size: 17px; }')
        caption = ('Обзорная карта · нажмите на область для выбора тайла\n'
                   'EXCLUDED отмечает исключённые тайлы; «Вернуть» снова включает выбранный тайл в измерения.\n'
                   'Карта создана до изменения исключений. Нажмите «Обновить карту».')
        frame = QtGui.QImage(5000, 5600, QtGui.QImage.Format.Format_Grayscale8)
        frame.fill(0)
        viewer.resize(3000, 720)
        viewer.set_image_frame(frame, caption, original_size=(10000, 11200))

        def settle():
            for _ in range(20):
                self.app.processEvents()

        settle()
        # Find the wrap boundary using the actual platform font and layout margins.
        label = viewer.caption
        shortest = label.heightForWidth(3000)
        wrap = next(w for w in range(300, 3000) if label.heightForWidth(w) == shortest)
        viewer.resize(viewer.width() - label.width() + wrap - 3, 720)
        settle()
        height = viewer.height() - viewer.view.viewport().height()
        threshold = round(frame.height() * .095 / viewer.view.devicePixelRatioF()) + 4
        line = label.fontMetrics().lineSpacing()
        for offset in (-line // 2, line // 2):
            viewer.resize(viewer.width(), height + threshold + offset)
            settle()
            states = set()
            for _ in range(24):
                self.app.processEvents()
                states.add((viewer.view.height(), viewer.view.transform().m11(), viewer.view_readout.text()))
            self.assertEqual(len(states), 1, states)
            self.assertFalse(viewer._fit_timer.isActive())
            self.assertTrue(viewer.caption.wordWrap())

        fitted = viewer.view.transform().m11()
        viewer.resize(viewer.width(), viewer.height() + 120)
        settle()
        self.assertGreater(viewer.view.transform().m11(), fitted)
        viewer.zoom_in_button.click()
        manual = viewer.view.transform().m11()
        viewer.resize(viewer.width(), viewer.height() - 120)
        settle()
        self.assertEqual(viewer.view.transform().m11(), manual)

    def test_full_screen_and_embedded_zoom_are_independent(self):
        self.viewer.set_image_frame(self.frame, 'Specimen')
        self.viewer.original_button.click()
        embedded = self.readout(self.viewer)
        dialog = self.viewer.open_fullscreen()
        self.assertIsNotNone(dialog)
        self.addCleanup(self.viewer.close_fullscreen)
        QTest.qWait(35)
        expanded = self.readout(dialog)
        dialog.original_button.click()
        self.assertIn('100%', expanded.text())
        dialog.zoom_in_button.click()
        self.assertIn('130%', expanded.text())
        self.assertIn('100%', embedded.text())
        self.assertNotIn('Preview', expanded.text())

    def test_reduced_frame_is_labeled_in_each_interface_language(self):
        self.viewer.set_image_frame(self.frame, 'Specimen', original_size=(1800, 900))
        for language, expected in (('en', 'Preview'), ('ru', 'Предпросмотр'), ('he', 'תצוגה מקדימה')):
            with self.subTest(language=language):
                self.viewer.retranslate(language)
                self.assertIn(expected, self.readout(self.viewer).text())
        self.viewer.set_image_frame(self.frame, 'Specimen')
        self.assertNotIn('תצוגה מקדימה', self.readout(self.viewer).text())

    def test_file_caption_leaves_full_size_dimensions_to_the_readout(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'specimen.png'
            self.assertTrue(self.frame.save(str(source)))
            self.viewer.set_image(source)
            self.assertTrue(image_pool().waitForDone(5000))
            self.app.processEvents()
            self.assertIn('900 × 450', self.readout(self.viewer).text())
            self.assertEqual(self.viewer.caption.text(), 'specimen.png')

    def test_compact_tabs_keep_viewer_controls_visible_after_switching(self):
        shell = QtWidgets.QWidget()
        self.addCleanup(shell.close)
        shell.setFixedSize(420, 250)
        shell.setStyleSheet('QWidget {font-size: 19px;} QToolButton {padding: 4px 6px;}')
        tabs = QtWidgets.QTabWidget(shell)
        layout = QtWidgets.QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(tabs)
        for label in ('Source', 'Filtered'):
            viewer = ImageViewer()
            viewer.retranslate('ru')
            tabs.addTab(viewer, label)
            viewer.set_image_frame(self.frame, 'Микроскопия', original_size=(1800, 900))
        shell.show()
        for index in (0, 1, 0):
            tabs.setCurrentIndex(index)
            QTest.qWait(35)
            viewer = tabs.currentWidget()
            readout = self.readout(viewer)
            self.assertLessEqual(viewer.view.geometry().bottom(), readout.geometry().top())
            self.assertLessEqual(readout.geometry().bottom(), viewer._actions.geometry().top())
            for control in (*viewer._actions.buttons, self.readout(viewer)):
                with self.subTest(index=index, control=control.accessibleName() or control.objectName()):
                    bounds = QtCore.QRect(control.mapTo(shell, QtCore.QPoint()), control.size())
                    self.assertTrue(control.isVisible() and shell.rect().contains(bounds), bounds)

    def test_toolbar_and_measurement_menu_icons_follow_dark_theme(self):
        self.viewer.set_image_frame(self.frame, 'Specimen')
        self.viewer.setStyleSheet('QWidget {background: #171d26; color: #eef1f5;}')
        QTest.qWait(35)
        enlarged = self.viewer.open_enlarged()
        self.addCleanup(self.viewer.close_fullscreen)
        QTest.qWait(35)
        for host in (self.viewer, enlarged):
            for button in (host.zoom_in_button, host.ruler_button, host.polygon_button):
                with self.subTest(host=host is enlarged, button=button.accessibleName()):
                    icons = [button.icon()]
                    if button.menu():
                        menu = button.menu()
                        menu.popup(button.mapToGlobal(QtCore.QPoint(0, button.height())))
                        QTest.qWait(25)
                        icons.append(menu.actions()[0].icon())
                        menu.close()
                    for icon in icons:
                        pixmap = icon.pixmap(48, 48).toImage()
                        colors = (pixmap.pixelColor(x, y) for y in range(pixmap.height()) for x in range(pixmap.width()))
                        self.assertTrue(any(color.alpha() >= 200 and color.lightness() >= 200 for color in colors))


if __name__ == '__main__':
    unittest.main()
