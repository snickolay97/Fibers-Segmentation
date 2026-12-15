"""End-user recovery guidance stays visible in each UI language."""
import unittest

from src.desktop.help_center import HelpCenter
from src.desktop.i18n import tr
from src.desktop.qt import QtWidgets


class ProjectProtectionHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_safety_instructions_are_visible_in_the_affected_topics(self):
        for language, phrases in {
            'en': ('new file name', 'reopen the project', 'Cancel transition', 'Retry reading drafts'),
            'ru': ('новое имя файла', 'заново откройте проект', 'Отменить переход', 'Повторить чтение черновиков'),
            'he': ('שם קובץ חדש', 'פתחו מחדש את הפרויקט', 'ביטול המעבר', 'קריאה חוזרת של הטיוטות'),
        }.items():
            help_window = HelpCenter(language=language)
            try:
                for topic, phrase in zip(('export', 'recovery', 'tile_editor', 'training_annotations'), phrases):
                    with self.subTest(language=language, topic=topic):
                        help_window.open_topic(topic)
                        self.assertIn(phrase.casefold(), help_window.browser.toPlainText().casefold())
                with self.subTest(language=language, topic='microscopy_2d'):
                    help_window.open_topic('microscopy_2d')
                    self.assertIn(phrases[-1].casefold(), help_window.browser.toPlainText().casefold())
                for topic in ('microscopy_2d', 'roi_manager', 'mask_measurements', 'fiber_analysis',
                              'training_annotations', 'model_evaluation', 'image_export'):
                    with self.subTest(language=language, topic=topic, operation='export'):
                        help_window.open_topic(topic)
                        self.assertIn(phrases[0], help_window.browser.toPlainText().casefold())
            finally:
                help_window.close()
                help_window.deleteLater()
        for language, expected in [('en', 'Cancel transition'), ('ru', 'Отменить переход'), ('he', 'ביטול המעבר')]:
            self.assertEqual(tr('Cancel transition', language=language), expected)

    def test_transition_help_and_pending_operations(self):
        for lang, cancel, pending, contour in [
            ('en', 'Cancel transition', 'already active', 'current contour'),
            ('ru', 'Отменить переход', 'уже активна', 'текущий контур'),
            ('he', 'ביטול המעבר', 'כבר פעילה', 'הנוכחי'),
        ]:
            window = HelpCenter(language=lang)
            try:
                for page in ('tile_editor', 'training_annotations', 'microscopy_2d', 'recovery'):
                    with self.subTest(language=lang, topic=page):
                        window.open_topic(page)
                        text = window.browser.toPlainText()
                        self.assertIn(cancel, text)
                        self.assertIn(contour if page in ('training_annotations', 'microscopy_2d') else pending, text)
            finally:
                window.close()
                window.deleteLater()
            for message in (
                'The tile version is already active. Choose Save changes to finish recording it in the project history.',
                'Finish or cancel the current contour before saving.',
                'Wait for the annotation operation to finish before continuing.',
            ):
                with self.subTest(language=lang, message=message):
                    if lang == 'en':
                        self.assertEqual(tr(message, language=lang), message)
                    else:
                        self.assertNotEqual(tr(message, language=lang), message)
