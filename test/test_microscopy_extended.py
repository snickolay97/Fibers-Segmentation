"""The extended microscopy table must describe the same reviewed TIFF pixels."""
import csv
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.desktop.microscopy_measurements import export_microscopy_measurements
from src.desktop.project import Project
from src.desktop.segmentation_feedback import mask_key
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region


class ExtendedMicroscopyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root / 'project.json')
        self.path = self.root / 'source.tif'
        pixels = np.full((2, 2, 11, 14), 100, dtype=np.uint16)
        pixels[1, 1, 3:5, 4:6] = [[0, 511], [512, 65535]]
        tifffile.imwrite(self.path, pixels, photometric='minisblack', metadata={'axes': 'ZCYX'})
        self.project.sources.append(dict(id='source', name='source.tif', path=str(self.path)))
        target = dict(kind='source', id='source')
        self.session = AnnotationSession(*read_annotation_region(
            self.project, target, 1, 1, (4, 3, 14, 11), microscopy=True))

    def _add(self, y, x, *, reviewed=True):
        mask = np.zeros_like(self.session.valid)
        mask[y, x] = True
        object_id = self.session.create_object(mask=mask)
        if reviewed:
            self.session.confirm_shape()
        return object_id

    def _export(self, **calibration):
        result = export_microscopy_measurements(self.session, self.root, calibration, object_kind='cell')
        return Path(result['path'])

    def _rows(self, folder, filename='extended_measurements.csv'):
        with (folder / filename).open(encoding='utf8', newline='') as handle:
            return list(csv.DictReader(handle))

    def test_selected_plane_anisotropy_and_full_source_coordinates(self):
        first = self._add(slice(2), slice(2))
        second = self._add(7, 9)
        original = self.path.read_bytes()
        folder = self._export(status='anisotropic', x_um=.4, y_um=.5)
        self.assertEqual(self.path.read_bytes(), original)
        legacy = self._rows(folder, 'objects.csv')
        self.assertNotIn('feret_max_px', legacy[0])
        one, two = self._rows(folder)
        self.assertEqual([one['object_id'], two['object_id']], [first, second])
        for row, old in zip((one, two), legacy):
            for field in ('object_kind', 'instance_id', 'object_id', 'touches_region_edge', 'area_px2'):
                self.assertEqual(row[field], old[field])
            for field, key in (('bbox_x', 'source_x'), ('bbox_y', 'source_y'),
                               ('centroid_x', 'source_centroid_x'), ('centroid_y', 'source_centroid_y'),
                               ('intensity_mean', 'mean_intensity'), ('intensity_median', 'median_intensity'),
                               ('area_um2', 'area_um2')):
                self.assertAlmostEqual(float(row[field]), float(old[key]))
        self.assertEqual((one['bbox_x'], one['bbox_y']), ('4', '3'))
        self.assertEqual((one['touches_region_edge'], one['touches_source_edge']), ('1', '0'))
        self.assertEqual((two['touches_region_edge'], two['touches_source_edge']), ('1', '1'))
        self.assertEqual(one['intensity_count'], '4')
        self.assertEqual(one['intensity_sum'], '66558')
        self.assertEqual(one['intensity_min'], '0')
        self.assertEqual(one['intensity_max'], '65535')
        self.assertEqual(two['intensity_std'], '')
        self.assertEqual(one['manual_added_px'], '')
        self.assertAlmostEqual(float(one['area_um2']), .8)
        self.assertAlmostEqual(float(one['perimeter_um']), 3.6)
        self.assertAlmostEqual(float(one['feret_min_um']), .8)
        self.assertAlmostEqual(float(one['feret_max_um']), math.hypot(.8, 1.))
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf8'))
        ext = manifest['extended_measurements']
        self.assertEqual(ext['source_shape_yx'], [11, 14])
        self.assertEqual(ext['source_axes'], 'ZCYX')
        self.assertEqual(ext['series_index'], 0)
        self.assertEqual(ext['pixel_size_xy_um'], [.4, .5])
        self.assertIn('feret_max_um', ext['methods'])
        self.assertEqual(ext['valid_mask_key'], mask_key(self.session.valid))
        self.assertEqual(ext['ignore_mask_key'], mask_key(self.session.ignore))
        self.assertEqual(ext['file'], 'extended_measurements.csv')
        self.assertEqual(manifest['files'][ext['file']],
                         hashlib.sha256((folder / ext['file']).read_bytes()).hexdigest())

    def test_nested_masks_are_measured_independently_with_drafts_excluded(self):
        mask = np.zeros_like(self.session.valid)
        mask[1:6, 2:7] = True
        mask[2:5, 3:6] = False
        self.session.create_object(mask=mask)
        self.session.confirm_shape()
        self._add(3, 4)
        self._add(1, 0, reviewed=False)
        self._add(4, 1, reviewed=False)
        self.session.set_ambiguous_crossing(True)
        self.session.paint([[7, 6]], 1, target='ignore')
        folder = self._export(status='resolution_only', x_um=100, y_um=100)
        ring, dot = self._rows(folder)
        self.assertEqual((ring['holes'], ring['area_px2'], ring['intensity_sum']), ('1', '16', '1600'))
        self.assertEqual(dot['intensity_sum'], '100')
        self.assertEqual((ring['area_um2'], dot['feret_max_um']), ('', ''))
        self.assertEqual(int(tifffile.imread(folder / 'known.tif').sum()), 17)
        repeat = self._export(status='resolution_only', x_um=100, y_um=100)
        self.assertEqual(self._rows(repeat), [ring, dot])

    def test_manual_scale_and_incomplete_original_coverage(self):
        self._add(slice(2), slice(2))
        row, = self._rows(self._export(status='manual', pixel_size_um=.25, x_um=.4, y_um=.5))
        self.assertAlmostEqual(float(row['perimeter_um']), 2.)
        self.assertAlmostEqual(float(row['area_um2']), .25)

    def test_confirmed_background_has_extended_header_and_no_objects(self):
        self.session.set_shape_complete(True)
        folder = self._export()
        self.assertEqual(self._rows(folder), [])
        self.assertIn('feret_min_px', (folder / 'extended_measurements.csv').read_text(encoding='utf8'))

    def test_error_while_computing_extended_table_publishes_nothing(self):
        self._add(1, 1)
        with patch('src.desktop.microscopy_measurements.mask_metrics', side_effect=ValueError('bad input')):
            with self.assertRaises(ValueError):
                self._export()
        self.assertEqual(list(self.root.glob('Microscopy_*')), [])
        self.assertEqual(list(self.root.glob('.microscopy_*')), [])
