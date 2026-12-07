import os
import unittest

import numpy as np


class WallReviewNumberTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from src.desktop.qt import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_number_stays_on_owned_pixels_and_readable_at_different_zooms(self):
        from src.desktop.qt import QtCore, QtWidgets
        from src.desktop.wall_review import _add_exclusion_overlay, _add_tile_number
        from src.desktop.widgets import ImageViewer

        viewer = ImageViewer()
        self.addCleanup(viewer.close)
        mask = np.zeros((50, 70), dtype=bool)
        mask[5:25, 4:24] = True
        mask[20:24, 20:65] = True
        preview = (80, 90, mask)
        overlay = _add_exclusion_overlay(viewer, preview)
        _add_tile_number(viewer, preview, 137)
        label, = [item for item in viewer.scene.items() if isinstance(item, QtWidgets.QGraphicsSimpleTextItem)]
        self.assertEqual(label.text(), '137')
        center = label.boundingRect().center()
        label_sizes = []
        for scale in (0.4, 3.0):
            viewer.view.resetTransform()
            viewer.view.scale(scale, scale)
            view_transform = viewer.view.viewportTransform()
            label_transform = label.deviceTransform(view_transform)
            label_sizes.append(label_transform.mapRect(label.boundingRect()).size())
            scene_center = view_transform.inverted()[0].map(label_transform.map(center))
            owned_pixel = overlay.mapFromScene(scene_center)
            self.assertTrue(mask[int(owned_pixel.y()), int(owned_pixel.x())])
        self.assertEqual(label_sizes[0], label_sizes[1])
        self.assertEqual(label.acceptedMouseButtons(), QtCore.Qt.MouseButton.NoButton)
        viewer.polygon._restore(([scene_center, scene_center + QtCore.QPointF(20, 0)], False))
        front_to_back = viewer.scene.items()
        for contour_item in (viewer.polygon._outline, *viewer.polygon._vertices):
            self.assertLess(front_to_back.index(label), front_to_back.index(contour_item))
            self.assertLess(front_to_back.index(contour_item), front_to_back.index(overlay))
