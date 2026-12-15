import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import numpy as np

from src.desktop import annotation_effort
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession


class AnnotationEffortTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix='effort_')
        self.addCleanup(temp.cleanup)
        self.project = Project.create(Path(temp.name) / 'project.json', name='Сравнение')
        self.destination = Path(temp.name) / 'effort.csv'
        self.image = np.arange(64, dtype=np.uint8).reshape(8, 8)
        self.valid = np.ones(self.image.shape, dtype=bool)
        self.context = dict(source_id='test-source', dataset_id='test-dataset', tile_name='tile_003',
                            pixel_source='active', source_offset=[25, 71], local_bounds=[2, 3, 10, 11],
                            bounds=[2, 3, 10, 11], channel=1, plane=2,
                            target={'kind': 'tile', 'id': 'test-dataset', 'tile_name': 'tile_003.png'})
        self.session = AnnotationSession(self.image, self.valid, self.context)

    @staticmethod
    def add(session, effort, action, **fields):
        session.feedback.append('annotation_effort', effort_id=effort, action=action, **fields)

    @staticmethod
    def read(path):
        with path.open(encoding='utf-8-sig', newline='') as stream:
            return list(csv.DictReader(stream))

    def test_effort_export_rejects_another_project(self):
        other = Project.create(self.destination.parent / 'other' / 'project.json')
        target = Path(other.workspace) / 'effort.csv'
        with self.assertRaises(ValueError):
            annotation_effort.export_annotation_effort(self.project, target)
        self.assertFalse(target.exists())

    def test_shared_history_and_requests_are_counted_once_and_retained_across_branches(self):
        effort = str(uuid4())
        draft = str(uuid4())
        comparison_key = 'контроль, α'
        self.add(self.session, effort, 'started', comparison_key=comparison_key, profile='selected-profile')
        self.add(self.session, effort, 'point_add', point_xy=[2, 3], label=1)
        initial = self.session.save(self.project)

        self.add(self.session, effort, 'point_add', point_xy=[1, 4], label=0)
        self.add(self.session, effort, 'point_remove', point_xy=[2, 3], label=1)
        self.add(self.session, effort, 'point_clear', changed=True)
        self.add(self.session, effort, 'box_set', box_xyxy=[1, 1, 5, 5])
        self.add(self.session, effort, 'request', request_id='request-1')
        provenance = dict(profile='actual-profile', checkpoint_sha256='b' * 64,
                          candidate_run='Run_002', device='cuda')
        self.session.record_attempt(provenance, request_id='request-1', status='started')
        self.session.save(self.project)

        self.add(self.session, effort, 'request', request_id='request-1')
        self.session.record_attempt(provenance, request_id='request-1', status='completed')
        self.add(self.session, effort, 'paint', points=[[1, 4], [3, 4]], changed=False)
        self.add(self.session, effort, 'erase', points=[[2, 4]], changed=True)
        self.add(self.session, effort, 'undo', changed=True)
        self.add(self.session, effort, 'redo', changed=True)
        self.add(self.session, effort, 'accept', object_id='object', proposal_id='proposal')
        self.add(self.session, effort, 'confirm_shape', object_id='object', mask_changed=True, active_ms=7250)
        self.session.save(self.project)

        branch = AnnotationSession.load(initial)
        self.add(branch, draft, 'started', comparison_key=comparison_key, profile='other-profile')
        self.add(branch, draft, 'point_invalid', point_xy=[60, 10], label=1)
        self.add(branch, draft, 'abandon', reason='closed')
        with self.assertRaises(ValueError):
            branch.save(self.project)
        branch.continue_from_review(self.project)
        branch.save(self.project)

        exported = annotation_effort.export_annotation_effort(self.project, self.destination)
        self.assertEqual(exported['rows'], 2)
        self.assertEqual(exported['skipped_versions'], 0)
        rows = {row['effort_id']: row for row in self.read(exported['path'])}
        row = rows[effort]
        self.assertEqual(row['comparison_key'], comparison_key)
        self.assertEqual(row['project_name'], 'Сравнение')
        self.assertEqual(row['session_id'], self.session.id)
        self.assertEqual(row['image_fingerprint'], self.session.image_fingerprint)
        self.assertEqual([row[key] for key in ('source_id', 'tile_name', 'source_x', 'source_y')],
                         ['test-source', 'tile_003', '25', '71'])
        self.assertEqual([row[key] for key in ('point_positive_clicks', 'point_negative_clicks',
                                              'point_remove_clicks', 'point_clear_actions', 'box_set_actions',
                                              'run_requests', 'manual_edit_actions', 'mask_changed_actions')],
                         ['1', '1', '1', '1', '1', '1', '4', '3'])
        self.assertEqual([row[key] for key in ('profile', 'checkpoint_sha256', 'candidate_run', 'device')],
                         ['actual-profile', 'b' * 64, 'Run_002', 'cuda'])
        self.assertEqual([row[key] for key in ('status', 'final_mask_changed', 'active_seconds',
                                              'object_id', 'proposal_id')],
                         ['shape_confirmed', 'true', '7.25', 'object', 'proposal'])
        self.assertGreaterEqual(float(row['wall_seconds']), 0)
        self.assertEqual([e['point_xy'] for e in json.loads(row['events_json']) if e['action'] == 'point_remove'],
                         [[2, 3]])
        request, = json.loads(row['requests_json'])
        self.assertEqual((request['request_id'], request['status']), ('request-1', 'completed'))
        self.assertEqual(rows[draft]['status'], 'abandoned')
        self.assertEqual(rows[draft]['comparison_key'], comparison_key)
        self.assertEqual(rows[draft]['point_invalid_clicks'], '1')
        self.assertEqual(rows[draft]['point_positive_clicks'], '0')
        self.assertEqual(rows[draft]['active_seconds'], '')

    def test_corrupted_feedback_is_skipped_without_attributing_legacy_operations(self):
        self.session.record_attempt({'profile': 'legacy'}, request_id='legacy-run', status='cancelled')
        original = self.session.save(self.project)
        actual = str(uuid4())
        self.add(self.session, actual, 'started')
        self.session.save(self.project)
        bogus = str(uuid4())
        self.add(self.session, bogus, 'started')
        damaged = self.session.save(self.project) / 'feedback.json'
        # Prepare legacy input after all saves. A changed draft now blocks further saves.
        manifest_path = original / 'annotation.json'
        document = json.loads(manifest_path.read_text(encoding='utf-8'))
        document.pop('feedback_sha256')
        manifest_path.write_text(json.dumps(document), encoding='utf-8')
        damaged.write_bytes(damaged.read_bytes() + b' ')

        exported = annotation_effort.export_annotation_effort(self.project, self.destination)
        self.assertEqual(exported['skipped_versions'], 1)
        row, = self.read(exported['path'])
        self.assertEqual(row['effort_id'], actual)
        self.assertEqual(row['status'], 'draft')
        self.assertEqual(row['ended_at'], '')
        self.assertEqual(row['wall_seconds'], '')

    def test_request_triggers_and_carried_proposals_keep_distinct_effort(self):
        prompted = str(uuid4())
        carried = str(uuid4())
        self.add(self.session, prompted, 'started', mode='interactive', device='cpu')
        self.add(self.session, prompted, 'point_remove_miss', point_xy=[1, 2])
        self.add(self.session, prompted, 'request_blocked', trigger='button')
        self.add(self.session, prompted, 'request', request_id='manual', trigger='button')
        self.add(self.session, prompted, 'request', request_id='preview', trigger='auto_preview')
        self.add(self.session, prompted, 'cancel_request')
        self.add(self.session, prompted, 'box_set', duration_ms=450, box_xyxy=[0, 0, 5, 5])
        mask = self.image < 7
        provenance = dict(profile='preview', checkpoint_sha256='a' * 64, device='cuda',
                          execution={'actual_device': 'cuda:0', 'requested_device': 'cuda'})
        proposal, = self.session.set_proposals([mask], provenance, request_id='preview', mode='interactive')
        self.add(self.session, carried, 'started', proposal_id=proposal, source_request_id='preview')
        self.add(self.session, carried, 'reject', proposal_id=proposal)
        version = self.session.save(self.project)
        (version / 'image.tif').unlink()
        (version / 'masks.npz').unlink()

        exported = annotation_effort.export_annotation_effort(self.project, self.destination)
        rows = {row['effort_id']: row for row in self.read(exported['path'])}
        row = rows[prompted]
        self.assertEqual([row[key] for key in ('target_scope', 'point_remove_clicks', 'point_remove_miss_clicks',
                                              'run_requests', 'blocked_run_actions', 'run_button_clicks',
                                              'auto_preview_requests', 'cancel_request_clicks', 'gesture_seconds')],
                         ['prompt', '0', '1', '2', '1', '2', '1', '1', '0.45'])
        row = rows[carried]
        self.assertEqual([row[key] for key in ('target_scope', 'status', 'device', 'requested_device', 'run_requests')],
                         ['proposal', 'rejected', 'cuda:0', 'cuda', '0'])
        request, = json.loads(row['requests_json'])
        self.assertFalse(request['invoked_in_effort'])
        self.assertEqual(request['request_id'], 'preview')
        self.assertEqual(request['result_count'], 1)

    def test_csv_publication_preserves_an_existing_destination_and_is_excel_readable(self):
        self.destination.write_bytes(b'untouched')
        self.destination.with_name('effort_002.csv').write_bytes(b'also untouched')
        effort = str(uuid4())
        self.add(self.session, effort, 'started', comparison_key='=malicious text')
        self.session.save(self.project)

        exported = annotation_effort.export_annotation_effort(self.project, self.destination)
        self.assertEqual(self.destination.read_bytes(), b'untouched')
        self.assertEqual(exported['path'], self.destination.with_name('effort_003.csv'))
        self.assertEqual(exported['path'].read_bytes()[:3], b'\xef\xbb\xbf')
        row, = self.read(exported['path'])
        self.assertEqual(row['comparison_key'], "'=malicious text")
        self.assertEqual(json.loads(row['events_json'])[0]['comparison_key'], '=malicious text')

    def test_a_linked_version_is_skipped_even_if_its_feedback_hash_matches(self):
        effort = str(uuid4())
        self.add(self.session, effort, 'started')
        version = self.session.save(self.project)
        outside = self.destination.with_name('outside-annotations')
        version.rename(outside)
        try:
            if os.name == 'nt':
                from _winapi import CreateJunction
                CreateJunction(str(outside), str(version))
            else:
                version.symlink_to(outside, target_is_directory=True)
        except PermissionError:
            self.skipTest('The environment does not allow creating links in test directories')

        result = annotation_effort.export_annotation_effort(self.project, self.destination)
        self.assertEqual(result['rows'], 0)
        self.assertEqual(result['skipped_versions'], 1)

    def test_feedback_path_must_be_a_regular_file(self):
        self.add(self.session, str(uuid4()), 'started')
        feedback = self.session.save(self.project) / 'feedback.json'
        feedback.unlink()
        feedback.mkdir()

        exported = annotation_effort.export_annotation_effort(self.project, self.destination)
        self.assertEqual(exported['rows'], 0)
        self.assertEqual(exported['skipped_versions'], 1)

    def test_a_real_later_edit_clears_the_shape_comparison_until_reviewed_again(self):
        edited = str(uuid4())
        rejected = str(uuid4())
        self.add(self.session, edited, 'started', object_id='object')
        self.add(self.session, edited, 'confirm_shape', object_id='object', mask_changed=False)
        self.add(self.session, edited, 'contour_click', point_xy=[2, 3])
        self.add(self.session, edited, 'contour_release', point_xy=[2, 3])
        self.add(self.session, edited, 'paint', changed=True)
        self.add(self.session, edited, 'erase', changed=False)
        self.add(self.session, rejected, 'started', proposal_id='negative-proposal')
        self.add(self.session, rejected, 'false_positive', proposal_id='negative-proposal')
        self.session.save(self.project)

        before = annotation_effort.export_annotation_effort(self.project, self.destination)
        rows = {row['effort_id']: row for row in self.read(before['path'])}
        self.assertEqual([rows[edited][key] for key in ('status', 'final_mask_changed', 'ended_at')],
                         ['shape_review_required', '', ''])
        self.assertEqual([rows[edited][key] for key in ('contour_clicks', 'contour_release_events')], ['1', '1'])
        self.assertEqual(rows[rejected]['status'], 'false_positive')

        self.add(self.session, edited, 'confirm_shape', object_id='object', mask_changed=True)
        self.add(self.session, edited, 'erase', changed=False)
        self.session.save(self.project)
        after = annotation_effort.export_annotation_effort(self.project, self.destination)
        rows = {row['effort_id']: row for row in self.read(after['path'])}
        self.assertEqual([rows[edited][key] for key in ('status', 'final_mask_changed')],
                         ['shape_confirmed', 'true'])


if __name__ == '__main__':
    unittest.main()
