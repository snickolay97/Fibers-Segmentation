"""Synthetic native masks for manual two-marker separation."""
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.desktop.segmentation_split import split_by_markers


class MarkerSplitTests(unittest.TestCase):
    def assert_partition(self, mask, points):
        original = mask.copy()
        children, geometry = split_by_markers(mask, points)
        np.testing.assert_array_equal(mask, original)
        self.assertEqual(geometry["markers_xy"], [list(p) for p in points])
        self.assertEqual(geometry["connectivity"], 8)
        self.assertFalse(geometry["watershed_line"])
        self.assertEqual(geometry["method"], "marker_watershed")
        self.assertNotIn("line_xy", geometry)
        a, b = children
        self.assertFalse((a & b).any())
        np.testing.assert_array_equal(a | b, original)
        for child, (x, y) in zip(children, points):
            self.assertTrue(child[y, x])
            self.assertEqual(child.dtype, np.bool_)
            self.assertEqual(cv2.connectedComponents(child.astype("uint8"), connectivity=8)[0], 2)
        return children

    def test_touching_discs_keep_holes_and_each_marker_owns_its_lobe(self):
        y, x = np.indices((51, 80))
        left = (x-22)**2 + (y-25)**2 <= 12**2
        right = (x-46)**2 + (y-25)**2 <= 12**2
        left[20:22, 18:20] = False
        mask = left | right
        points = [(22, 25), (46, 25)]
        a, b = self.assert_partition(mask, points)
        self.assertTrue(a[left & ~right].all())
        self.assertTrue(b[right & ~left].all())
        for child, again in zip((a, b), split_by_markers(mask, points)[0]):
            np.testing.assert_array_equal(child, again)

    def test_edge_and_diagonal_contact_work_in_native_coordinates(self):
        mask = np.zeros((17, 29), bool)
        mask[0:5, 19:24] = True
        mask[5:10, 24:] = True
        self.assert_partition(mask, [(21, 2), (26, 7)])
        self.assert_partition(np.ones((3, 4), bool), [(0, 0), (3, 2)])
        self.assert_partition(np.ones((1, 2), bool), [(0, 0), (1, 0)])

    def test_no_implicit_split_of_a_single_fiber_and_no_foreground_loss(self):
        fiber = np.zeros((11, 37), bool)
        fiber[4:7, 1:-1] = True
        for markers in ([], [(4, 5)], [(4, 5), (4, 5)]):
            with self.assertRaises(ValueError):
                split_by_markers(fiber, markers)
        # Two manual clicks can still over-segment a single fiber. It needs review.
        self.assert_partition(fiber, [(4, 5), (29, 5)])

    def test_outside_unconnected_and_non_native_inputs_are_refused(self):
        mask = np.zeros((11, 18), bool)
        mask[3:6, 2:16] = True
        for points in ([(2, 3), (16, 3)], [(2, 3), (-1, 3)], [(2, 3), (12, 11)],
                       [(2, 3), (18, 5)], [(2, 3), (3.5, 5)], [(2, 3), (4, 3), (6, 3)]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                split_by_markers(mask, points)
        points = [(2, 3), (12, 3)]
        for unusable in (mask.astype(np.uint8), mask[None], np.zeros_like(mask)):
            with self.assertRaises(ValueError):
                split_by_markers(unusable, points)
        mask[:, 5] = False
        with self.assertRaises(ValueError):
            split_by_markers(mask, points)

    def test_unassigned_watershed_pixels_cannot_create_a_background_line(self):
        mask = np.ones((5, 9), bool)
        labels = np.zeros(mask.shape, np.int32)
        labels[:, :4], labels[:, 5:] = 1, 2
        with patch("skimage.segmentation.watershed", return_value=labels), self.assertRaises(ValueError):
            split_by_markers(mask, [(2, 2), (6, 2)])
