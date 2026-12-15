"""Independent synthetic controls for native-grid measurements."""
import json
import math
import unittest

import numpy as np

from src.mask_metrics import INTENSITY_FIELDS, METRIC_FIELDS, METHODS, mask_metrics


def _brute_calipers(mask, scale):
    """Try every corner pair and every normal on tiny fixtures, without a hull."""
    corners = {(x + dx, y + dy) for y, x in zip(*np.nonzero(mask))
               for dx in (0, 1) for dy in (0, 1)}
    points = np.asarray(sorted(corners), dtype=float) * scale
    i, j = np.triu_indices(len(points), 1)
    pairs = points[j] - points[i]
    lengths = np.linalg.norm(pairs, axis=1)
    normals = pairs[:, ::-1] * (1, -1) / lengths[:, None]
    widths = np.ptp(normals @ points.T, axis=1)
    longest = pairs[np.isclose(lengths, lengths.max(), rtol=1e-12, atol=0)]
    angle = None
    if len(longest) == 1:
        dx, dy = longest[0]
        angle = math.degrees(math.atan2(-dy, dx)) % 180
    return lengths.max(), widths.min(), angle


class MaskMetricsTests(unittest.TestCase):
    def test_area_preserving_cell_ellipse_and_anisotropy(self):
        rectangle = np.ones((4, 3), bool)
        row = mask_metrics(rectangle, pixel_size_xy_um=(2., .5), manual_added=np.eye(4, 3, dtype=bool))
        self.assertAlmostEqual(row['manual_added_fraction'], .25)
        self.assertAlmostEqual(row['roundness'], 3/4)
        for unit, width, height, angle, key in (('px', 3, 4, 90, 'ellipse_angle_deg'),
                                                 ('um', 6, 2, 0, 'ellipse_angle_um_deg')):
            major = row['ellipse_major_' + unit]
            minor = row['ellipse_minor_' + unit]
            self.assertAlmostEqual(major, 2 * max(width, height) / math.sqrt(math.pi))
            self.assertAlmostEqual(minor, 2 * min(width, height) / math.sqrt(math.pi))
            self.assertAlmostEqual(math.pi * major * minor / 4, row['area_' + unit + '2'])
            self.assertAlmostEqual(row[key], angle)
        dot = mask_metrics(rectangle[:1, :1])
        self.assertAlmostEqual(dot['ellipse_major_px'], 2 / math.sqrt(math.pi))
        self.assertEqual(dot['roundness'], 1)
        for key in ('ellipse_angle_deg', 'ellipse_major_um', 'ellipse_minor_um', 'manual_added_fraction'):
            self.assertIsNone(dot[key])
        diagonal = np.eye(8, dtype=bool)
        self.assertAlmostEqual(mask_metrics(diagonal)['ellipse_angle_deg'], 135)
        self.assertAlmostEqual(mask_metrics(diagonal[:, ::-1])['ellipse_angle_deg'], 45)
        self.assertEqual(mask_metrics(np.ones((2, 49), bool))['ellipse_angle_deg'], 0)

    def test_signal_population_moments_mode_and_weighted_source_center(self):
        # Missing values stay distinct from a constant (including zero) signal.
        mask = np.array([[False, True], [True, False]])
        image = np.array([[65535, 0], [2, 65535]], dtype=np.uint16)
        row = mask_metrics(mask, origin_xy=(7, 15), image=image)
        self.assertEqual((row['intensity_center_x'], row['intensity_center_y']), (7, 16))
        self.assertEqual((row['intensity_mode'], row['intensity_skewness'], row['intensity_excess']), (0, 0, -2))
        for value in (0, 65535):
            row = mask_metrics(mask, origin_xy=(7, 15), image=np.full_like(image, value))
            self.assertEqual(row['intensity_mode'], value)
            self.assertIsNone(row['intensity_skewness'])
            self.assertIsNone(row['intensity_excess'])
            self.assertEqual((row['intensity_center_x'], row['intensity_center_y']),
                             (7.5, 15.5) if value else (None, None))
        image = np.array([[0, 511, 511, 65535, 256]], dtype='>u2')
        row = mask_metrics(np.ones_like(image, dtype=bool), image=image)
        self.assertEqual(row['intensity_mode'], 511)
        self.assertAlmostEqual(row['intensity_center_x'], (511*3 + 65535*3 + 256*4) / int(image.sum()))
        z = (image.astype(float) - image.mean()) / image.std()
        self.assertAlmostEqual(row['intensity_skewness'], np.mean(z**3))
        self.assertAlmostEqual(row['intensity_excess'], np.mean(z**4) - 3)

    def test_caliper_overlay_on_rectangles_oblique_and_disconnected_cells(self):
        for cells in (np.ones((4, 3), bool), np.eye(9, dtype=bool), np.array([[1, 0, 1]], bool)):
            overlay = {}
            row = mask_metrics(np.pad(cells, 2), feret_overlay=overlay)
            self.assertAlmostEqual(math.dist(*overlay['maximum']), row['feret_max_px'])
            self.assertAlmostEqual(math.dist(*overlay['minimum']), row['feret_min_px'])
            self.assertEqual(overlay['tied'], row['feret_angle_deg'] is None)
            corners = [(x+u, y+v) for y, x in zip(*np.nonzero(cells)) for u in (0, 1) for v in (0, 1)]
            (a, b), (c, d) = np.array(overlay['supports'])
            norm = c - a
            self.assertAlmostEqual(float(norm @ (b - a)), 0)
            self.assertAlmostEqual(np.linalg.norm(norm), row['feret_min_px'])
            np.testing.assert_allclose(b-a, d-c)
            distance = (np.array(corners) - a) @ norm / np.linalg.norm(norm)
            self.assertAlmostEqual(distance.min(), 0.)
            self.assertAlmostEqual(distance.max(), row['feret_min_px'])

    def test_chunked_histogram_preserves_mode_and_late_high_values(self):
        image = np.zeros((1025, 1024), dtype=np.uint16)
        image[:512] = 1
        image[-1] = 65535
        result = mask_metrics(np.ones_like(image, dtype=bool), image=image)
        self.assertEqual(result['intensity_mode'], 0)
        # Equal first two frequencies and a rare bright value only in the last block.
        sample = np.array([0.] * 512 + [1.] * 512 + [65535.])
        z = (sample - sample.mean()) / sample.std()
        self.assertAlmostEqual(result['intensity_skewness'], np.mean(z**3))
        self.assertAlmostEqual(result['intensity_excess'], np.mean(z**4) - 3)

    def test_padded_rectangle_source_coordinates_physical_sizes_and_provenance(self):
        mask = np.pad(np.ones((4, 3), bool), ((2, 1), (3, 2)))
        added = np.zeros_like(mask)
        added[2, 3:5] = True
        result = mask_metrics(mask, origin_xy=(-3, 10), source_shape=(30, 100),
                              pixel_size_xy_um=(.5, .25), manual_added=added)
        self.assertEqual((result['bbox_x'], result['bbox_y']), (0, 12))
        self.assertEqual((result['bbox_width'], result['bbox_height']), (3, 4))
        self.assertEqual((result['centroid_x'], result['centroid_y']), (1, 13.5))
        self.assertEqual(result['area_px2'], 12)
        self.assertEqual(result['area_um2'], 1.5)
        self.assertEqual(result['perimeter_px'], 14)
        self.assertEqual(result['perimeter_um'], 5)
        self.assertAlmostEqual(result['circularity'], 4 * math.pi * 12 / 14**2)
        self.assertEqual(result['feret_max_px'], 5)
        self.assertEqual(result['feret_min_px'], 3)
        self.assertAlmostEqual(result['feret_max_um'], math.hypot(1.5, 1))
        self.assertEqual(result['feret_min_um'], 1)
        self.assertIsNone(result['feret_angle_deg'])
        self.assertIsNone(result['feret_angle_um_deg'])
        self.assertTrue(result['touches_source_edge'])
        self.assertEqual(result['manual_added_px'], 2)
        self.assertTrue(all(result[k] is None for k in INTENSITY_FIELDS))
        self.assertEqual(tuple(result), METRIC_FIELDS)
        self.assertEqual(set(result), set(METHODS))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        json.dumps(METHODS, allow_nan=False)

    def test_holes_perimeter_and_diagonal_connectivity(self):
        mask = np.ones((5, 6), bool)
        mask[1:-1, 1:-1] = False
        row = mask_metrics(mask, origin_xy=(2, 5), source_shape=(12, 11))
        self.assertEqual((row['area_px2'], row['perimeter_px']), (18, 22 + 14))
        self.assertEqual((row['components'], row['holes']), (1, 1))
        self.assertFalse(row['touches_source_edge'])
        mask[0, 0] = False
        self.assertEqual(mask_metrics(mask)['holes'], 1)
        mask[0, 1] = False
        self.assertEqual(mask_metrics(mask)['holes'], 0)
        mask[:] = False
        mask[0, 0] = mask[1, 1] = mask[-1, -1] = True
        row = mask_metrics(mask, source_shape=mask.shape)
        self.assertEqual((row['components'], row['holes'], row['perimeter_px']), (2, 0, 12))
        self.assertTrue(row['touches_source_edge'])
        self.assertAlmostEqual(row['feret_max_px'], math.hypot(6, 5))

    def test_feret_coordinate_sign_and_anisotropy(self):
        diag = np.eye(3, dtype=bool)
        self.assertAlmostEqual(mask_metrics(diag)['feret_angle_deg'], 135)
        row = mask_metrics(diag[:, ::-1], pixel_size_xy_um=(.25, .5))
        self.assertAlmostEqual(row['feret_angle_deg'], 45)
        self.assertAlmostEqual(row['feret_angle_um_deg'], math.degrees(math.atan2(2, 1)))

    def test_disk_resolution_preserves_cell_edge_definition(self):
        # Each nonempty disk row and column has one interval and two outer
        # sides. Thus P approaches 8R and circularity approaches pi²/16.
        for radius in (10, 50, 200):
            y, x = np.ogrid[-radius:radius + 1, -radius:radius + 1]
            disk = x*x + y*y <= radius**2
            step = 1 / radius
            row = mask_metrics(disk, pixel_size_xy_um=(step, step))
            self.assertAlmostEqual(row['perimeter_um'], 8 + 4 * step)
            for name in ('feret_max_um', 'feret_min_um'):
                self.assertAlmostEqual(row[name], 2, delta=math.sqrt(2) * step)
            self.assertAlmostEqual(row['area_um2'], math.pi, delta=2 * step)
            self.assertAlmostEqual(row['circularity'], math.pi**2 / 16, delta=step)

    def test_calipers_against_all_pairs_with_distinct_and_tied_diameters(self):
        rng = np.random.default_rng(404)
        for shape in ((2, 3), (5, 4), (4, 7), (12, 2), (1, 11)):
            for _ in range(30):
                mask = rng.random(shape) < rng.uniform(.08, .9)
                if not mask.any():
                    continue
                row = mask_metrics(mask, pixel_size_xy_um=(.2, .45))
                for scale, unit, key in (((1, 1), 'px', 'feret_angle_deg'),
                                         ((.2, .45), 'um', 'feret_angle_um_deg')):
                    expected_max, expected_min, angle = _brute_calipers(mask, scale)
                    self.assertAlmostEqual(row['feret_max_' + unit], expected_max, places=10)
                    self.assertAlmostEqual(row['feret_min_' + unit], expected_min, places=10)
                    if angle is None:
                        self.assertIsNone(row[key])
                    else:
                        self.assertAlmostEqual(row[key], angle, places=10)

    def test_uint16_native_values_zeros_and_repeatability(self):
        image = np.array([[256, 511, 65535], [512, 65535, 0]], dtype=np.uint16)
        mask = np.array([[1, 1, 0], [1, 1, 1]], dtype=bool)
        image.flags.writeable = mask.flags.writeable = False
        row = mask_metrics(mask, image=image)
        self.assertEqual(row, mask_metrics(mask, image=image))
        self.assertEqual(row['intensity_count'], 5)
        self.assertEqual(row['intensity_sum'], 66814)
        self.assertEqual(row['intensity_min'], 0)
        self.assertEqual(row['intensity_max'], 65535)
        self.assertEqual(row['intensity_mean'], 66814 / 5)
        self.assertEqual(row['intensity_median'], 511)
        variance = sum((v - 66814 / 5)**2 for v in (256, 511, 512, 65535, 0)) / 4
        self.assertAlmostEqual(row['intensity_std'], math.sqrt(variance))
        large = np.ones((257, 257), bool)
        self.assertEqual(mask_metrics(large, image=np.full(large.shape, 65535, np.uint16))['intensity_sum'],
                         65535 * 257**2)

    def test_single_pixel_and_no_calibration(self):
        row = mask_metrics(np.ones((1, 1), bool), image=np.array([[5]], np.uint8))
        self.assertEqual((row['centroid_x'], row['centroid_y']), (0, 0))
        self.assertEqual((row['area_px2'], row['perimeter_px']), (1, 4))
        self.assertAlmostEqual(row['feret_max_px'], math.sqrt(2))
        self.assertEqual(row['feret_min_px'], 1)
        for key in ('feret_angle_deg', 'feret_angle_um_deg', 'area_um2', 'perimeter_um',
                    'feret_max_um', 'feret_min_um', 'manual_added_px', 'touches_source_edge', 'intensity_std'):
            self.assertIsNone(row[key], key)

    def test_invalid_grid_or_evidence(self):
        mask = np.eye(2, dtype=bool)
        for bad in (np.zeros_like(mask), mask.astype(np.uint8), mask[None, ...], mask[:0]):
            with self.assertRaises(ValueError):
                mask_metrics(bad)
        for bad in (dict(origin_xy=(0.1, 0)), dict(origin_xy=(-1, 0), source_shape=(3, 3)),
                    dict(source_shape=(1, 2)), dict(source_shape=(False, 2)),
                    dict(image=mask), dict(image=np.ones((4, 2), np.uint8)),
                    dict(image=np.ones(mask.shape, np.int16)), dict(manual_added=~mask),
                    dict(manual_added=mask.astype(np.uint8)), dict(manual_added=mask[:, :1])):
            with self.subTest(args=bad), self.assertRaises(ValueError):
                mask_metrics(mask, **bad)
        for bad in (0, (0, 1), (True, .5), (-1, 2), (1, float('nan')), (1, float('inf')),
                    (1, 2, 3), (1e300, 1e300), (1e-300, 1e-300), (10**500, 1)):
            with self.subTest(scale=bad), self.assertRaises(ValueError):
                mask_metrics(mask, pixel_size_xy_um=bad)
