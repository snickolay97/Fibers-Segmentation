"""Native-grid fiber evidence survives measurement publication and portable ROI sets."""
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import roi_sets, service
from src.desktop.mask_measurement_inputs import selected_mask_rois
from src.desktop.object_corrections import correct_objects
from src.desktop.project import Project
from src.desktop.segmentation_split import split_by_trace
from src.desktop.tile_edit import TileEdit, TileEditContext
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_publication import publish_annotations
from src.tile_edits import tile_artifact_path


class FiberInputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        options = PipelineSettings(target_size=64, overview_size=100, min_sub_object_area=1)
        self.project = Project.create(self.root/'project.json', settings=options.to_dict())
        image = np.zeros((132, 160), np.uint8)
        image[:6, :7] = 205
        original = image.astype(np.uint16) * 256
        tiff = self.root/'source.tif'
        tifffile.imwrite(tiff, original)
        source = service.add_sources(self.project, [tiff])[0]
        self.path = Path(source['path'])
        stat = self.path.stat()
        run = dict(settings=options.to_dict(), source=dict(size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns))
        self.base = self.root/'tiles'
        SmartSlicer(settings=options).slice(image, original, np.zeros_like(image), 'sample', self.base, run_info=run)
        self.dataset = dict(id='ds', name='sample', source_id=source['id'], path=str(self.base),
                            source_path=str(self.path), settings=options.to_dict(), labels_dir=None,
                            reviewed=True, results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.save()
        self.record = next(r for r in service.tile_records(self.dataset) if r['x1'] > 0 and r['y1'] > 0)
        self.tile = Path(self.record['filename']).stem

    def session(self, bounds=None):
        current = next(r for r in service.tile_records(self.dataset) if r['id'] == self.record['id'])

        def load(key):
            path = tile_artifact_path(self.base, current, key)
            return cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)

        image, valid = load('native_filename'), load('valid_mask') != 0
        bounds = bounds or [0, 0, image.shape[1], image.shape[0]]
        x0, y0, x1, y1 = bounds
        context = dict(dataset_id='ds', tile_name=self.tile, local_bounds=bounds)
        return AnnotationSession(image[y0:y1, x0:x1], valid[y0:y1, x0:x1], context)

    def publish(self, session, identifiers):
        for ident in identifiers:
            session.select(ident)
            session.set_class(1)
            session.confirm()
        summary = publish_annotations(self.project, 'ds', self.tile, session)
        return [(self.tile, summary['annotation_ids'][i]) for i in identifiers]

    def traced(self, *, mismatched_digest=False):
        session = self.session([3, 4, 28, 24])
        mask = np.zeros_like(session.valid)
        mask[4:7, :20] = True
        mask[7:17, 8:11] = True
        parent = session.create_object(mask=mask)
        children, geometry = split_by_trace(mask, [[0, 5], [6, 5], [19, 5]], 3)
        ids = session.replace_objects([parent], children, operation='split', geometry=geometry)
        if mismatched_digest:
            event_id = session.objects[ids[0]]['replacement_event_id']
            session.feedback.by_id[event_id]['child_masks'][0] = '0'*64
        return self.publish(session, ids)

    def rois(self, keys):
        return selected_mask_rois(self.project, self.dataset, keys)[-1]

    def test_width_of_reviewed_hand_drawn_fiber(self):
        from src.desktop import fiber_measurements as fibers, fiber_reports as reports
        session = self.session()
        ident = session.create_object(points=[[4, 8], [29, 8], [29, 13], [4, 13]])
        key, = self.publish(session, [ident])
        data = fibers.prepare_fiber(self.project, 'ds', key)
        self.assertEqual(data.info['reference']['mask_origin'], 'manual_annotation')
        np.testing.assert_array_equal(data.mask, data.manual)
        result = fibers.evaluate(data, data.candidate, data.method, step=2, radius=8)
        self.assertGreater(result['summary']['accepted'], 0)
        self.assertAlmostEqual(result['summary']['median_px'], 5, places=2)
        np.testing.assert_array_equal(data.mask, data.manual)
        # Simulate a report written when every manually drawn pixel excluded its section.
        from unittest.mock import patch, PropertyMock
        with patch.object(type(data), 'section_exclusions', new_callable=PropertyMock, return_value=data.manual):
            previous = fibers.evaluate(data, data.candidate, data.method, step=2, radius=8)
        self.assertEqual(previous['summary']['accepted'], 0)
        previous['summary'].pop('mean_width_px')
        old = reports.save(self.project, data, previous)
        state, summary, preview = reports.object_dimensions(self.project, 'ds', key)
        self.assertTrue(preview)
        self.assertAlmostEqual(summary['median_px'], 5, places=2)
        self.assertEqual(reports.load(self.project, data, old)['report']['summary']['accepted'], 0)
        reports.save(self.project, data, result)
        state, summary, preview = reports.object_dimensions(self.project, 'ds', key)
        self.assertEqual(state, 'Confirmed axis')
        self.assertFalse(preview)
        self.assertEqual(summary['median_px'], result['summary']['median_px'])

    def test_source_edge_and_corrected_pixels_survive_negative_padding(self):
        service.extract(self.project, 'ds', labels_mode='auto')
        row, = service.read_results(self.dataset)[1]
        key = row['Tile_Name'], int(row['Object_ID'])
        original, = self.rois([key])
        self.assertFalse(original['manual_added'].any())
        self.assertEqual(original['reference']['clipping_reasons'], ['source_edge'])
        expected = np.zeros_like(original['mask'])
        expected[0, :] = expected[:, 0] = True
        np.testing.assert_array_equal(original['clipped'], expected)
        summary = correct_objects(self.project, 'ds', key[0], [key[1]], self.dataset['measurement_signature'],
                                  [dict(tool='paint', points=[[6, 2], [10, 2]], width=1)])
        roi, = self.rois([(key[0], summary['object_id'])])
        manual = np.zeros((6, 11), bool)
        manual[2, 7:] = True
        np.testing.assert_array_equal(roi['manual_added'], manual)
        self.assertTrue(roi['reference']['manually_corrected'])
        self.assertFalse(roi['reference']['shape_reviewed'])
        self.assertIsNone(roi['reference']['manual_class_id'])
        self.assertIsNone(roi.get('trace_xy'))

    def test_tile_seam_and_invalid_diagonal_are_not_source_edges(self):
        native = tile_artifact_path(self.base, self.record, 'native_filename')
        edit = TileEdit(native, TileEditContext(str(self.root), 'ds', str(self.base), self.record, 'native'))
        edit.erase([(8, 8)], 0, 'line')
        edit.save()
        session = self.session()
        masks = [np.zeros_like(session.valid) for _ in range(2)]
        masks[0][2:5, :5] = True
        masks[1][9:12, 9:14] = True
        keys = self.publish(session, [session.create_object(mask=m) for m in masks])
        seam, invalid = self.rois(keys)
        self.assertEqual(seam['reference']['clipping_reasons'], ['tile_edge'])
        self.assertTrue(seam['clipped'][:, 0].all())
        self.assertEqual(int(seam['clipped'].sum()), 3)
        self.assertEqual(invalid['reference']['clipping_reasons'], ['invalid_neighbor'])
        self.assertTrue(invalid['clipped'][0, 0])
        self.assertEqual(int(invalid['clipped'].sum()), 1)

    def test_reviewed_trace_is_only_for_bound_first_child_on_native_grid(self):
        keys = self.traced()
        first, sibling = self.rois(keys)
        tx, ty = self.record['x1'], self.record['y1']
        self.assertEqual(first['trace_xy'], [[tx+3, ty+9], [tx+9, ty+9], [tx+22, ty+9]])
        self.assertIsNone(sibling.get('trace_xy'))
        self.assertEqual(first['reference']['clipping_reasons'], ['annotation_edge'])
        self.assertEqual(first['clipped'].sum(), 3)
        self.assertFalse(sibling['clipped'].any())
        self.assertTrue(first['reference']['shape_reviewed'])
        self.assertFalse(first['reference']['ambiguous_crossing'])
        self.assertEqual(first['reference']['manual_class'], 'fiber')
        np.testing.assert_array_equal(first['manual_added'], first['mask'])
        service.assign_object_class(self.project, 'ds', *keys[0], 'crossed_tubes')
        updated, = self.rois(keys[:1])
        self.assertEqual(updated['reference']['manual_class_id'], 3)
        self.assertIsNone(updated.get('trace_xy'))
        service.assign_object_class(self.project, 'ds', *keys[0], None)
        cleared, = self.rois(keys[:1])
        self.assertIsNone(cleared['reference']['manual_class_id'])

    def test_ignored_pixels_and_review_state_are_bound_to_saved_annotation(self):
        session = self.session([3, 4, 28, 24])
        mask = np.zeros_like(session.valid)
        mask[5:10, 5:16] = True
        session.paint([[4, 4]], 1, target='ignore')
        ident = session.create_object(mask=mask)
        session.set_ambiguous_crossing(True)
        with self.assertRaises(ValueError):
            self.publish(session, [ident])
        self.assertFalse(self.dataset.get('results_dir'))
        session.set_ambiguous_crossing(False)
        keys = self.publish(session, [ident])
        session.paint([[4, 4]], 1, erase=True, target='ignore')
        roi, = self.rois(keys)
        self.assertFalse(roi['reference']['ambiguous_crossing'])
        self.assertTrue(roi['reference']['shape_reviewed'])
        self.assertEqual(roi['reference']['clipping_reasons'], ['ignored_neighbor'])
        self.assertTrue(roi['clipped'][0, 0])
        self.assertEqual(roi['clipped'].sum(), 1)
        self.assertIsNone(roi.get('trace_xy'))
        path = Path(self.dataset['results_dir'])/'measurement_feedback'/'ignore.png'
        path.write_bytes(cv2.imencode('.png', np.zeros(mask.shape, np.uint8))[1].tobytes())
        with self.assertRaises(ValueError):
            self.rois(keys)

    def test_missing_annotation_context_never_reuses_another_sessions_trace(self):
        old = self.traced()
        # Same input fingerprint as the previous session. Ignore marks and reviews differ.
        session = self.session([3, 4, 28, 24])
        mask = np.zeros_like(session.valid)
        mask[11:14, 15:19] = True
        session.paint([[6, 5]], 1, target='ignore')
        self.publish(session, [session.create_object(mask=mask)])
        roi, = self.rois(old[:1])
        self.assertIn('unknown_annotation_bounds', roi['reference']['clipping_reasons'])
        self.assertIsNone(roi.get('trace_xy'))

    def test_mismatched_feedback_digest_drops_only_the_candidate(self):
        keys = self.traced(mismatched_digest=True)
        roi, = self.rois(keys[:1])
        self.assertIsNone(roi.get('trace_xy'))
        self.assertEqual(roi['reference']['manual_class'], 'fiber')

    def test_packed_layers_roundtrip_and_legacy_unknown(self):
        roi, = self.rois(self.traced()[:1])
        grid, meta, _ = roi_sets.open_image(self.project, self.path, 0, 0)
        first = roi_sets.region(grid, 0, roi, 'Region')
        old = {key: value for key, value in roi.items() if key not in ('clipped', 'manual_added', 'trace_xy')}
        legacy = roi_sets.region(grid, 0, old, 'Legacy')
        settings = dict(channels=[0], width=1, interpolation='bilinear', scale=None)
        ref = roi_sets.save_set(self.project, self.path, grid, meta, 'Set', [first, legacy], settings)
        packed = json.loads((self.root/ref['path']).read_bytes())['rois']
        for field in ('clipped_bits', 'manual_added_bits'):
            self.assertIsInstance(packed[0][field], str)
            self.assertNotIn(field, packed[1])
        reopened = Project.load(self.project.path)
        a, b = roi_sets.load_set(reopened, self.path, grid, ref)['rois']
        for layer in ('mask', 'clipped', 'manual_added'):
            self.assertEqual(a[layer].dtype, np.bool_)
            np.testing.assert_array_equal(a[layer], first[layer])
        self.assertEqual(a['trace_xy'], first['trace_xy'])
        for key in ('clipped', 'manual_added', 'trace_xy'):
            self.assertIsNone(b.get(key))

    def test_layer_and_trace_validation(self):
        mask = np.array([[1, 0, 1], [1, 1, 1]], bool)
        grid, _, _ = roi_sets.open_image(self.project, self.path, 0, 0)
        data = dict(kind='mask', mask=mask, origin=[3, 5], points=[])
        for invalid in (dict(manual_added=mask.astype(np.uint8)), dict(clipped=~mask),
                        dict(manual_added=mask[:, 1:]), dict(trace_xy=[[3, 5], [5, 5]]),
                        dict(trace_xy=[[3, 6], [7, 6]])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                roi_sets.region(grid, 0, dict(data, **invalid), 'Invalid')
        for value in ('AAAB', 'invalid', 'AQ==', None):
            with self.subTest(bits=value), self.assertRaises(ValueError):
                roi_sets._unpack(dict(kind='mask', bits='vA==', mask_shape=[2, 3], clipped_bits=value))


if __name__ == '__main__':
    unittest.main()
