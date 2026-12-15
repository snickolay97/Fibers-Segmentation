"""Open 2D microscopy directly on an imported TIFF from Sources."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.service import add_sources
from src.desktop.widgets import image_pool


class MicroscopyEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = Project.create(self.root / 'project.json')
        self.preferences = QtCore.QSettings(str(self.root / 'ui.ini'), QtCore.QSettings.Format.IniFormat)

    def _open_sources(self, *names):
        for name in names:
            path = self.root / f'{name}.tif'
            tifffile.imwrite(path, np.zeros((8, 12), dtype=np.uint8))
            add_sources(self.project, [path])
        self.window = MainWindow(self.project, language='en', preferences=self.preferences)
        self.addCleanup(self._close_window)
        self.window.sidebar.setCurrentRow(0)

    def _close_window(self):
        self.window.close()
        image_pool().waitForDone(5000)
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def _entry_button(self, label='2D Microscopy…'):
        sources_page = self.window.pages.currentWidget()
        button = next((button for button in sources_page.findChildren(QtWidgets.QPushButton)
                       if button.text() == label), None)
        self.assertIsNotNone(button, f'Sources has no {label} action')
        return button

    def test_entry_uses_highlighted_tiff_then_falls_back_to_first_source(self):
        self._open_sources('first', 'second')
        self.window.source_table.selectRow(1)
        button = self._entry_button()
        with patch('src.desktop.training_editor.TrainingEditor') as editor:
            editor.return_value.exec.return_value = QtWidgets.QDialog.DialogCode.Rejected
            button.click()
            editor.assert_called_once_with(
                self.project, parent=self.window, microscopy=True, source_id=self.project.sources[1]['id'])
            editor.reset_mock()

            self.window.source_table.clearSelection()
            button.click()
            editor.assert_called_once_with(
                self.project, parent=self.window, microscopy=True, source_id=self.project.sources[0]['id'])

    def test_entry_prompts_to_add_a_tiff_in_an_empty_project(self):
        self._open_sources()
        with (patch('src.desktop.training_editor.TrainingEditor') as editor,
              patch.object(QtWidgets.QMessageBox, 'warning')):
            self._entry_button().click()
        editor.assert_not_called()
        self.assertEqual(self.window.statusBar().currentMessage(), 'Add an image to open 2D Microscopy.')

    def test_entry_has_a_localized_label_and_contextual_help_key(self):
        self._open_sources('sample')
        for language, label in (('en', '2D Microscopy…'), ('ru', '2D-микроскопия…'),
                                ('he', 'מיקרוסקופיה דו־ממדית…')):
            with self.subTest(language=language):
                self.window.set_language(language)
                self.assertEqual(self._entry_button(label).property('helpKey'), 'microscopy_2d')

    def test_sources_action_labels_fit_at_the_minimum_window_width(self):
        self._open_sources()
        self.window.show()
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language):
                self.window.set_language(language)
                self.window.resize(self.window.minimumSize())
                self.app.processEvents()
                page = self.window.pages.currentWidget()
                for button in page.findChildren(QtWidgets.QPushButton):
                    if button.isVisible():
                        self.assertGreaterEqual(button.width(), button.minimumSizeHint().width(), button.text())
