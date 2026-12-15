"""Measurement identity, physical calibration and contour ownership on the native grid."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.object_corrections import add_object, delete_objects
from src.desktop.object_merging import exact_objects, merge_objects, undo_merge
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_publication import publish_annotations


def square(left, top, side=8):
    return [[left, top], [left+side, top], [left+side, top+side], [left, top+side]]


class RowContextTests(unittest.TestCase):
    def prepare(self, height=128, width=128):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        settings = PipelineSettings(target_size=64, overview_size=128, pixel_size_um=.5)
        self.project = Project.create(root/'project.json', settings=settings.to_dict())
        # A single protected component requires one tile, even when downsampled.
        self.image = np.full((height, width), 10, np.uint8)
        self.valid = np.ones_like(self.image, dtype=bool)
        SmartSlicer(settings=settings).slice(
            self.image, self.image, self.valid.astype(np.uint8), 'grain', root/'data')
        self.dataset = dict(id='one', name='grain', source_id='source', path=str(root/'data'),
                            reviewed=True, settings=self.project.settings, labels_dir=None, results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.save()
        self.record, = service.tile_records(self.dataset)
        self.tile = Path(self.record['filename']).stem

    def session(self, points):
        session = AnnotationSession(self.image, self.valid, dict(source_id='source', dataset_id='one',
            tile_name=self.tile, image_path=str(Path(self.dataset['path'])/self.record['native_filename'])))
        session.create_object(points=points)
        session.set_class(0)
        session.confirm()
        return session

    def publish(self, points):
        return publish_annotations(self.project, 'one', self.tile, self.session(points))

    def add(self, points):
        return add_object(self.project, 'one', self.tile, self.dataset['measurement_signature'], points)

    def rows(self):
        return service.read_results(self.dataset)[1]

    def assert_context(self, factor, areas):
        rows = self.rows()
        self.assertEqual([float(r['Area']) for r in rows], areas)
        self.assertEqual([float(r['Area_um2']) for r in rows], [a*.25 for a in areas])
        self.assertEqual([(r['Large_Image'], r['Tile_Name'], r['Measurement_Space'],
                           float(r['Source_Pixels_Per_Output_Pixel'])) for r in rows],
                         [('grain', self.tile, 'source_pixels', factor)] * len(areas))

    def test_exact_training_and_hand_contour_use_manifest_scale_without_rescaling_area(self):
        for h, w, factor in ((128, 128, 2.), (80, 96, 1.5), (48, 56, 1.)):
            with self.subTest(shape=(h, w)):
                self.prepare(h, w)
                self.publish(square(2, 2))
                self.add(square(20, 20))
                self.assert_context(factor, [64, 64])
                self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 1)

    def test_half_integer_edges_use_same_native_centres_in_both_editors(self):
        self.prepare()
        self.publish(square(2.5, 2.5))
        self.add(square(20.5, 20.5))
        entries = exact_objects(self.dataset, self.tile, self.rows())
        for index, offset in enumerate((2, 20)):
            mask = np.zeros_like(self.valid)
            obj = entries[index]
            y, x = np.nonzero(obj['mask'])
            left, top = obj['origin']
            mask[y+top, x+left] = True
            target = np.zeros_like(self.valid)
            target[offset:offset+8, offset:offset+8] = True
            np.testing.assert_array_equal(mask, target)

    def test_merge_and_undo_are_order_independent_and_parent_bytes_are_preserved(self):
        self.prepare()
        self.publish(square(2, 2))
        added = self.add(square(20, 20))
        parent = Path(self.dataset['last_csv'])
        saved = parent.read_bytes()
        for order in ([1, added['object_id']], [added['object_id'], 1]):
            merge_objects(self.project, 'one', self.tile, order, self.dataset['measurement_signature'])
            self.assert_context(2., [128])
            undo_merge(self.project, 'one', self.dataset['measurement_signature'])
            self.assertEqual(Path(self.dataset['last_csv']), parent)
            self.assertEqual(parent.read_bytes(), saved)
            self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 1)

    def test_invalid_scale_cannot_activate_a_publication(self):
        self.prepare()
        session = self.session(square(2, 2))
        record = self.record
        bad = dict(record, transform=dict(record['transform'], source_pixels_per_output_pixel=1.))
        original = Path(self.project.path).read_bytes()
        with patch.object(service, 'tile_records', return_value=[bad]), self.assertRaises(ValueError):
            publish_annotations(self.project, 'one', self.tile, session)
        self.assertFalse(self.dataset.get('results_dir'))
        self.assertEqual(Path(self.project.path).read_bytes(), original)

    def test_legacy_grid_is_explicit_and_invalid_manifest_is_not_legacy(self):
        self.prepare()
        from src.measurement_row import measurement_metadata
        self.assertEqual(measurement_metadata('grain', self.tile, None),
                         dict(Large_Image='grain', Tile_Name=self.tile, Measurement_Space='tile_pixels',
                              Source_Pixels_Per_Output_Pixel=1.))
        for factor in (None, False, 0., -1., float('inf'), float('nan'), 1., '2'):
            with self.subTest(factor=factor), self.assertRaises(ValueError):
                measurement_metadata('grain', self.tile, dict(
                    self.record, transform=dict(self.record['transform'], source_pixels_per_output_pixel=factor)))
        for name, tile, record in (('', self.tile, self.record), ('grain', 'foreign', self.record),
                                   ('grain', self.tile, {})):
            with self.assertRaises(ValueError):
                measurement_metadata(name, tile, record)

    def test_child_repairs_old_metadata_without_mutating_parent_or_cached_rows(self):
        from src.desktop import object_labels
        self.prepare()
        self.publish(square(2, 2))
        self.add(square(20, 20))
        snapshot = list(object_labels._measurement(self.dataset))
        parent = Path(self.dataset['last_csv'])
        saved = parent.read_bytes()
        # Emulate the result of reading a pre-D3 manual addition.
        snapshot[3] = [dict(row, Large_Image='', Source_Pixels_Per_Output_Pixel='1.0') for row in snapshot[3]]
        with patch.object(object_labels, '_measurement', return_value=tuple(snapshot)):
            delete_objects(self.project, 'one', self.tile, [1], self.dataset['measurement_signature'])
        self.assert_context(2., [64])
        self.assertEqual(snapshot[3][1]['Large_Image'], '')
        self.assertEqual(parent.read_bytes(), saved)

    def test_duplicate_geometry_after_merge_does_not_replace_parent(self):
        self.prepare()
        self.publish(square(2, 2))
        self.add(square(20, 20))
        self.add(square(40, 40))
        # Simulate imported overlap: the first two objects occupy the same
        # support as the third after an ordinary union. Keep all IDs distinct.
        from src.desktop import object_merging
        selected = exact_objects(self.dataset, self.tile, self.rows())
        parent = self.dataset['results_dir']
        signature = self.dataset['measurement_signature']
        objects = selected[:2]
        for obj in objects:
            obj['origin'] = selected[2]['origin']
        with patch.object(object_merging, 'exact_objects', return_value=selected), self.assertRaises(ValueError):
            merge_objects(self.project, 'one', self.tile, [1, 2], signature)
        self.assertEqual(self.dataset['results_dir'], parent)
        self.assertEqual(self.dataset['measurement_signature'], signature)

    def test_manual_annotation_and_contour_keep_both_profile_and_source_signature(self):
        self.prepare()
        session = self.session(square(2, 2))
        publish_annotations(self.project, 'one', self.tile, session)
        parent = json.loads((Path(self.dataset['results_dir'])/'measurement_run.json').read_bytes())
        summary = self.add(square(20, 20))
        run = json.loads((Path(self.dataset['results_dir'])/'measurement_run.json').read_bytes())
        self.assertEqual(summary['annotation_signature'], parent['annotation_signature'])
        self.assertEqual(parent['summary']['annotation_signature'], parent['annotation_signature'])
        self.assertEqual(run['merge']['polygon_profile'], 'pixel_edges')
        self.assertEqual(run['merge']['rasterization'], 'half_open_pixel_centres_v1')
        provenance = parent['training_annotation']['objects'][0]['provenance']
        self.assertEqual(provenance['contour']['polygon_profile'], 'pixel_edges')
        self.assertEqual(provenance['contour']['rasterization'], run['merge']['rasterization'])

    def test_exported_contour_can_be_read_with_both_area_columns(self):
        from src.desktop.model_training_input import read_training_rows
        self.prepare()
        self.publish(square(2, 2))
        added = self.add(square(20, 20))
        service.assign_object_class(self.project, 'one', self.tile, added['object_id'], 'fiber')
        output = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(output.cleanup)
        destination = Path(output.name)/'features.csv'
        service.export_training_csv(self.dataset, destination, project=self.project)
        for column, area in [('Area', 64.), ('Area_um2', 16.)]:
            _, rows, _ = read_training_rows(destination, column, lambda: None)
            self.assertEqual([row['values'][0] for row in rows], [area, area])
            self.assertEqual({row['dataset_id'] for row in rows}, {'grain'})

    def test_polygon_without_any_centre_and_self_intersections_cannot_create_objects(self):
        self.prepare()
        self.publish(square(2, 2))
        signature = self.dataset['measurement_signature']
        for points in (square(20.1, 20.1, .1), [[20, 20], [50, 50], [30, 50], [58, 20]]):
            with self.assertRaises(ValueError):
                self.session(points)
            with self.assertRaises(ValueError):
                self.add(points)
            self.assertEqual(self.dataset['measurement_signature'], signature)
