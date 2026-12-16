"""Startup remembers usable projects and keeps the default fallback safe."""
from contextlib import contextmanager, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from app import _open_startup_window, main
from src import __version__
from src.desktop import branding
from src.desktop.i18n import get_language, set_language
from src.desktop.project import LAST_PROJECT_KEY, Project
from src.desktop.qt import QtCore, QtWidgets


class DesktopStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='desktop_startup_')
        self.addCleanup(temp.cleanup)
        self.addCleanup(set_language, get_language())
        self.root = Path(temp.name)
        self.preferences = QtCore.QSettings(str(self.root / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        self.default = self.root / 'default' / 'project.json'
        self.study = Project.create(self.root / 'study' / 'project.json', name='Study')

    @contextmanager
    def open_window(self, **options):
        window = _open_startup_window(self.default, self.preferences, language='en', **options)
        try:
            yield window
        finally:
            window.close()
            window.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(window, QtCore.QEvent.Type.DeferredDelete)

    def test_command_line_and_title_show_the_same_version(self):
        output = StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as exit_status:
            main(['--version'])
        self.assertEqual(exit_status.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), f'SoLoData {__version__}')
        self.assertFalse(self.default.exists())
        with self.open_window(explicit_path=self.study.path) as window:
            for language in ('en', 'ru', 'he'):
                window.set_language(language)
                self.assertIn(f'SoLoData {__version__}', window.windowTitle())

    def test_first_launch_blocks_import_until_a_project_is_opened(self):
        with self.open_window() as window:
            with patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=(['synthetic.png'], '')) as files, \
                    patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value='tiles') as folder, \
                    patch.object(window, 'start_job') as job:
                for button in window.findChildren(QtWidgets.QPushButton):
                    if button.text() in ('Add images', 'Open prepared tiles', 'Open tiles…'):
                        button.click()
                window.add_sources()
                window.connect_dataset()
                files.assert_not_called()
                folder.assert_not_called()
                job.assert_not_called()
            self.assertFalse(window.start_job('add_sources', paths=['synthetic.png']))
            self.assertFalse(window.start_job('connect', dataset_path='tiles'))
            self.assertFalse((self.default.parent / 'jobs').exists())
            with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=('', '')):
                window.open_project()
            self.assertFalse(window.add_images_button.isEnabled())
            with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(self.study.path, '')):
                window.open_project()
            self.assertTrue(window.project_prompt.isHidden())
            self.assertEqual(window.project_name.text(), 'Study')
            with patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=(['synthetic.png'], '')), \
                    patch.object(window, 'start_job') as job:
                window.add_images_button.click()
                job.assert_called_once_with('add_sources', paths=['synthetic.png'])

    def test_project_prompt_survives_ui_refresh_until_creation(self):
        with self.open_window() as window:
            for language, title in [('en', 'No project selected'), ('ru', 'Проект не выбран'),
                                    ('he', 'לא נבחר פרויקט')]:
                window.set_language(language)
                window._set_busy(True)
                window._set_busy(False)
                self.assertFalse(window.project_prompt.isHidden())
                self.assertEqual(window.project_name.text(), title)
                self.assertTrue(window.project_menu_button.isEnabled())
                for button in (window.add_images_button, window.open_tiles_button, window.open_tiles_in_header):
                    self.assertFalse(button.isEnabled())
            with patch.object(QtWidgets.QInputDialog, 'getText', return_value=('Study B', True)), \
                    patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
                window.new_project()
            self.assertTrue(window.project_prompt.isHidden())
            self.assertEqual(window.project_name.text(), 'Study B')
            for busy in (True, False):
                window._set_busy(busy)
                for button in (window.add_images_button, window.open_tiles_button, window.open_tiles_in_header):
                    self.assertEqual(button.isEnabled(), not busy)

    def test_explicit_project_takes_precedence_then_last_selection_is_restored(self):
        other = Project.create(self.root / 'other' / 'project.json', name='Other')
        self.preferences.setValue(LAST_PROJECT_KEY, other.path)
        with self.open_window(explicit_path=self.study.path) as window:
            self.assertEqual(window.project.path, self.study.path)
            self.assertTrue(window.add_images_button.isEnabled())
        with self.open_window() as window:
            self.assertEqual(window.project.path, self.study.path)
            self.assertTrue(window.add_images_button.isEnabled())
            window._switch_project(other)
            self.assertEqual(self.preferences.value(LAST_PROJECT_KEY), other.path)
        with self.open_window() as window:
            self.assertEqual(window.project.path, other.path)
        self.assertFalse(self.default.exists())

    def test_missing_corrupt_and_locked_projects_fall_back_without_forgetting_them(self):
        missing = self.root / 'missing' / 'project.json'
        corrupt = self.root / 'corrupt.json'
        corrupt.write_text('[]', encoding='utf-8')
        lock = QtCore.QLockFile(self.study.path + '.lock')
        self.assertTrue(lock.tryLock(0))
        try:
            for path in (missing, corrupt, Path(self.study.path)):
                with self.subTest(path=path):
                    self.preferences.setValue(LAST_PROJECT_KEY, str(path))
                    with self.open_window() as window:
                        self.assertEqual(Path(window.project.path), self.default)
                        self.assertFalse(window.add_images_button.isEnabled())
                        self.assertFalse(window.project_prompt.isHidden())
                        self.assertIn('Opened the default project', window.statusBar().currentMessage())
                    self.assertEqual(self.preferences.value(LAST_PROJECT_KEY), str(path))
        finally:
            lock.unlock()
        self.assertFalse(missing.exists())
        self.assertEqual(corrupt.read_text(encoding='utf-8'), '[]')

    def test_smoke_test_uses_default_and_preserves_the_remembered_project(self):
        self.preferences.setValue(LAST_PROJECT_KEY, self.study.path)
        with self.open_window(smoke_test=True) as window:
            self.assertEqual(Path(window.project.path), self.default)
        self.assertEqual(self.preferences.value(LAST_PROJECT_KEY), self.study.path)

    @unittest.skipUnless(sys.platform == 'win32', 'Requires the Windows property system')
    def test_taskbar_fields_match_windows_property_names(self):
        import ctypes as c
        from ctypes import wintypes as w
        from uuid import UUID

        class Key(c.Structure):
            _fields_ = [('format_id', c.c_ubyte * 16), ('property_id', w.DWORD)]

        # The offscreen Qt platform does not initialize COM.
        ole = c.WinDLL('ole32')
        result = ole.CoInitializeEx(None, 2)
        if result >= 0:
            self.addCleanup(ole.CoUninitialize)
        else:
            self.assertEqual(result & 0xffffffff, 0x80010106)  # Already initialized as MTA.
        lookup = c.WinDLL('propsys').PSGetPropertyKeyFromName
        lookup.argtypes = w.LPCWSTR, c.POINTER(Key)
        lookup.restype = c.c_long
        fields = dict(branding.taskbar_properties('example.exe'))
        expected = {'RelaunchCommand': 'example.exe',
                    'RelaunchIconResource': str(branding.ASSET_DIRECTORY / 'solodata.ico') + ',0',
                    'RelaunchDisplayNameResource': 'SoLoData',
                    'ID': branding.WINDOWS_APP_ID}
        for name, value in expected.items():
            with self.subTest(name=name):
                key = Key()
                self.assertEqual(lookup('System.AppUserModel.' + name, c.byref(key)), 0)
                self.assertEqual(bytes(key.format_id), UUID(branding.APP_USER_MODEL_FORMAT).bytes_le)
                self.assertEqual(fields.get(key.property_id), value)
                if name == 'ID':
                    self.assertEqual(list(fields)[-1], key.property_id)
        self.assertEqual(len(fields), len(expected))

    def test_png_renders_if_the_ico_cannot_be_decoded(self):
        shutil.copyfile(branding.ASSET_DIRECTORY / 'solodata.png', self.root / 'solodata.png')
        (self.root / 'solodata.ico').write_bytes(b'invalid icon')
        with patch.object(branding, 'ASSET_DIRECTORY', self.root):
            self.assertFalse(branding.app_icon().pixmap(32, 32).isNull())


if __name__ == '__main__':
    unittest.main()
