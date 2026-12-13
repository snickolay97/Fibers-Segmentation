"""Analytical controls paired with tools/imagej_mask_reference.ijm.

These tests run only SoLoData. The independent ImageJ run is a separate step.
"""
import math
from pathlib import Path
import re
import statistics
import unittest

import numpy as np

from src.mask_metrics import mask_metrics


SAMPLES = (0, 256, 511, 512, 1024, 2048, 2048, 4095, 8191, 16383, 32767, 65535)
RECTANGLES = ((4, 2, 3, 4), (4, 2, 2, 2), (0, 0, 1, 1), (4, 2, 3, 4))


def measure_fixture(index):
    source = np.zeros((10, 12), dtype=np.uint16)
    source[2:6, 4:7] = np.asarray(SAMPLES).reshape(4, 3)
    x, y, width, height = RECTANGLES[index]
    roi = source[y:y+height, x:x+width]
    return mask_metrics(np.ones(roi.shape, bool), origin_xy=(x, y),
                        source_shape=source.shape, image=roi,
                        pixel_size_xy_um=(0.5, 0.25) if index == 3 else None)


class ImageJReferenceTests(unittest.TestCase):
    def test_macro_and_python_use_the_same_pixels_and_rectangles(self):
        path = Path(__file__).resolve().parents[1] / 'tools' / 'imagej_mask_reference.ijm'
        macro = path.read_text(encoding='utf-8')
        values = re.search(r'samples\s*=\s*newArray\(([^)]+)\)', macro)
        self.assertIsNotNone(values)
        self.assertEqual(tuple(map(int, values[1].split(','))), SAMPLES)
        rectangles = re.findall(r'makeRectangle\(([^)]+)\)', macro)
        self.assertEqual(tuple(tuple(map(int, row.split(','))) for row in rectangles), RECTANGLES)

    def test_rectangle_geometry_and_native_16_bit_statistics(self):
        result = measure_fixture(0)
        self.assertEqual((result['area_px2'], result['perimeter_px']), (12, 14))
        self.assertEqual((result['feret_max_px'], result['feret_min_px']), (5, 3))
        self.assertIsNone(result['feret_angle_deg'])  # Both diagonals attain the maximum.
        self.assertAlmostEqual(result['circularity'], 4 * math.pi * 12 / 196)
        self.assertEqual((result['bbox_x'], result['bbox_y'],
                          result['bbox_width'], result['bbox_height']), RECTANGLES[0])
        self.assertEqual((result['centroid_x'] + .5, result['centroid_y'] + .5), (5.5, 4))
        self.assertEqual(result['intensity_count'], 12)
        self.assertEqual((result['intensity_min'], result['intensity_max']), (0, 65535))
        self.assertEqual(result['intensity_sum'], 133370)
        self.assertEqual(result['intensity_mean'], 133370 / 12)
        self.assertEqual(result['intensity_median'], 2048)
        self.assertAlmostEqual(result['intensity_std'], statistics.stdev(SAMPLES))
        self.assertFalse(result['touches_source_edge'])

    def test_even_sample_median_and_single_pixel_conventions(self):
        # ImageJ's unsigned-short histogram median for this ROI is 512.
        square = measure_fixture(1)
        self.assertEqual(square['intensity_sum'], 1792)
        self.assertEqual(square['intensity_median'], (256 + 512) / 2)
        corner = measure_fixture(2)
        self.assertEqual((corner['centroid_x'], corner['centroid_y']), (0, 0))
        self.assertEqual(corner['intensity_count'], 1)
        self.assertEqual(corner['intensity_sum'], 0)
        self.assertIsNone(corner['intensity_std'])  # ImageJ uses zero here.
        self.assertTrue(corner['touches_source_edge'])

    def test_calibrated_microscopy_keeps_pixel_grid_circularity_and_raw_sum(self):
        result = measure_fixture(3)
        self.assertEqual(result['area_um2'], 1.5)
        self.assertEqual(result['perimeter_um'], 5)
        self.assertAlmostEqual(result['feret_max_um'], math.sqrt(3.25))
        self.assertEqual(result['feret_min_um'], 1)
        self.assertEqual((result['centroid_x'] + .5) * .5, 2.75)
        self.assertEqual((result['centroid_y'] + .5) * .25, 1)
        self.assertAlmostEqual(result['circularity'], 4 * math.pi * 12 / 196)
        self.assertEqual(result['intensity_sum'], 133370)
        self.assertEqual(result['intensity_mean'] * result['area_um2'], 16671.25)
