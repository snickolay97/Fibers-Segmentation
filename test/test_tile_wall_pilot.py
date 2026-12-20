"""CLI checks on synthetic TIFFs and native ownership masks."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np
import tifffile


TOOL = Path(__file__).resolve().parents[1] / 'tools' / 'tile_wall_pilot.py'


class TileWallPilotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.dataset = self.directory / 'dataset'
        self.manifest = self.dataset / 'overview' / 'synthetic_tiles_coords.json'
        self.manifest.parent.mkdir(parents=True)
        self.output = self.directory / 'results'

        height, width = 280, 420
        image = np.full((height, width, 3), 35, dtype=np.uint8)
        image[80:180, :, 1] = 90
        image[:38, :50, 1] = 0
        image[20:23, 278:360, 1] = 165
        image[160:175, 90:170, 1] = 255
        self.source = self.directory / 'synthetic.tif'
        tifffile.imwrite(self.source, image, photometric='rgb')
        self.guide = self.directory / 'guide.json'
        self.guide.write_text(json.dumps(dict(
            step_px=2, search_radius_preview_px=15, guard_preview_px=5,
            upper=dict(points=[[0, 44], [209, 44]], min_contrast=8),
            lower=dict(points=[[0, 86], [209, 86]], min_contrast=8),
        )), encoding='utf-8')

        def record(tile_id, coords, valid=None):
            x1, y1, x2, y2 = coords
            if valid is None:
                valid = np.full((y2 - y1, x2 - x1), 255, dtype=np.uint8)
            mask_name = f'mask_{tile_id}.png'
            cv2.imwrite(str(self.dataset / mask_name), valid)
            return dict(id=tile_id, x1=x1, y1=y1, x2=x2, y2=y2,
                        filename=f'synthetic_tile_{tile_id}.png', valid_mask=mask_name,
                        valid_pixels=int(np.count_nonzero(valid)))

        # Two masks have the same bounding rectangle and an irregular boundary.
        dividing_row = 78 + (np.arange(width) // 30 % 2)
        first = np.uint8(np.arange(114)[:, None] < dividing_row) * 255
        records = [
            record(1, (0, 0, 50, 38)),
            record(2, (50, 0, 110, 38)),
            record(3, (110, 0, 210, 38)),
            record(4, (210, 0, width, 38)),
            record(5, (0, 38, width, 152), first),
            record(6, (0, 38, width, 152), 255 - first),
            record(7, (0, 152, width, 208)),
            record(8, (0, 208, width, height)),
        ]
        self.manifest.write_text(json.dumps(dict(schema_version=3, image_shape=[height, width],
                                                 tiles=records)), encoding='utf-8')
        excluded = self.dataset / 'excluded_tiles'
        excluded.mkdir()
        (excluded / records[0]['filename']).touch()
        (self.dataset / 'tile_exclusions.json').write_text(json.dumps(dict(
            schema_version=1, tiles={'1': dict(kind='black', all_zero=True)},
        )), encoding='utf-8')

    def run_pilot(self):
        return subprocess.run([  # noqa: S603 - Fixed pilot script with synthetic TIFF, manifest and output paths.
            sys.executable, '-B', '-X', 'utf8', str(TOOL), '--tiff', str(self.source),
            '--manifest', str(self.manifest), '--guide', str(self.guide),
            '--channel', '1', '--output', str(self.output),
        ], capture_output=True, text=True, encoding='utf-8', check=False)

    def test_reports_wall_glare_signal_and_candidates_from_native_masks(self):
        files = (self.source, self.guide, *(path for path in self.dataset.rglob('*') if path.is_file()))
        before = {path: path.read_bytes() for path in files}
        result = self.run_pilot()
        self.assertEqual(result.returncode, 0, result.stderr)
        with (self.output / 'tiles.csv').open(encoding='utf-8-sig', newline='') as stream:
            rows = {int(row['tile_id']): row for row in csv.DictReader(stream)}
        expected = {1: 'already_black', 3: 'candidate_outside', 4: 'review_signal_outside',
                    5: 'review_wall', 6: 'keep_inside', 7: 'review_glare'}
        self.assertEqual({key: rows[key]['action'] for key in expected}, expected)
        self.assertEqual(rows[6]['inside_pixels'], rows[6]['valid_pixels'])
        summary = json.loads((self.output / 'contour.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['channel'], 1)
        self.assertAlmostEqual(summary['traces']['upper']['y_px'][60], 80, delta=4)
        self.assertAlmostEqual(summary['traces']['lower']['y_px'][60], 180, delta=4)
        self.assertGreater((self.output / 'wall_map.jpg').stat().st_size, 0)
        self.assertEqual({path: path.read_bytes() for path in files}, before)

    def test_detects_native_overlap_between_preview_samples(self):
        path = self.dataset / 'mask_5.png'
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        # Exchange an owned and an unowned pixel without changing the count.
        # Neither odd x coordinate is sampled by the twice-strided preview.
        mask[77, 119] = 0
        mask[81, 119] = 255
        cv2.imwrite(str(path), mask)
        result = self.run_pilot()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Overlapping native tile ownership', result.stderr)
        self.assertFalse((self.output / 'tiles.csv').exists())
