import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.object_corrections import delete_objects, add_object
from src.desktop.object_merging import merge_objects, undo_merge
from src.desktop.project import Project
from src.desktop.segmentation_measurements import (
    get_measurement_baseline, import_measurement_masks, replay_measurement_feedback)
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region
from src.desktop.training_publication import publish_annotations


class MeasurementFeedbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.project = Project.create(root/'project.json')
        native = np.zeros((40, 48), np.uint8)
        native[5:16, 6:18] = 190
        native[21:31, 28:40] = 220
        tifffile.imwrite(root/'input.tif', native)
        source = service.add_sources(self.project, [root/'input.tif'])[0]
        settings = PipelineSettings(target_size=64, overview_size=100, min_sub_object_area=1)
        self.project.settings = settings.to_dict()
        base = root/'dataset'
        SmartSlicer(settings=settings).slice(native, native, np.ones_like(native), 'sample', base)
        self.dataset = dict(id='one', name='sample', path=str(base), labels_dir=None, reviewed=True,
                            source_id=source['id'], source_path=source['path'], settings=settings.to_dict(),
                            results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.save()
        self.record = service.tile_records(self.dataset)[0]
        self.target = dict(kind='tile', id='one', tile_name=self.record['filename'])
        self.tile = Path(self.record['filename']).stem
        self.bounds = [0,0,native.shape[1],native.shape[0]]
        service.extract(self.project, 'one', labels_mode='auto')
        self.original_signature = self.dataset['measurement_signature']

    def session(self, variant='active', bounds=None):
        target = self.target if variant=='active' else dict(self.target, pixel_source=variant)
        return AnnotationSession(*read_annotation_region(self.project, target, 0, 0, bounds or self.bounds))

    def test_import_is_one_undo_preserves_class_and_does_not_certify_geometry(self):
        service.assign_object_class(self.project, 'one', self.tile, 1, 'particle')
        session = self.session()
        first = import_measurement_masks(self.project, session)
        self.assertEqual(first['imported'], 2)
        repeated = import_measurement_masks(self.project, session)
        self.assertEqual((repeated['existing'], repeated['imported']), (2,0))
        obj = next(o for o in session.objects.values() if o['class_id']==0)
        self.assertFalse(obj['shape_reviewed'])
        self.assertFalse(obj['reviewed'])
        baseline = get_measurement_baseline(self.project, session, obj)
        self.assertEqual((baseline['baseline_kind'],baseline['origin']), ('measurement_mask','automatic_threshold'))
        np.testing.assert_array_equal(baseline['before_mask'], obj['mask'])
        self.assertTrue(session.undo())
        self.assertFalse(session.objects)
        self.assertTrue(session.redo())
        self.assertEqual(len(session.objects), 2)
        original = self.session('original')
        ident = import_measurement_masks(self.project, original)['object_ids'][0]
        cross = get_measurement_baseline(self.project, original, original.objects[ident])
        self.assertTrue(cross['cross_variant'])
        self.assertIsNone(cross['before_mask'])
        partial = self.session(bounds=[6,5,11,12])
        self.assertEqual(import_measurement_masks(self.project, partial)['imported'], 0)
        ref = obj['provenance']['measurement_feedback']
        artifact = Path(self.project.workspace)/ref['version']/'verification_masks'/ref['mask']
        artifact.write_bytes(artifact.read_bytes()+b'changed')
        with self.assertRaises(ValueError):
            get_measurement_baseline(self.project, session, obj)

    def test_merge_add_delete_and_undo_preserve_exact_evidence(self):
        merge = merge_objects(self.project,'one',self.tile,[1,2],self.original_signature)
        merged_signature = self.dataset['measurement_signature']
        event, = replay_measurement_feedback(self.project, 'one')
        self.assertEqual(event['relation'],'merge')
        np.testing.assert_array_equal(event['native_input']['image'], self.session().image)
        np.testing.assert_array_equal(event['native_input']['validity'], self.session().valid)
        self.assertEqual([o['reference']['mask_origin'] for o in event['inputs']], ['automatic_threshold']*2)
        output, = event['outputs']
        self.assertEqual(sum(int(o['mask'].sum()) for o in event['inputs']), int(output['mask'].sum()))
        self.assertFalse(output['reference']['source_shape_reviewed'])
        self.assertEqual(output['reference']['starting_mask_origins'], ['automatic_threshold'])
        delete_objects(self.project, 'one', self.tile, [merge['object_id']], merged_signature)
        deletion, = replay_measurement_feedback(self.project,'one')
        self.assertEqual(deletion['relation'],'deleted')
        self.assertEqual(deletion['outputs'],[])
        self.assertFalse(deletion['complete'])
        undo_merge(self.project,'one',self.dataset['measurement_signature'])
        self.assertEqual(self.dataset['measurement_signature'], merged_signature)
        add_object(self.project,'one',self.tile,merged_signature,[[1,30],[5,30],[5,35],[1,35]])
        added, = replay_measurement_feedback(self.project,'one')
        self.assertEqual((added['relation'], added['inputs']), ('manual_addition', []))
        self.assertEqual(added['outputs'][0]['reference']['mask_origin'],'manual_contour')

    def test_yolo_envelope_and_unsigned_legacy_do_not_become_sam_predictions(self):
        label_dir = Path(self.project.path).parent/'import_labels'
        label_dir.mkdir()
        side = self.record['transform']['padded_native_shape'][0]
        vertices = [(3, 2), (22, 2), (22, 18), (3, 18)]
        polygon = ' '.join(str(value/side) for point in vertices for value in point)
        (label_dir/(self.tile+'.txt')).write_text('2 '+polygon+'\n')
        service.import_labels(self.project, 'one', label_dir, polygon_profile='pixel_edges')
        service.extract(self.project, 'one', labels_mode='annotations_only')
        session = self.session()
        ident, = import_measurement_masks(self.project, session)['object_ids']
        obj = session.objects[ident]
        info = get_measurement_baseline(self.project, session, obj)
        self.assertEqual((info['origin'], info['input_masks'][0]['source_class_id']), ('yolo_assisted_threshold',2))
        self.assertIsNone(obj['class_id'])
        self.assertNotIn('sam_p0', info)
        # Model a previously saved run whose object manifest was not hash-bound.
        run_path = Path(self.dataset['results_dir'])/'measurement_run.json'
        legacy = json.loads(run_path.read_text(encoding='utf8'))
        del legacy['object_locations_sha256'], legacy['csv_sha256']
        run_path.write_text(json.dumps(legacy), encoding='utf8')
        self.dataset['measurement_signature'] = service.fingerprint(legacy)
        old = self.session()
        old_id, = import_measurement_masks(self.project, old)['object_ids']
        info = get_measurement_baseline(self.project, old, old.objects[old_id])
        self.assertEqual(info['origin'], 'unknown')
        self.assertIsNone(info['before_mask'])
        self.assertIsNone(info['baseline_kind'])
        self.assertNotIn('sam_p0', info)

    def test_published_sam_replays_only_its_original_generated_mask_and_native_input(self):
        session = self.session()
        model = dict(backend='micro_sam', profile='vit_b', checkpoint_sha256='a'*64)
        original = np.zeros_like(session.valid)
        original[28:32, 6:10] = True
        final = original.copy()
        final[28:32,10] = True
        session.set_proposals([original], model, request_id='sam-request', mode='points')
        session.update_proposal(0, final)
        ident = session.accept_proposal(0)
        session.select(ident)
        session.set_class(0)
        session.confirm()
        publish_annotations(self.project,'one',self.tile,session)
        event, = replay_measurement_feedback(self.project,'one')
        np.testing.assert_array_equal(event['native_input']['image'], session.image)
        np.testing.assert_array_equal(event['native_input']['ignore'], session.ignore)
        reloaded = self.session()
        import_measurement_masks(self.project,reloaded)
        obj, = [o for o in reloaded.objects.values() if o['provenance']['measurement_feedback']['mask_origin'] == 'sam_assisted_annotation']
        info = get_measurement_baseline(self.project, reloaded, obj)
        np.testing.assert_array_equal(info['sam_p0'], original)
        np.testing.assert_array_equal(info['before_mask'], final)
        self.assertEqual(info['sam_proposal']['request_id'],'sam-request')
        other = self.session('original')
        import_measurement_masks(self.project,other)
        obj, = [o for o in other.objects.values() if o['provenance']['measurement_feedback']['mask_origin'] == 'sam_assisted_annotation']
        self.assertNotIn('sam_p0', get_measurement_baseline(self.project,other,obj))

    def test_historical_merge_replay_distinguishes_verified_inputs_and_observed_outputs(self):
        merge_objects(self.project, 'one', self.tile, [1, 2], self.original_signature)
        root = Path(self.dataset['results_dir'])
        run_path, labels_path = root/'measurement_run.json', root/'manual_object_labels.json'
        legacy = json.loads(run_path.read_text(encoding='utf8'))
        for field in ('segmentation_lineage', 'object_locations_sha256', 'csv_sha256', 'manual_labels_storage'):
            del legacy[field]
        signature = service.fingerprint(legacy)
        # Convert the synthetic child to a historical JSON-only measurement.
        from src.desktop.label_database import LabelDatabase
        from src.desktop.object_labels import _measurement
        store = LabelDatabase(root)
        labels = store.document(_measurement(self.dataset)[-1])
        store.path.unlink()
        store.marker.unlink()
        run_path.write_text(json.dumps(legacy), encoding='utf8')
        labels.update(measurement_signature=signature, measurement_reference='one:'+signature)
        labels_path.write_text(json.dumps(labels), encoding='utf8')
        self.dataset['measurement_signature'] = signature
        event, = replay_measurement_feedback(self.project, 'one')
        self.assertEqual(event['evidence'], 'legacy_input_hashes_output_captured_on_read')
        self.assertIsNone(event['native_input'])
        self.assertIsNone(event['outputs'][0]['review_at_publication'])
        self.assertEqual(sum(int(i['mask'].sum()) for i in event['inputs']), int(event['outputs'][0]['mask'].sum()))
        ref = event['inputs'][0]['reference']
        crop = Path(self.project.workspace)/ref['version']/'verification_masks'/ref['mask']
        crop.write_bytes(crop.read_bytes()+b'changed')
        with self.assertRaises(ValueError):
            replay_measurement_feedback(self.project, 'one')

    def test_split_keeps_the_drawn_boundary_and_whole_foreground(self):
        session = self.session()
        first = import_measurement_masks(self.project,session)['object_ids'][0]
        parent = session.objects[first]['mask'].copy()
        _, xx = np.nonzero(parent)
        middle = int(np.median(xx))
        left = parent.copy()
        left[:,middle:] = False
        right = parent & ~left
        geometry = dict(points=[[middle,0],[middle,39]], coordinate_space='native')
        children = session.replace_objects([first], [left,right], operation='split',geometry=geometry)
        for ident in children:
            session.select(ident)
            session.set_class(2)
            session.confirm()
        publish_annotations(self.project,'one',self.tile,session)
        event, = replay_measurement_feedback(self.project,'one')
        self.assertEqual((event['relation'], len(event['inputs']), len(event['outputs'])), ('split',1,2))
        full = np.zeros(parent.shape, np.uint8)
        for output in event['outputs']:
            ys, xs = np.nonzero(output['mask'])
            x,y = output['reference']['origin_xy']
            full[ys+y,xs+x] += 1
        np.testing.assert_array_equal(full,parent)
        run = json.loads((Path(self.dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
        self.assertEqual(run['training_annotation']['replacement_events'][0]['geometry'], geometry)

    def test_marker_split_requires_both_reviewed_children_and_keeps_the_seeds(self):
        from src.desktop.segmentation_split import split_by_markers
        session = self.session()
        ident = import_measurement_masks(self.project, session)['object_ids'][0]
        parent = session.objects[ident]['mask'].copy()
        ys, xs = np.nonzero(parent)
        points = [(int(xs[i]), int(ys[i])) for i in (0, -1)]
        masks, geometry = split_by_markers(parent, points)
        children = session.replace_objects([ident], masks, operation='split', geometry=geometry)
        for index, child in enumerate(children):
            session.select(child)
            session.set_class(0)
            session.confirm()
            if index == 0:
                with self.assertRaises(ValueError):
                    publish_annotations(self.project, 'one', self.tile, session)
                self.assertEqual(self.dataset['measurement_signature'], self.original_signature)
        publish_annotations(self.project, 'one', self.tile, session)
        event, = replay_measurement_feedback(self.project, 'one')
        self.assertEqual((event['relation'], len(event['outputs'])), ('split', 2))
        full = np.zeros_like(parent, dtype=np.uint8)
        for output in event['outputs']:
            ys, xs = np.nonzero(output['mask'])
            x, y = output['reference']['origin_xy']
            full[ys+y, xs+x] += 1
        np.testing.assert_array_equal(full, parent)
        run = json.loads((Path(self.dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
        self.assertEqual(run['training_annotation']['replacement_events'][0]['geometry'], geometry)

    def test_failed_new_publication_and_undo_restore_history_and_version_pointers(self):
        stale = Project.load(self.project.path)
        old_history = list(self.project.history)
        version_root = Path(self.dataset['results_dir']).parent
        original_dirs = set(version_root.iterdir())
        with patch.object(self.project, 'save', side_effect=OSError('disk error')), self.assertRaises(OSError):
            merge_objects(self.project,'one',self.tile,[1,2],self.original_signature)
        self.assertEqual(set(version_root.iterdir()),original_dirs)
        self.assertEqual(self.project.history,old_history)
        self.assertEqual(self.dataset['measurement_signature'],self.original_signature)
        merge_objects(self.project,'one',self.tile,[1,2],self.original_signature)
        signature = self.dataset['measurement_signature']
        committed = list(self.project.history)
        versions = set(version_root.iterdir())
        with self.assertRaises(ValueError):
            merge_objects(stale,'one',self.tile,[1,2],self.original_signature)
        self.assertEqual(set(version_root.iterdir()), versions)
        self.assertEqual(Project.load(self.project.path).get_dataset('one')['measurement_signature'], signature)
        with patch.object(self.project, 'save', side_effect=OSError('disk error')), self.assertRaises(OSError):
            undo_merge(self.project,'one',signature)
        self.assertEqual(self.project.history, committed)
        self.assertEqual(self.dataset['measurement_signature'], signature)
