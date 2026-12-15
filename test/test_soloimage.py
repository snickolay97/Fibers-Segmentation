"""Exercise the shared command directory against isolated project copies."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import service
from src.desktop.help import help_text
from src.desktop.help_center import TOPICS
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets as Q
from src.desktop.soloimage import COMMANDS


class ImageCommandsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        project = Project.create(root / 'study' / 'project.json')
        prefs = QtCore.QSettings(str(root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(project, preferences=prefs, language='en')
        self.addCleanup(self.close_window)
        self.window.resize(1050, 710)
        self.window.show()
        self.window.find_command()
        self.app.processEvents()

    def close_window(self):
        self.window.close()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def add_source(self):
        raw = np.arange(2 * 3 * 10 * 20, dtype=np.uint16).reshape(2, 3, 10, 20)
        tifffile.imwrite(self.root / 'planes.tif', raw, metadata={'axes': 'ZCYX'}, photometric='minisblack')
        service.add_sources(self.window.project, [self.root / 'planes.tif'])
        self.window.refresh_project()
        return self.window.project.sources[0]

    def select(self, key):
        page = self.window.soloimage
        page.query.clear()
        page.table.setCurrentCell([c.key for c in page.matches].index(key), 0)
        self.assertEqual(page._command().key, key)
        return page

    def test_multilingual_aliases_and_contextual_help(self):
        host = self.window
        self.assertIs(host.pages.currentWidget(), host.soloimage)
        for lang in ('ru', 'he', 'en'):
            host.set_language(lang, persist=False)
            self.app.processEvents()
            page = host.soloimage
            self.assertEqual(host.page_title.text(), 'SoLoImage')
            self.assertTrue(page.rect().contains(page.go.geometry()))
            for query, expected in [('Разделить по маркерам', 'manual'), ('Feret', 'measure'),
                                    ('פרופיל', 'stack'), ('развёртка', 'fiber'),
                                    ('Z Project', 'stack'), ('היסטוגרמה', 'regions'), ('otsu', 'source')]:
                page.query.setText(query)
                self.assertIn(expected, [cmd.key for cmd in page.matches], (lang, query))
            page.query.setText('absolutely-unknown-command')
            self.assertFalse(page.go.isEnabled())
            self.assertTrue(page.status.text())
            for key in ('soloimage', 'stack_viewer', 'classic_layers', 'recipes'):
                host.show_help(key)
                self.assertEqual(host._help_center._current_topic, key)
                self.assertGreater(len(host._help_center.browser.toPlainText()), 450)
                self.assertNotEqual(help_text(key, lang), help_text('not_a_key', lang))
            host._help_center.close()
            for cmd in COMMANDS:
                self.assertIn(cmd.help_key, TOPICS)
                if lang != 'en':
                    for label in (cmd.name, cmd.purpose):
                        self.assertNotEqual(tr(label, lang), tr(label, 'en'), (lang, label))

    def test_layer_controls_preserve_shared_channel_and_background_terms(self):
        from src.desktop import classic_controls, parameter_reference
        self.assertIn('opening', classic_controls.CHOICES['background'])
        for language, catalog in [('ru', parameter_reference._RU), ('he', parameter_reference._HE)]:
            self.assertEqual(tr('White top-hat', language), catalog['White top-hat'])
        self.assertEqual(tr('Source channel', 'ru'), 'Исходный канал')
        self.assertEqual(tr('Назначение', 'en'), 'Purpose')

    def test_empty_missing_and_busy_inputs_explain_why_and_do_not_launch(self):
        host = self.window
        for key in ('source', 'regions', 'stack', 'tile', 'fiber', 'recipes', 'measure'):
            page = self.select(key)
            self.assertFalse(page.go.isEnabled(), key)
            self.assertTrue(page._reason(key))
        page = self.select('disk')
        self.assertTrue(page.go.isEnabled())
        source = self.add_source()
        page = self.select('source')
        self.assertTrue(host.source_layers.isEnabled())
        self.assertTrue(page.go.isEnabled())
        host._set_busy(True)
        self.assertFalse(page.go.isEnabled())
        self.assertFalse(host.source_layers.isEnabled())
        host._set_busy(False)
        Path(source['path']).rename(self.root / 'moved.tif')
        with patch.object(page, '_open') as launch:
            page.run()
            launch.assert_not_called()
        self.assertFalse(page.go.isEnabled())
        self.assertIn('unavailable', page.status.text())

    def test_local_plane_routes_and_language_rebuild_preserve_preparation(self):
        host = self.window
        source = self.add_source()
        original = host.collect_settings()
        page = self.select('source')
        page.channel.setValue(2)
        page.plane.setValue(1)
        self.assertEqual((page.channel.value(), page.plane.value()), (2, 1))
        page.query.setText('otsu')
        host.set_language('ru', persist=False)
        self.assertEqual(host.soloimage.capture(), (source['id'], 2, 1, 'otsu'))
        with patch('src.desktop.classic_dialog.open_source_layers') as layers:
            self.select('source').go.click()
            layers.assert_called_once_with(host, source, 2, 1, settings=None)
            host.source_layers.click()
            self.assertEqual(layers.call_args.args[2:], (0, 0))
            self.assertEqual(layers.call_args.kwargs['settings'], original)
        with patch('src.desktop.roi_manager.open_regions') as regions:
            self.select('regions').go.click()
            regions.assert_called_once_with(host, path=source['path'], channel=2, plane=1)
        with patch('src.desktop.stack_dialog.StackDialog') as stack:
            self.select('stack').go.click()
            stack.assert_called_once_with(host, path=source['path'], project=host.project, channel=2, plane=1)
            stack.return_value.exec.assert_called_once()
            stack.return_value.deleteLater.assert_called_once()
        with patch('src.desktop.recipe_dialog.RecipeDialog') as recipes:
            self.select('recipes').go.click()
            recipes.assert_called_once_with(host, host.project, 2, 1)
            recipes.return_value.exec.assert_called_once()
        self.assertEqual(host.collect_settings(), original)
        self.assertEqual(host.selected_source_ids(), [source['id']])
        self.select('reports').go.click()
        self.assertIs(host.analytics.tabs.currentWidget(), host.measurements)
        self.assertIs(host.pages.currentWidget(), host.analytics)
        with patch.object(host.objects_page.masks, 'leave', return_value=False):
            host.sidebar.setCurrentRow(3)
            host.find_command()
            self.assertIs(host.pages.currentWidget(), host.objects_page)
