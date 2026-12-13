"""Exercise source-grid ROI drawing through real Qt pointer and keyboard events."""
import os
from pathlib import Path
import tempfile
from threading import Event, get_ident
import time
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import roi_canvas
from src.desktop.file_revision import file_revision
from src.desktop.i18n import get_language, set_language
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.roi_canvas import RoiCanvas
from src.desktop.widgets import image_pool
from src.image_io import read_tiff_region

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


_LEFT = QtCore.Qt.MouseButton.LeftButton
_KEY = QtCore.Qt.Key


class RoiCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        self.canvas = RoiCanvas()
        self.addCleanup(self.canvas.deleteLater)
        self.addCleanup(self.canvas.close)
        self.canvas.resize(560, 450)
        # Deliberately nonuniform preview scaling with odd strides.
        self.canvas.set_image(np.zeros((8, 19), np.uint8)[:, ::2], (36, 65))
        self.canvas.show()
        self.app.processEvents()
        self.view = self.canvas.view
        self.target = self.view.viewport()
        self.events = []
        self.canvas.created.connect(self.events.append)

    def at(self, x, y, offset=.5):
        return self.view.mapFromScene(QtCore.QPointF(x + offset, y + offset))

    def click(self, x, y, offset=.5):
        QTest.mouseClick(self.target, _LEFT, pos=self.at(x, y, offset))

    def drag(self, a, b):
        QTest.mousePress(self.target, _LEFT, pos=a)
        QTest.mouseMove(self.target, b)
        QTest.mouseRelease(self.target, _LEFT, pos=b)

    def zoom(self, anchor, delta):
        wheel = QtGui.QWheelEvent(QtCore.QPointF(anchor), QtCore.QPointF(self.target.mapToGlobal(anchor)),
                                  QtCore.QPoint(), QtCore.QPoint(0, delta), QtCore.Qt.MouseButton.NoButton,
                                  QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.ScrollPhase.ScrollUpdate, False)
        self.app.sendEvent(self.target, wheel)

    def test_centres_and_half_open_edges_are_independent_of_preview_dimensions(self):
        self.assertEqual(self.view.sceneRect(), QtCore.QRectF(0, 0, 65, 36))
        self.assertEqual(self.view.scene().items()[0].sceneBoundingRect(), self.view.sceneRect())
        self.canvas.buttons['point'].click()
        self.click(64, 35)
        self.assertEqual(self.events.pop(), dict(kind='point', points=[[64, 35]]))
        for kind, expected in [('line', [[64, 35], [0, 0]]), ('rectangle', [[0, 0], [65, 36]]),
                               ('oval', [[0, 0], [65, 36]])]:
            with self.subTest(kind=kind):
                self.canvas.buttons[kind].click()
                self.drag(self.at(64, 35), self.at(0, 0))
                self.assertEqual(self.events.pop(), dict(kind=kind, points=expected))
                self.assertFalse(self.canvas.buttons['reset'].isEnabled())
        self.canvas.buttons['rectangle'].click()
        self.click(12, 10)
        self.assertEqual(self.events.pop()['points'], [[12, 10], [13, 11]])
        self.canvas.buttons['line'].click()
        self.click(6, 12)
        self.assertFalse(self.events)

    def test_outside_start_is_ignored_and_drag_end_is_clipped_to_the_source(self):
        self.canvas.set_mode('rectangle')
        self.drag(QtCore.QPoint(5, 1), self.at(20, 25))
        self.assertFalse(self.events)
        self.drag(self.at(3, 6), QtCore.QPoint(self.target.width() - 1, self.target.height() - 1))
        self.assertEqual(self.events.pop()['points'], [[3, 6], [65, 36]])

    def test_polyline_keyboard_double_click_and_toolbar(self):
        self.canvas.buttons['polyline'].click()
        self.click(2, 3)
        self.assertFalse(self.canvas.buttons['finish'].isEnabled())
        self.click(8, 9)
        QTest.keyClick(self.view, _KEY.Key_Backspace)
        self.click(20, 15)
        self.canvas.buttons['undo'].click()
        self.click(28, 26)
        QTest.keyClick(self.view, _KEY.Key_Return)
        self.assertEqual(self.events.pop(), dict(kind='polyline', points=[[2, 3], [28, 26]]))
        self.click(1, 2)
        self.click(10, 21)
        QTest.mouseDClick(self.target, _LEFT, pos=self.at(10, 21))
        self.assertEqual(self.events, [dict(kind='polyline', points=[[1, 2], [10, 21]])])
        self.click(20, 21)
        self.click(12, 13)
        QTest.keyClick(self.view, _KEY.Key_Escape)
        self.assertEqual(len(self.events), 1)
        self.assertFalse(self.canvas.buttons['finish'].isEnabled())

    def test_polygon_snaps_to_corners_and_closes_implicitly(self):
        self.canvas.buttons['polygon'].click()
        for x, y in [(0, 0), (65, 0), (65, 36), (0, 0)]:
            self.click(x, y, 0)
        self.canvas.buttons['finish'].click()
        self.assertEqual(self.events, [dict(kind='polygon', points=[[0, 0], [65, 0], [65, 36]])])
        self.click(12, 20)
        self.canvas.buttons['reset'].click()
        self.assertFalse(self.canvas.buttons['undo'].isEnabled())
        self.click(12, 20)
        self.canvas.buttons['pan'].click()
        self.assertFalse(self.canvas.buttons['reset'].isEnabled())

    def test_zoom_pan_and_fit_leave_pixel_selection_unchanged(self):
        scale = self.view.transform().m11()
        anchor = self.at(33, 16)
        self.zoom(anchor, 480)
        self.assertGreater(self.view.transform().m11(), scale)
        self.assertLessEqual((self.at(33, 16) - anchor).manhattanLength(), 2)
        self.drag(anchor, anchor + QtCore.QPoint(52, -10))
        self.assertGreater((self.at(33, 16) - anchor).manhattanLength(), 35)
        self.canvas.buttons['point'].click()
        self.click(33, 16)
        self.canvas.buttons['fit'].click()
        self.assertAlmostEqual(self.view.transform().m11(), scale)
        self.click(33, 16)
        self.assertEqual(self.events, [dict(kind='point', points=[[33, 16]])] * 2)

    def test_overlay_coordinates_color_holes_and_image_replacement(self):
        mask = np.array([[True, False, True], [True, False, False]], bool)
        original = mask.copy()
        rois = [dict(id='m', kind='mask', origin=[5, 15], mask=mask, name='Mask'),
                dict(id='p', kind='point', points=[[3, 5]], name='Point', color='#aa4411'),
                dict(id='e', kind='rectangle', points=[[1, 2], [5, 9]], name='Rect'),
                dict(id='l', kind='line', points=[[0, 0], [5, 8]], name='Line'),
                dict(id='h', kind='oval', points=[[0, 0], [5, 8]], visible=False, name='Hidden')]
        self.canvas.set_rois(rois, {'m'})
        items = {item.toolTip(): item for item in self.view.scene().items() if item.toolTip()}
        self.assertEqual(set(items), {'Mask', 'Point', 'Rect', 'Line'})
        self.assertEqual(items['Point'].pos(), QtCore.QPointF(3.5, 5.5))
        self.assertEqual(items['Point'].pen().color().name(), '#aa4411')
        self.assertEqual(items['Line'].path().boundingRect(), QtCore.QRectF(.5, .5, 5, 8))
        self.assertEqual(items['Rect'].path().boundingRect(), QtCore.QRectF(1, 2, 4, 7))
        self.assertEqual(items['Mask'].sceneBoundingRect(), QtCore.QRectF(5, 15, 3, 2))
        self.assertEqual(items['Mask'].image.pixelColor(1, 0).alpha(), 0)
        self.assertGreater(items['Mask'].image.pixelColor(0, 0).alpha(), 0)
        self.assertGreater(items['Mask'].zValue(), items['Line'].zValue())
        self.canvas.set_rois(rois, {'p'})
        self.assertEqual(len(self.view.scene().items()), 5)
        point = next(item for item in self.view.scene().items() if item.toolTip() == 'Point')
        self.assertNotEqual(point.pen().color().name(), '#aa4411')
        self.canvas.set_mode('polygon')
        self.click(8, 9)
        self.canvas.set_image(np.ones((6, 11), np.uint8), (12, 22))
        self.assertEqual(len(self.view.scene().items()), 1)
        self.assertFalse(self.canvas.buttons['undo'].isEnabled())
        np.testing.assert_array_equal(mask, original)

    def test_toolbar_translations_and_layout_direction_do_not_mirror_the_grid(self):
        for language, title in [('en', 'Rectangle'), ('ru', 'Прямоугольник'), ('he', 'מלבן')]:
            with self.subTest(language=language):
                set_language(language)
                canvas = RoiCanvas()
                self.addCleanup(canvas.deleteLater)
                self.addCleanup(canvas.close)
                if language == 'he':
                    canvas.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft)
                canvas.resize(560, 450)
                canvas.set_image(np.zeros((4, 9), np.uint8), (400, 900))
                canvas.show()
                self.app.processEvents()
                self.assertEqual(canvas.buttons['rectangle'].accessibleName(), title)
                self.assertTrue(all(not b.icon().isNull() for b in canvas.buttons.values()))
                self.assertLessEqual(canvas.width(), 560)
                self.assertLess(canvas.view.mapFromScene(1., 1.).x(), canvas.view.mapFromScene(899., 1.).x())

    def source(self, raw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(image_pool().waitForDone, 5000)
        self.addCleanup(self.canvas.hide)
        path = Path(tmp.name) / 'image.tif'
        tifffile.imwrite(path, raw, photometric='minisblack',
                         metadata={'axes': 'CYX' if raw.ndim == 3 else 'YX'})
        self.canvas.set_image(np.zeros((10, 15), np.uint8), raw.shape[-2:])
        return path

    def wait(self, condition):
        deadline = time.monotonic() + 5
        while not condition():
            self.assertLess(time.monotonic(), deadline, self.canvas.overview.text())
            QTest.qWait(10)

    def test_native_patch_at_zoom_uses_original_channel_and_overview_contrast(self):
        raw = np.zeros((2, 720, 1280), np.uint16)
        raw[1] = np.resize(np.array([0, 1000, 1250, 1500, 2000, 65535], np.uint16), raw.shape[1:])
        path = self.source(raw)
        self.canvas.set_source(path, 1, 0, 1000, 2000, file_revision(path))
        self.canvas.set_rois([dict(id='dot', kind='point', points=[[640, 360]])], {'dot'})
        self.assertIn('Reduced preview', self.canvas.overview.text())
        self.zoom(self.at(640, 360), 600)
        self.wait(lambda: self.canvas._patch is not None)
        self.assertIn('Source pixels', self.canvas.overview.text())
        x, y, right, bottom = self.canvas._patch_bounds
        self.assertGreater(x, 0)
        self.assertGreater(y, 0)
        item = self.canvas._patch
        self.assertEqual(item.sceneBoundingRect(), QtCore.QRectF(x, y, right - x, bottom - y))
        self.assertLess(item.zValue(), self.canvas._overlays[0].zValue())
        image = item.pixmap().toImage()
        for i in range(6):
            value = float(raw[1, y, x + i])
            self.assertEqual(image.pixelColor(i, 0).red(), round(max(0., min(255., (value - 1000) * .255))))
        self.canvas.set_mode('point')
        self.click(640, 360)
        self.assertEqual(self.events, [dict(kind='point', points=[[640, 360]])])
        self.canvas.set_mode('pan')
        start = self.at(640, 360)
        self.drag(start, start - QtCore.QPoint(160, 0))
        self.wait(lambda: self.canvas._patch is not None and self.canvas._patch_bounds[0] > x)
        self.assertTrue(self.canvas._covers(self.canvas._patch_bounds, self.canvas._visible()))
        self.canvas.buttons['fit'].click()
        self.assertIsNone(self.canvas._patch)
        self.assertIn('Reduced preview', self.canvas.overview.text())

    def test_native_read_superseded_by_new_channel_never_repaints_current_view(self):
        raw = np.zeros((2, 100, 150), np.uint8)
        raw[0].fill(55)
        raw[1].fill(177)
        path = self.source(raw)
        entered, resume = Event(), Event()
        calls = []

        def delayed(path, channel, plane, bounds):
            calls.append((channel, get_ident()))
            if channel == 0:
                entered.set()
                resume.wait(4)
            return read_tiff_region(path, channel, plane, bounds)

        with patch.object(roi_canvas, 'read_tiff_region', side_effect=delayed):
            self.canvas.set_source(path, 0, 0, 55, 55)
            try:
                self.wait(entered.is_set)
                self.canvas.set_image(np.zeros((10, 15), np.uint8), (100, 150))
                self.canvas.set_source(path, 1, 0, 177, 177)
            finally:
                resume.set()
            self.wait(lambda: self.canvas._patch is not None)
        self.assertEqual([c for c, _ in calls], [0, 1])
        self.assertTrue(all(thread != get_ident() for _, thread in calls))
        self.assertEqual(self.canvas._patch.pixmap().toImage().pixelColor(0, 0).red(), 177)

    def test_replaced_or_incompatible_tiff_cannot_cover_the_overview(self):
        path = self.source(np.ones((100, 150), np.uint16))
        revision = file_revision(path)

        def changed(*args):
            raw = read_tiff_region(*args)
            stat = path.stat()
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
            return raw

        with patch.object(roi_canvas, 'read_tiff_region', side_effect=changed):
            self.canvas.set_source(path, 0, 0, 0, 255)
            self.wait(lambda: 'TIFF changed' in self.canvas.overview.text())
        self.assertIsNone(self.canvas._patch)
        with patch.object(roi_canvas, 'read_tiff_region') as read:
            self.canvas.set_source(path, 0, 0, 0, 255, revision)
            self.wait(lambda: 'TIFF changed' in self.canvas.overview.text())
            self.canvas.set_image(np.zeros((10, 15), np.uint8), (100, 149))
            self.canvas.set_source(path, 0, 0, 0, 255)
            self.wait(lambda: 'TIFF changed' in self.canvas.overview.text())
            read.assert_not_called()

    def test_detail_limits_show_reduced_preview_without_changing_coordinates(self):
        path = self.source(np.zeros((100, 150), np.uint8))
        with patch.object(roi_canvas, 'TIFF_VIEW_DEFAULTS', {'region_pixels': 10}), \
                patch.object(roi_canvas, 'read_tiff_region') as read:
            self.canvas.set_source(path, 0, 0, 0, 255)
            self.wait(lambda: 'zoom in further' in self.canvas.overview.text())
            read.assert_not_called()
        with patch.object(roi_canvas, 'read_tiff_region', side_effect=BufferError):
            self.canvas.set_source(path, 0, 0, 0, 255)
            self.wait(lambda: '64 MiB' in self.canvas.overview.text())
        self.assertIsNone(self.canvas._patch)
        self.assertIn('Reduced preview', self.canvas.overview.text())
        self.canvas.set_mode('point')
        self.click(75, 42)
        self.assertEqual(self.events[0]['points'], [[75, 42]])

    def test_closing_mid_read_invalidates_the_pending_detail(self):
        path = self.source(np.ones((100, 150), np.uint8))
        started, resume = Event(), Event()

        def blocked(*args):
            started.set()
            resume.wait(4)
            return read_tiff_region(*args)

        with patch.object(roi_canvas, 'read_tiff_region', side_effect=blocked):
            self.canvas.set_source(path, 0, 0, 0, 255)
            try:
                self.wait(started.is_set)
                token = self.canvas._pending[0]
                self.canvas.close()
                self.assertTrue(token.is_set())
            finally:
                resume.set()
            self.assertTrue(image_pool().waitForDone(5000))
            self.app.processEvents()
        self.assertIsNone(self.canvas._patch)
