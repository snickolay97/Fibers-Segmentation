import unittest

import numpy as np

from src.tile_wall import assess_tile, rasterized_outline, touches_outline


class WallBoundaryTests(unittest.TestCase):
    def test_owned_pixel_on_inner_edge_or_vertex_counts_as_contact(self):
        outline = np.array([[10, 10], [20, 10], [20, 20], [10, 20]], dtype=np.int32)
        raw = np.zeros((30, 30), dtype=np.uint8)
        with rasterized_outline(outline) as raster:
            for x, y, expected in ((10, 15, True), (20, 20, True), (11, 15, False), (9, 15, False)):
                with self.subTest(x=x, y=y):
                    box = (x, y, x + 1, y + 1)
                    valid = np.ones((1, 1), dtype=bool)
                    self.assertEqual(touches_outline(valid, box, raster), expected)
                    _, inside = assess_tile(raw, box, valid, outline, 0, raster=raster)
                    self.assertEqual(inside, int(x >= 10))

    def test_diagonal_line_uses_source_grid_and_only_owned_pixels(self):
        outline = np.array([[56, 40], [43, 43], [19, 38], [23, 30], [47, 3]], dtype=np.int32)
        box = (47, 40, 53, 43)
        valid = np.zeros((3, 6), dtype=bool)
        with rasterized_outline(outline) as raster:
            # Clipping and redrawing this edge on the tile would move it to row 0.
            valid[0, 4] = True
            self.assertFalse(touches_outline(valid, box, raster))
            valid[1, 4] = True
            self.assertTrue(touches_outline(valid, box, raster))
