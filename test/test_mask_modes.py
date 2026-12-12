"""Object mode switches retain the canvas and isolate mask editing commands."""

import os
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.segmentation_review import SegmentationReview

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


def _objects():
    """Two distinct synthetic masks on one native grid, with non-adjacent IDs."""
    return [dict(row=dict(Object_ID=str(ident), Area='100'), origin=(x, 25),
                 entry={'tile_shape': [80, 120]}, mask=np.ones((10, 10), bool),
                 manual_added=np.full((10, 10), ident == 10, bool))
            for ident, x in [(1, 10), (10, 60)]]


class MaskModesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def review(self, language='en'):
        self.addCleanup(set_language, get_language())
        set_language(language)
        review = SegmentationReview()
        self.addCleanup(self._dispose, review)
        review.install_object_panels(QtWidgets.QWidget(), QtWidgets.QWidget())
        review.resize(900, 555)
        review.show()
        review.dataset = {'id': 'sample', 'measurement_signature': 'first'}
        review.record = {'filename': 'example_0001.png', 'id': 1}
        review._current = review._native = review._can_undo = True
        image = QtGui.QImage(120, 80, QtGui.QImage.Format.Format_Grayscale8)
        image.fill(25)
        review.objects_view.set_image_frame(image, 'Example')
        self.app.processEvents()
        return review

    def _dispose(self, review):
        review.close()
        review.deleteLater()
        self.app.processEvents()

    def test_mode_change_keeps_zoom_and_object_and_disables_mask_shortcuts(self):
        review = self.review()
        review._ready(review._token, _objects(), '')
        review.select_ids([10])
        self.app.processEvents()
        canvas = review.objects_view
        canvas.zoom(2)
        self.app.processEvents()  # Let the zoomed viewport expose scroll bars.
        frame = canvas._pixmap_item
        scale = canvas.view.transform().m11()
        before = canvas.view.viewport().size()
        undo = []
        review.undo_requested.connect(undo.append)
        self.assertTrue(review.undo_button.isEnabled())
        for mode in (1, 2):
            review.set_object_mode(mode)
            self.app.processEvents()
            self.assertIs(canvas._pixmap_item, frame)
            self.assertEqual(canvas.view.viewport().size(), before)
            self.assertAlmostEqual(canvas.view.transform().m11(), scale)
            self.assertEqual(review.object_panels.currentIndex(), mode)
            for button in (review.correct_button, review.merge_button, review.undo_button,
                           review.batch_edit_button, review.delete_button, review.draw_button,
                           review.add_button, review.select_all_button, review.clear_button):
                self.assertFalse(button.isEnabled(), button.text())
            review.undo_button.click()
            review.select_all_masks()
            for key in (QtCore.Qt.Key.Key_A, QtCore.Qt.Key.Key_Z):
                QTest.keyClick(canvas.view, key, QtCore.Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(undo, [])
            self.assertEqual(review.selected_ids(), [10])
        review.set_object_mode(0)
        self.assertTrue(review.correct_button.isEnabled())
        self.assertTrue(review.undo_button.isEnabled())
        review.undo_button.click()
        self.assertEqual(undo, ['first'])

    def test_click_selects_one_exact_object_and_keeps_mask_mode_multiselect(self):
        review = self.review()
        review._ready(review._token, _objects(), '')
        picks = []
        review.object_picked.connect(lambda *args: picks.append(args))
        review.objects_view.clicked.emit(15, 28)
        review.objects_view.clicked.emit(65, 28)
        self.assertEqual(review.selected_ids(), [1, 10])
        self.assertEqual(picks, [])
        self.assertTrue(review.merge_button.isEnabled())
        review.set_object_mode(1)
        self.assertEqual(review.selected_ids(), [])
        for mode, x, ident in [(1, 65, 10), (2, 15, 1)]:
            review.set_object_mode(mode)
            review.objects_view.clicked.emit(x, 28)
            review.objects_view.clicked.emit(55, 28)
            self.assertEqual(review.selected_ids(), [ident])
            self.assertEqual(picks[-1], ('example_0001', ident))
        self.assertEqual(len(picks), 2)
        review.set_busy(True)
        review.objects_view.clicked.emit(65, 28)
        self.assertEqual(review.selected_ids(), [1])
        self.assertEqual(len(picks), 2)

    def test_pending_selection_and_stale_callbacks(self):
        review = self.review()
        events = []
        review.tile_changing.connect(lambda: events.append(('changing', review.selected_ids())))
        review.masks_ready.connect(lambda: events.append(('ready', review.selected_ids())))
        review.set_object_mode(2)
        review.select_ids(['10'])
        token = review._token
        review._ready(token - 1, _objects(), '')
        self.assertEqual(events, [])
        review._ready(token, _objects(), '')
        self.assertEqual(events, [('ready', [10])])
        review.set_context(None, [], [], False)
        review._ready(token, _objects(), '')
        self.assertEqual(events[-2:], [('changing', []), ('ready', [])])
        self.assertEqual(review.selected_ids(), [])
        self.assertFalse(review._objects)

    def test_class_colors_follow_manual_labels_without_altering_masks_or_selection(self):
        review = self.review()
        masks = _objects()
        masks[0]['row'].update(Class_ID=0, Class_Name='Particle')
        masks[1]['row'].update(Manual_Class='fiber')
        review._ready(review._token, masks, '')
        review.select_ids([1])
        review.set_object_mode(1)
        frame = review.objects_view._pixmap_item
        self.assertFalse(review.class_legend.isVisible())
        review.class_colors.click()
        self.assertTrue(review.class_legend.isVisible())
        keys = review.class_legend.findChildren(QtWidgets.QLabel)
        self.assertEqual([key.text() for key in keys], ['1', '2', '3', '4', '5', '6', '–'])
        self.assertEqual(keys[1].toolTip(), 'Fiber')

        def swatch(index):
            return review.list.item(index).icon().pixmap(10, 10).toImage().pixelColor(5, 5)

        # The detector class is unrelated to the manual target.
        self.assertEqual(swatch(0), QtGui.QColor('#aab2c2'))
        self.assertIn(swatch(1).name(), keys[1].styleSheet())
        self.assertNotEqual(swatch(0), swatch(1))
        masks[0]['row']['Manual_Class'] = 'particle'
        review.refresh_class_colors()
        self.assertIn(swatch(0).name(), keys[0].styleSheet())
        self.assertNotEqual(swatch(0), swatch(1))
        fill = review._items[0].pixmap().toImage().pixelColor(5, 5)
        np.testing.assert_allclose(fill.getRgb()[:3], swatch(0).getRgb()[:3], atol=1)
        masks[0]['row']['Manual_Class'] = ''
        review.refresh_class_colors()
        self.assertEqual(swatch(0), QtGui.QColor('#aab2c2'))
        review.class_colors.click()
        self.assertEqual(swatch(0), QtGui.QColor(review.PALETTE[1]))
        self.assertEqual(review.selected_ids(), [1])
        self.assertIs(review.objects_view._pixmap_item, frame)
        for obj in masks:
            self.assertTrue(obj['mask'].all())

    def test_action_captions_and_legend_are_localized(self):
        for language, empty, single, multiple in [
                ('en', 'Go to gallery', 'Assign a class to #10', 'Review selected (2)'),
                ('ru', 'К галерее', 'Назначить класс объекту № 10', 'Проверить выбранные (2)'),
                ('he', 'מעבר לגלריה', 'שיוך מחלקה לעצם מס׳ 10', 'בדיקת הנבחרים (2)')]:
            with self.subTest(language=language):
                review = self.review(language)
                review._ready(review._token, _objects(), '')
                self.assertTrue(review.legend.isVisible())
                self.assertEqual(review.label_button.accessibleName(), empty)
                review.select_ids([10])
                self.assertEqual(review.label_button.accessibleName(), single)
                self.assertIn('10', review.status.text())
                review.select_ids([1, 10])
                self.assertEqual(review.label_button.accessibleName(), multiple)
                self.assertIn('2', review.status.text())
                review.tabs.setCurrentIndex(0)
                self.assertTrue(review.legend.isHidden())
                review.tabs.setCurrentWidget(review.comparison)
                self.assertTrue(review.legend.isVisible())
                self.assertNotEqual(review.merge_button.toolTip(), review.undo_button.toolTip())
                self.assertNotEqual(review.batch_edit_button.toolTip(), review.correct_button.toolTip())
                self.assertTrue(review.legend.accessibleName())
                self.assertGreater(review.tabs.width(), review.object_panels.width())
