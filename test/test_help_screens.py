"""Synthetic, offscreen checks for in-memory main-window illustrations."""

import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_screens
from src.desktop.i18n import get_language, set_language
from src.desktop.qt import QtCore, QtGui, QtWidgets


class HelpScreensTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.window = QtWidgets.QMainWindow()
        self.surface = QtWidgets.QWidget()
        self.surface.setStyleSheet('background-color: #22aaff;')
        self.window.setCentralWidget(self.surface)
        self.window.resize(800, 600)
        self.window.show()
        self.addCleanup(self.window.close)
        self.app.processEvents()

    def test_only_main_window_rendered_even_with_modal_password_dialog(self):
        before = help_screens.capture(self.window)
        self.assertTrue(before.startswith(b'\x89PNG'))
        image = QtGui.QImage.fromData(before)
        self.assertEqual(image.size(), self.window.size())
        self.assertEqual(image.pixelColor(400, 300).name(), '#22aaff')
        dialog = QtWidgets.QDialog(self.window)
        dialog.resize(400, 300)
        dialog.setStyleSheet('background-color: #ffee00;')
        field = QtWidgets.QLineEdit(dialog)
        field.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        field.setText('not a real credential')
        dialog.open()
        self.addCleanup(dialog.close)
        self.app.processEvents()
        self.assertEqual(help_screens.capture(self.window), before)
        with self.assertRaises(ValueError):
            help_screens.capture(dialog)

    def test_protected_field_and_hidden_window_block_capture(self):
        field = QtWidgets.QLineEdit(self.surface)
        field.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        field.show()
        with self.assertRaises(ValueError):
            help_screens.capture(self.window)
        field.setEchoMode(QtWidgets.QLineEdit.EchoMode.Normal)
        field.setText('sk-' + 'x' * 32)
        with self.assertRaises(ValueError):
            help_screens.capture(self.window)
        field.hide()
        self.window.hide()
        with self.assertRaises(ValueError):
            help_screens.capture(self.window)

    def test_large_images_fit_and_retain_aspect_ratio(self):
        for w, h in ((2000, 1300), (850, 1700)):
            self.window.resize(w, h)
            image = QtGui.QImage.fromData(help_screens.capture(self.window))
            self.assertLessEqual(image.width(), 1440)
            self.assertLessEqual(image.height(), 1000)
            self.assertAlmostEqual(image.width() / image.height(), w / h, delta=0.003)

    def test_scrolling_clips_target_to_viewport(self):
        area = QtWidgets.QScrollArea(self.surface)
        content = QtWidgets.QWidget()
        content.resize(450, 500)
        control = QtWidgets.QPushButton(content)
        control.setGeometry(15, 400, 100, 35)
        area.setWidget(content)
        area.setGeometry(12, 45, 300, 200)
        area.show()
        self.app.processEvents()
        visible = help_screens._visible_rect
        self.assertTrue(visible(self.window, control, control.rect()).isEmpty())
        area.ensureWidgetVisible(control)
        rect = visible(self.window, control, control.rect())
        self.assertEqual(rect.size(), control.size())
        self.assertEqual(rect.topLeft(), control.mapTo(self.window, QtCore.QPoint()))

    def test_illustrated_steps_navigate_only_whitelisted_controls(self):
        from src.desktop.main_window import MainWindow
        from src.desktop.project import Project

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        project = Project.create(folder / 'project.json', 'Guide demo')
        prefs = QtCore.QSettings(str(folder / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        main = MainWindow(project, language='ru', preferences=prefs)
        self.addCleanup(main.close)
        main.show()
        self.app.processEvents()
        original = Path(project.path).read_bytes()
        finish = Mock()
        guide = help_screens.show_guide(main, ['data_page', 'arbitrary', 'tile_size', 'fiber'], 'ru', finish)
        self.addCleanup(guide.close)

        def wait_picture():
            deadline = time.monotonic() + 3
            while guide.picture.image is None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertIsNotNone(guide.picture.image, guide.status.text())
            self.assertTrue(guide.picture.image.rect().contains(guide.picture.target.toRect().center()))

        wait_picture()
        self.assertEqual(guide.progress.text(), f'Шаг 1 из {len(guide.ids)}')
        self.assertEqual(guide.ids[:4], ['data_page', 'tile_size', 'objects_features', 'fiber'])
        normal = guide.picture.grab().toImage()
        guide.zoom.click()
        self.assertNotEqual(normal, guide.picture.grab().toImage())
        guide.next.click()
        wait_picture()
        self.assertEqual(guide.picture.number, 2)
        self.assertEqual(guide.destination, 'tile_size')
        guide.next.click()
        wait_picture()
        self.assertEqual(guide.destination, 'objects_features')
        guide.next.click()
        wait_picture()
        self.assertEqual(guide.destination, 'fiber')
        self.assertEqual(guide.status.text(), guide.text('example'))
        self.assertTrue(guide.next.isEnabled())
        guide.step(len(guide.ids) - 1)
        self.assertEqual(guide.destination, 'return_card')
        self.assertFalse(guide.next.isEnabled())
        guide.back.click()
        guide.reject()
        finish.assert_called_once_with()
        self.assertFalse(guide.timer.isActive())
        self.assertIsNone(guide.picture.image)
        self.assertEqual(Path(project.path).read_bytes(), original)

    def test_unavailable_steps_and_localization(self):
        titles = set()
        for language in ('en', 'ru', 'he'):
            guide = help_screens.show_guide(self.window, ['bad-id'], language, lambda: None)
            titles.add(guide.windowTitle())
            self.assertFalse(guide.next.isEnabled())
            self.assertFalse(guide.back.isEnabled())
            self.assertEqual(guide.status.text(), guide.text('unavailable'))
            self.assertIsNone(guide.picture.image)
            guide.close()
        self.assertEqual(len(titles), 3)
