"""A display pixel covers the same source rectangle for every channel layout."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.image_io import read_tiff_overview, read_tiff_region


class TiffOverviewGridTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_interleaved_and_gray_overviews_match_across_fractional_row_boundaries(self):
        image = np.zeros((3247, 2069), np.uint8)
        image[::16] = 255
        gray = self.root / 'gray.tif'
        rgb = self.root / 'rgb.tif'
        tifffile.imwrite(gray, image)
        tifffile.imwrite(rgb, np.repeat(image[:, :, None], 3, axis=2), photometric='rgb')

        expected, size = read_tiff_overview(gray, 0, 0, 2400)
        actual, rgb_size = read_tiff_overview(rgb, 0, 0, 2400)
        self.assertEqual(size, rgb_size)
        self.assertEqual(actual.shape, (2400, 1529))
        np.testing.assert_array_equal(actual, expected)
        # Source row 128 straddles display rows 94 and 95.
        np.testing.assert_array_equal(actual[93:96, 0], [0, 99, 89])

    def test_large_constant_uint16_region_stays_constant_across_both_axes(self):
        source = self.root / 'constant.tif'
        image = np.full((3252, 2075), 65535, np.uint16)
        tifffile.imwrite(source, image, byteorder='>')
        region = read_tiff_region(source, 0, 0, (3, 5, 2072, 3252), size=(1529, 2400))
        self.assertEqual(region.dtype, np.dtype('uint16'))
        self.assertEqual((region.min(), region.max()), (65535, 65535))

    def test_fractional_cells_share_edge_intensities_in_both_axes(self):
        source = self.root / 'rgb.tif'
        image = np.full((7, 11, 3), 65535, np.uint16)
        region = np.array([[0, 0, 60, 0, 0], [0, 15, 0, 30, 0], [0, 0, 0, 0, 90]], np.uint16)
        image[1:4, 4:9, 1] = region
        tifffile.imwrite(source, image, byteorder='>', photometric='rgb')
        args = (source, 1, 0, (4, 1, 9, 4))
        # Column coverage gives [0,36,0], [6,9,12], [0,0,54].
        # The middle row contributes one third to each displayed row.
        np.testing.assert_array_equal(read_tiff_region(*args, size=(3, 2)), [[2, 27, 4], [2, 3, 40]])
        np.testing.assert_array_equal(read_tiff_region(*args), region)
        self.assertEqual(read_tiff_region(*args, size=(1, 1)).item(), 13)

    def test_binary_preview_does_not_mix_adjacent_labels(self):
        source = self.root / 'labels.tif'
        image = np.array([[0, 1, 0, 1, 0], [1, 1, 0, 0, 0], [0, 0, 1, 1, 0]], np.uint8)
        tifffile.imwrite(source, image)
        mask = read_tiff_region(source, 0, 0, (0, 0, 5, 3), size=(3, 2), binary=True)
        np.testing.assert_array_equal(mask, [[0, 1, 1], [1, 1, 0]])
