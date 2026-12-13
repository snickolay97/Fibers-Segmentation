"""Analytical, native-grid checks for ROI rasterization and sampling."""
import json
import math
import unittest
from unittest.mock import patch

import numpy as np

from src.mask_metrics import mask_metrics
from src.roi_geometry import (MAX_PROFILE_SAMPLES, MAX_VERTICES, combine, is_simple_polygon,
                              line_profile, raster, validate_roi)


def roi(kind, *points):
    return dict(kind=kind, points=points)


def cells(region, shape):
    x, y, mask = raster(region, shape)
    out = np.zeros(shape, bool)
    out[y:y + mask.shape[0], x:x + mask.shape[1]] = mask
    return out


class RoiRasterTests(unittest.TestCase):
    def test_edge_rectangle_and_polygon_agree_at_last_pixel(self):
        rect = roi('rectangle', (4, 2), (7, 6))
        polygon = roi('polygon', (4, 2), (7, 2), (7, 6), (4, 6))
        for r in (rect, polygon):
            x, y, mask = raster(r, (6, 7))
            self.assertEqual((x, y, mask.shape, mask.dtype), (4, 2, (4, 3), np.bool_))
            metrics = mask_metrics(mask, origin_xy=(x, y), source_shape=(6, 7))
            self.assertEqual(metrics['area_px2'], 12)
            self.assertEqual((metrics['centroid_x'], metrics['centroid_y']), (5., 3.5))
            self.assertTrue(metrics['touches_source_edge'])

    def test_imagej_diagonal_edge_ties_and_tight_crop(self):
        # Pixel centres on the diagonal belong to the left triangle only.
        left = roi('polygon', (0, 0), (5, 5), (0, 5))
        right = roi('polygon', (0, 0), (5, 0), (5, 5))
        expected = np.tri(5, dtype=bool)
        np.testing.assert_array_equal(cells(left, (5, 5)), expected)
        np.testing.assert_array_equal(cells(right, (5, 5)), ~expected)
        x, y, mask = raster(right, (5, 5))
        self.assertEqual((x, y, mask.shape), (1, 0, (4, 4)))
        np.testing.assert_array_equal(cells(roi('polygon', *reversed(right['points'])), (5, 5)), ~expected)

    def test_concave_and_fractional_polygon_with_multiple_spans_per_row(self):
        shape = (6, 8)
        points = [(1, 0), (7, 0), (7, 6), (5, 6), (5, 2), (3, 2), (3, 6), (1, 6)]
        expected = np.zeros(shape, bool)
        expected[:, 1:7] = True
        expected[2:, 3:5] = False
        np.testing.assert_array_equal(cells(roi('polygon', *points), shape), expected)
        fractional = roi('polygon', (0.5, 0.5), (3.5, 0.5), (3.5, 2.5), (0.5, 2.5))
        x, y, mask = raster(fractional, shape)
        self.assertEqual((x, y, mask.shape, mask.sum()), (1, 1, (2, 3), 6))

    def test_point_and_analytic_oval(self):
        x, y, mask = raster(roi('point', (4, 3)), (4, 5))
        self.assertEqual((x, y, mask.shape, mask[0, 0]), (4, 3, (1, 1), True))
        x, y, mask = raster(roi('oval', (2, 1), (6, 5)), (5, 6))
        self.assertEqual((x, y), (2, 1))
        expected = np.ones((4, 4), bool)
        expected[[0, 0, -1, -1], [0, -1, 0, -1]] = False
        np.testing.assert_array_equal(mask, expected)
        self.assertEqual(raster(roi('oval', (2, 2), (3, 3)), (3, 3))[2].sum(), 1)

    def test_background_padding_may_leave_grid_but_foreground_may_not(self):
        original = np.zeros((7, 8), bool)
        original[2:5, 2:6] = True
        original[3, 3] = False
        source = dict(kind='mask', points=[], origin=[-2, -2], mask=original)
        x, y, mask = raster(source, (3, 4))
        self.assertEqual((x, y, mask.shape, mask.sum()), (0, 0, (3, 4), 11))
        mask[:] = False
        self.assertEqual(original.sum(), 11)
        original[0, 0] = True
        with self.assertRaises(ValueError):
            raster(source, (3, 4))

    def test_union_and_intersection_preserve_holes_and_islands(self):
        ring = np.ones((5, 5), bool)
        ring[1:4, 1:4] = False
        a = dict(kind='mask', origin=[3, 2], points=[], mask=ring)
        b = roi('rectangle', (4, 1), (7, 8))
        c = roi('point', (9, 9))
        shape = (10, 10)
        both = combine([a, b], shape, 'intersection')
        self.assertEqual((both['kind'], both['origin'], both['points']), ('mask', [4, 2], []))
        self.assertEqual(both['mask'].sum(), 6)
        np.testing.assert_array_equal(cells(both, shape), cells(a, shape) & cells(b, shape))
        joined = combine([a, c, both], shape, 'union')
        np.testing.assert_array_equal(cells(joined, shape), cells(a, shape) | cells(c, shape))
        joined['mask'][:] = False
        self.assertEqual(ring.sum(), 16)
        for other in (c, roi('point', (5, 4))):
            with self.assertRaises(ValueError):
                combine([a, other], shape, 'intersection')

    def test_simple_polygon_rejects_crossing_backtracking_and_repetition(self):
        self.assertTrue(is_simple_polygon([[0, 0], [1, 0], [2, 0], [2, 2], [0, 2]]))
        for points in ([(0, 0), (3, 0), (2, 0), (2, 2)], [(0, 1), (2, 1), (1, 1)],
                       [(0, 0), (3, 3), (0, 3), (3, 0)], [(0, 0), (1, 1), (0, 0)],
                       [(0, 0), (2, 0), (2, 2), (1, 0), (0, 2)], [(0, 0)] * (MAX_VERTICES + 1)):
            self.assertFalse(is_simple_polygon(points))
            with self.assertRaises(ValueError):
                raster(roi('polygon', *points), (4, 4))

    def test_out_of_range_degenerate_and_ambiguous_inputs(self):
        for bad in (None, {}, dict(kind='mask', origin=[0, 0], mask=np.ones((4, 4), np.uint8)),
                    dict(kind='mask', mask=np.ones((1, 1), bool)),
                    dict(kind='mask', origin=[0, 0], mask=np.zeros((4, 4), bool)),
                    roi('rectangle', (0, 0), (0, 1)), roi('oval', (2, 3), (1, 1)),
                    roi('polyline', (1, 1), (1, 1)), roi('point', (2, 4)), roi('point', (-1, 1)),
                    roi('point', (True, 0)), roi('point', (np.nan, 0)), roi('point', (0, 1, 2)),
                    roi('rectangle', (1, 1), (3, 5)), roi('circle', (1, 1))):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                validate_roi(bad, (4, 4))
        segment = roi('line', (0, 0), (1, 0))
        validate_roi(segment, (1, 2))
        with self.assertRaises(ValueError):
            raster(segment, (1, 2))
        for bad_shape in ((1.5, 4), (4,), (0, 4), (True, 4)):
            with self.assertRaises(ValueError):
                validate_roi(segment, bad_shape)

    def test_large_source_small_crop_and_preallocation_limits(self):
        shape = (500_000, 500_000)
        p = roi('point', (499_999, 499_999))
        self.assertEqual(raster(p, shape)[2].size, 1)
        with self.assertRaises(ValueError):
            raster(roi('oval', (0, 0), (500_000, 500_000)), shape)
        with self.assertRaises(ValueError):
            combine([p, roi('point', (0, 0))], shape, 'union')
        for args in (([p], 'union'), ([], 'intersection'), ([p, p], 'minus')):
            with self.assertRaises(ValueError):
                combine(args[0], shape, args[1])

    def test_vector_validation_skips_full_masks_but_detects_empty_support(self):
        shape = (4000, 8000)
        with patch('src.roi_geometry.np.zeros', side_effect=AssertionError), \
                patch('src.roi_geometry.np.ones', side_effect=AssertionError):
            for kind in ('rectangle', 'oval'):
                validate_roi(roi(kind, (0, 0), (8000, 4000)), shape)
            validate_roi(roi('polygon', (0, 0), (8000, 0), (0, 4000)), shape)
        for empty in (roi('polygon', (0, 0), (1, 0), (1, 1)), roi('oval', (0, 0), (.2, .2)),
                      roi('rectangle', (.1, .1), (.4, .4))):
            for fn in (validate_roi, raster):
                with self.assertRaises(ValueError):
                    fn(empty, shape)


