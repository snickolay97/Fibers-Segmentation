"""Users can find the identity checks from Help and the calibration tooltip."""
import unittest

from src.desktop.help import help_text
from src.desktop.help_center import HelpCenter
from src.desktop.qt import QtWidgets


class IdentityHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_help_and_context_in_all_languages(self):
        window = HelpCenter(language='en')
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        for language, version, empty in [('en', 'prepared version', 'empty TXT'),
                                         ('ru', 'версии подготовки', 'пустой TXT'),
                                         ('he', 'גרסת ההכנה', 'TXT ריק')]:
            with self.subTest(language=language):
                window.retranslate(language)
                window.open_topic('sources')
                text = window.browser.toPlainText().replace('\u2066', '').replace('\u2069', '')
                for fragment in ('255', '256', 'uint16', version, 'SHA-256', 'PNG', 'JPEG', 'BMP', 'WebP'):
                    self.assertIn(fragment, text)
                self.assertIn(version, help_text('pixel_size_um', language))
                window.open_topic('measure_objects')
                text = window.browser.toPlainText().replace('\u2066', '').replace('\u2069', '')
                self.assertIn(empty, text)
                self.assertIn('SHA-256', text)
                window.search.setText('SHA-256')
                self.assertIn(('topic', 'sources'), window._nav_items)
                window.search.clear()
