"""Keep tile review readable in compact and translated workspaces."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtWidgets
from src.desktop.segmentation_review import SegmentationReview

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


class SegmentationWorkspaceDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_mask_editor_and_sam_training_are_visible_on_their_workflow_pages(self):
        self.addCleanup(set_language, get_language())
        labels = {
            'en': ('Mask editor…', 'Open in separate window', 'SAM data and fine-tuning…'),
            'ru': ('Редактор масок…', 'В отдельном окне', 'Данные и дообучение SAM…'),
            'he': ('עורך המסכות…', 'פתיחה בחלון נפרד', 'נתונים וכוונון SAM…'),
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            prefs = QtCore.QSettings(str(path / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
            window = MainWindow(Project.create(path / 'project.json'), language='en', preferences=prefs)
            try:
                window.resize(1050, 710)
                window.show()
                for language, (masks, separate, training) in labels.items():
                    window.set_language(language, persist=False)
                    for row, text in ((0, masks), (3, separate), (5, training)):
                        with self.subTest(language=language, row=row):
                            window.sidebar.setCurrentRow(row)
                            if row == 5:
                                window.model_evaluation.workspace.select('sam')
                            self.app.processEvents()
                            page = window.pages.currentWidget()
                            if row == 3:
                                workspace = window.objects_page
                                self.assertEqual(workspace.masks.mode, 'manual')
                                self.assertFalse(window.detect_objects_button.isVisible())
                                self.assertFalse(window.import_txt_button.isVisible())
                                self.assertFalse(workspace.search_dock.isVisible())
                                self.assertFalse(workspace.settings.isVisible())
                                detach = workspace.masks.detach
                                self.assertTrue(detach.visibleRegion().contains(detach.rect()))
                                self.assertFalse(detach.isEnabled())
                                self.assertFalse(detach.icon().isNull())
                                self.assertEqual(detach.property('helpKey'), 'mask_start')
                                self.assertEqual(detach.text(), text)
                                self.assertEqual(detach.accessibleName(), text)
                                self.assertEqual(detach.toolTip(), text)
                                continue
                            buttons = [button for button in page.findChildren(QtWidgets.QPushButton)
                                       if button.text() == text]
                            self.assertEqual(len(buttons), 1)
                            self.assertTrue(buttons[0].visibleRegion().contains(buttons[0].rect()))
                            if row == 0:
                                self.assertTrue(buttons[0].property('primary'))
                                self.assertFalse(buttons[0].icon().isNull())
                                self.assertEqual(buttons[0].property('helpKey'), 'mask_start')
                            if row == 5 and language == 'en':
                                with patch.object(window, '_run_training_editor') as run:
                                    buttons[0].click()
                                editor = run.call_args.args[0]
                                try:
                                    self.assertEqual(editor.tabs.tabText(editor.tabs.currentIndex()), 'Dataset')
                                finally:
                                    editor.deleteLater()
            finally:
                window.close()
                window.deleteLater()
                self.app.processEvents()

    def test_mask_list_and_labeling_stay_visible_in_a_compact_preview_pane(self):
        self.addCleanup(set_language, get_language())
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language):
                set_language(language)
                review = SegmentationReview()
                try:
                    review.resize(650, 490)
                    review.list.addItems([f'#{index} · 450 px²' for index in range(30)])
                    review.show()
                    self.app.processEvents()
                    seventh_row = review.list.visualItemRect(review.list.item(6))
                    self.assertTrue(review.list.viewport().rect().contains(seventh_row))
                    button = review.label_button
                    bounds = button.rect().translated(button.mapTo(review, button.rect().topLeft()))
                    self.assertTrue(review.rect().contains(bounds))
                    self.assertFalse(button.visibleRegion().isEmpty())
                    self.assertGreater(review.tabs.width(), review.list.width())
                finally:
                    review.close()
                    review.deleteLater()

    def test_comparison_and_labeling_are_reachable_with_settings_dock_open(self):
        self.addCleanup(set_language, get_language())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            preferences = QtCore.QSettings(str(path / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
            window = MainWindow(Project.create(path / 'project.json'), language='ru', preferences=preferences)
            try:
                window.objects_page.masks.select_mode('auto')
                window.sidebar.setCurrentRow(3)
                window.show()
                window.show_log.setChecked(False)
                window.resize(1050, 710)
                self.app.processEvents()
                for language in ('en', 'ru', 'he'):
                    with self.subTest(language=language):
                        window.set_language(language, persist=False)
                        self.app.processEvents()
                        self.assertEqual(window.objects_page.masks.mode, 'auto')
                        settings = window._workspaces['segmentation'].panels['settings']
                        if settings.isHidden():
                            toggle = window.objects_page.settings
                            self.assertTrue(toggle.isVisible())
                            toggle.click()
                        self.app.processEvents()
                        self.assertTrue(settings.isVisible())
                        review = window.segmentation_review
                        tab_bar = review.tabs.tabBar()
                        comparison_tab = tab_bar.tabRect(review.tabs.indexOf(review.comparison))
                        self.assertTrue(tab_bar.rect().contains(comparison_tab))
                        QTest.mouseClick(tab_bar, QtCore.Qt.MouseButton.LeftButton, pos=comparison_tab.center())
                        self.assertIs(review.tabs.currentWidget(), review.comparison)
                        button = review.label_button
                        self.assertTrue(button.visibleRegion().contains(button.rect()))
                window.segmentation_review.label_button.click()
                self.assertEqual(window.sidebar.currentRow(), 3)
                self.assertEqual(window.object_modes.currentIndex(), 3)
                self.assertTrue(window.object_gallery.isVisible())
            finally:
                window.close()
                window.deleteLater()
                self.app.processEvents()

    def test_mask_actions_fit_and_can_be_scrolled_into_view_at_large_scales(self):
        self.addCleanup(set_language, get_language())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            preferences = QtCore.QSettings(str(path / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
            window = MainWindow(Project.create(path / 'project.json'), language='en', preferences=preferences)
            try:
                window.show()
                window.objects_page.masks.select_mode('auto')
                window.sidebar.setCurrentRow(3)
                for language in ('en', 'ru', 'he'):
                    window.set_language(language, persist=False)
                    for scale, width, height in ((100, 1050, 710), (150, 1600, 1100), (200, 2120, 1450)):
                        with self.subTest(language=language, scale=scale):
                            preferences.setValue('appearance/scale', str(scale))
                            window.resize(width, height)
                            window._update_interface_scale()
                            QTest.qWait(30)
                            self.assertEqual(window._ui_scale, scale / 100)
                            review = window.segmentation_review
                            edits = next(scroll for scroll in review.findChildren(QtWidgets.QScrollArea)
                                         if scroll.isAncestorOf(review.merge_button))
                            for button in edits.findChildren(QtWidgets.QPushButton):
                                self.assertLessEqual(button.sizeHint().width(), button.width(), button.text())
                                self.assertLessEqual(button.sizeHint().height(), button.height(), button.text())
                                edits.ensureWidgetVisible(button, 0, 0)
                                self.app.processEvents()
                                viewport = edits.viewport()
                                bounds = button.rect().translated(button.mapTo(viewport, button.rect().topLeft()))
                                self.assertTrue(viewport.rect().contains(bounds), (button.text(), bounds, viewport.rect()))
                            for button in (review.select_all_button, review.clear_button, review.label_button):
                                self.assertLessEqual(button.sizeHint().width(), button.width(), button.text())
                                self.assertLessEqual(button.sizeHint().height(), button.height(), button.text())
                            if scale >= 150:
                                self.assertGreater(review.tabs.width(), review.list.width())
                review = window.segmentation_review
                QTest.mouseClick(review.label_button, QtCore.Qt.MouseButton.LeftButton)
                self.assertEqual(window.sidebar.currentRow(), 3)
                self.assertEqual(window.object_modes.currentIndex(), 3)
                self.assertTrue(window.object_gallery.isVisible())
            finally:
                window.close()
                window.deleteLater()
                self.app.processEvents()
