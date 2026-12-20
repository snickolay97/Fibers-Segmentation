"""Exercise CLI process behavior and saved PNGs on real temporary files."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image
import tifffile

import main
from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import mask_measurement_inputs, service
from src.desktop.object_merging import exact_objects
from src.desktop.project import Project, atomic_json
from src.desktop.storage_names import filesystem_path
from src.desktop.training_annotations import AnnotationSession
from src.overview_reconstructor import HighResOverviewReconstructor
from src.partition_geometry import checked_imwrite, png_shape, read_tile_image
from src.tile_manager import TileManager


class ScienceIOTests(unittest.TestCase):
    def setUp(self):
        parent = Path(tempfile.gettempdir())
        temp = tempfile.TemporaryDirectory(dir=filesystem_path(parent))
        self.addCleanup(temp.cleanup)
        self.root = parent / Path(temp.name).name

    def cli(self, *args):
        script = Path(__file__).resolve().parents[1] / 'main.py'
        return subprocess.run(  # noqa: S603 - Fixed Python and CLI, test cases supply literal options.
            [sys.executable, '-B', str(script), *args],
            cwd=self.root, capture_output=True, timeout=60)

    def test_help_and_invalid_options_do_no_work(self):
        source = self.root / 'data' / '1_raw_large_images'
        source.mkdir(parents=True)
        tifffile.imwrite(source / 'unselected.tif', np.zeros((16, 16), np.uint8))
        before = set(self.root.rglob('*'))
        help_result = self.cli('--help')
        self.assertEqual(help_result.returncode, 0)
        self.assertIn(b'--mode', help_result.stdout)
        self.assertNotIn(b'Initializing', help_result.stdout)
        self.assertEqual(set(self.root.rglob('*')), before)
        for args in (('--bad-flag',), ('--mode', 'manage_tiles'), ('--dataset', 'sim')):
            self.assertEqual(self.cli(*args).returncode, 2)
            self.assertEqual(set(self.root.rglob('*')), before)

    def test_cli_leaves_unrelated_implicit_raw_dataset_in_place(self):
        settings = PipelineSettings(target_size=64, overview_size=96)
        raw = self.root / 'data' / '3_raw_sliced_tiles_1500' / 'sim'
        selected = self.root / 'tiles' / 'sim'
        for folder, value in ((selected, 45), (raw, 119)):
            pixels = np.full((18, 18), value, np.uint8)
            manifest = SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'sim', folder)
        filename = manifest['tiles'][0]['filename']
        before = (raw / filename).read_bytes()
        result = self.cli('--mode', 'manage_tiles', '--output-dir', 'tiles', '--dataset', 'sim', '--exclude', '1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((selected / 'excluded_tiles' / filename).is_file())
        self.assertFalse((raw / 'excluded_tiles').exists())
        self.assertEqual((raw / filename).read_bytes(), before)

    def test_cli_rejects_invalid_dataset_and_tile_syntax_before_running(self):
        for tail in (('extract_features', '--dataset', ''), ('extract_features', '--dataset', '../other'),
                     ('manage_tiles', '--dataset', 'sim', '--exclude', '1,,2'),
                     ('manage_tiles', '--dataset', 'sim', '--exclude', '0-2')):
            with self.subTest(tail=tail):
                result = self.cli('--mode', *tail)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertIn(b'usage:', result.stderr)
                self.assertFalse(list(self.root.iterdir()))

    def test_cli_keyboard_interrupt_produces_one_cancellation_summary(self):
        output = io.StringIO()
        with patch('src.pipeline_manager.BiomedicalPipelineManager.run', side_effect=KeyboardInterrupt), \
                redirect_stdout(output):
            self.assertEqual(main.main(['--mode', 'extract_features']), 130)
        self.assertTrue(json.loads(output.getvalue())['cancelled'])

    def test_cli_reports_mixed_batch_and_returns_failure(self):
        source = self.root / 'source'
        source.mkdir()
        (source / 'broken.tif').write_bytes(b'not TIFF')
        tifffile.imwrite(source / 'good.tif', np.zeros((16, 16), np.uint8))
        result = self.cli('--input-dir', 'source', '--output-dir', 'tiles')
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'broken.tif', result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual((summary['processed'], summary['failed']), (1, 1))
        self.assertTrue((self.root / 'tiles' / 'good').is_dir())
        self.assertFalse((self.root / 'tiles' / 'broken').exists())
        result = self.cli('--mode', 'extract_features', '--dataset', 'good',
                          '--output-dir', 'tiles', '--features-dir', 'features')
        self.assertEqual(result.returncode, 0)
        summary = json.loads(result.stdout)
        self.assertEqual(summary['processed'], 1)
        self.assertTrue(Path(summary['datasets'][0]['features']['csv_path']).is_file())

    @unittest.skipUnless(os.name == 'nt', 'Windows path API')
    def test_png_read_write_and_headers_cross_win32_boundary(self):
        image = np.arange(50, dtype=np.uint16).reshape(5, 10) * 1234
        for length in (250, 259, 260, 265, 280):
            for letter in ('X', 'Я'):
                with self.subTest(length=length, letter=letter):
                    count = length - len(str(self.root)) - 5
                    if count <= 0 or count > 251:
                        continue
                    path = self.root / (letter * count + '.png')
                    self.assertEqual(len(str(path)), length)
                    checked_imwrite(path, image)
                    for filename in (path, filesystem_path(path)):
                        self.assertEqual(png_shape(filename), image.shape)
                        np.testing.assert_array_equal(read_tile_image(filename, cv2.IMREAD_UNCHANGED), image)

    def test_uint16_map_shows_labels_and_boundaries_after_rgb_decode(self):
        raw = np.zeros((132, 282), np.uint16)
        raw[4:16, 8:20] = raw[4:16, 138:150] = 65535
        before = raw.copy()
        settings = PipelineSettings(target_size=128, overview_size=400, save_raw_tiles=True)
        out, raw_out = self.root / 'out', self.root / 'raw' / 'sim'
        SmartSlicer(settings=settings).slice((raw >> 8).astype(np.uint8), raw, raw > 0,
                                             'sim', out, raw_out)
        initial = next((out / 'overview').glob('*MAP*.png'))
        with Image.open(initial) as image:
            first = np.asarray(image.convert('RGB'))
        self.assertTrue(np.any(np.all(first == (220, 220, 0), axis=2)))
        self.assertTrue(np.any(first[:, :, 1] > first[:, :, 0]))
        TileManager(output_dir=raw_out.parent).exclude('sim', [1])
        result = HighResOverviewReconstructor().reconstruct_dataset(raw_out, target_dim=400)
        with Image.open(result) as image:
            rebuilt = np.asarray(image.convert('RGB'))
        self.assertTrue(np.any(np.all(rebuilt == (220, 220, 0), axis=2)))
        self.assertTrue(np.any(rebuilt[:, :, 0] > rebuilt[:, :, 1]))
        self.assertTrue(np.any(rebuilt[:, :, 1] > rebuilt[:, :, 0]))
        np.testing.assert_array_equal(raw, before)
        native = read_tile_image(raw_out / 'native' / 'native_0001.png', cv2.IMREAD_UNCHANGED)
        self.assertEqual(native.dtype, np.uint16)
        self.assertEqual(native.max(), 65535)

    @unittest.skipUnless(os.name == 'nt', 'Windows path API')
    def test_atomic_json_handles_long_staging_and_final_names(self):
        for length in (236, 278):
            path = self.root / ('z' * (length - len(str(self.root)) - 18)) / 'annotations.json'
            self.assertEqual(len(str(path)), length)
            atomic_json(path, {'n': 1}, create=True)
            with self.assertRaises(FileExistsError):
                atomic_json(path, {'n': 9}, create=True)
            self.assertEqual(json.loads(filesystem_path(path).read_bytes()), {'n': 1})
            atomic_json(path, {'n': 2})
            self.assertEqual(json.loads(filesystem_path(path).read_bytes()), {'n': 2})
            self.assertFalse(list(filesystem_path(path.parent).glob('*.tmp-*')))

    @unittest.skipUnless(os.name == 'nt', 'Windows path API')
    def test_annotation_exchange_keeps_plain_paths_and_long_files_readable(self):
        folder = self.root / ('y' * (241 - len(str(self.root)) - 1))
        target = folder / 'export'
        self.assertGreater(len(str(target / 'instances.tif')), 259)
        raw = np.arange(400, dtype=np.uint16).reshape(20, 20)
        session = AnnotationSession(raw, np.ones_like(raw, bool), {'source_id': 'synthetic'})
        expected = np.zeros_like(raw, bool)
        expected[2:9, 4:14] = True
        ident = session.create_object(mask=expected)
        session.set_class(0)
        session.confirm()
        report = session.export(target)
        self.assertEqual(report['path'], str(target))
        restored = AnnotationSession.import_export(target)
        np.testing.assert_array_equal(restored.image, raw)
        np.testing.assert_array_equal(restored.objects[ident]['mask'], expected)
        with self.assertRaises(ValueError):
            session.export(target)

    @unittest.skipUnless(os.name == 'nt', 'Windows path API')
    def test_published_long_mask_path_can_be_reopened_and_measured(self):
        root = self.root / ('x' * max(1, 155 - len(str(self.root)) - 1))
        settings = PipelineSettings(target_size=128, overview_size=200)
        project = Project.create(root / 'project.json', settings=settings.to_dict())
        pixels = np.zeros((40, 52), np.uint8)
        pixels[3:19, 10:26] = 200
        base = root / 'tiles'
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'synthetic', base)
        dataset = dict(id='test', name='synthetic', path=str(base), labels_dir=None, reviewed=True,
                       results_current=False, settings=project.settings)
        project.datasets.append(dataset)
        project.save()
        service.extract(project, 'test', labels_mode='auto')
        reopened = Project.load(project.path)
        saved = reopened.get_dataset('test')
        self.assertEqual(Path(saved['results_dir']).parent.parent, root / 'measurements')
        _, rows = service.read_results(saved)
        self.assertEqual(len(rows), 1)
        tile = rows[0]['Tile_Name']
        path = Path(saved['results_dir']) / 'verification_masks' / 'object_locations' / tile / 'obj_001.png'
        self.assertGreaterEqual(len(str(path)), 260)
        self.assertTrue(filesystem_path(path).is_file())
        self.assertEqual(len(exact_objects(saved, tile, rows)), 1)
        snapshots = {}
        result, = mask_measurement_inputs.iter_measurements(reopened, saved, rows,
                                                           include_intensity=False, snapshots=snapshots)
        self.assertEqual(result['area_px2'], 256)
        self.assertTrue(mask_measurement_inputs.inputs_are_current(reopened, snapshots))
