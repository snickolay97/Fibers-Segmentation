"""Convention and rejection checks for native and normalized annotation polygons."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from src import yolo_polygons as yolo
from src.app_settings import PipelineCancelled


def box(x, y, w=16, h=16):
    return np.array([[x, y], [x+w, y], [x+w, y+h], [x, y+h]], float)


def full(points, profile='pixel_edges', shape=(64, 64), output=(64, 64)):
    x, y, crop = yolo.rasterize_polygon(points, profile, shape, output)
    result = np.zeros(shape, bool)
    assert crop.dtype == np.bool_
    assert 0 <= x <= shape[1]-crop.shape[1] and 0 <= y <= shape[0]-crop.shape[0]
    result[y:y+crop.shape[0], x:x+crop.shape[1]] = crop
    return result


class GeometryTests(unittest.TestCase):
    def test_different_conventions_same_txt(self):
        points = box(16, 16) / 64
        self.assertEqual(full(points).sum(), 256)
        self.assertEqual(full(points, 'pixel_indices').sum(), 289)
        self.assertEqual(full(points, 'legacy').sum(), 289)
        np.testing.assert_array_equal(full(points), full(box(16, 16, 15, 15)/64, 'pixel_indices'))

    def test_edge_ties_and_adjacent_faces(self):
        for start in [16, 16.5, 16.5-1/512, 16.5+1/512]:
            a = full(box(start, start)/64)
            b = full(box(start+16, start)[::-1]/64)
            self.assertEqual((a & b).sum(), 0)
            self.assertEqual((a | b).sum(), 512)
            self.assertEqual(a[16, 16], start <= 16.5)
        corners = box(16, 16)
        a = full(corners[[0, 1, 2]]/64)
        b = full(corners[[0, 2, 3]]/64)
        self.assertEqual([a.sum(), b.sum(), (a & b).sum()], [136, 120, 0])
        np.testing.assert_array_equal(a | b, full(corners/64))

    def test_concave_and_clipped_window(self):
        from src.polygon_geometry import edge_mask
        vertices = [(2, 2), (10, 2), (10, 12), (8, 12), (8, 5), (4, 5), (4, 12), (2, 12)]
        target = np.zeros((14, 14), bool)
        target[2:12, 2:10] = True
        target[5:12, 4:8] = False
        np.testing.assert_array_equal(edge_mask(vertices, target.shape), target)
        np.testing.assert_array_equal(edge_mask(vertices[::-1], (6, 7), origin=(3, 3)), target[3:9, 3:10])
        self.assertEqual(full(box(16, 16, 0.25, 16)/64).sum(), 0)
        self.assertEqual(full(box(16.25, 16, 0.5, 40)/64).sum(), 40)

    def test_padded_corners_and_non_square(self):
        self.assertEqual(full(box(48, 8, 12, 32)/64, shape=(48, 56)).sum(), 256)
        self.assertEqual(full(box(56, 8, 8, 32)/64, shape=(48, 56)).sum(), 0)
        self.assertEqual(full(box(0, 0, 1, 1), shape=(42, 73), output=(42, 73)).sum(), 42*73)
        self.assertEqual(full(box(48, 48)/64).sum(), 256)
        self.assertEqual(full(box(16, 16)/64, shape=(96, 128)).sum(), 1024)

    def test_index_grid_first_and_noninteger_inverse_scale(self):
        p = box(16, 16, 15, 15)/64
        for source, size in [(64, 16), (96, 24), (128, 32)]:
            a = full(p, 'pixel_indices', (source, source))
            self.assertEqual(a.sum(), size*size)
            np.testing.assert_array_equal(a, full(box(16, 16)/64, shape=a.shape))
        self.assertEqual(full(p, 'legacy', (128, 128)).sum(), 961)
        self.assertEqual(full(box(56, 1, 4, 8)/64, 'pixel_indices', (48, 56)).sum(), 0)
        digital = np.zeros((64, 64), np.uint8)
        triangle = np.array([(9, 7), (36, 19), (22, 40)], np.int32)
        cv2.drawContours(digital, [triangle], -1, 255, -1)
        xx = np.floor((np.arange(96) + 0.5) * 64/96).astype(int)
        actual = full(triangle/64, 'pixel_indices', (83, 96))
        np.testing.assert_array_equal(actual, digital[xx[:83, None], xx] > 0)

    def test_decimal_precision_and_legacy_truncation(self):
        legacy = []
        for start in (16, 17, 18):
            poly = np.round(box(start, start)/1500, 6)
            kw = dict(shape=(80, 80), output=(1500, 1500))
            legacy.append(full(poly, 'legacy', **kw).sum())
            self.assertEqual(full(poly, **kw).sum(), 256)
            self.assertEqual(full(poly, 'pixel_indices', **kw).sum(), 289)
        self.assertEqual(legacy, [256, 324, 289])
        for p in [box(3.5, 4)/64, box(48, 48)/64]:
            with self.assertRaises(ValueError):
                full(p, 'pixel_indices')

    def test_normalization_restores_ties_without_absorbing_a_distinct_position(self):
        exact = box(3.5, 3.5)/1500
        for _ in range(10):
            exact = (exact*1500)/1500
        m = full(exact, shape=(64, 64), output=(1500, 1500))
        self.assertTrue(m[3, 3])
        self.assertEqual(m.sum(), 256)
        shifted = np.nextafter(box(16.5, 16.5)/64, np.inf)
        self.assertFalse(full(shifted)[16, 16])

    def test_no_accidental_closure_after_index_rounding(self):
        vertices = box(16, 16)/64
        closed = np.vstack([vertices, vertices[0]])
        self.assertEqual(len(yolo.validate_indices(closed, (64, 64))), 4)
        closed[-1, 1] += 1e-7
        with self.assertRaises(ValueError):
            yolo.validate_indices(closed, (64, 64))
        with self.assertRaises(ValueError):
            yolo.validate_indices(vertices, (1_000_000, 1_000_000))

    def test_cancellation_and_unsupported_profile(self):
        with self.assertRaises(PipelineCancelled):
            yolo.rasterize_polygon(box(16, 16)/64, 'pixel_edges', (64, 64), (64, 64),
                                   cancelled=lambda: True)
        with self.assertRaises(ValueError):
            full(box(16, 16)/64, 'automatic')


class LabelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.txt = Path(tmp.name) / 'input.txt'

    def test_accept_single_closure_and_retain_source_line(self):
        self.txt.write_text('\n0 .25 .25 .5 .25 .5 .5 .25 .5 .25 .25\n', encoding='utf-8-sig')
        (line, label, p), = yolo.iter_polygons(self.txt, 'pixel_edges')
        self.assertEqual((line, label), (2, 0))
        np.testing.assert_array_equal(p, box(16, 16)/64)
        self.assertEqual(yolo.read_yolo_polygons(self.txt)[0][1].shape, (5, 2))

    def test_reject_reverse_rotated_duplicate_even_with_class_conflict(self):
        for row in ['1 .5 .5 .5 .25 .25 .25 .25 .5', '0 .25 .25 .375 .25 .5 .25 .5 .5 .25 .5']:
            self.txt.write_text('0 .25 .25 .5 .25 .5 .5 .25 .5\n\n'+row, encoding='utf-8')
            self.assertEqual(len(list(yolo.iter_polygons(self.txt, 'legacy'))), 2)
            with self.assertRaisesRegex(ValueError, r'input\.txt.*1.*3'):
                list(yolo.iter_polygons(self.txt, 'pixel_edges'))

    def test_reject_degenerate_repeated_crossing_and_touching(self):
        for coords in [
            '0 0 .25 .25 .5 .5', '0 0 1 0 1 0 1 1',
            '0 0 1 0 .5 0 1 1', '0 0 1 1 0 1 1 0',
            '.125 .125 .625 .625 .25 .625 .75 .125',
            '0 0 1 0 1 1 .5 0 0 1', '0 0 1 0 1 1 0 0 0 1',
        ]:
            self.txt.write_text('\n\n0 '+coords, encoding='utf-8')
            with self.subTest(coords=coords), self.assertRaisesRegex(ValueError, r'input\.txt.*3'):
                list(yolo.iter_polygons(self.txt, 'pixel_edges'))
        self.assertEqual(len(yolo.read_yolo_polygons(self.txt)), 1)

    def test_original_syntax_and_class_checks(self):
        for row in ['7 0 0 1 0 0 1', '0 0 0 1 0 0 inf', '0 0 0 1 0 0 nan', '1 0 0 1 0',
                    '1 0 0 1.5 0 0 1', '0 nan 0 1 1 0 1', '1 0 0 x 1 0 1']:
            self.txt.write_text(row, encoding='utf-8')
            with self.subTest(row=row), self.assertRaises(ValueError):
                yolo.read_yolo_polygons(self.txt)
