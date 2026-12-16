"""Exercise the mask measurement guide as rendered by the desktop help window."""

import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language

try:
    from src.desktop.qt import QtCore, QtWidgets
except ImportError:
    QtWidgets = None
else:
    from src.desktop.help import help_label, help_text
    from src.desktop.help_center import HelpCenter
    from src.desktop.mask_measurement_ui import MeasurementPanel


@unittest.skipIf(QtWidgets is None, 'Qt binding is not installed')
class MaskMeasurementHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.guide = HelpCenter(language='en')
        self.addCleanup(self.app.processEvents)
        self.addCleanup(self.guide.deleteLater)
        self.addCleanup(self.guide.close)

    def plain(self):
        return self.guide.browser.toPlainText().translate(dict.fromkeys(map(ord, '\u2066\u2067\u2068\u2069')))

    def test_search_badge_and_method_examples(self):
        key = 'mask_measurements'
        for lang, folder, keyword, selected, all_masks, deviation, skipped in (
            ('en', 'Results', 'Feret', 'Measure selected…', 'Measure all…', 'standard deviation', 'Skipped'),
            ('ru', 'Результаты', 'Фере', 'Измерить выбранные…', 'Измерить все…', 'стандартное отклонение', 'Пропущено'),
            ('he', 'תוצאות', 'פרה', 'מדידת העצמים שנבחרו…', 'מדידת הכול…', 'סטיית התקן', 'דולג'),
        ):
            with self.subTest(language=lang):
                set_language(lang)
                self.guide.retranslate(lang)
                panel = MeasurementPanel()
                self.addCleanup(panel.deleteLater)
                self.assertEqual(panel.property('helpKey'), key)
                badge = help_label(key)
                self.addCleanup(badge.deleteLater)
                self.assertNotEqual(badge.toolTip(), help_text('unknown_key', lang))
                self.assertEqual(badge.toolTip(), help_text(key, lang))
                self.guide.search.setText(keyword)
                item = self.guide._nav_items['topic', key]
                self.assertEqual(item.parent().text(0), '05 · ' + folder)
                self.guide.open_parameter(badge.property('helpKey'))
                self.assertEqual(self.guide._current_topic, key)
                text = self.plain()
                for token in (selected, all_masks, deviation, skipped, 'geometry_only', 'rejected',
                              '3 × 4', '14 px', '5 px', 'n − 1', 'π²/16', '8R', 'uint16', 'measurements.csv',
                              'measurements.xlsx', 'manifest.json', 'touches_source_edge', 'manual_added_px',
                              'source_png', 'prepared_raw'):
                    self.assertIn(token, text)
                for button in (panel.run_button, panel.open_button, panel.feret_button, panel.export_button):
                    self.assertIn(button.text(), text)
                for token in ('1/12', '−2', 'excluded', 'area_px2_below_min'):
                    self.assertIn(token, text)

    def test_related_topics_and_microscopy_export(self):
        for lang in ('en', 'ru', 'he'):
            self.guide.retranslate(lang)
            for key in ('object_features', 'results', 'microscopy_2d', 'export'):
                with self.subTest(language=lang, topic=key):
                    self.guide.open_topic(key)
                    self.assertIn('href="topic:mask_measurements"', self.guide.browser.toHtml())
                    self.guide._follow_link(QtCore.QUrl('topic:mask_measurements'))
                    self.assertEqual(self.guide._current_topic, 'mask_measurements')
                    self.assertIn(f'href="topic:{key}"', self.guide.browser.toHtml())
            self.guide.search.setText('extended_measurements.csv')
            self.assertIn(('topic', 'microscopy_2d'), self.guide._nav_items)
            self.guide.open_topic('microscopy_2d')
            for token in ('objects.csv', 'extended_measurements.csv', 'touches_region_edge',
                          'touches_source_edge', 'manifest.json', 'unprocessed_source_jpeg_digital_values'):
                self.assertIn(token, self.plain())