class LineProfileTests(unittest.TestCase):
    def test_full_uint16_range_zero_and_endpoints(self):
        image = np.array([[0, 256, 511, 512, 65535]], np.uint16)
        image.setflags(write=False)
        p = line_profile(roi('line', (0, 0), (4, 0)), image)
        self.assertEqual(p['distance_px'], [0, 1, 2, 3, 4])
        self.assertEqual(p['distance_um'], [None] * 5)
        self.assertEqual(p['count'], [1] * 5)
        self.assertEqual(p['intensity'], image[0].tolist())
        self.assertEqual(set(map(len, p.values())), {5})
        json.dumps(p, allow_nan=False)

    def test_diagonal_bilinear_on_affine_ramp_and_reversed_path(self):
        y, x = np.indices((9, 10))
        image = (300 * y + 10 * x).astype(np.uint16)
        start, stop = (1.25, 1.5), (6.75, 5.25)
        p = line_profile(roi('line', start, stop), image, width=3, pixel_size_xy_um=(.2, .5))
        self.assertAlmostEqual(p['distance_px'][-1], math.dist(start, stop))
        self.assertLessEqual(max(np.diff(p['distance_px'])), 1.)
        self.assertAlmostEqual(p['distance_um'][-1], math.hypot(5.5 * .2, 3.75 * .5))
        self.assertEqual((p['x'][-1], p['y'][-1]), stop)
        np.testing.assert_allclose(p['intensity'], 10*np.array(p['x']) + 300*np.array(p['y']))
        back = line_profile(roi('line', stop, start), image)
        np.testing.assert_allclose(back['intensity'], p['intensity'][::-1])

    def test_nearest_and_bilinear_at_half_pixel_differ(self):
        image = np.array([[0, 10, 50], [100, 120, 200]], np.uint8)
        line = roi('line', (.5, .5), (1.5, .5))
        self.assertEqual(line_profile(line, image, interpolation='nearest')['intensity'], [120, 200])
        self.assertEqual(line_profile(line, image, interpolation='bilinear')['intensity'], [57.5, 95])

    def test_edge_strip_omits_external_pixels_and_keeps_valid_zeros(self):
        image = np.array([[0, 10], [30, 20], [60, 90]], np.uint8)
        line = roi('line', (0, 0), (1, 0))
        p = line_profile(line, image, width=3)
        self.assertEqual(p['count'], [2, 2])
        self.assertEqual(p['intensity'], [15., 15.])
        self.assertEqual(line_profile(line, image, width=101)['intensity'], [30., 40.])

    def test_polyline_joint_and_anisotropic_path_do_not_cut_across_bend(self):
        image = np.arange(12, dtype=np.uint8).reshape(3, 4)
        p = line_profile(roi('polyline', (0, 0), (3, 0), (3, 2)), image, width=3,
                         pixel_size_xy_um=(.5, 2.))
        self.assertEqual(p['distance_px'], [0, 1, 2, 3, 4, 5])
        self.assertEqual(p['distance_um'], [0, .5, 1., 1.5, 3.5, 5.5])
        self.assertEqual(p['count'], [2] * 6)
        self.assertEqual(p['intensity'], [2, 3, 4, 2.5, 6.5, 10.5])
        p = line_profile(roi('polyline', (0, 0), (.2, 0), (.2, .2)), image, pixel_size_xy_um=(2., 1.))
        self.assertAlmostEqual(p['distance_px'][-1], .4)
        self.assertAlmostEqual(p['distance_um'][-1], .6)

    def test_batched_wide_strip_uses_all_positions(self):
        image = np.ones((5, 3100), np.uint16) * 50000
        p = line_profile(roi('line', (0, 2), (3099, 2)), image, width=101)
        self.assertEqual(p['count'], [5] * 3100)
        self.assertEqual(p['intensity'], [50000] * 3100)

    def test_invalid_profile_inputs_and_limit(self):
        image = np.ones((5, 5), np.uint16)
        line = roi('line', (0, 0), (4, 4))
        for options in (dict(width=0), dict(width=2), dict(width=103), dict(width=True), dict(width=1.5),
                        dict(interpolation='cubic'), dict(pixel_size_xy_um=(0, 1)), dict(pixel_size_xy_um=(1,)),
                        dict(pixel_size_xy_um=(np.inf, 1)), dict(pixel_size_xy_um=(1e308, 1e308))):
            with self.assertRaises(ValueError):
                line_profile(line, image, **options)
        for invalid in (image[..., None], image.astype(bool), np.full((5, 5), np.nan)):
            with self.assertRaises(ValueError):
                line_profile(line, invalid)
        with self.assertRaises(ValueError):
            line_profile(roi('point', (0, 0)), image)
        with self.assertRaises(ValueError):
            line_profile(roi('line', (0, 0), (MAX_PROFILE_SAMPLES, 0)),
                         np.zeros((1, MAX_PROFILE_SAMPLES + 1), np.uint8))
