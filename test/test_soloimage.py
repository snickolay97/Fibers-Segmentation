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
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets as Q
from src.desktop.soloimage import COMMANDS

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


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
                if key == 'soloimage':
                    self.assertIn('Ctrl+End', host._help_center.browser.toPlainText())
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
        self.assertEqual(host.soloimage.capture()[:4], (source['id'], 2, 1, 'otsu'))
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

    def test_command_columns_drag_and_scroll_at_minimum_size_in_all_languages(self):
        host = self.window
        button = QtCore.Qt.MouseButton.LeftButton
        self.assertEqual(host.size(), host.minimumSize())
        for language in ('en', 'ru', 'he'):
            host.set_language(language, persist=False)
            self.app.processEvents()
            page = host.soloimage
            table = page.table
            header = table.horizontalHeader()
            sign = -1 if header.isRightToLeft() else 1
            for column in (0, 1):
                before = table.columnWidth(column)
                self.assertEqual(header.sectionResizeMode(column), Q.QHeaderView.ResizeMode.Interactive)
                x = header.sectionViewportPosition(column) + (before-1 if sign > 0 else 0)
                start = QtCore.QPoint(x, header.viewport().height() // 2)
                end = start + QtCore.QPoint(32*sign, 0)
                QTest.mouseMove(header.viewport(), start)
                QTest.mousePress(header.viewport(), button, pos=start)
                QTest.mouseMove(header.viewport(), end)
                QTest.mouseRelease(header.viewport(), button, pos=end)
                self.assertEqual(table.columnWidth(column), before+32)
            widths = table.columnWidth(0), table.columnWidth(1)
            bar = table.verticalScrollBar()
            self.assertTrue(bar.isVisible())
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(0)
            viewport = table.viewport()
            point = QtCore.QPointF(viewport.rect().center())
            event = QtGui.QWheelEvent(point, QtCore.QPointF(viewport.mapToGlobal(point.toPoint())),
                QtCore.QPoint(), QtCore.QPoint(0, -120), QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.ScrollPhase.ScrollUpdate, False)
            self.assertIsNotNone(host._parameter_wheel_guard)
            self.app.sendEvent(viewport, event)
            self.assertGreater(bar.value(), 0)
            bar.setValue(0)
            grip = QtCore.QPoint(bar.width()//2, 12)
            QTest.mousePress(bar, button, pos=grip)
            QTest.mouseMove(bar, grip + QtCore.QPoint(0, 85))
            QTest.mouseRelease(bar, button, pos=grip + QtCore.QPoint(0, 85))
            self.assertGreater(bar.value(), 0)
            offset = bar.value()
            page.refresh()
            self.app.processEvents()
            self.assertEqual(bar.value(), offset)
            page.query.setText('stack')
            page.query.clear()
            self.assertEqual((table.columnWidth(0), table.columnWidth(1)), widths)
            self.assertTrue(page.rect().contains(page.go.geometry()))

    def test_rebuild_keeps_horizontal_and_vertical_offsets_independent_of_selection(self):
        host = self.window
        page = self.select('disk')
        table = page.table
        table.setColumnWidth(0, 486)
        table.setColumnWidth(1, 348)
        self.app.processEvents()
        table.horizontalScrollBar().setValue(70)
        table.verticalScrollBar().setValue(210)
        self.assertEqual(page._scroll_position(), (70, 210))
        for update in (host.refresh_project, host.toggle_theme, lambda: host.set_language('ru', persist=False),
                       lambda: host.set_language('he', persist=False)):
            update()
            self.app.processEvents()
            page = host.soloimage
            self.assertEqual(page._scroll_position(), (70, 210))
            self.assertEqual(page._command().key, 'disk')
            self.assertEqual((page.table.columnWidth(0), page.table.columnWidth(1)), (486, 348))
        host.sidebar.setCurrentRow(0)
        host.set_language('en', persist=False)
        self.app.processEvents()
        self.assertEqual(host.soloimage.capture()[-1], (70, 210))
        host.find_command()
        self.app.processEvents()
        self.assertEqual(host.soloimage._scroll_position(), (70, 210))

    def test_browse_from_search_and_table_then_enter_once(self):
        page = self.window.soloimage
        query, table = page.query, page.table
        key = QtCore.Qt.Key
        control = QtCore.Qt.KeyboardModifier.ControlModifier
        query.setFocus()
        QTest.keyClick(query, key.Key_Down)
        self.assertEqual(table.currentRow(), 1)
        QTest.keyClick(query, key.Key_PageDown)
        self.assertGreater(table.currentRow(), 1)
        QTest.keyClick(query, key.Key_End, control)
        self.assertEqual(table.currentRow(), len(COMMANDS)-1)
        self.assertTrue(table.viewport().rect().intersects(table.visualItemRect(table.currentItem())))
        self.assertTrue(query.hasFocus())
        with patch.object(page, '_open') as launch:
            QTest.keyClick(query, key.Key_Return)
            launch.assert_called_once_with('help')
        QTest.keyClick(query, key.Key_Up)
        self.assertEqual(table.currentRow(), len(COMMANDS)-2)
        QTest.keyClick(query, key.Key_PageUp)
        self.assertLess(table.currentRow(), len(COMMANDS)-2)
        QTest.keyClick(query, key.Key_Home, control)
        self.assertEqual(table.currentRow(), 0)
        query.setText('otsu')
        QTest.keyClick(query, key.Key_Down)
        QTest.keyClick(query, key.Key_Home)
        self.assertEqual(query.cursorPosition(), 0)
        self.assertEqual(page._command().key, 'tile')
        query.clear()
        table.setFocus()
        QTest.keyClick(table, key.Key_End)
        self.assertEqual(table.currentRow(), len(COMMANDS)-1)
        QTest.keyClick(table, key.Key_Home)
        self.assertEqual(table.currentRow(), 0)
