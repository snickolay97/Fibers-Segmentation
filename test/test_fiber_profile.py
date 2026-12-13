"""Check the width plot and the reverse mapping from a straightened image."""
import os
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.fiber_profile import FiberProfile, reason_text
from src.desktop.i18n import get_language, set_language
from src.desktop.qt import QtCore, QtGui, QtWidgets
from src.fiber_sections import analyze_axis


def _section(i, distance_um=None, reason=''):
    return dict(distance_px=float(i), distance_um=distance_um, x=i+3.25, y=8.5, nx=-.6, ny=.8,
                width_px=5., width_um=1.25 if distance_um is not None else None, edt_px=6.,
                edt_um=1.35 if distance_um is not None else None, reason=reason, start=None, end=None)


def _click(widget, rect, x, y):
    point = QtCore.QPointF(rect.left()+x*rect.width(), rect.top()+y*rect.height())
    left = QtCore.Qt.MouseButton.LeftButton
    widget.mousePressEvent(QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonPress, point, point,
                                            left, left, QtCore.Qt.KeyboardModifier.NoModifier))


def _key(widget, key):
    widget.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, QtCore.Qt.KeyboardModifier.NoModifier))


class FiberProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        self.sections = [_section(i, d) for i, d in enumerate((0., .2, 1.))]
        self.strip = np.arange(15, dtype=float).reshape(5, 3)

    def widget(self):
        view = FiberProfile()
        self.addCleanup(view.deleteLater)
        self.addCleanup(view.close)
        view.resize(460, 360)
        view.show()
        self.app.processEvents()
        self.events = []
        view.located.connect(lambda *args: self.events.append(args))
        return view

    def test_calibration_switches_both_axes_and_nearest_section(self):
        view = self.widget()
        view.set_results(self.sections, self.strip)
        self.assertFalse(self.events)
        self.assertEqual([v[0] for v, _ in view.curves], [5., 6.])
        _click(view, view.plot_rect(), .19, .5)
        self.assertEqual(self.events[-1], (0, 3.25, 8.5))
        view.microns.click()
        self.assertEqual([v[0] for v, _ in view.curves], [1.25, 1.35])
        _click(view, view.plot_rect(), .19, .5)
        self.assertEqual(self.events[-1], (1, 4.25, 8.5))
        view.normal.click()
        self.assertEqual([v[0] for v, _ in view.curves], [1.35])
        view.normal.click()
        view.edt.click()
        self.assertEqual([v[0] for v, _ in view.curves], [1.25])
        view.set_results([_section(i) for i in range(3)], self.strip)
        self.assertFalse(view.microns.isEnabled())
        self.assertEqual(view.unit, 'px')
        self.assertEqual(view.xmax, 2.)

    def test_strip_selects_exact_sample_and_keyboard_traverses_normal(self):
        view = self.widget()
        view.set_results(self.sections, self.strip)
        self.app.processEvents()
        rect, _ = view._strip_view()
        self.assertAlmostEqual(rect.width()/rect.height(), 3./5)
        _click(view, rect, .5, .9)
        self.assertEqual(self.events[-1], (1, 4.25-1.2, 8.5+1.6))
        self.assertIn('13 DN', view.status.text())
        _key(view, QtCore.Qt.Key.Key_Up)
        _key(view, QtCore.Qt.Key.Key_Right)
        self.assertEqual(self.events[-1], (2, 5.25-.6, 8.5+.8))
        _click(view, view.plot_rect(), 1., .5)
        self.assertEqual(self.events[-1], (2, 5.25, 8.5))
        self.assertEqual(view.row, view.radius)

    def test_anisotropic_horizontal_band_uses_native_values_and_sample_spacing(self):
        mask = np.zeros((15, 25), bool)
        mask[5:10, 2:23] = True
        y, x = np.indices(mask.shape)
        image = (500*y+x).astype(np.uint16)
        _, sections, strip = analyze_axis(mask, [[5, 7], [20, 7]], image=image,
                                          pixel_size_xy_um=(.5, .25), step=3, radius=4)
        view = self.widget()
        view.set_results(sections, strip)
        self.app.processEvents()
        self.assertEqual([v[2] for v, _ in view.curves], [5., 6.])
        view.microns.click()
        self.assertEqual([v[2] for v, _ in view.curves], [1.25, 1.5])
        self.assertEqual(view.xmax, 7.5)
        rect, _ = view._strip_view()
        self.assertAlmostEqual(rect.width()/rect.height(), 6*3/9)
        _click(view, rect, 2.5/6, 6.5/9)
        self.assertEqual(self.events[-1], (2, 11., 9.))
        self.assertEqual(strip[6, 2], image[9, 11])
        self.assertIn('4511 DN', view.status.text())

    def test_unavailable_strip_pixels_are_not_zero_and_do_not_emit_locations(self):
        view = self.widget()
        unavailable = []
        view.location_unavailable.connect(lambda: unavailable.append(view.index))
        self.strip[0, 1] = np.nan
        self.strip[0, 2] = 65535.
        before = self.strip.copy()
        self.strip.flags.writeable = False
        view.set_results(self.sections, self.strip)
        self.app.processEvents()
        rect, _ = view._strip_view()
        _click(view, rect, .5, .1)
        self.assertFalse(self.events)
        self.assertEqual(unavailable, [1])
        self.assertIn('Outside image', view.status.text())
        self.assertNotEqual(view._image.pixel(0, 0), view._image.pixel(1, 0))
        _key(view, QtCore.Qt.Key.Key_Left)
        self.assertEqual(self.events[-1], (0, 3.25+1.2, 8.5-1.6))
        self.assertIn('0 DN', view.status.text())
        _key(view, QtCore.Qt.Key.Key_End)
        self.assertIn('65535 DN', view.status.text())
        np.testing.assert_array_equal(self.strip, before)

    def test_rejections_appear_as_gaps_in_both_series_in_all_languages(self):
        reasons = ['', 'outside_mask', 'multiple_intervals', 'strip_edge', 'image_edge', 'manual_added', 'clipped']
        english = [reason_text(r) for r in reasons]
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language):
                set_language(language)
                view = self.widget()
                if language == 'he':
                    view.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft)
                self.assertEqual(view.property('helpKey'), 'fiber_analysis')
                sections = [_section(i, reason=r) for i, r in enumerate(reasons)]
                view.set_results(sections, np.ones((7, len(reasons))))
                for values, _ in view.curves:
                    self.assertTrue(np.isnan(values[1:]).all())
                for i, reason in enumerate(reasons):
                    if i:
                        _key(view, QtCore.Qt.Key.Key_Right)
                    self.assertIn(reason_text(reason), view.status.text())
                    if language != 'en':
                        self.assertNotEqual(reason_text(reason), english[i])
                self.assertFalse(view.grab().isNull())
                self.assertEqual(view.width(), 460)

    def test_thin_strip_window_tracks_keyboard_and_clear_discards_results(self):
        view = self.widget()
        n = 3000
        view.set_results([_section(i) for i in range(n)], np.ones((5, n)))
        self.app.processEvents()
        first_layer = view._layer
        _key(view, QtCore.Qt.Key.Key_End)
        self.assertFalse(view.grab().isNull())
        self.assertIs(view._layer, first_layer)
        rect, source = view._strip_view()
        self.assertGreater(source.left(), 0)
        self.assertEqual(source.right(), n)
        _click(view, rect, 1., .5)
        self.assertEqual(self.events[-1], (n-1, n-1+3.25, 8.5))
        _key(view, QtCore.Qt.Key.Key_Home)
        self.assertEqual(view._strip_view()[1].left(), 0)
        view.clear()
        self.events.clear()
        _key(view, QtCore.Qt.Key.Key_End)
        _click(view, rect, .5, .5)
        self.assertFalse(self.events)
        self.assertIsNone(view.strip)
        self.assertFalse(view.status.text())

    def test_all_rejected_and_invalid_shapes(self):
        view = self.widget()
        for bad in (np.ones((4, 3)), np.ones((5, 4)), np.ones(3)):
            with self.assertRaises(ValueError):
                view.set_results(self.sections, bad)
        view.set_results([_section(i, reason='image_edge') for i in range(3)], np.full((5, 3), np.nan))
        self.assertFalse(view.has_widths)
        self.assertFalse(view.grab().isNull())
        self.assertIn(reason_text('image_edge'), view.status.text())
        view.set_results([], None)
        self.assertFalse(view.sections)


if __name__ == '__main__':
    unittest.main()
