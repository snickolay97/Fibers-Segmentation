"""End-to-end controls for the annotation → native support → component pipeline."""
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.block3_feature_extractor import TopologicalFeatureExtractor, inspect_labels
from src.partition_geometry import checked_imwrite
from src.tile_scale import fixed_canvas, scale_metadata


def box(left, top, right, bottom, class_id=0, side=64):
    coordinates = (left, top, right, top, right, bottom, left, bottom)
    return str(class_id) + ' ' + ' '.join(f'{v / side:.12f}' for v in coordinates) + '\n'


def square(left, right):
    return {(x, y) for y in range(left, right) for x in range(left, right)}


class ContourExtractionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.tiles, self.output = root / 'tiles', root / 'out'
        self.label = root / 'labels' / 'sample_tile_0001.txt'
        self.label.parent.mkdir()
        self.verify = self.output / 'verification_masks'
        for name in ('native', 'valid_masks', 'overview'):
            (self.tiles / name).mkdir(parents=True)

    def prepare(self, shape=(64, 64), *, image=None, valid=None, side=64):
        if image is None:
            image = np.full(shape, 180, np.uint8)
        if valid is None:
            valid = np.ones_like(image, dtype=bool)
        h, w = image.shape
        transform = scale_metadata(h, w, side)
        record = dict(id=1, filename=self.label.with_suffix('.png').name, native_filename='native/a.png',
                      valid_mask='valid_masks/a.png', valid_pixels=int(valid.sum()),
                      x1=0, x2=w, y1=0, y2=h, transform=transform, canvas_shape=[side, side])
        checked_imwrite(self.tiles / record['native_filename'], image)
        checked_imwrite(self.tiles / record['valid_mask'], valid.astype(np.uint8) * 255)
        checked_imwrite(self.tiles / record['filename'], fixed_canvas(image, transform))
        manifest = dict(schema_version=3, source_name='sample', image_shape=[h, w], tiles=[record])
        (self.tiles / 'overview/sample_tiles_coords.json').write_text(json.dumps(manifest), encoding='utf8')

    def extractor(self, **options):
        return TopologicalFeatureExtractor(str(self.tiles), str(self.label.parent), str(self.output),
                                           'sample', settings=SimpleNamespace(pixel_size_um=0.5), **options)

    def measure(self, text, profile='pixel_edges', **options):
        self.label.write_text(text, encoding='utf-8')
        extractor = self.extractor(**options)
        extractor.polygon_profile = profile
        self.summary = extractor.execute()
        self.saved = json.loads((self.verify / 'object_locations.json').read_bytes())
        with Path(self.summary['csv_path']).open(encoding='utf-8-sig') as f:
            self.rows = list(csv.DictReader(f))
        self.assertEqual(len(self.rows), self.summary['objects'])
        locations = {item['object_id']: item for item in self.saved['objects']}
        self.assertEqual(len(locations), len(self.rows))
        supports = []
        for row in self.rows:
            item = locations[int(row['Object_ID'])]
            data = (self.verify / item['mask']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), item['mask_sha256'])
            y, x = np.nonzero(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED))
            supports.append(set(zip(x + item['origin_xy'][0], y + item['origin_xy'][1])))
            self.assertEqual(len(supports[-1]), float(row['Area']))
            self.assertEqual(float(row['Area_um2']), len(supports[-1]) / 4)
        return supports

    def bundle(self):
        return {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob('*') if p.is_file()}

    def test_edges_own_shared_side_once_including_exact_half_ties(self):
        self.prepare()
        for shift in (0, 0.5):
            with self.subTest(shift=shift):
                left = box(16+shift, 16+shift, 32+shift, 32+shift)
                right = box(32+shift, 16+shift, 48+shift, 32+shift)
                a, b = self.measure(left + right)
                self.assertEqual([len(a), len(b), len(a & b)], [256, 256, 0])
                self.assertEqual(a, square(16, 32))
                self.assertEqual(b, {(x + 16, y) for x, y in a})

    def test_diagonal_partition_has_no_gap_and_no_duplicate_centres(self):
        self.prepare()
        a, b = self.measure('0 .25 .25 .5 .25 .5 .5\n0 .25 .25 .5 .5 .25 .5\n')
        self.assertFalse(a & b)
        self.assertEqual(a | b, square(16, 32))
        self.assertEqual((len(a), len(b)), (136, 120))

    def test_reduced_canvas_uses_native_pixels_for_both_profiles(self):
        self.prepare((128, 128))
        for profile, end in [('pixel_edges', 32), ('pixel_indices', 31)]:
            with self.subTest(profile=profile):
                mask, = self.measure(box(16, 16, end, end), profile)
                self.assertEqual(len(mask), 1024)
                self.assertEqual(mask, square(32, 64))
                row, = self.rows
                self.assertEqual(row['Measurement_Space'], 'source_pixels')
                self.assertEqual(row['Large_Image'], 'sample')
                self.assertEqual(float(row['Source_Pixels_Per_Output_Pixel']), 2)

    def test_legacy_replays_truncation_but_edges_resist_translation(self):
        self.prepare(shape=(80, 80), side=1500)
        for start, legacy in [(16, 256), (17, 324), (18, 289)]:
            with self.subTest(origin=start):
                text = box(start, start, start+16, start+16, side=1500)
                self.assertEqual(len(self.measure(text, 'legacy')[0]), legacy)
                pixels, = self.measure(text)
                self.assertEqual(len(pixels), 256)
                self.assertEqual(pixels, square(start, start+16))

    def test_area_filter_and_native_padding_are_separate(self):
        self.prepare(shape=(48, 56))
        text = ''.join(box(8, y, 8 + width, y+1) for y, width in [(4, 29), (7, 30), (10, 31)])
        text += box(48, 8, 60, 40) + box(56, 8, 64, 40)
        masks = self.measure(text)
        self.assertEqual(list(map(len, masks)), [30, 31, 256])
        self.assertEqual(masks[-1], {(x, y) for x in range(48, 56) for y in range(8, 40)})
        self.assertEqual([item['label_line'] for item in self.saved['omitted_labels']], [1, 5])

    def test_legacy_fill_is_preserved_but_invalid_rows_cannot_be_republished(self):
        self.prepare()
        self.assertEqual(self.measure(box(16, 16, 32, 32), 'legacy'), [square(16, 33)])
        old = self.bundle()
        for text in ('0 .125 .125 .625 .625 .25 .625 .75 .125\n',
                     '0 .125 .125 .25 .25 .75 .75\n',
                     box(8, 8, 10, 10) + box(8, 8, 10, 10, class_id=5)):
            with self.subTest(data=text):
                self.label.write_text(text, encoding='utf8')
                # The compatibility reader can still load the source of an old result.
                self.assertTrue(TopologicalFeatureExtractor._parse_yolo(self.label, 64, 64))
                with self.assertRaisesRegex(ValueError, self.label.name):
                    self.extractor(polygon_profile='legacy').execute()
                self.assertTrue(inspect_labels(self.tiles, self.label.parent, polygon_profile='legacy')['errors'])
                self.assertEqual(self.bundle(), old)

    def test_thresholded_components_retain_origin_and_physical_line_numbers(self):
        image = np.zeros((64, 64), np.uint8)
        image[18:28, 18:28] = image[18:28, 44:54] = 180
        self.prepare(image=image)
        a, b = self.measure('\n\n' + box(0, 0, 64, 64, class_id=1))
        self.assertEqual(a, square(18, 28))
        self.assertEqual(b, {(x + 26, y) for x, y in a})
        self.assertEqual(self.summary['polygon_profile'], 'pixel_edges')
        self.assertEqual(self.saved['polygon_profile'], 'pixel_edges')
        self.assertEqual(self.saved['annotation_signature'], self.summary['annotation_signature'])
        self.assertEqual([(x['label_file'], x['label_line'], x['label_component'], x['label_class_id'])
                          for x in self.saved['objects']], [(self.label.name, 3, i, 1) for i in (1, 2)])

    def test_same_component_after_split_rejected_before_publish(self):
        image = np.zeros((64, 64), np.uint8)
        image[18:28, 18:28] = image[18:28, 44:54] = 180
        self.prepare(image=image)
        self.measure(box(8, 8, 40, 40))
        old = self.bundle()
        with self.assertRaises(ValueError) as conflict:
            self.measure('\n' + box(0, 0, 64, 64) + '\n' + box(40, 14, 56, 32, class_id=5))
        for detail in (self.label.name, '2', '4', '5', '100'):
            self.assertIn(detail, str(conflict.exception))
        self.assertEqual(self.bundle(), old)

    def test_ownership_clipping_can_make_two_different_polygons_equal(self):
        allowed = np.zeros((64, 64), bool)
        allowed[16:32, 16:32] = True
        self.prepare(valid=allowed)
        with self.assertRaises(ValueError):
            self.measure(box(8, 8, 40, 40) + box(12, 12, 32, 32))
        self.assertFalse(self.bundle())

    def test_partial_intersection_only_is_not_a_duplicate(self):
        self.prepare()
        a, b = self.measure(box(16, 16, 32, 32) + box(24, 24, 40, 40))
        self.assertEqual(a & b, square(24, 32))
        self.assertEqual(len(a | b), 448)

    def test_preflight_requires_profile_and_rejects_ambiguous_rows(self):
        self.prepare()
        self.label.write_text(box(16, 16, 32, 32), encoding='utf8')
        with self.assertRaises(ValueError):
            self.extractor().execute()
        for text in (box(16, 16, 32, 32) + box(16, 16, 32, 32, class_id=5),
                     '0 .125 .125 .625 .625 .25 .625 .75 .125\n', '0 .125 .125 .25 .25 .75 .75\n'):
            with self.subTest(data=text):
                self.label.write_text(text, encoding='utf8')
                self.assertTrue(inspect_labels(self.tiles, self.label.parent, polygon_profile='pixel_edges')['errors'])
                with self.assertRaises(ValueError):
                    self.extractor(polygon_profile='pixel_edges').execute()
        self.assertFalse(self.bundle())

    def test_source_change_before_publish_preserves_prior_bundle(self):
        self.prepare()
        self.measure(box(16, 16, 32, 32))
        old = self.bundle()

        def replace_labels(event):
            self.label.write_text(box(0, 0, 64, 64), encoding='utf8')

        with self.assertRaises(ValueError):
            self.measure(box(24, 24, 40, 40), progress=replace_labels)
        self.assertEqual(self.bundle(), old)

    def test_unmatched_text_does_not_block_automatic_mode(self):
        self.prepare()
        (self.label.parent / 'notes.txt').write_text('unrelated notes', encoding='utf8')
        result = self.extractor().execute()
        self.assertEqual(result['objects'], 1)
        self.assertEqual(result['local_otsu_method'], 'native-valid-v2')

    def test_stored_profile_binds_text_and_transform_for_direct_extraction(self):
        from src.label_profiles import write_profile

        self.prepare()
        self.label.write_text(box(16, 16, 32, 32), encoding='utf8')
        manifest = self.tiles / 'overview/sample_tiles_coords.json'
        records = json.loads(manifest.read_bytes())['tiles']
        write_profile(self.label.parent, 'pixel_edges', records)
        result = self.extractor().execute()
        self.assertEqual(result['polygon_profile'], 'pixel_edges')
        old = self.bundle()
        with self.assertRaises(ValueError):
            self.extractor(polygon_profile='pixel_indices').execute()
        self.label.write_text(box(8, 8, 40, 40), encoding='utf8')
        with self.assertRaises(ValueError):
            self.extractor().execute()
        self.label.write_text(box(16, 16, 32, 32), encoding='utf8')
        self.prepare(shape=(128, 128))
        with self.assertRaises(ValueError):
            self.extractor().execute()
        self.assertEqual(self.bundle(), old)

    def test_omissions_keep_source_line_and_reason(self):
        image = np.full((48, 56), 180, np.uint8)
        image[8:16, 24:32] = 10
        valid = np.ones_like(image, dtype=bool)
        valid[16:24, 32:40] = False
        self.prepare(image=image, valid=valid)
        text = ('\n' + box(1, 0, 1.25, 40) + box(56, 8, 64, 40)
                + box(24, 8, 32, 16) + box(32, 16, 40, 24) + box(16, 16, 21, 21))
        self.assertEqual(self.measure(text), [])
        self.assertEqual([(r['label_line'], r['reason']) for r in self.saved['omitted_labels']],
                         [(2, 'no_center'), (3, 'padding'), (4, 'no_signal'), (5, 'no_valid_pixels'),
                          (6, 'below_minimum_area')])

    def test_indices_outside_generator_have_a_physical_line_number_in_preflight(self):
        self.prepare()
        self.label.write_text('\n\n' + box(8, 8, 64, 64), encoding='utf8')
        error, = inspect_labels(self.tiles, self.label.parent, polygon_profile='pixel_indices')['errors']
        self.assertIn(self.label.name, error['error'])
        self.assertIn('3', error['error'])
        with self.assertRaises(ValueError):
            self.extractor(polygon_profile='pixel_indices').execute()
        self.assertFalse(self.bundle())

    def test_native_valid_otsu_has_no_model_padding_under_all_profiles(self):
        image = np.zeros((64, 90), np.uint8)
        image[17:47] = np.repeat([100, 150, 220], 30)
        self.prepare(image=image, valid=image > 0)
        expected = {(x, y) for y in range(17, 47) for x in range(30, 90)}
        for profile, last in [('pixel_edges', 64), ('pixel_indices', 63), ('legacy', 64)]:
            with self.subTest(profile=profile):
                mask, = self.measure(box(0, 0, last, last), profile)
                self.assertEqual(len(mask), 1800)
                self.assertEqual(mask, expected)
                self.assertEqual(self.summary['local_otsu_method'], 'native-valid-v2')

    def test_duplicate_diagnostic_is_localized(self):
        from src.desktop.i18n import get_language, set_language

        self.addCleanup(set_language, get_language())
        image = np.zeros((64, 64), np.uint8)
        image[18:28, 18:28] = 180
        self.prepare(image=image)
        for language, marker in [('en', 'lines'), ('ru', 'строки'), ('he', 'שורות')]:
            with self.subTest(language=language):
                set_language(language)
                with self.assertRaises(ValueError) as conflict:
                    self.measure(box(8, 8, 40, 40) + box(16, 16, 32, 32))
                self.assertIn(marker, str(conflict.exception))
                self.assertIn(self.label.name, str(conflict.exception))
                self.assertIn('100', str(conflict.exception))
