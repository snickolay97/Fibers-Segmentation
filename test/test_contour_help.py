"""Contextual help must explain both profiles, preview and draft recovery."""
import unittest

from src.desktop.help import help_text
from src.desktop.help_center import HelpCenter
from src.desktop.qt import QtWidgets


class ContourHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_measurement_topic_and_tooltip_in_three_languages(self):
        window = HelpCenter(language='en')
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        for lang, name, draft, undo, command in [
                ('en', 'Pixel indices', 'draft', 'Discard import', 'Measure from TXT'),
                ('ru', 'Индексы пикселей', 'черновик', 'Отменить импорт', 'Измерить по TXT'),
                ('he', 'אינדקסים של פיקסלים', 'טיוטה', 'ביטול הייבוא', 'מדידה לפי TXT')]:
            with self.subTest(language=lang):
                window.retranslate(lang)
                window.open_topic('measure_objects')
                details = window.browser.toPlainText().replace('\u2066', '').replace('\u2069', '')
                for phrase in (name, draft, undo, command, '256', '289', '128', '64'):
                    self.assertIn(phrase, details, phrase)
                self.assertIn(command, help_text('measure_objects', lang))
                window.search.setText('YOLO')
                self.assertIn(('topic', 'segmentation'), window._nav_items)
                window.search.clear()
