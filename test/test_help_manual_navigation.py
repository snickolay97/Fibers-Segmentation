"""Keep localized Help routes and indexed instructions aligned with the desktop."""

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.default_settings import TILE_VIEW_DEFAULTS
from src.desktop.help_center import TOPICS, parameter_location
from src.desktop.help_retrieval import _records
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.main_window import MainWindow
from src.desktop.parameter_reference import parameter_entry
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class ManualNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_preparation_routes_and_tile_tabs_match_actual_controls(self):
        self.addCleanup(set_language, get_language())
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                prefs = QtCore.QSettings(str(root / 'test.ini'), QtCore.QSettings.Format.IniFormat)
                window = MainWindow(Project.create(root / 'project.json'), language=language, preferences=prefs)
                try:
                    for toggle, fields in window._filter_parameter_groups.items():
                        control = window._settings_fields[toggle]
                        self.assertEqual(parameter_entry(toggle, language)['title'], control.text())
                        for key in fields:
                            field = window._settings_fields[key]
                            self.assertEqual(parameter_entry(key, language)['title'],
                                             field.property('parameterTitle'), key)
                            route = tr(parameter_location(key)[0], language=language)
                            self.assertIn(tr('Choose filters'), route)
                            if toggle in ('enable_bilateral', 'enable_closing', 'enable_dilation'):
                                self.assertIn(control.text(), route)
                    for index, key in enumerate(('tile_model', 'tile_native', 'tile_ownership'), 1):
                        self.assertIn(window.tile_tabs.tabText(index), tr(TOPICS[key]['title']))
                finally:
                    window.close()

    def test_manual_excerpts_retain_action_names_and_limits(self):
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language):
                topics = {}
                for kind, key, _, body in _records(language):
                    if kind == 'topic':
                        topics.setdefault(key, []).append(body)
                for key, actions in (
                        ('getting_started', ('Prepare selected images',)),
                        ('sources', ('Delete dataset…', 'Move to trash', 'Dataset trash…', 'Restore dataset',
                                     'Delete image…', 'Restore image…')),
                        ('wall_review', ('Exclude boundary tiles', 'Edit outline', 'Tile boundaries')),
                        ('tiles', ('Restore prepared tile', 'Rebuild overview')),
                        ('image_export', ('Save displayed image…', 'Export saved file…'))):
                    for action in actions:
                        self.assertIn(tr(action, language=language), ' '.join(topics[key]))
                self.assertTrue(any('1:1' in p and str(TILE_VIEW_DEFAULTS['native_pixels'] // 1_000_000) in p
                                    for p in topics['tile_resolution']))
                self.assertTrue(any('175%' in p and '180%' in p for p in topics['interface_scale']))
                self.assertTrue(any('PNG' in p and '.tiff' in p for p in topics['image_export']))
