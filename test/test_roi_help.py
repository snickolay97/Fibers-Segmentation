"""Check the ROI workflow and its entry points in each help language."""

from importlib import import_module
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language, tr

try:
    from src.desktop.qt import QtCore, QtWidgets
except ImportError:
    QtWidgets = None
else:
    # Register control labels for all three languages.
    import_module('src.desktop.roi_results')
    import_module('src.desktop.roi_text')
    from src.desktop.help import help_label, help_text
    from src.desktop.help_center import HelpCenter
    from src.desktop.roi_help import HINT


@unittest.skipIf(QtWidgets is None, 'Qt binding is not installed')
class RoiHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.guide = HelpCenter(language='en')
        self.addCleanup(self.app.processEvents)
        self.addCleanup(self.guide.deleteLater)
        self.addCleanup(self.guide.close)

    def test_context_help_search_and_units(self):
        cases = (
            ('en', 'bilinear', 'alignment'),
            ('ru', 'билинейн', 'совмещен'),
            ('he', 'בילינ', 'חפיפה'),
        )
        for i, (lang, interpolation, alignment) in enumerate(cases):
            with self.subTest(language=lang):
                set_language(lang)
                self.guide.retranslate(lang)
                badge = help_label('roi_manager')
                self.addCleanup(badge.deleteLater)
                self.assertEqual(badge.toolTip(), HINT[i])
                self.assertNotEqual(badge.toolTip(), help_text('unknown_key', lang))
                for query in (tr('Regions…'), interpolation, tr('Set scale…'), 'ImageJ .roi', 'profiles.csv',
                              'histogram.csv', tr('Scale bar PNG…'), tr('Intensity histogram…')):
                    self.guide.search.setText(query)
                    self.assertIn(('topic', 'roi_manager'), self.guide._nav_items, (lang, query))
                self.guide.open_parameter(badge.property('helpKey'))
                self.assertEqual(self.guide._current_topic, 'roi_manager')
                text = self.guide.browser.toPlainText().translate(dict.fromkeys(map(ord, '\u2066\u2067\u2068\u2069')))
                for label in ('Regions…', 'Save set', 'Open version…', 'Set scale…', 'Combine', 'Intersect',
                              'Edit region…', 'Import…', 'Measure', 'Intensity profile', 'Export CSV…',
                              'Scale bar PNG…', 'Intensity histogram…'):
                    self.assertIn(tr(label), text, (lang, label))
                self.assertIn(tr('Show C {channel}', channel=1), text)
                for token in (interpolation, alignment, 'Enter', 'Backspace', 'Esc', 'Home', 'End',
                              '1–101', '3 × 2', '20', 'TIFF', 'ImageJ', '.roi', '.zip', 'C/Z/T',
                              'measurements.csv', 'profiles.csv', 'manifest.json'):
                    self.assertIn(token.casefold(), text.casefold(), (lang, token))

    def test_related_guides_work_both_ways(self):
        for lang in ('en', 'ru', 'he'):
            self.guide.retranslate(lang)
            for source in ('object_features', 'source_viewer', 'mask_measurements', 'image_contour'):
                with self.subTest(language=lang, topic=source):
                    self.guide.open_topic(source)
                    self.assertIn('href="topic:roi_manager"', self.guide.browser.toHtml())
                    self.guide._follow_link(QtCore.QUrl('topic:roi_manager'))
                    self.assertEqual(self.guide._current_topic, 'roi_manager')
                    self.assertIn(f'href="topic:{source}"', self.guide.browser.toHtml())
