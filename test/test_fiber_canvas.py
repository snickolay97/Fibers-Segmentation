"""Exercise the native fibre-axis editor with real Qt events on synthetic data."""

import os
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.default_settings import FIBER_DEFAULTS
from src.desktop.fiber_canvas import FiberCanvas
from src.desktop.i18n import get_language, set_language
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


_LEFT = QtCore.Qt.MouseButton.LeftButton
_KEY = QtCore.Qt.Key
_AXIS = [[4, 16], [25, 16], [53, 16]]


class FiberCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        self.canvas = FiberCanvas()
        self.addCleanup(self.canvas.deleteLater)
        self.addCleanup(self.canvas.close)
        self.canvas.resize(470, 390)
        self.image = np.arange(36 * 118, dtype=np.uint16).reshape(36, 118)[:, ::2]
        self.mask = np.zeros_like(self.image, dtype=bool)
        self.mask[8:25, 3:55] = True
        self.mask[10:12, 15:19] = False
        self.manual = np.zeros_like(self.mask)
        self.manual[8:25, 28:31] = True
        self.graph = dict(
            nodes=[dict(id=i, x=x, y=16, kind='endpoint', degree=1, pixels=[[x, 16]])
                   for i, x in enumerate((4, 53), 1)],
            branches=[dict(id=1, start=1, end=2, points=[[4, 16], [22, 19], [53, 16]])],
            axis=[p.copy() for p in _AXIS],
        )
        self.sections = [
            dict(x=20, y=16, start=[20, 7.5], end=[20, 24.5], reason=''),
            dict(x=29, y=16, start=[29, 7.5], end=[29, 24.5], reason='manual_added'),
            dict(x=17, y=16, start=None, end=None, reason='multiple_intervals'),
        ]
        self.events, self.drafts = [], []
        self.canvas.axis_changed.connect(lambda: self.events.append(self.canvas.points()))
        self.canvas.draft_changed.connect(self.drafts.append)
        self.canvas.set_data(self.image, self.mask, self.graph, self.manual)
        self.canvas.set_sections(self.sections)
        self.canvas.show()
        self.app.processEvents()
        self.view = self.canvas.view
        self.target = self.view.viewport()

    def at(self, x, y):
        return self.view.mapFromScene(QtCore.QPointF(x, y))

    def click(self, x, y):
        QTest.mouseClick(self.target, _LEFT, pos=self.at(x, y))

    def zoom(self, x, y):
        pos = self.at(x, y)
        wheel = QtGui.QWheelEvent(QtCore.QPointF(pos), QtCore.QPointF(self.target.mapToGlobal(pos)),
                                  QtCore.QPoint(), QtCore.QPoint(0, 600), QtCore.Qt.MouseButton.NoButton,
                                  QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.ScrollPhase.ScrollUpdate, False)
        self.app.sendEvent(self.target, wheel)

    def test_native_geometry_and_programmatic_axis_are_independent_of_inputs(self):
        self.assertEqual(self.view.sceneRect(), QtCore.QRectF(-.5, -.5, 59, 36))
        self.assertEqual(self.view.scene().items()[0].sceneBoundingRect(), self.view.sceneRect())
        self.assertEqual(self.canvas._outline.boundingRect(), QtCore.QRectF(2.5, 7.5, 52, 17))
        self.assertEqual(self.canvas._outline.elementCount(), 16)  # The outer rectangle and a hole.
        self.assertEqual(self.canvas._manual.pixelColor(29, 15).alpha(), 185)
        self.assertEqual(self.canvas._manual.pixelColor(31, 15).alpha(), 0)
        self.graph['axis'][0][0] = 99
        self.canvas.points()[0][0] = -1
        self.assertEqual(self.canvas.points(), _AXIS)
        self.canvas.set_axis([[0, 0], [2.25, 3.5], [58, 35]])
        self.assertEqual(self.canvas.points(), [[0, 0], [2.25, 3.5], [58, 35]])
        self.assertFalse(self.canvas._sections)
        self.assertFalse(self.events)
        self.assertFalse(self.drafts)

    def test_drag_commits_once_and_undo_restores_without_reusing_old_results(self):
        before = self.image.copy(), self.mask.copy(), self.manual.copy()
        self.canvas.locate(0, 20, 16)
        self.click(25, 16)
        self.assertFalse(self.events)
        self.assertIsNotNone(self.canvas._marker)
        QTest.mousePress(self.target, _LEFT, pos=self.at(25, 16))
        QTest.mouseMove(self.target, self.at(23, 11))
        self.assertTrue(self.canvas.has_draft())
        self.assertEqual(self.canvas.points(), _AXIS)
        QTest.mouseMove(self.target, self.at(24, 12))
        QTest.mouseRelease(self.target, _LEFT, pos=self.at(24, 12))
        self.assertEqual(self.drafts, [True, False])
        self.assertEqual(self.events, [[[4, 16], [24, 12], [53, 16]]])
        self.assertFalse(self.canvas._sections)
        self.assertIsNone(self.canvas._marker)
        QTest.keyClick(self.view, _KEY.Key_Z, QtCore.Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.events[-1], _AXIS)
        self.assertFalse(self.canvas._sections)
        self.assertFalse(self.canvas.buttons['undo'].isEnabled())
        for source, original in zip((self.image, self.mask, self.manual), before):
            np.testing.assert_array_equal(source, original)

    def test_insert_nearest_segment_delete_and_hide_axis(self):
        self.canvas.buttons['add'].click()
        self.click(32, 18)
        self.assertEqual(self.events, [[[4, 16], [25, 16], [32, 18], [53, 16]]])
        self.click(32, 18)
        self.canvas.buttons['delete'].click()
        self.click(32, 3)
        self.canvas.layers['axis'].click()
        self.click(32, 18)
        self.assertEqual(len(self.events), 1)
        self.canvas.layers['axis'].click()
        self.click(32, 18)
        self.assertEqual(self.events[-1], _AXIS)
        self.canvas.buttons['undo'].click()
        self.assertEqual(self.events[-1][2], [32, 18])

    def test_new_line_cannot_replace_the_previous_axis_before_confirmation(self):
        self.canvas.buttons['new'].click()
        self.click(0, 0)
        self.assertTrue(self.canvas.has_draft())
        self.assertFalse(self.canvas.buttons['finish'].isEnabled())
        self.click(12, 10)
        QTest.keyClick(self.view, _KEY.Key_Backspace)
        self.click(38, 23)
        self.assertEqual(self.canvas.points(), _AXIS)
        self.assertFalse(self.events)
        QTest.keyClick(self.view, _KEY.Key_Escape)
        self.assertFalse(self.canvas.has_draft())
        self.assertEqual(self.canvas._sections, self.sections)
        self.canvas.buttons['new'].click()
        self.click(0, 0)
        self.click(58, 35)
        QTest.keyClick(self.view, _KEY.Key_Return)
        self.assertEqual(self.events, [[[0, 0], [58, 35]]])
        self.assertEqual(self.drafts, [True, False, True, False])
        self.assertEqual(self.canvas.mode, 'move')
        self.canvas.buttons['undo'].click()
        self.assertEqual(self.events[-1], _AXIS)

    def test_double_click_finishes_once_and_unchanged_axis_keeps_results(self):
        self.canvas.buttons['new'].click()
        for point in _AXIS:
            self.click(*point)
        QTest.mouseDClick(self.target, _LEFT, pos=self.at(*_AXIS[-1]))
        self.assertFalse(self.events)
        self.assertEqual(self.canvas._sections, self.sections)
        self.canvas.set_axis([])
        self.canvas.buttons['new'].click()
        self.click(5, 10)
        QTest.mouseDClick(self.target, _LEFT, pos=self.at(21, 12))
        self.assertEqual(self.events, [[[5, 10], [21, 12]]])

    def test_pan_zoom_fit_and_locate_retain_native_pixel_centres(self):
        scale = self.view.transform().m11()
        self.zoom(25, 16)
        self.assertGreater(self.view.transform().m11(), scale)
        self.canvas.buttons['pan'].click()
        previous = self.at(25, 16)
        QTest.mousePress(self.target, _LEFT, pos=previous)
        QTest.mouseMove(self.target, previous + QtCore.QPoint(60, 20))
        QTest.mouseRelease(self.target, _LEFT, pos=previous + QtCore.QPoint(60, 20))
        self.assertGreater(self.at(25, 16).x(), previous.x())
        self.canvas.locate(1, 29.25, 16.125)
        self.assertTrue(self.target.rect().contains(self.at(29.25, 16.125)))
        self.assertEqual(self.canvas._marker, (1, QtCore.QPointF(29.25, 16.125)))
        self.assertFalse(self.events)
        self.canvas.buttons['add'].click()
        self.click(31, 18)
        self.assertEqual(self.events[-1][2], [31, 18])
        self.canvas.buttons['fit'].click()
        self.assertAlmostEqual(self.view.transform().m11(), scale)

    def test_middle_button_pans_during_a_draft_and_undo_removes_only_one_vertex(self):
        self.zoom(25, 16)
        self.canvas.buttons['new'].click()
        self.click(25, 16)
        self.click(29, 17)
        middle = QtCore.Qt.MouseButton.MiddleButton
        origin = self.at(25, 16)
        target = origin + QtCore.QPoint(34, 8)
        QTest.mousePress(self.target, middle, pos=origin)
        QTest.mouseMove(self.target, target)
        QTest.mouseRelease(self.target, middle, pos=target)
        self.assertEqual(self.at(25, 16), target)
        self.canvas.undo()
        self.assertTrue(self.canvas.has_draft())
        self.assertFalse(self.canvas.buttons['finish'].isEnabled())
        self.click(28, 15)
        self.canvas.buttons['finish'].click()
        self.assertEqual(self.events, [[[25, 16], [28, 15]]])

    def test_each_overlay_is_independent_including_sections_without_boundaries(self):
        for check in self.canvas.layers.values():
            check.setChecked(False)
        base = self.target.grab().toImage()
        for name, check in self.canvas.layers.items():
            with self.subTest(name=name):
                check.setChecked(True)
                self.assertNotEqual(base, self.target.grab().toImage())
                check.setChecked(False)
        self.canvas.set_sections(self.sections[2:])
        self.canvas.layers['rejected'].click()
        self.assertNotEqual(base, self.target.grab().toImage())
        self.canvas.layers['rejected'].click()
        self.canvas.locate(0, 17, 16)
        self.assertNotEqual(base, self.target.grab().toImage())
        self.canvas.clear_marker()
        self.assertEqual(base, self.target.grab().toImage())
        self.canvas.locate(0, 17, 16)
        self.canvas.locate(0, -1, 16)
        self.assertEqual(base, self.target.grab().toImage())
        self.assertFalse(self.events)

    def test_fragmented_contour_fallback_retains_exact_boundary_pixels(self):
        mask = np.zeros((500, 500), bool)
        mask[::2, 1::2] = True
        self.canvas.set_data(mask.astype(np.uint8), mask, dict(nodes=[], branches=[], axis=[]))
        self.assertIsInstance(self.canvas._outline, QtGui.QImage)
        self.assertEqual(self.canvas._outline.pixelColor(0, 0).alpha(), 0)
        self.assertGreater(self.canvas._outline.pixelColor(1, 0).alpha(), 0)
        self.assertFalse(self.events)

    def test_switch_crop_resets_draft_history_and_stale_overlays_without_edit_signal(self):
        self.canvas.buttons['delete'].click()
        self.click(4, 16)
        self.canvas.buttons['new'].click()
        self.click(3, 5)
        self.canvas.set_data(np.zeros((4, 7), np.uint8), np.ones((4, 7), bool),
                             dict(nodes=[], branches=[], axis=[]))
        self.assertFalse(self.canvas.has_draft())
        self.assertFalse(self.canvas.buttons['undo'].isEnabled())
        self.assertFalse(self.canvas.layers['manual'].isEnabled())
        self.assertFalse(self.canvas.points())
        self.assertEqual(len(self.events), 1)
        self.canvas.buttons['add'].click()
        self.click(1, 2)
        self.click(3, 2)
        self.assertEqual(self.events[-1], [[1, 2], [3, 2]])

    def test_bad_shapes_nonfinite_points_and_limits_fail_before_replacing_work(self):
        with self.assertRaises(ValueError):
            self.canvas.set_data(self.image, self.mask[1:], self.graph)
        with self.assertRaises(ValueError):
            self.canvas.set_data(self.image.astype(float), self.mask, self.graph)
        for axis in ([[np.nan, 0]], [[59, 35]], [[0, 0]] * (1 + FIBER_DEFAULTS['max_vertices'])):
            with self.assertRaises(ValueError):
                self.canvas.set_axis(axis)
        with self.assertRaises(ValueError):
            self.canvas.set_sections([self.sections[0]] * (1 + FIBER_DEFAULTS['max_sections']))
        self.assertEqual(self.canvas.points(), _AXIS)
        self.assertEqual(self.canvas._sections, self.sections)
        self.assertFalse(self.events)

    def test_three_languages_fit_and_never_mirror_the_scientific_image(self):
        for language, title in [('en', 'New axis'), ('ru', 'Новая ось'), ('he', 'ציר חדש')]:
            set_language(language)
            other = FiberCanvas()
            self.addCleanup(other.deleteLater)
            if language == 'he':
                other.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft)
            other.set_data(self.image, self.mask, self.graph)
            other.resize(470, 390)
            other.show()
            self.app.processEvents()
            self.assertEqual(other.property('helpKey'), 'fiber_analysis')
            self.assertEqual(other.buttons['new'].accessibleName(), title)
            self.assertLessEqual(other.minimumSizeHint().width(), 470)
            self.assertLess(other.view.mapFromScene(0, 0).x(), other.view.mapFromScene(58, 0).x())
            other.close()
