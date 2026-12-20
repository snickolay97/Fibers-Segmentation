"""Verify the fiber guide, contextual links and worked examples on synthetic pixels."""

from importlib import import_module
import os
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.default_settings import FIBER_DEFAULTS, FIBER_DEFAULTS_VERSION
from src.desktop.i18n import get_language, set_language, tr
from src.fiber_sections import analyze_axis

try:
    from src.desktop.qt import QtCore, QtWidgets
except ImportError:
    QtWidgets = None
else:
    # Register the same control labels as the desktop in standalone runs.
    for module in ('fiber_canvas', 'fiber_profile', 'fiber_text', 'roi_text'):
        import_module(f'src.desktop.{module}')
    from src.desktop.fiber_help import HINT
    from src.desktop.help import help_label, help_text
    from src.desktop.help_center import HelpCenter


class FiberExampleTests(unittest.TestCase):
    def test_tortuosity_follows_two_oblique_segments(self):
        mask = np.zeros((64, 64), bool)
        mask[18:44, 12:52] = True
        summary, _, _ = analyze_axis(mask, [[20, 25], [30, 32.5], [40, 25]], image=mask.astype('uint16'))
        self.assertEqual((summary['length_px'], summary['chord_px'], summary['tortuosity_px']), (25, 20, 1.25))

    def test_section_count_and_two_width_estimates(self):
        mask = np.zeros((75, 55), bool)
        mask[35:40, 5:50] = True
        summary, sections, strip = analyze_axis(mask, [[20, 37], [30, 37]], image=mask.astype('uint16'),
                                               step=2, radius=32)
        self.assertEqual((summary['length_px'], summary['accepted'], strip.shape), (10, 6, (65, 6)))
        self.assertEqual({(s['width_px'], s['edt_px']) for s in sections}, {(5, 6)})
        self.assertEqual((summary['median_px'], summary['iqr_px']), (5, 0))


@unittest.skipIf(QtWidgets is None, 'Qt binding is not installed')
class FiberHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.guide = HelpCenter(language='en')
        self.addCleanup(self.app.processEvents)
        self.addCleanup(self.guide.deleteLater)
        self.addCleanup(self.guide.close)

    def test_context_search_controls_and_limits(self):
        for i, lang in enumerate(('en', 'ru', 'he')):
            with self.subTest(language=lang):
                set_language(lang)
                self.guide.retranslate(lang)
                badge = help_label('fiber_analysis')
                self.addCleanup(badge.deleteLater)
                self.assertEqual(badge.toolTip(), HINT[i])
                self.assertNotEqual(badge.toolTip(), help_text('unknown_key', lang))
                for query in (tr('Fiber…'), tr('Tortuosity'), tr('Confirm and save…'), tr('New axis'),
                              '2×EDT', 'sections.csv'):
                    self.guide.search.setText(query)
                    self.assertIn(('topic', 'fiber_analysis'), self.guide._nav_items, (lang, query))
                self.guide.open_parameter(badge.property('helpKey'))
                self.assertEqual(self.guide._current_topic, 'fiber_analysis')
                rendered = self.guide.browser.toPlainText().translate(dict.fromkeys(map(ord, '\u2066\u2067\u2068\u2069')))
                for label in ('Fiber…', 'Regions…', 'Exact mask', 'New axis', 'Accept axis', 'Discard draft',
                              'Move vertex', 'Insert vertex', 'Delete vertex', 'Fit image', 'Width profile',
                              'Normal width', 'Tortuosity', 'Whole plane', 'Calculate', 'Suggested axis',
                              'Confirm and save…', 'Save graph', 'Open version…', 'Export…'):
                    self.assertIn(tr(label).casefold(), rendered.casefold(), (lang, label))
                step, radius = FIBER_DEFAULTS['step'], FIBER_DEFAULTS['radius']
                for phrase in (
                    (f'Factory settings v{FIBER_DEFAULTS_VERSION}', f'step of {step} px', f'half-width of {radius} px'),
                    (f'настройках версии {FIBER_DEFAULTS_VERSION}', f'шаг равен {step} px', f'полосы — {radius} px'),
                    (f'היצרן בגרסה {FIBER_DEFAULTS_VERSION}', f'המרבי הוא {step}', f'הרצועה היא {radius}'),
                )[i]:
                    self.assertIn(phrase, rendered, (lang, phrase))
                for token in ('2D', '3D', 'Enter', 'Esc', 'Ctrl+Z', 'Backspace',
                              'Home', 'End', 'IQR', '2×EDT', 'Aspect_Ratio', 'Branch_Points', 'Fiji',
                              f'1–{FIBER_DEFAULTS["max_step"]}', f'1–{FIBER_DEFAULTS["max_radius"]}',
                              str(FIBER_DEFAULTS['orientation_bins']), 'multiple_intervals', 'outside_mask', 'strip_edge',
                              'image_edge', 'manual_added', 'clipped', 'manifest.json', 'branches.csv',
                              'sections.csv', 'axis.csv', 'orientation.csv', 'summary.csv', 'strip.tif'):
                    self.assertIn(token, rendered, (lang, token))

    def test_navigation_to_and_from_workflow(self):
        for lang in ('en', 'ru', 'he'):
            self.guide.retranslate(lang)
            for source in ('object_features', 'roi_manager', 'mask_measurements'):
                with self.subTest(language=lang, topic=source):
                    self.guide.open_topic(source)
                    self.assertIn('href="topic:fiber_analysis"', self.guide.browser.toHtml())
                    self.guide._follow_link(QtCore.QUrl('topic:fiber_analysis'))
                    self.assertEqual(self.guide._current_topic, 'fiber_analysis')
                    self.assertIn(f'href="topic:{source}"', self.guide.browser.toHtml())
