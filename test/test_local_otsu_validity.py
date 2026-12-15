"""Native ownership must bound automatic candidates and local Otsu samples."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from src.block3_feature_extractor import TopologicalFeatureExtractor
from src.desktop.tile_edit import TileEdit, TileEditContext
from src.partition_geometry import checked_imwrite, validate_dataset
from src.tile_scale import fixed_canvas, scale_metadata


FULL = '0 0 0 1 0 1 1 0 1\n'


class LocalOtsuValidityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / 'tiles'
        for subdir in ('native', 'valid_masks', 'overview', 'excluded_tiles'):
            (self.base / subdir).mkdir(parents=True)
        self.manifest = self.base / 'overview/a_tiles_coords.json'
        self.labels = self.root / 'labels'
        self.labels.mkdir()
        self.label = self.labels / 'a_tile_0001.txt'
        self.output = self.root / 'out'
        self.locations = self.output / 'verification_masks/object_locations.json'

    def prepare(self, image, valid):
        # Give every other source pixel to a second, excluded tile.
        h, w = image.shape
        transform = scale_metadata(h, w, 64)
        records = []
        for i, mask in enumerate((valid, ~valid), 1):
            if not mask.any():
                continue
            record = dict(id=i, filename=f'a_tile_{i:04d}.png', native_filename=f'native/n{i}.png',
                          valid_mask=f'valid_masks/v{i}.png', valid_pixels=int(mask.sum()),
                          x1=0, x2=w, y1=0, y2=h, transform=transform, canvas_shape=[64, 64])
            records.append(record)
            native = image if i == 1 else np.zeros_like(image)
            model_dir = self.base if i == 1 else self.base / 'excluded_tiles'
            checked_imwrite(model_dir / record['filename'], fixed_canvas(native, transform))
            checked_imwrite(self.base / record['native_filename'], native)
            checked_imwrite(self.base / record['valid_mask'], mask.astype(np.uint8) * 255)
        manifest = dict(schema_version=3, source_name='a', image_shape=[h, w], tiles=records)
        self.manifest.write_text(json.dumps(manifest), encoding='utf-8')
        validate_dataset(self.base, check_pixels=True)
        return records[0]

    def measure(self, label=None):
        labels = self.root / 'no_labels'
        if label is not None:
            labels = self.labels
            self.label.write_text(label, encoding='utf-8')
        result = TopologicalFeatureExtractor(str(self.base), str(labels), str(self.output),
                                             polygon_profile='pixel_edges').execute()
        with Path(result['csv_path']).open(encoding='utf-8-sig') as stream:
            areas = [float(row['Area']) for row in csv.DictReader(stream)]
        self.assertEqual(result['objects'], len(areas))
        return areas

    @staticmethod
    def stripes():
        image = np.zeros((64, 90), np.uint8)
        image[17:47, :] = np.repeat([100, 150, 220], 30)
        return image

    def test_oversized_yolo_matches_neutral_edit_and_uses_active_mask_after_erasure(self):
        image = self.stripes()
        record = self.prepare(image, image > 0)
        original = self.measure(FULL)
        context = TileEditContext(str(self.root), 'test', str(self.base), record, 'native')
        edit = TileEdit(self.base / record['native_filename'], context)
        edit.save()
        neutral = self.measure(FULL)
        edit.erase([(89, 46)], 0, 'line')
        edit.save()
        cropped = self.measure(FULL)
        self.assertEqual((original, neutral, cropped), ([1800], [1800], [1799]))

    def test_same_black_pixels_count_only_when_owned_in_auto_and_yolo(self):
        ring = np.ones((60, 60), bool)
        ring[15:45, 15:45] = False
        image = np.zeros(ring.shape, np.uint8)
        image[ring] = np.repeat([100, 150, 220], 900)
        for valid, expected in ((ring, 1800), (np.ones_like(ring), 2700)):
            self.prepare(image, valid)
            for label in (None, FULL):
                with self.subTest(yolo=bool(label), center_owned=valid[30, 30]):
                    self.assertEqual(self.measure(label), [expected])

    def test_auto_restricts_candidates_before_search_and_after_closing(self):
        image = self.stripes()
        image[:, 45] = 0
        valid = image > 0
        record = self.prepare(image, valid)
        # A separate bright patch outside ownership must not become a candidate.
        image[1:10, 5:15] = 255
        checked_imwrite(self.base / record['native_filename'], image)
        search = TopologicalFeatureExtractor._find_contours
        with patch.object(TopologicalFeatureExtractor, '_find_contours', wraps=search) as observed:
            self.measure()
        self.assertFalse(observed.call_args.args[0][~valid].any())

    def test_empty_intersection_ignores_bright_foreign_pixels(self):
        image = self.stripes()
        record = self.prepare(image, image > 0)
        image[:12] = 255
        checked_imwrite(self.base / record['native_filename'], image)
        self.assertEqual(self.measure('0 0 0 1 0 1 .1 0 .1\n'), [])
        self.assertEqual(json.loads(self.locations.read_text())['objects'], [])
        self.assertEqual(self.measure(FULL), [1800])

    def test_v3_invalid_ownership_aborts_without_replacing_previous_masks(self):
        image = self.stripes()
        record = self.prepare(image, image > 0)
        self.measure(FULL)
        saved = self.locations.read_bytes()
        mask = (image > 0).astype(np.uint8) * 255
        for bad in (mask[:-1], mask // 2, np.zeros_like(mask), np.stack([mask] * 3, axis=-1)):
            with self.subTest(shape=bad.shape, peak=bad.max()):
                checked_imwrite(self.base / record['valid_mask'], bad)
                with self.assertRaises(ValueError):
                    self.measure(FULL)
                self.assertEqual(self.locations.read_bytes(), saved)
        manifest = json.loads(self.manifest.read_text())
        del manifest['tiles'][0]['valid_mask']
        self.manifest.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            self.measure(FULL)

    def test_edit_cannot_own_a_pixel_outside_prepared_mask(self):
        image = self.stripes()
        record = self.prepare(image, image > 0)
        context = TileEditContext(str(self.root), 'test', str(self.base), record, 'native')
        TileEdit(self.base / record['native_filename'], context).save()
        mask = (image > 0).astype(np.uint8) * 255
        mask[0, 0], mask[17, 0] = 255, 0
        checked_imwrite(self.base / record['valid_mask'], mask)
        with self.assertRaises(ValueError):
            self.measure(FULL)

    def test_method_version_is_recorded_only_for_native_v3_even_when_empty(self):
        image = self.stripes()
        self.prepare(image, image > 0)
        self.label.write_text('')
        legacy = self.root / 'legacy'
        legacy.mkdir()
        checked_imwrite(legacy / 'a_tile_0001.png', image)
        for base, method in ((self.base, 'native-valid-v2'), (legacy, None)):
            with self.subTest(native=base == self.base):
                result = TopologicalFeatureExtractor(str(base), str(self.labels), str(self.output),
                                            polygon_profile='pixel_edges').execute()
                self.assertEqual(result['objects'], 0)
                self.assertEqual(result.get('local_otsu_method'), method)
                self.assertEqual(json.loads(self.locations.read_text()).get('local_otsu_method'), method)
