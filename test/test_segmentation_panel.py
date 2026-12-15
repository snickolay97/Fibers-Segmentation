"""Qt entry points for nonblocking local segmentation training and promotion."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import tr
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop import segmentation_runs as runs
from src.desktop.segmentation_lock import OperationLock
from src.desktop.segmentation_panel import SegmentationPanel


class SegmentationPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temporary.cleanup)
        self.editor = QtWidgets.QDialog()
        self.editor.project = Project.create(Path(self.temporary.name)/'study'/'project.json', name='Training test')
        self.editor._job = None
        self.editor._preview_queued = False
        self.editor._preview_timer = QtCore.QTimer(self.editor)
        self.editor._release_sam_worker = Mock()
        self.editor._apply_deployment = Mock()
        self.editor._current_model_settings = Mock(return_value={'profile':['sam2','sam2.1_hiera_small'], 'device':'cpu'})
        self.panel = SegmentationPanel(self.editor)
        self.addCleanup(self.cleanup_panel)

    def cleanup_panel(self):
        proc = self.panel.process
        if proc is not None:
            proc.kill()
            proc.waitForFinished(5000)
        self.editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def wait(self):
        until = time.monotonic() + 35
        while self.panel.process is not None and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(.01)
        self.assertIsNone(self.panel.process)

    def fixture(self, mode='source_holdout'):
        p = self.panel
        snapshot = p.catalog/'Snapshots'/'Snapshot_001'
        snapshot.mkdir(parents=True)
        (snapshot/'manifest.json').write_text(json.dumps(dict(split_mode=mode,counts=dict(eligible_samples=8),
                                                       test_lockbox=dict(groups=['test-group']))))
        run = p.catalog/'Runs'/'Run_001'
        run.mkdir(parents=True)
        (run/'state.json').write_text(json.dumps(dict(state='completed')))
        (run/'run.json').write_text(json.dumps(dict(snapshot=str(snapshot),profile='vit_b_lm',config={'device':'cuda'})))
        p.refresh()
        return run

    def test_real_background_readiness_snapshot_and_failed_command(self):
        panel = self.panel
        panel.refresh()
        panel.show()
        self.assertIsNotNone(panel.process)
        self.assertFalse(panel.snapshot.isEnabled())
        self.assertFalse(panel.groups.isEnabled())
        self.wait()
        self.assertIn('0', panel.counts.text())
        panel.snapshot.click()
        self.wait()
        self.assertEqual(panel.snapshots.currentText(), 'Snapshot_001', panel.message.text())
        self.assertFalse(panel.start.isEnabled())
        self.assertTrue((Path(panel.snapshots.currentData())/'manifest.json').is_file())
        panel._command('status', ['--run','Run_999'])
        self.wait()
        failure = panel.message.text()
        self.assertTrue(failure)
        self.assertNotEqual(failure, tr('Command in progress…'))
        panel._poll()
        self.assertEqual(failure, panel.message.text())

    def test_dataset_tab_opens_actual_snapshot_and_compares_saved_masks(self):
        import numpy as np
        import tifffile
        from src.desktop.segmentation_snapshot import build_snapshot
        from src.desktop.service import add_sources
        from src.desktop.training_annotations import AnnotationSession
        from src.desktop.training_editor import TrainingEditor, read_annotation_region

        project = self.editor.project
        for index in range(3):
            path = Path(self.temporary.name) / f'source-{index}.tif'
            tifffile.imwrite(path, np.arange(24 * 32, dtype=np.uint16).reshape(24, 32) + index)
            source = add_sources(project, [path])[0]
            session = AnnotationSession(*read_annotation_region(
                project, dict(kind='source', id=source['id']), 0, 0, [0, 0, 32, 24]))
            original = np.zeros((24, 32), dtype=bool)
            original[4:12, 4:12] = True
            session.set_proposals([original], {'profile': 'vit_b'})
            session.accept_proposal(0)
            session.paint([[4, 4]], 1, erase=True)
            session.confirm_shape()
            manual = np.zeros_like(original)
            manual[15:19, 15:19] = True
            session.create_object(mask=manual)
            session.confirm_shape()
            session.set_shape_complete(True)
            session.save(project)

        snapshot = self.panel.catalog / 'Snapshots' / 'Snapshot_001'
        manifest = build_snapshot(project, snapshot)
        editor = TrainingEditor(project, parent=self.editor)
        button = editor.findChild(QtWidgets.QPushButton, 'viewTrainingSnapshot')
        self.assertIsNotNone(button)
        editor.tabs.setCurrentIndex(editor.tabs.count() - 1)
        self.assertTrue(editor.tabs.currentWidget().isAncestorOf(button))
        button.click()
        dialog = editor.snapshot_viewer
        self.assertEqual(dialog.snapshots.currentText(), snapshot.name)
        self.assertEqual(dialog.examples.rowCount(), len(manifest['samples']))

        def select(predicate):
            index = next(i for i, sample in enumerate(manifest['samples']) if predicate(sample))
            dialog.examples.setCurrentCell(index, 0)
            self.app.processEvents()

        select(lambda sample: sample['split'] == 'train' and sample['baseline_kind'] == 'sam_proposal')
        left = dialog.baseline_view._base_image
        right = dialog.target_view._base_image
        self.assertNotEqual(left.pixelColor(4, 4), right.pixelColor(4, 4))
        self.assertEqual(left.pixelColor(5, 6), right.pixelColor(5, 6))
        select(lambda sample: sample['split'] == 'train' and sample['baseline_kind'] is None)
        self.assertIsNone(dialog.baseline_view._base_image)
        self.assertIsNotNone(dialog.target_view._base_image)
        select(lambda sample: sample['split'] == 'test')
        self.assertIsNone(dialog.baseline_view._base_image)
        self.assertIsNone(dialog.target_view._base_image)
        self.assertFalse((self.panel.catalog / 'Lockbox').exists())

        damaged = next(row for row in manifest['samples'] if row['split'] == 'validation')
        (snapshot / damaged['path']).write_bytes(b'damaged snapshot sample')
        select(lambda sample: sample['id'] == damaged['id'])
        self.assertEqual(dialog.status.text(), tr('Could not read this saved example.'))
        self.assertIsNone(dialog.baseline_view._base_image)
        self.assertIsNone(dialog.target_view._base_image)

    def test_editing_experiment_groups_rechecks_the_open_projects_readiness(self):
        panel = self.panel
        with patch('src.desktop.segmentation_groups.edit_groups',side_effect=[False,True]) as dialog, \
                patch.object(panel,'_data') as check:
            panel.groups.click()
            check.assert_not_called()
            panel.groups.click()
            dialog.assert_called_with(panel, self.editor.project)
            check.assert_called_once_with('readiness')
        with patch('src.desktop.segmentation_groups.edit_groups',side_effect=RuntimeError('group fixture')):
            panel.groups.click()
        self.assertIn('group fixture', panel.message.text())

    def test_protects_inference_and_explicit_settings_for_replay_activation_and_rollback(self):
        panel = self.panel
        self.fixture(mode='within_source_demo')
        self.assertFalse(panel.final_test.isEnabled())
        self.assertFalse(panel.start.isEnabled())
        panel.demo.setChecked(True)
        panel.replay.setChecked(True)
        panel.device.setCurrentText('cuda')
        with patch.object(panel,'_command') as command:
            self.editor._preview_queued = True
            panel.start.click()
            command.assert_not_called()
            self.editor._release_sam_worker.assert_not_called()
            self.editor._preview_queued = False
            panel.start.click()
            name, args = command.call_args.args
            self.assertEqual(name, 'start')
            self.assertEqual(args[args.index('--profile')+1], 'vit_b_lm')
            self.assertEqual(args[args.index('--parent-run')+1], 'Run_001')
            self.editor._release_sam_worker.assert_called_once_with()
            self.assertFalse(panel.activate.isEnabled())
            panel.reviewed.setChecked(True)
            panel.experimental.setChecked(True)
            panel.activate.click()
            name, args = command.call_args.args
            self.assertEqual(name, 'activate')
            self.assertIn('--reviewed', args)
            self.assertIn('--experimental', args)
            self.assertEqual(json.loads(args[args.index('--previous-settings')+1]), self.editor._current_model_settings())

    def test_final_test_confirmation_and_consumed_group(self):
        panel = self.panel
        self.fixture()
        panel.reference.setCurrentIndex(panel.reference.findData('sam2.1_hiera_small'))
        with patch.object(panel, '_command') as command:
            buttons = QtWidgets.QMessageBox.StandardButton
            with patch.object(QtWidgets.QMessageBox,'question',return_value=buttons.No):
                panel.final_test.click()
            command.assert_not_called()
            with patch.object(QtWidgets.QMessageBox,'question',return_value=buttons.Yes):
                panel.final_test.click()
            name, args = command.call_args.args
            self.assertEqual(name, 'compare')
            self.assertEqual(args[args.index('--split')+1], 'test')
            self.assertEqual(args[args.index('--reference')+1], 'sam2.1_hiera_small')
        consumed = panel.catalog/'Lockbox'/'Final_001'
        consumed.mkdir(parents=True)
        (consumed/'consumed.json').write_text(json.dumps(dict(groups=['test-group'])))
        panel.refresh()
        self.assertFalse(panel.final_test.isEnabled())
        self.assertTrue(panel.validation.isEnabled())

    def test_validation_only_snapshot_and_previous_candidate_reference(self):
        panel = self.panel
        run = self.fixture(mode='source_validation_only')
        previous = run.parent/'Run_000'
        previous.mkdir()
        (previous/'candidate.json').write_text('{}')
        panel.refresh()
        self.assertTrue(panel.start.isEnabled())
        self.assertFalse(panel.final_test.isEnabled())
        panel.reference.setCurrentIndex(panel.reference.findData('run:Run_000'))
        with patch.object(panel, '_command') as command:
            panel.validation.click()
            self.assertIn('--reference-run', command.call_args.args[1])
            self.assertIn('Run_000', command.call_args.args[1])
            panel.reference.setCurrentIndex(0)
            panel.validation.click()
            self.assertNotIn('--reference-run', command.call_args.args[1])
            self.assertNotIn('--reference', command.call_args.args[1])

    def test_report_displays_paired_metrics_and_archived_details(self):
        panel = self.panel
        run = self.fixture()
        folder = run/'Comparisons'/'Comparison_001'
        folder.mkdir(parents=True)
        doc = dict(split='validation',paired_samples=2,independent_groups=2,boundary_tolerance_native_px=2,
                   macro={'dice':dict(baseline=.5,candidate=.75,delta=.25)}, rows=[{'id':'synthetic'}])
        (folder/'report.json').write_text(json.dumps(doc))
        panel.refresh()
        self.assertTrue(panel.open_report.isEnabled())
        panel.open_report.click()
        table = panel.findChild(QtWidgets.QTableWidget)
        self.assertEqual([table.item(0,col).text() for col in range(4)], ['dice','0.5','0.75','0.25'])
        saved = panel.findChild(QtWidgets.QPlainTextEdit).toPlainText()
        self.assertEqual(json.loads(saved), doc)

    def test_real_activation_and_rollback_reapply_previous_editor_settings(self):
        panel = self.panel
        path = self.fixture()
        spec = runs.read_json(path/'run.json')
        spec.update(snapshot_sha256='fixture-snapshot', base_sha256='fixture-base')
        (path/'run.json').write_text(json.dumps(spec))
        (path/'run.sha256').write_text(runs.digest(spec))
        # The deployment CLI verifies bytes and provenance. The editor bridge
        # is a spy so this UI fixture is never interpreted as a model.
        (path/'candidate.pth').write_bytes(b'disposable UI fixture')
        (path/'candidate.json').write_text(json.dumps(dict(profile='vit_b_lm',snapshot_sha256=spec['snapshot_sha256'],
                       base_sha256=spec['base_sha256'],checkpoint_sha256=runs.file_hash(path/'candidate.pth'))))
        panel.reviewed.setChecked(True)
        panel.experimental.setChecked(True)
        panel.activate.click()
        self.editor._job = object()
        self.wait()
        self.assertEqual(runs.selected_model(panel.workspace)['run'], 'Run_001', panel.message.text())
        self.editor._apply_deployment.assert_not_called()
        self.editor._job = None
        panel._finish_deployment()
        self.editor._apply_deployment.assert_called_once_with()
        self.assertTrue(panel.rollback.isEnabled())
        panel.rollback.click()
        self.wait()
        selected = runs.selected_model(panel.workspace)
        self.assertEqual(selected, dict(kind='previous',settings=self.editor._current_model_settings()))
        self.assertEqual(self.editor._apply_deployment.call_count, 2)
        self.assertFalse(panel.rollback.isEnabled())

    def test_poll_cancel_and_resume_reflect_selected_run_device(self):
        panel = self.panel
        path = self.fixture()
        with OperationLock(path/'.execution.lock'):
            (path/'state.json').write_text(json.dumps(dict(state='running',time=runs.moment(),
                        progress=dict(phase='train',epoch=1,epochs=3,step=2,total=4,loss=.13))))
            panel._poll()
            self.assertEqual(panel.progress.value(),2)
            self.assertTrue(panel.cancel.isEnabled())
            panel.cancel.click()
            self.wait()
            self.assertTrue((path/'cancel.request').exists(), panel.message.text())
        (path/'state.json').write_text(json.dumps(dict(state='cancelled')))
        panel._poll()
        self.assertFalse(panel.resume.isEnabled())
        (path/'restart.pt').write_bytes(b'presence check only')
        panel._poll()
        self.assertTrue(panel.resume.isEnabled())
        with patch.object(panel, '_command') as command:
            self.editor._job = object()
            panel.resume.click()
            command.assert_not_called()
            self.editor._job = None
            panel.resume.click()
            command.assert_called_once_with('resume',['--run','Run_001'])
            self.editor._release_sam_worker.assert_called_once_with()
