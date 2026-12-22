"""Synthetic fibres on the native cell grid. No model weights or real data."""
import json
import math
import unittest

import numpy as np

from src.app_settings import PipelineCancelled
from src.fiber_sections import MAX_AXIS_VERTICES, MAX_SECTIONS, analyze_axis, validate_axis


class FiberSectionsTests(unittest.TestCase):
    def setUp(self):
        self.mask = np.zeros((21, 41), bool)
        self.mask[8:13, 3:38] = True
        self.points = [[4, 10], [36, 10]]
        y, x = np.indices(self.mask.shape)
        self.image = (300 * y + 5 * x).astype(np.uint16)

    def run_axis(self, **kwargs):
        return analyze_axis(kwargs.pop('mask', self.mask), kwargs.pop('points', self.points),
                            image=kwargs.pop('image', self.image), **kwargs)

    def test_area_width_and_fiber_ar_use_matching_units_even_without_sections(self):
        summary, _, strip = self.run_axis(radius=1, pixel_size_xy_um=(.4, .7), geometry_only=True)
        self.assertIsNone(strip)
        self.assertIsNone(summary['median_px'])
        self.assertEqual(summary['mask_area_px2'], 175)
        self.assertAlmostEqual(summary['mask_area_um2'], 49)
        self.assertAlmostEqual(summary['mean_width_px'], 175 / 32)
        self.assertAlmostEqual(summary['mean_width_um'], 49 / 12.8)
        self.assertAlmostEqual(summary['fiber_ar_px'], 32**2 / 175)
        self.assertAlmostEqual(summary['fiber_ar_um'], 12.8**2 / 49)
        unscaled, _, _ = self.run_axis()
        self.assertIsNone(unscaled['mean_width_um'])
        self.assertIsNone(unscaled['fiber_ar_um'])
        self.assertEqual(unscaled['fiber_ar_px'], summary['fiber_ar_px'])

    def test_odd_width_native_intervals_and_distinct_distance_estimate(self):
        summary, sections, strip = self.run_axis(step=2, radius=12, pixel_size_xy_um=(.4, .7))
        self.assertEqual((summary['accepted'], summary['total']), (17, 17))
        self.assertEqual((summary['length_px'], summary['chord_px'], summary['tortuosity_px']), (32, 32, 1))
        self.assertAlmostEqual(summary['length_um'], 12.8)
        self.assertEqual((summary['q1_px'], summary['median_px'], summary['q3_px'], summary['iqr_px']),
                         (5, 5, 5, 0))
        self.assertAlmostEqual(summary['q1_um'], 3.5)
        self.assertEqual(summary['iqr_um'], 0)
        self.assertEqual(strip.shape, (25, 17))
        self.assertTrue(np.isnan(strip[:2]).all() and np.isnan(strip[-2:]).all())
        np.testing.assert_array_equal(strip[2:-2], self.image[:, 4:37:2])
        row = sections[8]
        self.assertEqual((row['distance_px'], row['x'], row['y'], row['nx'], row['ny']), (16, 20, 10, 0, 1))
        self.assertEqual((row['start'], row['end']), ([20, 7.5], [20, 12.5]))
        self.assertEqual((row['width_px'], row['edt_px']), (5, 6))
        self.assertAlmostEqual(row['width_um'], 3.5)
        self.assertAlmostEqual(row['edt_um'], 4.2)
        json.dumps([sections, summary], allow_nan=False)

    def test_subpixel_even_width_bilinear_reverse_and_unavailable_scale(self):
        self.mask[12] = False
        points = [[35.5, 9.5], [4, 9.5]]
        summary, sections, strip = self.run_axis(points=points, radius=4, step=5)
        self.assertEqual(len(sections), 8)
        self.assertEqual(sections[-1]['distance_px'], 31.5)
        self.assertEqual(summary['median_px'], 4)
        self.assertTrue(all(v is None for k, v in summary.items() if k.endswith('_um')))
        for i, row in enumerate(sections):
            self.assertIsNone(row['distance_um'])
            self.assertIsNone(row['edt_um'])
            self.assertIsNone(row['width_um'])
            self.assertAlmostEqual(strip[5, i], 300 * 8.5 + 5 * row['x'])

    def test_anisotropic_oblique_section_is_perpendicular_in_physical_space(self):
        mask = np.zeros_like(self.mask)
        mask[4:17, 3:38] = True
        summary, sections, _ = self.run_axis(mask=mask, points=[[12, 6], [28, 14]], step=3,
                                              radius=19, pixel_size_xy_um=(2, 1))
        row = sections[len(sections)//2]
        self.assertAlmostEqual(row['x'], 20)
        self.assertAlmostEqual(row['y'], 10)
        self.assertAlmostEqual(32 * row['nx'] * 2 + 8 * row['ny'], 0)
        self.assertAlmostEqual(math.hypot(row['nx'], row['ny']), 1)
        self.assertAlmostEqual(row['width_um'], 13 * math.hypot(1, .25))
        self.assertAlmostEqual(row['width_px'], 13 * math.hypot(1, .125))
        self.assertAlmostEqual(summary['length_um'], math.hypot(32, 8))

    def test_manual_clipped_multi_and_truncation_reasons(self):
        manual = np.zeros_like(self.mask)
        manual[11, 8] = True
        clipped = np.zeros_like(self.mask)
        clipped[8, 16] = True
        self.mask[2, 12] = True
        self.mask[:8, 20] = True
        clipped[0, 20] = True
        summary, sections, _ = self.run_axis(step=4, radius=12, manual_added=manual, clipped=clipped)
        self.assertEqual(summary['accepted'], len(sections) - 4)
        self.assertEqual([row['reason'] for row in sections[1:5]],
                         ['manual_added', 'multiple_intervals', 'clipped', 'image_edge'])
        for row in sections[1:5]:
            for name in ('start', 'end', 'width_px', 'width_um', 'edt_px', 'edt_um'):
                self.assertIsNone(row[name])
            self.assertTrue(np.isfinite([row[k] for k in ('x', 'y', 'nx', 'ny')]).all())
        summary, sections, _ = self.run_axis(step=5, radius=1)
        self.assertEqual(summary['accepted'], 0)
        self.assertIsNone(summary['median_px'])
        self.assertIsNone(summary['iqr_px'])
        self.assertTrue(all(row['reason'] == 'strip_edge' for row in sections))

    def test_axis_cannot_bridge_single_missing_cell_between_samples(self):
        self.mask[10, 11] = False
        with self.assertRaisesRegex(ValueError, 'axis_outside'):
            self.run_axis(step=30)
        self.mask[10, 11] = True
        # A straight diagonal may pass between two foreground cells at a corner.
        mask = np.eye(12, dtype=bool)
        summary, _, _ = self.run_axis(mask=mask, points=[[1, 1], [10, 10]], image=mask.astype(np.uint8))
        self.assertAlmostEqual(summary['length_px'], math.hypot(9, 9))

    def test_hairpin_backtracking_and_closed_axis_are_not_single_open_fibres(self):
        for points in ([[5, 9], [30, 10], [15, 9.4], [15, 11]],
                       [[5, 9], [30, 11], [5, 11], [30, 9]],
                       [[5, 9], [20, 9], [15, 9]], [[5, 9], [5, 11], [20, 11], [5, 9]],
                       [[5, 9], [5, 9]], [[5, 9], [math.inf, 10]]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                self.run_axis(points=points)

    def test_joint_bisector_and_cumulative_distances_use_physical_lengths(self):
        summary, rows, _ = self.run_axis(points=[[16, 8], [20, 8], [20, 12]], step=2,
                                         pixel_size_xy_um=(1, 2))
        self.assertEqual(summary['length_um'], 12)
        self.assertAlmostEqual(summary['chord_um'], math.hypot(4, 8))
        self.assertEqual([row['distance_um'] for row in rows], [0, 2, 4, 8, 12])
        self.assertAlmostEqual(rows[2]['nx'], -2 / math.sqrt(5))
        self.assertAlmostEqual(rows[2]['ny'], 1 / math.sqrt(5))

    def test_variable_width_quartiles_use_only_valid_sections(self):
        self.mask[:] = False
        for k in range(5):
            self.mask[9-k:12+k, 3+7*k:10+7*k] = True
        manual = np.zeros_like(self.mask)
        manual[7, 34] = True
        summary, sections, _ = self.run_axis(points=[[6, 10], [34, 10]], step=7, manual_added=manual)
        self.assertEqual([row['width_px'] for row in sections], [3, 5, 7, 9, None])
        self.assertEqual((summary['q1_px'], summary['median_px'], summary['q3_px'], summary['iqr_px']),
                         (4.5, 6, 7.5, 3))

    def test_rotated_strips_at_multiple_widths_and_resolutions(self):
        for resolution in (1, 2):
            c = 45 * resolution
            y, x = np.indices((2*c + 1, 2*c + 1)) - c
            for angle in (0, 15, 30, 45, 60, 75, 90, 135):
                u, v = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                points = [[c + sign*u*30*resolution, c + sign*v*30*resolution] for sign in (-1, 1)]
                for width in (3, 8, 13):
                    with self.subTest(resolution=resolution, angle=angle, width=width):
                        mask = ((np.abs(x*u + y*v) <= 34*resolution)
                                & (np.abs(y*u - x*v) < .5*width*resolution))
                        summary, _, _ = self.run_axis(mask=mask, points=points, image=mask.astype(np.uint8),
                                                      pixel_size_xy_um=(1/resolution, 1/resolution))
                        self.assertEqual(summary['accepted'], summary['total'])
                        self.assertAlmostEqual(summary['length_um'], 60)
                        # The sampled mask can shift each cell boundary by half a diagonal.
                        self.assertAlmostEqual(summary['median_um'], width, delta=math.sqrt(2) / resolution)

    def test_semicircular_fibres_at_two_resolutions(self):
        for resolution in (1, 2):
            r = 25 * resolution
            centre = 35 * resolution
            y, x = np.indices((centre * 2 + 1, centre * 2 + 1))
            mask = (np.abs(np.hypot(x - centre, y - centre) - r) <= 3 * resolution) & (y >= centre)
            t = np.linspace(0, math.pi, 91)
            points = np.column_stack((centre + r * np.cos(t), centre + r * np.sin(t)))
            summary, _, _ = self.run_axis(mask=mask, points=points, image=mask.astype(np.uint8),
                                          pixel_size_xy_um=(1/resolution, 1/resolution), radius=10*resolution)
            self.assertAlmostEqual(summary['length_um'], 25*math.pi, delta=.01)
            self.assertAlmostEqual(summary['chord_um'], 50)
            self.assertAlmostEqual(summary['tortuosity_um'], math.pi/2, delta=.001)
            self.assertAlmostEqual(summary['median_um'], 6, delta=.6/resolution)

    def test_controlled_cancellation_and_invalid_options(self):
        with self.assertRaises(PipelineCancelled):
            self.run_axis(cancelled=lambda: True)
        checks = iter([False, False, False, True])
        with self.assertRaises(PipelineCancelled):
            self.run_axis(cancelled=lambda: next(checks))
        for options in (dict(radius=0), dict(radius=513), dict(radius=True), dict(step=0),
                        dict(step=101), dict(pixel_size_xy_um=(1, 0)), dict(image=self.image[1:]),
                        dict(pixel_size_xy_um=(1, 1e300)), dict(pixel_size_xy_um=(1e-300, 1)),
                        dict(manual_added=~self.mask), dict(clipped=np.zeros((4, 4), bool))):
            with self.subTest(options=list(options)), self.assertRaises(ValueError):
                self.run_axis(**options)

    def test_axis_validation_and_work_limits(self):
        validate_axis(self.mask, self.points)
        for points in (np.array(1), [[1, 5], [4]], [[True, 5], [7, 10]], [[3, 5], ['4', 8]]):
            with self.subTest(points=points), self.assertRaisesRegex(ValueError, 'invalid_axis'):
                validate_axis(self.mask, points)
        with self.assertRaisesRegex(ValueError, 'section_limit'):
            validate_axis(self.mask, [[1, 2]]*(MAX_AXIS_VERTICES + 1))
        mask = np.ones((3, MAX_SECTIONS + 1), bool)
        for step, radius in [(1, 1), (2, 512)]:
            with self.subTest(step=step, radius=radius), self.assertRaisesRegex(ValueError, 'section_limit'):
                self.run_axis(mask=mask, points=[[0, 1], [MAX_SECTIONS, 1]], image=mask.astype(np.uint8),
                              step=step, radius=radius)
