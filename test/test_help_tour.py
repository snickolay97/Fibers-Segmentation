"""Offline walkthrough tests on a fresh workspace, without real images or credentials."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_tour as tour
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class HelpTourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        isolated = patch.dict(os.environ, LOCALAPPDATA=temp.name)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.project = Project.create(self.folder / 'project.json', 'Guide')
        preferences = QtCore.QSettings(str(self.folder / 'ui.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project, language='en', preferences=preferences)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)

    def test_offline_assistant_handoff_and_return(self):
        window = self.window
        with patch('src.desktop.help_credentials.read_key', return_value=None), patch(
                'src.desktop.help_openai.spent', return_value=0), patch('src.desktop.help_openai.ask') as ask:
            window.show_help('gamma')
            center = window._help_center
            center.ai_button.click()
            assistant = center.assistant
            assistant.walk(True)
            self.app.processEvents()
            guide = assistant.guide
            self.assertTrue(guide.isVisible())
            self.assertFalse(center.isVisible())
            self.assertFalse(assistant.isVisible())
            guide.next.click()
            guide.reject()
            self.app.processEvents()
            self.assertIsNone(assistant.guide)
            self.assertTrue(center.isVisible())
            self.assertTrue(assistant.isVisible())
            ask.assert_not_called()
            assistant.close()
            center.close()

    def test_every_destination_visible_or_has_visible_prerequisite_in_all_languages(self):
        for language in ('en', 'ru', 'he'):
            self.window.set_language(language, persist=False)
            self.app.processEvents()
            labels = tour.catalog(language)
            self.assertEqual(set(labels), set(tour.TARGETS))
            self.assertIn({'en': 'Review', 'ru': 'Проверьте', 'he': 'בדקו'}[language], labels['tile_size'])
            manifest = Path(self.project.path).read_bytes()
            original = self.window.collect_settings()
            with patch.object(self.window, 'start_job') as worker:
                guide = tour.start(self.window, labels, language, Mock())
                for i, key in enumerate(labels):
                    with self.subTest(key=key, language=language):
                        guide.step(i)
                        self.app.processEvents()
                        guide.track()
                        self.assertTrue(guide.highlight.isVisible())
                        self.assertFalse(guide.highlight.target.isEmpty())
                        expected = tour.prerequisite(self.window, key) or key
                        self.assertEqual(guide.instruction.text(), labels[expected])
                guide.reject()
                worker.assert_not_called()
            self.assertEqual(original, self.window.collect_settings())
            self.assertEqual(manifest, Path(self.project.path).read_bytes())

    def test_steps_scroll_into_view_without_capturing_clicks_or_mutating_controls(self):
        window = self.window
        done = Mock()
        guide = tour.start(window, ['preparation_page', 'gamma', 'tile_size', 'save_project'], 'en', done)
        self.assertEqual(window.sidebar.currentRow(), 0)
        self.assertFalse(guide.back.isEnabled())
        with patch.object(window, '_persist_settings') as save:
            guide.next.click()
            self.app.processEvents()
            self.assertEqual(window.sidebar.currentRow(), 1)
            gamma = window._settings_fields['gamma']
            self.assertIs(tour.resolve(window, 'gamma'), gamma)
            guide.track()
            self.assertTrue(guide.highlight.testAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents))
            self.assertEqual(guide.highlight.focusPolicy(), QtCore.Qt.FocusPolicy.NoFocus)
            self.assertTrue(guide.highlight.target.contains(gamma.mapTo(window, gamma.rect().center())))
            guide.next.click()
            self.app.processEvents()
            guide.track()
            size = window._settings_fields['target_size']
            self.assertTrue(guide.highlight.target.contains(size.mapTo(window, size.rect().center())))
            guide.back.click()
            self.assertEqual(guide.index, 1)
            guide.step(3)
            self.assertFalse(guide.next.isEnabled())
            guide.reject()
            self.assertFalse(guide.timer.isActive())
            self.assertFalse(guide.highlight.isVisible())
            done.assert_called_once_with()
            save.assert_not_called()

    def test_reject_unknown_ids_and_avoid_side_effects_on_sensitive_page_transitions(self):
        window = self.window
        done = Mock()
        self.assertIsNone(tour.start(window, ['save_button.click', 'deleteLater', {}, 1], 'en', done))
        done.assert_called_once_with()
        with patch.object(window, 'selected_dataset', return_value={'id': 'synthetic'}):
            self.assertIsNone(tour.reveal(window, 'tile_list'))
            self.assertEqual(tour.prerequisite(window, 'tile_list'), 'tiles_page')
        with patch.object(window.objects_page.masks, 'editor', object()), patch.object(
                window.objects_page.masks, 'leave') as leave:
            self.assertIsNone(tour.reveal(window, 'preview'))
            leave.assert_not_called()
        with patch.object(window, '_busy', True):
            self.assertIsNone(tour.reveal(window, 'soloimage_search'))
        self.assertEqual(window.sidebar.currentRow(), 0)

    def test_tour_tracks_manual_mode_choice_and_disabled_targets(self):
        window = self.window
        guide = tour.start(window, ['measure_objects', 'tile_preview'], 'en', Mock())
        self.assertEqual(window.objects_page.masks.mode, 'manual')
        self.assertEqual(guide.instruction.text(), guide.names['mask_auto'])
        window.objects_page.masks.select_mode('auto')
        self.app.processEvents()
        guide.track()
        self.assertEqual(guide.instruction.text(), guide.names['measure_objects'])
        guide.next.click()
        self.assertEqual(guide.status.text(), guide.text('blocked'))
        guide.reject()
