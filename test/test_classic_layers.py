"""Analytical checks on synthetic 2D fields and non-destructive native drafts."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile
from skimage import filters

from src.app_settings import PipelineCancelled, PipelineSettings
from src.classic_layers import DEFAULTS, plan_region, run_classic, validate_params
from src.desktop import classic_io, service
from src.desktop.microscopy_import import MicroscopyImportError, _read_instance_map
from src.desktop.project import Project
from src.tile_edits import file_sha256


class ClassicTests(unittest.TestCase):
    def test_integer_threshold_both_polarities_zero_and_validity(self):
        image = np.array([[0, 256, 511, 65535, 0]], np.uint16)
        valid = np.array([[1, 1, 1, 1, 0]], bool)
        p = dict(method='manual', low=0, high=256)
        foreground = run_classic(image, p, valid=valid)
        self.assertEqual(foreground.summary['coverage'], .5)
        self.assertEqual(foreground.components[0]['sum_raw'], 256)
        inverse = run_classic(image, dict(p, polarity='dark'), valid=valid)
        np.testing.assert_array_equal(foreground.mask ^ inverse.mask, valid)
        self.assertEqual(inverse.components[0]['sum_raw'], 511 + 65535)
        self.assertEqual(image.tolist(), [[0, 256, 511, 65535, 0]])
        self.assertEqual(valid.tolist(), [[True, True, True, True, False]])

    def test_automatic_cut_uses_entire_native_roi(self):
        image = np.array([[0, 455, 498, 500, 65535], [400, 491, 502, 509, 65000]], np.uint16)
        region = image < 1000
        for method in ('otsu', 'li', 'triangle', 'yen'):
            with self.subTest(method=method):
                cutoff = getattr(filters, 'threshold_'+method)(image[region])
                result = run_classic(image, dict(method=method), roi=region)
                self.assertEqual(result.summary['cutoff'], float(cutoff))
                np.testing.assert_array_equal(result.threshold, (image > cutoff) & region)
                constant = run_classic(np.full_like(image, 99), dict(method=method, polarity='dark'))
                self.assertTrue(constant.summary['constant'])
                self.assertFalse(constant.mask.any())

    def test_halo_matches_full_grid_and_preserves_roi_boundary(self):
        image = np.random.default_rng(9).integers(0, 65536, (65, 75), dtype=np.uint16)
        roi = np.zeros_like(image, bool)
        roi[20:40, 31:52] = True
        for background in ('rolling_ball', 'paraboloid', 'opening', 'none'):
            for filt in ('gaussian', 'median', 'outliers'):
                with self.subTest(background=background, filter=filt):
                    params = dict(background=background, radius=3, filter=filt, method='manual', low=0)
                    left, top, right, bottom = plan_region(params, image.shape, (31, 20, 52, 40))
                    window = np.s_[top:bottom, left:right]
                    result = run_classic(image[window], params, roi=roi[window], source_shape=image.shape,
                                         origin=(left, top))
                    full = run_classic(image, params)
                    np.testing.assert_array_equal(result.filtered[roi[window]], full.filtered[roi])
                    np.testing.assert_allclose(result.background[roi[window]], full.background[roi])
                    self.assertEqual(result.summary['source_edge'], 0)
                    self.assertEqual(result.summary['seam'], 0)
                    self.assertEqual(result.summary['roi_edge'], 1)

    def test_morphology_connectivity_and_inaccessible_holes(self):
        image = np.zeros((13, 13), np.uint8)
        image[3:10, 3:10] = 100
        image[5, 7] = 0
        image[8, 6] = 0
        before = image.copy()
        valid = np.ones_like(image, bool)
        valid[5, 7] = False
        result = run_classic(image, dict(method='manual', morphology='fill'), valid=valid)
        self.assertEqual(result.summary['before_morph_px'], 47)
        self.assertEqual(result.summary['after_morph_px'], 48)
        self.assertFalse(result.mask[5, 7])
        self.assertEqual(result.components[0]['perimeter_px'], 32)
        self.assertEqual(result.components[0]['seam'], True)
        diagonal = run_classic(np.eye(2, dtype=np.uint8), dict(method='manual'))
        self.assertEqual(diagonal.summary['kept'], 1)
        self.assertEqual(diagonal.components[0]['perimeter_px'], 8)
        for op in ('erode', 'open', 'close', 'dilate'):
            edited = run_classic(image, dict(method='manual', morphology=op), valid=valid)
            self.assertFalse(edited.mask[5, 7])
        np.testing.assert_array_equal(image, before)

    def test_technical_seam_does_not_exclude_particles(self):
        grid = np.zeros((12, 16), np.uint8)
        grid[0, 4] = grid[6, 0] = grid[6, 10] = grid[6, 14] = 1
        roi = np.ones_like(grid, bool)
        roi[:, 11:13] = False
        result = run_classic(grid, dict(method='manual', exclude_source=True, exclude_roi=True),
                             origin=(7, 0), source_shape=(40, 30), roi=roi)
        self.assertEqual(result.summary['excluded_edge'], 2)
        self.assertEqual(result.summary['seam'], 1)
        self.assertEqual(result.summary['kept'], 2)
        self.assertEqual(result.labels[6, 0], 1)
        self.assertEqual(result.labels[6, 14], 2)
        self.assertEqual(result.components['instance_id'].tolist(), [0, 1, 0, 2])

    def test_shape_area_rejections_reported_and_logical_ops_are_copies(self):
        image = np.zeros((20, 16), np.uint16)
        image[0, 0] = image[2:5, 2:6] = image[8:16, 12] = 512
        r = run_classic(image, dict(method='manual', min_area=2, min_circularity=50))
        self.assertEqual(r.summary['kept'], 1)
        self.assertAlmostEqual(r.components['circularity'][1], 4*np.pi*12/14**2)
        self.assertEqual(r.components['reject_circularity'].tolist(), [False, False, True])
        a = image > 0
        b = np.zeros_like(a)
        b[1:6, 4:10] = True
        aa, bb = a.copy(), b.copy()
        for op, mask in (('intersection', a & b), ('union', a | b), ('xor', a ^ b), ('difference', a & ~b)):
            result = run_classic(image, {}, reference=a, binary=b, operation=op)
            np.testing.assert_array_equal(result.mask, mask)
        np.testing.assert_array_equal(aa, a)
        np.testing.assert_array_equal(bb, b)

    def test_limits_and_strict_types(self):
        for bad in (dict(filter='noise'), dict(radius=0), dict(low=True), dict(high=65536),
                    dict(low=15, high=2), dict(min_area=4, max_area=3), dict(code='unknown')):
            with self.assertRaises(ValueError):
                validate_params(bad)
        with self.assertRaises(ValueError):
            plan_region(DEFAULTS, (10000, 10000))
        with self.assertRaises(ValueError):
            run_classic(np.ones((3, 2), np.uint8), {}, roi=np.zeros((3, 2), bool))
        with self.assertRaises(ValueError):
            run_classic(np.ones((3, 2), np.uint8), {}, binary=np.zeros((2, 3), bool))
        with self.assertRaises(PipelineCancelled):
            run_classic(np.ones((3, 2), np.uint8), {}, cancelled=lambda: True)


class LayerFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_one_bit_binary_tiff_keeps_grid_and_is_not_an_instance_map(self):
        path = self.root/'binary.tif'
        mask = np.eye(7, 13, dtype=bool)
        mask[0, -1] = True
        tifffile.imwrite(path, mask, photometric='minisblack')
        with tifffile.TiffFile(path) as tif:
            self.assertEqual(tif.pages[0].bitspersample, 1)
        with self.assertRaises(MicroscopyImportError):
            _read_instance_map(path, mask.shape)
        valid = np.ones_like(mask)
        loaded, digest = classic_io.load_binary(path, valid)
        np.testing.assert_array_equal(loaded, mask)
        self.assertEqual(digest, file_sha256(path))
        valid[0, -1] = False
        with self.assertRaisesRegex(ValueError, 'classic_binary'):
            classic_io.load_binary(path, valid)

    def test_export_is_complete_versioned_cancellable_and_lossless(self):
        image = np.array([[0, 12, 65, 580], [256, 511, 512, 65535]], np.uint16)
        valid = np.ones_like(image, bool)
        result = run_classic(image, dict(method='manual', low=256))
        args = self.root, image, valid, valid, result, dict(channel=0, plane=0)
        first = classic_io.export_layers(*args)
        self.assertEqual(first.name, 'Classic_001')
        self.assertEqual(classic_io.export_layers(*args).name, 'Classic_002')
        manifest = json.loads((first/'manifest.json').read_bytes())
        for file, sha in manifest['files'].items():
            self.assertEqual(sha, file_sha256(first/file))
        with (first/'particles.csv').open(encoding='utf-8-sig') as stream:
            row, = csv.DictReader(stream)
            self.assertEqual(int(row['sum_raw']), 66814+580)
        loaded, digest = classic_io.load_binary(first/'mask.tif', valid)
        self.assertEqual(digest, manifest['files']['mask.tif'])
        np.testing.assert_array_equal(loaded, result.mask)
        np.testing.assert_array_equal(tifffile.imread(first/'instances.tif'), result.labels)
        with self.assertRaises(ValueError):
            classic_io.load_binary(first/'filtered.tif', valid)
        with self.assertRaises(PipelineCancelled):
            classic_io.export_layers(*args, cancelled=lambda: True)
        self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_source_tile_and_changed_source_are_checked(self):
        settings = PipelineSettings(target_size=128, overview_size=256, save_raw_tiles=True)
        project = Project.create(self.root/'case'/'project.json', settings=settings.to_dict())
        path = self.root/'sample.tif'
        image = np.zeros((80, 205), np.uint16)
        image[20:36, 21:46] = image[30:42, 150:166] = 55053
        tifffile.imwrite(path, image)
        source, = service.add_sources(project, [path])
        bundle = classic_io.load_source(source, 0, 0, project=project)
        np.testing.assert_array_equal(bundle['pixels'], image)
        dataset = project.get_dataset(service.prepare(project)['datasets'][0])
        record = service.tile_records(dataset)[-1]
        previous = Path(project.path).read_bytes()
        data = classic_io.load_tile(project, dataset, record)
        x, y = data['origin']
        h, w = data['valid'].shape
        np.testing.assert_array_equal(data['pixels'], image[y:y+h, x:x+w]*data['valid'])
        self.assertEqual(previous, Path(project.path).read_bytes())
        tifffile.imwrite(source['path'], image+1)
        with self.assertRaisesRegex(ValueError, 'classic_changed'):
            classic_io.load_source(source, 0, 0, project=project)

    def test_large_source_crop_keeps_halo_and_exact_origin(self):
        image = np.zeros((3000, 3000), np.uint8)
        image[1400:1500, 1100:1200] = 254
        path = self.root/'large.tif'
        tifffile.imwrite(path, image)
        box = (1100, 1400, 1200, 1500)
        src = classic_io.load_source(dict(path=str(path)), 0, 0, bbox=box)
        x, y = src['origin']
        x0, y0, x1, y1 = src['limits']
        self.assertEqual((x+x0, y+y0, x+x1, y+y1), box)
        self.assertEqual((x0, y0), (classic_io.MARGIN, classic_io.MARGIN))
        region = np.zeros_like(src['pixels'], bool)
        region[y0:y1, x0:x1] = True
        result = run_classic(src['pixels'], dict(method='manual', filter='gaussian'), roi=region,
                             source_shape=src['source_shape'], origin=src['origin'])
        self.assertEqual(result.summary['roi_edge'], 1)
        self.assertEqual(result.summary['seam'], 0)
        self.assertEqual(result.summary['source_edge'], 0)
