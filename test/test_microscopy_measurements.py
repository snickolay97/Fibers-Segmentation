"""Microscopy exports preserve reviewed instances and selected TIFF evidence."""
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.microscopy_measurements import export_microscopy_measurements
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region


class MicroscopyMeasurementsTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root / 'project.json')
        self.path = self.root / 'input.tif'
        self.image = np.arange(100, dtype=np.uint16).reshape(10, 10) * 10
        tifffile.imwrite(self.path, self.image)
        self.project.sources.append(dict(id='source-id', name='input.tif', path=str(self.path),
                                         experiment_id='experiment-id'))
        self._open_region()

    def _open_region(self, channel=0, plane=0):
        target = dict(kind='source', id='source-id')
        image, valid, context = read_annotation_region(self.project, target, channel, plane, (3, 2, 9, 8))
        self.session = AnnotationSession(image, valid, context)

    def _mask(self, *points):
        mask = np.zeros(self.session.image.shape, dtype=bool)
        for y, x in points:
            mask[y, x] = True
        return mask

    def _review(self, *points):
        ident = self.session.create_object(mask=self._mask(*points), provenance={'origin': 'manual'})
        self.session.confirm_shape()
        return ident

    def _export(self, calibration=None, **kwargs):
        result = export_microscopy_measurements(self.session, self.root, calibration or {}, **kwargs)
        return result, Path(result['path'])

    def _rows(self, target):
        with (target / 'objects.csv').open(encoding='utf8', newline='') as handle:
            return list(csv.DictReader(handle))

    def test_measurements_do_not_enter_another_project(self):
        self._review((1, 1), (2, 1), (3, 1))
        other = Project.create(self.root / 'other' / 'project.json')
        with self.assertRaises(ValueError):
            export_microscopy_measurements(self.session, Path(other.workspace), {})
        self.assertFalse(list(Path(other.workspace).glob('Microscopy_*')))

    def test_touching_reviewed_masks_keep_ids_and_exact_native_measurements(self):
        first = self._review((1, 1), (1, 2), (2, 1))
        second = self._review((1, 3), (2, 3))
        self.session.set_shape_complete(True)

        result, target = self._export(dict(status='anisotropic', source='OME PhysicalSizeX/Y', x_um=.2, y_um=.5),
                                      object_kind='cell')

        instances = tifffile.imread(target / 'instances.tif')
        self.assertEqual(instances.dtype, np.uint32)
        expected = np.zeros((6, 6), dtype=np.uint32)
        expected[1, 1:3] = 1
        expected[2, 1] = 1
        expected[1:3, 3] = 2
        np.testing.assert_array_equal(instances, expected)
        self.assertEqual(result['objects'], 2)
        self.assertEqual(target.name, 'Microscopy_001')
        one, two = self._rows(target)
        self.assertEqual([one['object_id'], two['object_id']], [first, second])
        self.assertEqual(one['object_kind'], 'cell')
        self.assertNotIn('class_id', one)
        self.assertEqual(int(one['area_px2']), 3)
        self.assertAlmostEqual(float(one['area_um2']), .3)
        self.assertAlmostEqual(float(one['mean_intensity']), 1130 / 3)
        self.assertEqual(float(one['median_intensity']), 350)
        self.assertEqual([int(one[key]) for key in ('source_x', 'source_y', 'width', 'height')], [4, 3, 2, 2])
        self.assertAlmostEqual(float(one['source_centroid_x']), 13 / 3)
        self.assertAlmostEqual(float(one['source_centroid_y']), 10 / 3)
        self.assertEqual(one['touches_region_edge'], '0')
        manifest = json.loads((target / 'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(manifest['context']['bounds'], [3, 2, 9, 8])
        self.assertEqual(manifest['source_sha256'], hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(manifest['files']['instances.tif'], hashlib.sha256((target / 'instances.tif').read_bytes()).hexdigest())
        self.assertEqual(manifest['objects'][0]['provenance'], {'origin': 'manual'})
        np.testing.assert_array_equal(tifffile.imread(target / 'known.tif'), np.ones((6, 6)))

    def test_incomplete_export_counts_and_excludes_drafts_ambiguous_and_pending(self):
        self._review((1, 1))
        self.session.create_object(mask=self._mask((1, 2)))
        self.session.create_object(mask=self._mask((1, 3)))
        self.session.set_ambiguous_crossing(True)
        self.session.set_proposals([self._mask((1, 4))], {'origin': 'model'})

        result, target = self._export(dict(status='resolution_only', x_um=254, y_um=254, source='TIFF inch/cm'))

        self.assertEqual(result['objects'], 1)
        self.assertEqual(self._rows(target)[0]['area_um2'], '')
        manifest = json.loads((target / 'manifest.json').read_text(encoding='utf8'))
        self.assertFalse(manifest['coverage']['shape_complete'])
        self.assertFalse(manifest['coverage']['instance_complete'])
        self.assertEqual(manifest['coverage']['unreviewed_objects'], 1)
        self.assertEqual(manifest['coverage']['ambiguous_objects'], 1)
        self.assertEqual(manifest['coverage']['pending_proposals'], 1)
        np.testing.assert_array_equal(tifffile.imread(target / 'known.tif'), self._mask((1, 1)))

    def test_shape_complete_still_leaves_ambiguous_and_ignored_pixels_unknown(self):
        self._review((1, 1))
        self.session.create_object(mask=self._mask((1, 3)))
        self.session.set_ambiguous_crossing(True)
        self.session.paint([[4, 4]], 1, target='ignore')
        self.session.set_shape_complete(True)

        _, target = self._export(dict(status='manual', pixel_size_um=.25, source='manual'))

        manifest = json.loads((target / 'manifest.json').read_text(encoding='utf8'))
        self.assertTrue(manifest['coverage']['shape_complete'])
        self.assertFalse(manifest['coverage']['instance_complete'])
        self.assertEqual(float(self._rows(target)[0]['area_um2']), .0625)
        expected = np.ones((6, 6), dtype=np.uint8)
        expected[1, 3] = 0
        expected[4, 4] = 0
        np.testing.assert_array_equal(tifffile.imread(target / 'known.tif'), expected)

    def test_overlap_rejects_export_before_publishing(self):
        self._review((1, 1), (1, 2))
        self._review((1, 2), (1, 3))

        with self.assertRaisesRegex(ValueError, 'overlap'):
            self._export()

        self.assertFalse(list(self.root.glob('*Microscopy*')))

    def test_no_reviewed_objects_rejects_export(self):
        with self.assertRaisesRegex(ValueError, 'shape-reviewed'):
            self._export()

        self.session.create_object(mask=self._mask((1, 1)))
        with self.assertRaisesRegex(ValueError, 'shape-reviewed'):
            self._export()

        self.assertFalse(list(self.root.glob('*Microscopy*')))

    def test_confirmed_empty_field_exports_known_background_and_a_header_only_csv(self):
        self.session.paint([[4, 4]], 1, target='ignore')
        self.session.set_shape_complete(True)

        result, target = self._export()

        self.assertEqual(result['objects'], 0)
        self.assertTrue(result['complete'])
        self.assertEqual(self._rows(target), [])
        self.assertIn('area_px2', (target / 'objects.csv').read_text(encoding='utf8').split(','))
        np.testing.assert_array_equal(tifffile.imread(target / 'instances.tif'), np.zeros((6, 6)))
        expected = np.ones((6, 6), dtype=np.uint8)
        expected[4, 4] = 0
        np.testing.assert_array_equal(tifffile.imread(target / 'known.tif'), expected)

    def test_corrupt_review_cannot_include_ignored_pixels(self):
        self._review((1, 1))
        self.session.ignore[1, 1] = True

        with self.assertRaisesRegex(ValueError, 'valid pixels'):
            self._export()

        self.assertFalse(list(self.root.glob('*Microscopy*')))

    def test_changed_source_is_rejected(self):
        self._review((1, 1))
        tifffile.imwrite(self.path, self.image + 1)

        with self.assertRaisesRegex(ValueError, 'changed'):
            self._export()

    def test_mean_uses_only_the_selected_channel_and_plane(self):
        data = np.stack((self.image, self.image + 100, self.image + 200, self.image + 300)).reshape(2, 2, 10, 10)
        tifffile.imwrite(self.path, data, photometric='minisblack', metadata={'axes': 'ZCYX'})
        self._open_region(channel=1, plane=0)
        self._review((1, 1), (1, 2))

        _, target = self._export()

        row, = self._rows(target)
        self.assertEqual(float(row['mean_intensity']), 445)
        np.testing.assert_array_equal(tifffile.imread(target / 'image.tif'), data[0, 1, 2:8, 3:9])

    def test_edge_flag_marks_partial_object_without_removing_it(self):
        self._review((5, 4), (4, 4))

        _, target = self._export(dict(status='manual', pixel_size_um=None, source='manual'))

        row, = self._rows(target)
        self.assertEqual(row['touches_region_edge'], '1')
        self.assertEqual(row['area_px2'], '2')
        self.assertEqual(row['area_um2'], '')

    def test_invalid_calibration_magnitudes_report_validation_error(self):
        self._review((1, 1))

        for magnitude in (float('inf'), 10**400, 0, True):
            with self.subTest(magnitude=magnitude), self.assertRaisesRegex(ValueError, 'calibration is invalid'):
                self._export(dict(status='manual', pixel_size_um=magnitude, source='manual'))

        self.assertFalse(list(self.root.glob('*Microscopy*')))

    def test_tile_context_is_rejected(self):
        self._review((1, 1))
        self.session.context['target']['kind'] = 'tile'

        with self.assertRaisesRegex(ValueError, 'region of an original image'):
            self._export()

    def test_versioned_publication_leaves_existing_folder_intact(self):
        self._review((1, 1))
        first = self.root / 'Microscopy_001'
        first.mkdir()
        (first / 'keep.txt').write_text('preserve', encoding='utf8')
        _, second = self._export()
        _, third = self._export()

        self.assertEqual(second.name, 'Microscopy_002')
        self.assertEqual(third.name, 'Microscopy_003')
        self.assertEqual(list(first.iterdir()), [first / 'keep.txt'])
        self.assertEqual((first / 'keep.txt').read_text(encoding='utf8'), 'preserve')

    def test_concurrent_exports_get_distinct_complete_versions(self):
        self._review((1, 1))

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self._export)
            second = pool.submit(self._export)
            destinations = [first.result()[1], second.result()[1]]

        self.assertEqual({path.name for path in destinations}, {'Microscopy_001', 'Microscopy_002'})
        for target in destinations:
            self.assertEqual(len(self._rows(target)), 1)
            self.assertTrue((target / 'manifest.json').is_file())


if __name__ == '__main__':
    unittest.main()
