"""Editor ownership, cancellation and stale-result protection for warm SAM jobs."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np

from tools.test_workspace import TemporaryWorkspace
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.sam_backend import SamError, SamResult
from src.desktop.training_editor import TrainingEditor


class ControlledJob:
    """Keep real request identity while controlling only worker completion."""

    def __init__(self, owner, model, request, directory):
        self.owner, self.model, self.request = owner, model, deepcopy(request)
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.key = request.key(model)
        self.cancelled = False
        self.response = None
        self.error = None
        self.progress = 'Waiting for controlled completion'

    def complete(self, *, key=None):
        mask = np.ones(self.request.image.shape, bool)
        mask[7:10, 8:11] = False
        self.response = SamResult.from_arrays(
            key or self.key, self.request, [mask], [.98],
            dict(profile=self.model.profile, origin='model',
                 cache=dict(model_hit=len(self.owner.jobs) > 1,
                            embedding_hit=len(self.owner.jobs) > 1)))

    def poll(self):
        if self.cancelled:
            raise SamError('Cancelled controlled request', 'cancelled')
        if self.error:
            self.owner.active = None
            raise self.error
        if self.response is not None:
            self.owner.active = None
        return self.response

    def cancel(self):
        self.cancelled = True
        if self.owner.active is self:
            self.owner.active = None


class ControlledSession:
    def __init__(self):
        self.jobs = []
        self.active = None
        self.close_count = 0

    def start(self, model, request, directory):
        if self.active is not None:
            self.active.cancel()
        self.active = ControlledJob(self, model, request, directory)
        self.jobs.append(self.active)
        return self.active

    def close(self):
        self.close_count += 1
        if self.active is not None:
            self.active.cancel()


class SamSessionEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temporary = TemporaryWorkspace(prefix='sam_session_ui_')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root / 'project.json')
        self.editor = TrainingEditor(self.project)
        self._editor_deleted = False
        self.addCleanup(self.dispose)
        checkpoint = self.root / 'weights.pt'
        checkpoint.write_bytes(b'controlled-model-identity')
        index = next(i for i in range(self.editor.sam_profile.count())
                     if self.editor.sam_profile.itemData(i)[1] == 'sam2.1_hiera_large')
        self.editor.sam_profile.setCurrentIndex(index)
        self.editor.sam_checkpoint.setText(str(checkpoint))
        self.editor.sam_python.setText(sys.executable)
        self.pixels = np.arange(24 * 32, dtype=np.uint16).reshape(24, 32)
        valid = np.ones(self.pixels.shape, bool)
        valid[:, :2] = False
        self.editor.open_region(self.pixels, valid, dict(source_id='CONTROLLED_SESSION'))
        self.editor.session.ignore[:, -2:] = True
        self.editor.points = [(6, 6, 1)]
        self.worker = ControlledSession()
        worker_patch = patch('src.desktop.sam_backend.SamWorkerSession', return_value=self.worker)
        self.factory = worker_patch.start()
        self.addCleanup(worker_patch.stop)

    def dispose(self):
        if not self._editor_deleted:
            self.editor.close()
            self.editor.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(self.editor, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def start(self):
        self.editor.sam_run.click()
        self.assertIsNotNone(self.editor._job, self.editor.status.text())
        # Tests complete synchronously instead of allowing timer races.
        self.editor.timer.stop()
        return self.editor._job

    def finish(self, job):
        job.complete()
        self.editor._poll_sam()
        self.assertIsNone(self.editor._job)

    def test_auto_preview_waits_for_worker_and_accepts_only_latest_prompt_set(self):
        self.finish(self.start())
        self.assertTrue(self.editor.accept_button.isEnabled())
        self.editor.points.append((9, 5, 1))
        self.editor.prompt_changed()
        self.assertFalse(self.editor.accept_button.isEnabled())
        self.editor._preview_timer.stop()
        self.editor._auto_preview()
        active = self.editor._job
        self.editor.points.append((15, 10, 0))
        self.editor.prompt_changed()
        self.editor._preview_timer.stop()
        self.editor._auto_preview()
        self.assertIs(active, self.editor._job)
        self.editor.accept_proposal()
        self.assertFalse(self.editor.session.objects)
        active.complete()
        self.editor._poll_sam()
        latest = self.editor._job
        self.assertIsNot(active, latest)
        self.assertFalse(active.cancelled)
        self.assertEqual(latest.request.points, self.editor.points)
        self.assertFalse(self.editor.accept_button.isEnabled())
        self.finish(latest)
        self.assertTrue(self.editor.accept_button.isEnabled())
        self.editor.accept_proposal()
        self.assertEqual(len(self.editor.session.objects), 1)
        self.assertFalse(self.editor.points)

    def test_undo_accept_restores_editable_proposal_and_redo_restores_same_object(self):
        self.finish(self.start())
        proposal = self.editor.session.pending_proposals[0]['id']
        self.editor.accept_button.click()
        ident = self.editor.session.selected_id
        self.editor.undo_button.click()
        self.assertEqual(self.editor.session.pending_proposals[0]['id'], proposal)
        self.assertIsNotNone(self.editor._proposal)
        self.assertTrue(self.editor.redo_button.isEnabled())
        self.editor.redo_button.click()
        self.assertIsNone(self.editor._proposal)
        self.assertEqual(self.editor.session.selected_id, ident)
        self.assertEqual(self.editor.session.objects[ident]['proposal_id'], proposal)

    def test_close_records_cancellation_in_saved_revision(self):
        from src.desktop.training_annotations import AnnotationSession
        job = self.start()
        request_id = self.editor._attempt['request_id']
        self.editor.reject()
        self.assertTrue(job.cancelled)
        archived = AnnotationSession.load(self.editor.session.saved_path)
        self.assertEqual(archived.feedback.attempts[request_id]['status'], 'cancelled')

    def test_manual_preview_waits_for_generate_button(self):
        self.editor.auto_preview.setChecked(False)
        self.editor.prompt_changed()
        self.assertFalse(self.editor._preview_timer.isActive())
        self.assertFalse(self.worker.jobs)
        self.finish(self.start())
        self.assertTrue(self.editor.accept_button.isEnabled())

    def test_removing_last_positive_discards_inflight_result_and_only_redraws_markers(self):
        job = self.start()
        region_token = self.editor._token
        with patch('src.desktop.training_gestures.annotation_overlay') as compose:
            self.editor.points.clear()
            self.editor.prompt_changed()
            self.assertFalse(self.editor._preview_timer.isActive())
            self.assertEqual(self.editor._token, region_token)
            compose.assert_not_called()
        hint = self.editor.status.text()
        self.editor._poll_sam()
        self.assertEqual(self.editor.status.text(), hint)
        self.finish(job)
        self.assertFalse(self.editor.session.pending_proposals)
        self.assertEqual(self.editor.status.text(), hint)

    def test_efficient_sam_excess_points_do_not_run_and_removal_resumes_preview(self):
        index = next(i for i in range(self.editor.sam_profile.count())
                     if self.editor.sam_profile.itemData(i)[1] == 'efficient_sam_vitt')
        self.editor.sam_profile.setCurrentIndex(index)
        self.editor.box = [3, 3, 21, 19]
        self.editor.points = [(x, 7, 1) for x in range(5, 10)]
        self.editor.prompt_changed()
        self.assertIn('5', self.editor.prompt_hint.text())
        self.assertIn('4', self.editor.prompt_hint.text())
        self.assertFalse(self.editor.sam_run.isEnabled())
        self.assertFalse(self.editor._preview_timer.isActive())
        self.editor.points.pop()
        self.editor.prompt_changed()
        self.assertTrue(self.editor.sam_run.isEnabled())
        self.assertTrue(self.editor._preview_timer.isActive())
        self.editor._preview_timer.stop()
        self.editor._auto_preview()
        self.finish(self.editor._job)
        self.assertEqual(len(self.editor.session.pending_proposals), 1)

    def test_prompt_only_repeat_reuses_session_and_keeps_native_draft_unreviewed(self):
        first = self.start()
        self.finish(first)
        self.editor.clear_prompts()
        self.editor.points = [(7, 6, 1), (14, 12, 0)]
        second = self.start()
        self.assertNotEqual(first.key, second.key)
        self.assertEqual(first.request.image_key(first.model), second.request.image_key(second.model))
        self.finish(second)
        self.factory.assert_called_once()
        self.assertEqual(self.worker.close_count, 0)
        self.assertTrue(self.editor._proposal_provenance['cache']['embedding_hit'])
        self.assertEqual(len(self.editor.session.pending_proposals), 1)
        proposal = self.editor._proposals[0]
        self.assertEqual(proposal.shape, self.pixels.shape)
        self.assertFalse(proposal[:, :2].any())
        self.assertFalse(proposal[:, -2:].any())
        self.assertFalse(proposal[8, 9])
        np.testing.assert_array_equal(self.editor.session.image, self.pixels)
        self.editor.accept_proposal()
        accepted = next(iter(self.editor.session.objects.values()))
        self.assertFalse(accepted['reviewed'])
        self.assertIsNone(accepted['class_id'])

    def test_rapid_prompt_changes_cancel_previous_jobs_and_reject_stale_key(self):
        first = self.start()
        self.editor.clear_prompts()
        self.editor.points = [(8, 7, 1)]
        second = self.start()
        self.editor.clear_prompts()
        self.editor.points = [(9, 8, 1)]
        third = self.start()
        self.assertTrue(first.cancelled)
        self.assertTrue(second.cancelled)
        self.assertFalse(third.cancelled)
        third.complete(key=first.key)
        self.editor._poll_sam()
        self.assertEqual(self.editor.session.pending_proposals, [])
        self.assertIsNone(self.editor._job)
        self.finish(self.start())
        self.assertEqual(len(self.editor.session.pending_proposals), 1)
        self.assertEqual(self.worker.close_count, 0)

    def test_late_completion_with_matching_key_cannot_cross_generation(self):
        job = self.start()
        job.complete()
        self.editor._token += 1
        self.editor._poll_sam()
        self.assertEqual(self.editor.session.pending_proposals, [])
        self.assertIsNone(self.editor._job)

    def test_explicit_cancel_releases_active_and_idle_worker_then_allows_restart(self):
        first = self.start()
        self.editor.cancel_request()
        self.assertTrue(first.cancelled)
        self.assertIsNone(self.editor._job)
        self.assertFalse(self.editor.timer.isActive())
        self.assertEqual(self.worker.close_count, 1)
        self.finish(self.start())
        self.assertEqual(len(self.editor.session.pending_proposals), 1)
        self.editor.cancel_request()
        self.assertEqual(self.worker.close_count, 2)
        self.assertEqual(len(self.editor.session.pending_proposals), 1)
        self.finish(self.start())
        self.factory.assert_called_once()

    def test_settings_changes_release_worker_and_cancel_pending_result(self):
        alternative = self.root / 'alternative.pt'
        alternative.write_bytes(b'another-controlled-model')
        actions = [
            lambda: self.editor.sam_checkpoint.setText(str(alternative)),
            lambda: self.editor.device.setCurrentText('cuda'),
            lambda: self.editor.sam_python.setText(str(self.root / 'different-python.exe')),
            lambda: self.editor.sam_profile.setCurrentIndex(0),
            lambda: self.editor.sam_mode.setCurrentIndex(self.editor.sam_mode.findData('amg')),
        ]
        for action in actions:
            with self.subTest(action=actions.index(action)):
                job = self.start()
                previous_closes = self.worker.close_count
                action()
                self.assertTrue(job.cancelled)
                self.assertIsNone(self.editor._job)
                self.assertGreater(self.worker.close_count, previous_closes)
                self.assertEqual(self.editor.session.pending_proposals, [])

    def test_region_change_keeps_idle_model_but_cannot_publish_previous_result(self):
        first = self.start()
        replacement = self.pixels.copy()
        replacement[0, 0] += 1
        self.editor.open_region(replacement, np.ones(replacement.shape, bool),
                                dict(source_id='ANOTHER_REGION'))
        self.assertTrue(first.cancelled)
        self.assertEqual(self.worker.close_count, 0)
        self.assertEqual(self.editor.session.pending_proposals, [])
        self.editor.points = [(6, 6, 1)]
        second = self.start()
        self.assertNotEqual(first.request.image_key(first.model), second.request.image_key(second.model))
        self.finish(second)
        np.testing.assert_array_equal(self.editor.session.image, replacement)

    def test_worker_failure_preserves_manual_object_and_allows_retry(self):
        ident = self.editor.create_contour([(4, 3), (13, 3), (13, 14), (4, 14)])
        expected = self.editor.session.objects[ident]['mask'].copy()
        job = self.start()
        job.error = SamError('Controlled out of memory', 'out_of_memory')
        self.editor._poll_sam()
        self.assertIsNone(self.editor._job)
        self.assertFalse(self.editor.timer.isActive())
        self.assertEqual(self.editor.session.pending_proposals, [])
        self.assertIn('Controlled out of memory', self.editor.status.text())
        np.testing.assert_array_equal(self.editor.session.objects[ident]['mask'], expected)
        self.finish(self.start())
        np.testing.assert_array_equal(self.editor.session.objects[ident]['mask'], expected)

    def test_close_cancels_active_job_and_releases_worker(self):
        job = self.start()
        self.editor.close()
        self.assertTrue(job.cancelled)
        self.assertGreater(self.worker.close_count, 0)
        self.assertIsNone(self.editor._job)

    def test_accept_releases_idle_worker(self):
        self.finish(self.start())
        self.editor.accept()
        self.assertGreater(self.worker.close_count, 0)

    def test_parent_deletion_releases_idle_worker_without_close_event(self):
        self.finish(self.start())
        self.editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.editor, QtCore.QEvent.Type.DeferredDelete)
        self._editor_deleted = True
        self.assertGreater(self.worker.close_count, 0)


if __name__ == '__main__':
    unittest.main()
