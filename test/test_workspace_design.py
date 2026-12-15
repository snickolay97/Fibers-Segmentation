"""Regression checks for visible space and access in the redesigned workspace."""

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class WorkspaceDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        directory = Path(self.temporary.name)
        self.project = Project.create(directory / 'project.json', 'Workspace review')
        self.preferences = QtCore.QSettings(str(directory / 'settings.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = None
        self.addCleanup(self.close_window)
        self.open_window()

    def open_window(self):
        self.window = MainWindow(self.project, language='en', preferences=self.preferences)
        self.window.resize(1440, 900)
        self.window.show()
        self.app.processEvents()

    def close_window(self):
        if self.window is None:
            return
        # Dispose of the Qt tree before Python can collect it during the next window's construction.
        self.window.close()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)
        self.window = None
        self.app.processEvents()

    def test_log_is_collapsed_by_default_and_choice_survives_reopen(self):
        self.assertFalse(self.window.log.isVisible())
        self.window._log('Diagnostic detail')
        self.window.show_log.click()
        self.assertTrue(self.window.log.isVisible())
        self.assertIn('Diagnostic detail', self.window.log.toPlainText())
        self.close_window()
        self.open_window()
        self.assertTrue(self.window.log.isVisible())

    def test_progress_and_stop_are_available_while_a_job_is_running(self):
        self.assertFalse(self.window.progress.isVisible())
        self.assertFalse(self.window.cancel_button.isVisible())
        self.window._set_busy(True)
        self.assertTrue(self.window.progress.isVisible())
        self.assertTrue(self.window.cancel_button.isVisible())
        self.assertTrue(self.window.cancel_button.isEnabled())
        self.window._set_busy(False)
        self.assertFalse(self.window.cancel_button.isVisible())

    def test_image_panels_get_more_space_with_the_default_layout(self):
        for index, stage, image_key in ((1, 'preparation', 'images'), (3, 'segmentation', 'image')):
            with self.subTest(stage=stage):
                if stage == 'segmentation':
                    self.window.objects_page.masks.select_mode('auto')
                self.window.sidebar.setCurrentRow(index)
                self.app.processEvents()
                self.app.processEvents()
                workspace = self.window._workspaces[stage]
                image = workspace.panels[image_key]
                settings = workspace.panels['settings']
                self.assertTrue(image.isVisible())
                if stage == 'segmentation':
                    self.assertTrue(settings.isHidden())
                    settings.toggleViewAction().trigger()
                    self.app.processEvents()
                self.assertTrue(settings.isVisible())
                self.assertGreater(image.width(), settings.width() * 1.35)

    def test_project_menu_is_available_at_the_supported_window_size(self):
        for language in ('ru', 'he', 'en'):
            with self.subTest(language=language):
                self.window.set_language(language)
                self.window.resize(1050, 710)
                self.app.processEvents()
                menu_button = self.window.findChild(QtWidgets.QToolButton, 'projectMenu')
                self.assertIsNotNone(menu_button)
                for button in (menu_button, self.window.save_button, self.window.theme_button,
                               self.window.help_button, self.window.language_combo):
                    self.assertTrue(button.isVisible())
                    rectangle = QtCore.QRect(button.mapTo(self.window, QtCore.QPoint()), button.size())
                    self.assertTrue(self.window.rect().contains(rectangle))
                self.assertIn('archiveProject', {action.objectName() for action in menu_button.menu().actions()})
                for _ in range(2):
                    theme = self.window.theme_button
                    help_button = self.window.help_button
                    language_box = self.window.language_combo
                    self.assertFalse(theme.icon().isNull())
                    self.assertFalse(help_button.icon().isNull())
                    self.assertEqual(help_button.toolButtonStyle(), QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                    self.assertFalse(language_box.itemIcon(language_box.currentIndex()).isNull())
                    self.assertEqual(language_box.layoutDirection(), QtCore.Qt.LayoutDirection.LeftToRight)
                    self.assertEqual(language_box.currentData(), language)
                    previous = theme.icon().pixmap(24, 24).toImage()
                    theme.click()
                    self.app.processEvents()
                    self.assertNotEqual(previous, theme.icon().pixmap(24, 24).toImage())

    def test_object_navigation_fits_the_minimum_window_in_each_language(self):
        captions = {
            'ru': (['Данные', 'Подготовка', 'Тайлы', 'Объекты', 'Результаты', 'Модели'],
                   ['Маски', 'Классы', 'Признаки', 'Галерея']),
            'he': (['נתונים', 'הכנה', 'אריחים', 'עצמים', 'תוצאות', 'מודלים'],
                   ['מסכות', 'מחלקות', 'מאפיינים', 'גלריה']),
            'en': (['Data', 'Preparation', 'Tiles', 'Objects', 'Results', 'Models'],
                   ['Masks', 'Classes', 'Features', 'Gallery']),
        }
        self.window.resize(1050, 710)
        self.window.sidebar.setCurrentRow(3)
        for language, (pages, modes) in captions.items():
            with self.subTest(language=language):
                self.window.set_language(language, persist=False)
                self.app.processEvents()
                sidebar = self.window.sidebar
                tabs = self.window.object_modes
                self.assertEqual([sidebar.item(i).text() for i in range(sidebar.count())], pages + ['SoLoImage'])
                self.assertEqual(self.window.page_title.text(), pages[3])
                self.assertEqual([tabs.tabText(i) for i in range(tabs.count())], modes)
                self.assertTrue(tabs.isVisible())
                for index, caption in enumerate(modes):
                    rect = tabs.tabRect(index)
                    self.assertTrue(tabs.rect().contains(rect), caption)
                    self.assertGreaterEqual(rect.width(), tabs.fontMetrics().horizontalAdvance(caption), caption)

    def test_large_preferred_scale_recovers_when_the_window_grows(self):
        self.window.set_language('ru')
        self.preferences.setValue('appearance/scale', '150')
        self.window.resize(1050, 710)
        self.window._update_interface_scale()
        compact_text = self.window.save_button.fontMetrics().height()
        self.assertEqual(self.window._ui_scale, 1.0)
        self.assertEqual(self.preferences.value('appearance/scale'), '150')
        self.window.resize(1600, 1100)
        self.window._update_interface_scale()
        self.assertGreater(self.window.save_button.fontMetrics().height(), compact_text)
        self.assertEqual(self.window._ui_scale, 1.5)

    def test_tile_tabs_and_actions_do_not_require_horizontal_scrolling(self):
        for language in ('ru', 'he', 'en'):
            with self.subTest(language=language):
                self.window.set_language(language)
                self.window.resize(1050, 710)
                self.window.sidebar.setCurrentRow(2)
                self.app.processEvents()
                self.app.processEvents()
                tab_bar = self.window.tile_tabs.tabBar()
                self.assertTrue(all(tab_bar.rect().contains(tab_bar.tabRect(index))
                                    for index in range(tab_bar.count())))
                actions_scroll = self.window.tile_splitter.widget(1)
                self.assertEqual(actions_scroll.horizontalScrollBar().maximum(), 0)

    def test_automatic_search_labels_fit_beside_step_buttons(self):
        for language in ('en', 'ru', 'he'):
            self.window.set_language(language)
            self.window.sidebar.setCurrentRow(1)
            for scale in (100, 150, 200):
                self.preferences.setValue('appearance/scale', str(scale))
                self.window.resize(1050 * scale // 100, 710 * scale // 100)
                self.window._update_interface_scale()
                self.assertEqual(self.window._ui_scale, scale / 100)
                self.app.processEvents()
                self.app.processEvents()
                for key in ('search_window_end', 'straight_shift_left'):
                    with self.subTest(language=language, scale=scale, key=key):
                        field = self.window._settings_fields[key]
                        editor = field.lineEdit()
                        self.assertTrue(field.isVisible())
                        self.assertEqual(editor.text(), field.specialValueText())
                        # Leave room for QLineEdit's text inset and caret at either end.
                        width = editor.fontMetrics().horizontalAdvance(editor.text())
                        self.assertGreaterEqual(editor.contentsRect().width(), width + 5)

    def test_tile_resolution_labels_fit_in_the_image_dock(self):
        self.window.set_language('ru')
        self.window.resize(1050, 710)
        self.window.sidebar.setCurrentRow(2)
        self.app.processEvents()
        self.app.processEvents()
        combo = self.window.tile_quality
        option = QtWidgets.QStyleOptionComboBox()
        option.initFrom(combo)
        field = combo.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_ComboBox, option,
                                             QtWidgets.QStyle.SubControl.SC_ComboBoxEditField, combo)
        for index in range(combo.count()):
            self.assertGreaterEqual(field.width(), combo.fontMetrics().horizontalAdvance(combo.itemText(index)))
