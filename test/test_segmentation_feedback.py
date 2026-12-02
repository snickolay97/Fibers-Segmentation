import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from src.desktop.project import Project
from src.desktop.segmentation_feedback import ContentStore
from src.desktop.training_annotations import AnnotationSession


class SegmentationFeedbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix='feedback_')
        self.addCleanup(temp.cleanup)
        self.project = Project.create(Path(temp.name)/'project.json')
        self.image = np.arange(990, dtype=np.uint16).reshape(30, 33)*45
        self.valid = np.ones(self.image.shape, bool)
        self.valid[:, -1] = False
        self.context = dict(source_id='fixture', experiment_id='experiment', source_name='A',
                            pixel_source='original', channel=2, plane=1, bounds=[5,7,38,37])
        self.s = AnnotationSession(self.image, self.valid, self.context)
        self.p0 = np.zeros(self.image.shape, bool)
        self.p0[6:17, 9:23] = True
        self.p0[11:14, 14:19] = False
        self.provenance = dict(backend='sam2', profile='sam2.1_hiera_small', checkpoint_sha256='abc',
                               points=[[12,9,1],[10,3,0]], box=[8,5,24,18])

    def generate(self, name='request-1', inputs=None):
        return self.s.set_proposals([self.p0] if inputs is None else inputs, self.provenance,
                request_id=name, request_key='input-sha', mode='interactive',
                parameters={'multimask_output':False})

    def test_original_exact_mask_survives_edits_acceptance_reopen_and_an_independent_class(self):
        pid, = self.generate()
        original_version = self.s.save(self.project)
        updated = self.p0.copy()
        updated[5, 11] = True
        self.s.update_proposal(0, updated, edit={'tool':'paint','points':[[11,5]],'width':1})
        oid = self.s.accept_proposal(0)
        self.assertFalse(self.s.objects[oid]['shape_reviewed'])
        self.s.confirm_shape()
        self.s.set_shape_complete(True)
        version = self.s.save(self.project)
        reopened = AnnotationSession.load(version)
        example = reopened.feedback_for_object(oid)
        np.testing.assert_array_equal(example['p0'], self.p0)
        np.testing.assert_array_equal(example['target'], updated)
        self.assertEqual(example['proposal_id'], pid)
        self.assertEqual(example['request_key'], 'input-sha')
        self.assertEqual(example['provenance'], self.provenance)
        self.assertEqual(example['disposition'], 'corrected_accepted')
        self.assertTrue(example['shape_reviewed'])
        self.assertTrue(reopened.shape_complete)
        self.assertFalse(reopened.complete)
        self.assertIsNone(reopened.objects[oid]['class_id'])
        self.assertEqual(reopened.export(Path(self.project.workspace)/'labeled')['objects'], 0)
        self.assertEqual(AnnotationSession.load(original_version).pending_proposals[0]['id'], pid)
        blobs = Path(self.project.workspace)/'segmentation_feedback/blobs'
        self.assertEqual(len(list(blobs.glob('*.tif'))), 1)
        self.assertEqual((original_version/'image.tif').read_bytes(), (version/'image.tif').read_bytes())
        self.assertTrue(any(e.get('edit', {}).get('points') == [[11, 5]] for e in reopened.feedback.events))
        np.testing.assert_array_equal(self.image, reopened.image)

    def test_clipping_an_ignored_or_invalid_prediction_pixel_is_not_a_human_edit(self):
        self.s.paint([[12, 9]], 1, target='ignore')
        raw = self.p0.copy()
        raw[0, -1] = True
        visible = raw & self.valid & ~self.s.ignore
        self.s.set_proposals([visible], self.provenance, raw_masks=[raw])
        restored = AnnotationSession.load(self.s.save(self.project))
        np.testing.assert_array_equal(restored.pending_proposals[0]['mask'], visible)
        ident = restored.accept_proposal(0)
        restored.confirm_shape()
        example = AnnotationSession.load(restored.save(self.project)).feedback_for_object(ident)
        np.testing.assert_array_equal(example['p0'], raw)
        np.testing.assert_array_equal(example['target'], visible)
        self.assertEqual(example['disposition'], 'accepted_unchanged')
        with self.assertRaises(ValueError):
            restored.set_proposals([visible], self.provenance, raw_masks=[~raw])
        restored.set_proposals([visible], {**self.provenance, 'clipped_invalid_pixels':2})
        older = restored.accept_proposal(0)
        self.assertEqual(restored.feedback_for_object(older)['p0_domain'], 'visible_only')
        self.assertIsNone(restored.feedback_for_object(older)['p0'])

    def test_unchanged_target_later_edits_and_undo_have_distinct_revision_heads(self):
        self.generate()
        oid = self.s.accept_proposal(0)
        self.s.confirm_shape()
        accepted = self.s.feedback_for_object(oid)
        self.assertEqual(accepted['disposition'], 'accepted_unchanged')
        self.s.paint([[11, 5]], 1)
        self.assertFalse(self.s.feedback_for_object(oid)['shape_reviewed'])
        previous_review = self.s.feedback_for_object(oid, reviewed_only=True)
        self.assertEqual(previous_review['revision_id'], accepted['revision_id'])
        np.testing.assert_array_equal(previous_review['target'], self.p0)
        self.s.undo()
        self.assertEqual(self.s.feedback_for_object(oid)['revision_id'], accepted['revision_id'])
        self.s.redo()
        self.s.confirm_shape()
        self.assertNotEqual(self.s.feedback_for_object(oid)['revision_id'], accepted['revision_id'])
        self.s.delete_object(oid)
        self.assertNotIn(oid, self.s.objects)
        self.s.undo()
        self.assertEqual(self.s.feedback_for_object(oid)['disposition'], 'corrected_accepted')
        kinds = [e['kind'] for e in self.s.feedback.events]
        for k in ('object_deleted','accepted_unchanged','undo','redo'):
            self.assertIn(k, kinds)

    def test_accept_and_reject_restore_pending_with_original_identity(self):
        pid, = self.generate()
        oid = self.s.accept_proposal(0)
        self.s.undo()
        self.assertNotIn(oid, self.s.objects)
        self.assertEqual(self.s.pending_proposals[0]['id'], pid)
        self.s.redo()
        self.assertIn(oid, self.s.objects)
        self.assertFalse(self.s.pending_proposals)
        self.s.undo()
        self.s.reject_proposal(0)
        self.assertEqual(self.s.false_positive_feedback(), [])
        self.s.undo()
        self.s.reject_proposal(0, false_positive=True)
        fp, = AnnotationSession.load(self.s.save(self.project)).false_positive_feedback()
        self.assertEqual(pid, fp['proposal_id'])
        self.assertFalse(fp['target'].any())
        np.testing.assert_array_equal(fp['coverage'], self.p0)
        self.s.undo()
        self.assertFalse(self.s.false_positive_feedback())
        self.assertEqual(self.s.pending_proposals[0]['id'], pid)

    def test_model_refinements_and_empty_results_preserve_all_attempts(self):
        old, = self.generate()
        initial_count = len(self.s.feedback.events)
        self.assertEqual(self.generate(), [old])
        self.assertEqual(len(self.s.feedback.events), initial_count)
        with self.assertRaises(ValueError):
            self.generate(inputs=[~self.p0 & self.valid])
        new, = self.generate('request-2', [np.zeros_like(self.p0), self.p0])
        self.assertNotEqual(old, new)
        self.assertEqual(len(self.s.feedback.generated), 3)
        self.assertEqual(self.s.feedback.generated[new]['result_index'], 1)
        self.assertEqual(self.s.feedback.events[-1]['previous_proposal_ids'], [old])
        self.s.record_attempt(self.provenance, request_id='cancelled', status='cancelled')
        reloaded = AnnotationSession.load(self.s.save(self.project))
        self.assertIn(old, reloaded.feedback.generated)
        self.assertEqual(reloaded.feedback.attempts['cancelled']['status'], 'cancelled')

    def test_manual_miss_split_boundary_merge_and_crossing_policy(self):
        ident = self.s.create_object(mask=self.p0)
        self.s.mark_missed_object()
        self.s.confirm_shape()
        self.assertIsNone(self.s.feedback_for_object(ident)['p0'])
        self.assertEqual(self.s.feedback_for_object(ident)['disposition'], 'missed_object')
        self.s.set_ambiguous_crossing(True)
        left = self.p0.copy()
        left[:, 16:] = False
        right = self.p0 & ~left
        line = {'line_xy':[[16,5],[16,18]], 'convention':'ordered local XY'}
        children = self.s.replace_objects([ident], [left,right], operation='split', geometry=line)
        for child in children:
            r = self.s.feedback_for_object(child)
            self.assertFalse(r['ambiguous_crossing'])
            self.assertFalse(r['shape_reviewed'])
            self.assertEqual(r['split_lineage']['line_xy'], line['line_xy'])
            self.assertEqual(r['split_lineage']['children'], children)
        self.s.undo()
        self.assertTrue(self.s.objects[ident]['ambiguous_crossing'])
        self.s.redo()
        merged, = self.s.replace_objects(children, [self.p0], operation='merge')
        with self.assertRaises(ValueError):
            self.s.replace_objects([merged], [left,left], operation='split')
        reloaded = AnnotationSession.load(self.s.save(self.project))
        self.assertEqual(reloaded.feedback_for_object(merged)['parent_object_ids'], children)
        np.testing.assert_array_equal(reloaded.objects[merged]['mask'], self.p0)

    def test_background_worker_completion_never_overwrites_visible_pending(self):
        visible, = self.generate()
        changed = self.p0.copy()
        changed[5, 12] = True
        self.s.set_proposals([changed], self.provenance, request_id='late', request_key='older-key', present=False)
        self.assertEqual(self.s.pending_proposals[0]['id'], visible)
        saved = AnnotationSession.load(self.s.save(self.project))
        attempt = saved.feedback.attempts['late']
        self.assertEqual(attempt['status'], 'superseded')
        result = next(e for e in saved.feedback.generated.values() if e['request_id'] == 'late')
        np.testing.assert_array_equal(saved.feedback.read_mask(result['p0'], self.image.shape), changed)

    def test_measured_batch_rejection_and_imported_split_merge_lineage(self):
        measured = dict(origin='measurement', measurement_feedback={'event_id':'imported-parent'})
        item = dict(mask=self.p0, provenance=measured, class_id=4)
        with self.assertRaises(ValueError):
            self.s.import_measured_objects([item, dict(item, class_id=56)])
        self.assertFalse(self.s.objects)
        ident, = self.s.import_measured_objects([item])
        self.assertFalse(self.s.objects[ident]['reviewed'])
        self.assertIsNone(self.s.feedback_for_object(ident)['p0'])
        left = self.p0.copy()
        left[:, 17:] = False
        children = self.s.replace_objects([ident], [left, self.p0 & ~left], operation='split')
        merged, = self.s.replace_objects(children, [self.p0], operation='merge')
        self.assertEqual(self.s.objects[merged]['provenance']['measurement_parents'], [measured['measurement_feedback']])
        self.s.undo()
        self.s.undo()
        self.s.undo()
        self.assertFalse(self.s.objects)

    def test_legacy_review_migrates_shape_but_no_unproven_p0(self):
        ident = self.s.create_object(mask=self.p0, provenance={'origin':'model','manually_modified':True})
        self.s.set_class(0)
        self.s.confirm()
        self.s.set_complete(True)
        saved = self.s.save(self.project)
        doc = json.loads((saved/'annotation.json').read_text(encoding='utf8'))
        for k in ('feedback_sha256', 'native_image_sha256', 'shape_complete'):
            del doc[k]
        for item in doc['objects']:
            for k in ('revision_id','shape_reviewed','ambiguous_crossing','proposal_id','parent_object_ids'):
                del item[k]
        (saved/'annotation.json').write_text(json.dumps(doc), encoding='utf8')
        legacy = AnnotationSession.load(saved)
        record = legacy.feedback_for_object(ident)
        self.assertTrue(record['shape_reviewed'])
        self.assertTrue(legacy.shape_complete)
        self.assertIsNone(record['p0'])
        self.assertEqual(record['disposition'], 'unknown')
        self.assertTrue(legacy.objects[ident]['reviewed'])

    def test_failed_save_retries_without_mutating_earlier_versions_or_duplicating_history(self):
        self.generate()
        previous = self.s.save(self.project)
        raw = (previous/'feedback.json').read_bytes()
        self.s.accept_proposal(0)
        with patch.object(ContentStore, 'put_packed', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.s.save(self.project)
        self.assertEqual(len(list(previous.parent.glob('Annotation_*'))), 1)
        self.assertEqual((previous/'feedback.json').read_bytes(), raw)
        with patch.object(self.project, 'save', side_effect=OSError('project busy')):
            with self.assertRaises(OSError):
                self.s.save(self.project)
        recovered = self.s.save(self.project)
        self.assertEqual(len(list(previous.parent.glob('Annotation_*'))), 2)
        self.assertEqual(sum(event.get('path') == str(recovered) for event in self.project.history), 1)
        self.assertEqual(len(AnnotationSession.load(recovered).objects), 1)

    def test_changed_blob_is_detected_before_exposing_feedback(self):
        pid, = self.generate()
        self.s.accept_proposal(0)
        saved = self.s.save(self.project)
        blob = self.s.feedback.store.root/(self.s.feedback.generated[pid]['p0']+'.mask')
        data = bytearray(blob.read_bytes())
        data[-1] ^= 1
        blob.write_bytes(data)
        with self.assertRaises(ValueError):
            AnnotationSession.load(saved)
