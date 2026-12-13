"""Independent geometric and intensity references for axial orientations."""
import json
import math
import unittest

import numpy as np

from src.app_settings import PipelineCancelled
from src.fiber_orientation import distributions, gradient_distribution, tangent_distribution


def _expected(weights):
    """Default half-open five-degree bins, indexed from positive X towards positive Y-up."""
    return [weights.get(i, 0.) for i in range(36)]


def _gradient_reference(image):
    """Scalar, whole-grid reference using symmetric pixel pairs and replicated edges."""
    pixels = np.pad(image.astype(np.int64), 2, mode='edge')
    weights = ((4, 5), (10, 8), (20, 10), (10, 8), (4, 5))

    def derivative(patch):
        return sum(a*int(row[3]-row[1]) + b*int(row[4]-row[0]) for row, (a, b) in zip(patch, weights))

    energy = [0] * 36
    for y, x in np.ndindex(image.shape):
        patch = pixels[y:y+5, x:x+5]
        dx, dy = derivative(patch), derivative(patch.T)
        direction = (90. - math.degrees(math.atan2(dy, dx))) % 180.
        energy[int(direction // 5)] += dx*dx + dy*dy
    total = sum(energy)
    return [value/total for value in energy] if total else [None]*36


class FiberOrientationTests(unittest.TestCase):
    def test_local_gradient_matches_java_reference_on_uint16_ramp(self):
        # Directionality 738176d local_gradient_orientation + ImageJ a376e43
        # Convolver.convolveFloat, run in isolation. prepareBins includes both
        # endpoints: 37 entries from 0 to 180, with the last folded into 0.
        y, x = np.mgrid[:127, :191]
        image = ((373*x + 191*y + 13*x*y) % 65536).astype(np.uint16)
        expected = [
            .01028737776923, .02920925808218, .07041310156217, .05246599587132,
            .10409309434880, .11064755851882, .10071632295196, .07845171405792,
            .08819516218703, .09949784312991, .04177218638449, .04763996998061,
            .05234363795619, .03524699092182, .02289441810608, .02839375046329,
            .01002902074035, .00470135347639, .00000506651588, .00000544015557,
            .00000446823335, .00000399481735, .00000773308522, .00000723828077,
            .00000895917539, .00001874457495, .00001444499159, .00001783739613,
            .00002217853676, .00004645486663, .00002530862071, .00000704383137,
            .00002871792700, .00003808509470, .00001558251897, .01272394486909,
        ]
        np.testing.assert_allclose(gradient_distribution(image, block=33), expected, atol=2e-8, rtol=0)

    def test_all_boundaries_are_half_open_and_invariant_to_reversal(self):
        for k in range(36):
            for offset in (-1e-7, 0., 1e-7):
                degrees = 5*k + offset
                angle = math.radians(degrees)
                points = [(0., 0.), (math.cos(angle), -math.sin(angle))]
                index = (k-1) % 36 if offset < 0 else k
                with self.subTest(degrees=degrees):
                    self.assertEqual(tangent_distribution(points)[index], 1.)
                    self.assertEqual(tangent_distribution(points[::-1])[index], 1.)

    def test_length_weighting_zero_segments_and_image_y_direction(self):
        # Three horizontal pixels in two pieces and four vertical pixels in one.
        points = [[1, 1], [2, 1], [4, 1], [4, 1], [4, 5]]
        self.assertEqual(tangent_distribution(points), _expected({0: 3/7, 18: 4/7}))
        self.assertEqual(tangent_distribution(points[::-1]), _expected({0: 3/7, 18: 4/7}))
        self.assertEqual(tangent_distribution([[1, 1], [1, 1]]), [None]*36)
        self.assertEqual(tangent_distribution([[0, 0], [1, 1]]), _expected({27: 1.}))
        self.assertEqual(tangent_distribution([[0, 1], [1, 0]]), _expected({9: 1.}))

    def test_anisotropy_changes_angles_and_lengths_but_not_the_image_histograms(self):
        # 3-4-5 triangle sides become 6, 2, sqrt(40). The rising diagonal
        # rotates from 53.13 degrees in pixels to 18.43 degrees in physical space.
        points = [(0, 0), (3, 0), (3, 4), (6, 0)]
        y, x = np.indices((7, 10), dtype=np.uint16)
        whole = gradient_distribution(200*x)
        rows = distributions(points, 100*y, scale=(2., .5), whole=whole)
        self.assertEqual([(r['start_deg'], r['stop_deg']) for r in rows], [(i, i+5) for i in range(0, 180, 5)])
        self.assertEqual([r['axis_px'] for r in rows], _expected({0: 3/12, 18: 4/12, 10: 5/12}))
        total = 8 + math.sqrt(40)
        physical = _expected({0: 6/total, 18: 2/total, 3: math.sqrt(40)/total})
        np.testing.assert_allclose([r['axis_um'] for r in rows], physical, atol=1e-15)
        self.assertEqual([r['gradient_crop'] for r in rows], _expected({0: 1.}))
        self.assertEqual([r['gradient_plane'] for r in rows], _expected({18: 1.}))
        json.dumps(rows, allow_nan=False)

    def test_absent_calibration_plane_and_flat_intensities_are_undefined(self):
        for dtype, level in ((np.uint8, 0), (np.uint16, 65535)):
            grid = np.full((4, 7), level, dtype)
            rows = distributions([[1, 1], [4, 1]], grid)
            self.assertEqual([r['axis_px'] for r in rows], _expected({0: 1.}))
            for name in ('axis_um', 'gradient_crop', 'gradient_plane'):
                self.assertEqual([r[name] for r in rows], [None]*36)
            json.dumps(rows, allow_nan=False)

    def test_tiled_gradient_matches_direct_reference_at_seams_and_corners(self):
        # Non-contiguous, non-square, partial last blocks and strong border contrast.
        data = np.random.default_rng(47).integers(0, 65536, (9, 26), dtype=np.uint16)
        image = data[:, ::2]
        image[0, 0], image[-1, -1] = 65535, 0
        before = image.copy()
        image.flags.writeable = False
        expected = _gradient_reference(image)
        for block in (1, 2, 3, 5, 9, 16, 768):
            with self.subTest(block=block):
                actual = gradient_distribution(image, block=block)
                np.testing.assert_allclose(actual, expected, atol=1e-14, rtol=1e-13)
                self.assertAlmostEqual(sum(actual), 1.)
        np.testing.assert_array_equal(image, before)

    def test_brightness_inversion_and_low_uint16_bits(self):
        # Entirely within a single 8-bit display level. Contrast inversion
        # changes the gradient sign but leaves an axial distribution unchanged.
        y, x = np.indices((8, 11), dtype=np.uint16)
        small = (5*x + 3*y).astype(np.uint8)
        expected = _gradient_reference(small)
        for image in (small, 32768+small.astype(np.uint16), 65535-small.astype(np.uint16)):
            np.testing.assert_allclose(gradient_distribution(image, block=3), expected, atol=1e-14)

    def test_cancellation_propagates_before_the_next_block(self):
        calls = []

        def check():
            calls.append(1)
            if len(calls) == 3:
                raise PipelineCancelled()

        image = np.arange(80, dtype=np.uint16).reshape(8, 10)
        with self.assertRaises(PipelineCancelled):
            gradient_distribution(image, check=check, block=3)
        self.assertEqual(len(calls), 3)

    def test_invalid_calibration_cannot_produce_a_physical_histogram(self):
        for scale in ((0, 1), (1, -1), (math.nan, 1), (1, math.inf), (1.,), (1., 1., 1.)):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                tangent_distribution([[0, 0], [3, 4]], scale)

    def test_invalid_axes_and_intensity_grids(self):
        for points in ([[0., 1.], [math.inf, 2.]], [[math.nan, 0.]], [[0., 1., 2.]], [0., 1.]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                tangent_distribution(points)
        for image in (np.zeros((2, 3, 4), np.uint8), np.zeros((4, 4), np.int16), np.ones((5, 5)),
                      np.empty((0, 3), np.uint8), np.empty((2, 0), np.uint16),
                      np.ones((3, 2), np.uint32), np.ones((3, 2), np.uint64)):
            with self.subTest(shape=image.shape, dtype=image.dtype), self.assertRaises(ValueError):
                gradient_distribution(image)
        with self.assertRaises(ValueError):
            gradient_distribution(np.ones((3, 4), np.uint8), block=0)


if __name__ == '__main__':
    unittest.main()
