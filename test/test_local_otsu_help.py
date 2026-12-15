"""Users can find the active-pixel rule and identify unverified historical results."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.help import help_text
from src.desktop.help_center import HelpCenter
from src.desktop.qt import QtWidgets


class LocalOtsuHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.window = HelpCenter(language='en')
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)

    def test_factor_tooltip_and_reference_include_real_zeros(self):
        key = 'tier2_threshold_factor'
        for lang, phrase in [('en', 'including zeros'), ('ru', 'включая нули'), ('he', 'כולל אפסים')]:
            with self.subTest(language=lang):
                self.window.retranslate(lang)
                self.window.open_parameter(key)
                self.assertIn(phrase, help_text(key, lang))
                self.assertIn(phrase, self.window.details.toPlainText())

    def test_masks_help_explains_native_selection_and_worked_example(self):
        for lang, grid, manual in [
            ('en', 'original resolution', 'manual masks'),
            ('ru', 'исходном разрешении', 'ручные маски'),
            ('he', 'ברזולוציה המקורית', 'מסכות ידניות'),
        ]:
            with self.subTest(language=lang):
                self.window.retranslate(lang)
                self.window.open_topic('measure_objects')
                text = self.window.browser.toPlainText().casefold()
                for term in (grid, manual, 'yolo', '150', '105', '1800'):
                    self.assertTrue(term in text, term)

    def test_results_warning_and_next_step_are_searchable(self):
        for lang, restricted, action in [
            ('en', 'view only', 'Find and measure again'),
            ('ru', 'только для просмотра', 'Найти и измерить заново'),
            ('he', 'לצפייה בלבד', 'חיפוש ומדידה מחדש'),
        ]:
            with self.subTest(language=lang):
                self.window.retranslate(lang)
                self.window.open_topic('results')
                self.window.search.setText('measurement_run.json')
                self.assertIn(('topic', 'results'), self.window._nav_items)
                text = self.window.browser.toPlainText()
                self.assertTrue(restricted in text, restricted)
                self.assertTrue(action in text, action)
