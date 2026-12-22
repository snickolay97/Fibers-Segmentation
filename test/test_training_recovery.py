"""Exercise published draft identity, read failures and explicit recovery in the editor."""
import csv
import hashlib
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
import tifffile
from PyQt6.QtTest import QTest

from tools.test_workspace import TemporaryWorkspace
from src.default_settings import FACTORY_DEFAULTS
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.service import add_sources
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_dataset_export import export_training_dataset
from src.desktop.training_editor import TrainingEditor, read_annotation_region
from src.desktop.training_navigation import restored_region


class DraftRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root / 'P' / 'project.json')
        image = np.arange(48 * 64, dtype=np.uint16).reshape(48, 64)
        tifffile.imwrite(self.root / 'i.tif', image)
        source = add_sources(self.project, [self.root / 'i.tif'])[0]
        self.region = read_annotation_region(self.project, dict(kind='source', id=source['id']),
                                             0, 0, [0, 0, 64, 48])
        self.session = AnnotationSession(*self.region)
        self.mask = np.zeros(image.shape, bool)
        self.mask[8:16, 10:19] = True
        self.ident = self.session.create_object(self.mask.copy())
        self.session.set_class(1)
        self.session.confirm()
        with patch('src.desktop.training_annotations.timestamp', return_value='2026-10-20T00:00:01+00:00'):
            self.first = self.session.save(self.project)
        self.session.paint([(19, 12)], 1)
        self.mask[12, 19] = True
        self.session.set_class(0)
        self.session.confirm()
        self.last = self.session.save(self.project)
        self.third = self.last.parent / 'Annotation_003'
        self.editor = TrainingEditor(self.project)
        self.editor.show()
        self.editor.activateWindow()
        QTest.qWait(30)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.editor.close()
        self.editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def hashes(self):
        return [hashlib.sha256((folder / name).read_bytes()).hexdigest()
                for folder in (self.first, self.last) for name in ('masks.npz', 'annotation.json', 'image.tif')]

    def wait(self):
        until = time.monotonic() + 5
        while (self.editor._region_token is not None or self.editor._export_task is not None) and time.monotonic() < until:
            QTest.qWait(10)
        self.assertIsNone(self.editor._region_token)
        self.assertIsNone(self.editor._export_task)

    def ctrl_s(self):
        self.editor.viewer.view.setFocus()
        QTest.qWait(10)
        QTest.keyClick(self.editor.viewer.view, QtCore.Qt.Key.Key_S, QtCore.Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(20)

    def assert_latest(self):
        session = self.editor.session
        self.assertEqual(Path(session.saved_path), self.last)
        obj = session.objects[self.ident]
        self.assertEqual(obj['class_id'], 0)
        self.assertTrue(obj['reviewed'])
        np.testing.assert_array_equal(obj['mask'], self.mask)
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            self.editor._export()
            self.editor._export_dataset()
            self.wait()
        for path in ('Training_export_001', 'Training_dataset_001'):
            directory = self.root / path
            with (directory / 'objects.csv').open(encoding='utf8') as stream:
                [row] = csv.DictReader(stream)
            self.assertEqual(int(row['class_id']), 0)
            expected = self.mask
            if path == 'Training_dataset_001':
                side = FACTORY_DEFAULTS['target_size']
                h, w = self.mask.shape
                expected = np.pad(self.mask, ((0, side-h), (0, side-w)))
            np.testing.assert_array_equal(tifffile.imread(directory / row.get('instance_mask', 'instances.tif')) == 1,
                                          expected)

    def inject(self, name, occurrence=1):
        editor = self.editor
        target, attr = (np, 'load') if name == 'masks.npz' else (Path, 'read_text')
        original = getattr(target, attr)
        reads = []

        def fail_once(path, *args, **kwargs):
            if Path(path).name == name and Path(path).parent.name == self.last.name:
                reads.append(path)
                if len(reads) == occurrence:
                    raise PermissionError('single read failure')
            return original(path, *args, **kwargs)

        with patch.object(target, attr, new=fail_once):
            editor.load_button.click()
            self.wait()
        self.assertGreaterEqual(len(reads), occurrence)
        self.assertEqual(Path(editor.session.saved_path), self.first)

    def verify_failure(self, name, occurrence=1):
        before = self.hashes()
        self.inject(name, occurrence)
        e = self.editor
        self.ctrl_s()
        self.assertFalse(self.third.exists())
        self.assertTrue(e.recovery_pending)
        self.assertIn('002', e.status.text())
        self.assertIn('001', e.status.text())
        self.assertFalse(e.save_button.isEnabled())
        with self.assertRaises(ValueError):
            e.session.save(self.project)
        with self.assertRaises(ValueError):
            e.session.export(self.root / 'bypass')
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            e._export()
            e._export_dataset()
            self.wait()
        self.assertFalse(any(self.root.glob('Training_*')))
        e.retry_button.click()
        self.wait()
        self.assertFalse(e.recovery_pending)
        self.assert_latest()
        self.assertFalse(self.third.exists())
        self.assertEqual(before, self.hashes())

    def test_unreadable_mask_blocks_save_and_both_exports_then_retries(self):
        self.verify_failure('masks.npz')

    def test_unreadable_manifest_scan_blocks_save_and_both_exports_then_retries(self):
        self.verify_failure('annotation.json')

    def test_unreadable_manifest_load_blocks_save_and_both_exports_then_retries(self):
        self.verify_failure('annotation.json', 2)

    def test_same_region_button_retries_instead_of_keeping_old_session(self):
        self.inject('masks.npz')
        self.editor.load_button.click()
        self.wait()
        self.assert_latest()

    def test_failed_confirmation_before_publication_keeps_review_only(self):
        e = self.editor
        e.reopen_annotations(self.first)
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=QtWidgets.QMessageBox.StandardButton.Yes):
            with patch.object(e.session, 'save', side_effect=OSError('before publication')):
                e.continue_button.click()
        self.assertTrue(e.recovery_pending)
        self.assertFalse(e.history_pending)
        self.assertTrue(e.continue_button.isVisible())
        self.ctrl_s()
        self.assertFalse(self.third.exists())

    def test_interrupted_explicit_continuation_keeps_origin_and_one_event(self):
        e = self.editor
        before = self.hashes()
        e.reopen_annotations(self.first)
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=QtWidgets.QMessageBox.StandardButton.Yes):
            with patch.object(self.project, 'add_history', side_effect=PermissionError('history interrupted')):
                e.continue_button.click()
                self.assertTrue(self.third.is_dir())
                self.assertTrue(e.has_pending_changes())
                self.assertIn('Ctrl+S', e.status.text())
                self.assertFalse(e.continue_button.isVisible())
                self.assertFalse(e.save_for_transition())
            self.assertTrue(e.save_for_transition())
        self.assertFalse(e.has_pending_changes())
        self.assertFalse(e.recovery_pending)
        self.assertFalse((self.last.parent / 'Annotation_004').exists())
        self.assertEqual(self.hashes(), before)
        doc = json.loads((self.third / 'annotation.json').read_bytes())
        self.assertEqual(doc['continued_from'], self.first.name)
        records = [ev for ev in Project.load(self.project.path).history if ev.get('path') == str(self.third)]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['continued_from'], self.first.name)

    def test_explicit_view_requires_separate_confirmation_before_continuing(self):
        e = self.editor
        before = self.hashes()
        e.reopen_annotations(self.first)
        self.ctrl_s()
        self.assertFalse(self.third.exists())
        answers = QtWidgets.QMessageBox.StandardButton
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=answers.No):
            e.continue_button.click()
        self.assertTrue(e.recovery_pending)
        self.assertFalse(self.third.exists())
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=answers.Yes):
            e.continue_button.click()
        self.assertFalse(e.recovery_pending)
        self.assertTrue(self.third.is_dir())
        doc = json.loads((self.third / 'annotation.json').read_text(encoding='utf8'))
        self.assertEqual(doc['continued_from'], self.first.name)
        self.assertEqual(doc['objects'][0]['class_id'], 1)
        self.assertEqual(self.hashes(), before)
        export_training_dataset(self.project, self.root / 'confirmed')
        with (self.root / 'confirmed' / 'objects.csv').open(encoding='utf8') as stream:
            self.assertEqual(next(csv.DictReader(stream))['class_id'], '1')

    def test_unreadable_only_version_and_strict_reader_do_not_fall_back(self):
        with patch.object(np, 'load', side_effect=PermissionError('locked')):
            self.editor.load_button.click()
            self.wait()
            self.assertIsNone(self.editor.session)
            self.assertTrue(self.editor.retry_button.isVisible())
            self.assertFalse(self.editor.dataset_export_button.isEnabled())
            with self.assertRaises(ValueError):
                restored_region(self.project, *self.region, strict=True)
        self.editor.load_button.click()
        self.wait()
        self.assert_latest()

    def test_reverse_clock_uses_numeric_version_in_both_exports(self):
        self.set_clock('2026-10-20T00:00:00+00:00')

    def test_tied_clock_uses_numeric_version_in_both_exports(self):
        self.set_clock('2026-10-20T00:00:01+00:00')

    def set_clock(self, timestamp):
        path = self.last / 'annotation.json'
        doc = json.loads(path.read_text(encoding='utf8'))
        doc['time'] = timestamp
        path.write_text(json.dumps(doc), encoding='utf8')
        self.editor.load_button.click()
        self.wait()
        self.assert_latest()

    def test_newer_publication_invalidates_an_open_editor(self):
        self.editor.load_button.click()
        self.wait()
        self.session.save(self.project)
        self.assertIsNone(self.editor.save_annotations())
        self.assertFalse((self.last.parent / 'Annotation_004').exists())
        with self.assertRaises(ValueError):
            self.editor.session.export(self.root / 'bypass')

    def test_raw_previous_version_cannot_publish_without_confirmation(self):
        older = AnnotationSession.load(self.first)
        with self.assertRaises(ValueError):
            older.export(self.root / 'unconfirmed')
        with self.assertRaises(ValueError):
            older.save(self.project)
        self.assertFalse(self.third.exists())

    def test_independent_region_does_not_block_current_editor(self):
        self.editor.load_button.click()
        self.wait()
        target = self.region[2]['target']
        other = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, 21, 30]))
        other.save(self.project)
        self.assertIsNotNone(self.editor.save_annotations())

    def test_gap_cannot_move_the_next_publication_backwards(self):
        self.first.rename(self.first.parent / 'retired')
        self.editor.load_button.click()
        self.wait()
        self.assertEqual(self.editor.save_annotations(), self.third)

    def test_missing_latest_directory_cannot_reuse_number_and_retries(self):
        before = self.hashes()
        hidden = self.last.rename(self.root / 'hidden')
        with self.subTest(action='strict'), self.assertRaises(ValueError):
            restored_region(self.project, *self.region, strict=True)
        with self.subTest(action='dataset'), self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'dataset')
        with self.subTest(action='region'), self.assertRaises(ValueError):
            AnnotationSession.load(self.first).export(self.root / 'region', project=self.project)
        self.editor.load_button.click()
        self.wait()
        self.ctrl_s()
        self.assertFalse(self.last.exists())
        self.assertTrue(self.editor.recovery_pending)
        self.assertIn('002', self.editor.status.text())
        with self.assertRaises(ValueError):
            AnnotationSession(*self.region).save(self.project)
        self.assertFalse(self.last.exists())
        hidden.rename(self.last)
        self.editor.retry_button.click()
        self.wait()
        self.assert_latest()
        self.assertEqual(self.hashes(), before)

    def test_latest_directory_check_survives_relocation_and_an_unrelated_newer_draft(self):
        target = self.region[2]['target']
        other = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, 21, 30]))
        self.assertEqual(other.save(self.project), self.third)
        self.last.rename(self.root / 'hidden')
        new = Path(self.project.workspace).rename(self.root / 'relocated')
        project = Project.load(new / 'project.json')
        region = read_annotation_region(project, target, 0, 0, [0, 0, 64, 48])
        with self.subTest(action='strict'), self.assertRaises(ValueError):
            restored_region(project, *region, strict=True)
        with self.subTest(action='dataset'), self.assertRaises(ValueError):
            export_training_dataset(project, self.root / 'dataset')
        independent = read_annotation_region(project, target, 0, 0, [0, 0, 21, 30])
        current = restored_region(project, *independent, strict=True)[3]
        self.assertEqual(current.id, other.id)
        self.assertEqual(current.save(project).name, 'Annotation_004')

    def test_missing_latest_reserves_number_without_blocking_a_new_independent_region(self):
        self.last.rename(self.root / 'hidden')
        other = read_annotation_region(self.project, self.region[2]['target'], 0, 0, [0, 0, 21, 30])
        self.assertIsNone(restored_region(self.project, *other, strict=True)[3])
        self.assertEqual(AnnotationSession(*other).save(self.project), self.third)
        self.assertFalse(self.last.exists())
        with self.assertRaises(ValueError):
            restored_region(self.project, *self.region, strict=True)

    def fail_after_rename(self):
        from src.desktop import training_annotations
        revision = training_annotations.draft_revision

        def fail(folder):
            if self.third.exists():
                raise PermissionError('after rename')
            return revision(folder)

        with patch.object(training_annotations, 'draft_revision', side_effect=fail):
            with self.assertRaises(PermissionError):
                self.session.save(self.project)
        self.assertTrue(self.third.exists())

    def test_retry_after_revision_failure_records_same_draft_once(self):
        self.fail_after_rename()
        before = (self.third / 'annotation.json').read_bytes()
        self.assertEqual(self.session.save(self.project), self.third)
        self.assertFalse((self.last.parent / 'Annotation_004').exists())
        self.assertEqual(before, (self.third / 'annotation.json').read_bytes())
        events = [event for event in Project.load(self.project.path).history if event.get('path') == str(self.third)]
        self.assertEqual(len(events), 1)

    def test_retry_after_revision_failure_rejects_changed_publication(self):
        self.fail_after_rename()
        (self.third / 'masks.npz').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.session.save(self.project)
        self.assertFalse((self.last.parent / 'Annotation_004').exists())
        self.assertFalse(any(event.get('path') == str(self.third) for event in self.project.history))

    def test_retry_after_revision_failure_preserves_further_manual_edits(self):
        self.fail_after_rename()
        self.session.set_class(4)
        self.session.confirm()
        fourth = self.session.save(self.project)
        self.assertEqual(fourth.name, 'Annotation_004')
        self.assertEqual(AnnotationSession.load(self.third).objects[self.ident]['class_id'], 0)
        self.assertEqual(AnnotationSession.load(fourth).objects[self.ident]['class_id'], 4)
        self.assertEqual([Path(event['path']) for event in Project.load(self.project.path).history
                          if event.get('action') == 'save_training_annotation'][-2:], [self.third, fourth])

    def test_unrecognized_new_manifest_returns_a_draft_error(self):
        self.third.mkdir()
        (self.third / 'annotation.json').write_text('{}', encoding='utf8')
        with self.assertRaises(ValueError):
            self.session.save(self.project)
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'dataset')

    def test_in_place_replacement_with_restored_mtime_is_not_a_stable_revision(self):
        self.editor.load_button.click()
        self.wait()
        manifest = self.last / 'annotation.json'
        before = manifest.stat()
        old = manifest.read_bytes()
        new = old.replace(b'"class_id": 0', b'"class_id": 1')
        self.assertNotEqual(new, old)
        manifest.write_bytes(new)
        os.utime(manifest, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertIsNone(self.editor.save_annotations())
        self.assertFalse(self.third.exists())

    def test_unavailable_latest_version_does_not_enable_effort_export(self):
        self.inject('masks.npz')
        with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=('', '')) as choose:
            self.editor._export_effort()
        choose.assert_not_called()

    def test_reread_after_repeated_failure_preserves_the_first_two_versions(self):
        before = self.hashes()
        self.inject('masks.npz')
        self.inject('annotation.json')
        self.editor.retry_recovery()
        self.wait()
        self.assert_latest()
        self.assertEqual(self.hashes(), before)

    def test_repeated_damage_never_unblocks_save_or_autosave_on_exit(self):
        path = self.last / 'annotation.json'
        doc = json.loads(path.read_text(encoding='utf8'))
        doc['objects'][0]['mask_sha256'] = '0' * 64
        path.write_text(json.dumps(doc), encoding='utf8')
        self.editor.load_button.click()
        self.wait()
        self.assertTrue(self.editor.recovery_pending)
        self.editor.retry_button.click()
        self.wait()
        self.assertTrue(self.editor.recovery_pending)
        self.editor.close()
        self.assertFalse(self.third.exists())

    def test_missing_manifest_is_not_treated_as_an_empty_region(self):
        (self.last / 'annotation.json').rename(self.last / 'unavailable.json')
        self.editor.load_button.click()
        self.wait()
        self.ctrl_s()
        self.assertFalse(self.third.exists())
        self.assertTrue(self.editor.recovery_pending)
        with self.assertRaises((ValueError, OSError)):
            export_training_dataset(self.project, self.root / 'dataset')

    def test_strict_reader_rejects_damage_without_publication(self):
        (self.last / 'masks.npz').write_bytes(b'broken')
        with self.assertRaises(ValueError):
            restored_region(self.project, *self.region, strict=True)
        session = restored_region(self.project, *self.region)[3]
        self.assertEqual(Path(session.saved_path), self.first)
        with self.assertRaises(ValueError):
            session.save(self.project)
        self.assertFalse(self.third.exists())

    def test_independent_histories_are_not_ranked_by_clock(self):
        other = AnnotationSession(*self.region)
        other.create_object(self.mask)
        other.set_class(4)
        other.confirm()
        other.save(self.project)
        with self.assertRaises(ValueError):
            restored_region(self.project, *self.region, strict=True)
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'dataset')

    def test_same_folder_conflict_blocks_direct_export_of_the_latest_branch(self):
        other = AnnotationSession(*self.region)
        other.create_object(self.mask)
        other.set_class(4)
        other.confirm()
        path = other.save(self.project)
        self.assertNotEqual(other.id, self.session.id)
        loaded = AnnotationSession.load(path)
        with self.assertRaises(ValueError):
            loaded.export(self.root / 'direct', project=self.project)
        self.assertFalse((self.root / 'direct').exists())

    def test_explicit_continuation_of_one_history_allows_direct_export(self):
        older = AnnotationSession.load(self.first)
        path = older.continue_from_review(self.project)
        self.assertEqual(path, self.third)
        AnnotationSession.load(path).export(self.root / 'direct', project=self.project)
        with (self.root / 'direct' / 'objects.csv').open(encoding='utf8') as stream:
            self.assertEqual(next(csv.DictReader(stream))['class_id'], '1')

    def split_history(self):
        other = AnnotationSession(*self.region)
        other.create_object(self.mask)
        other.set_class(4)
        other.confirm()
        self.assertEqual(other.save(self.project), self.third)
        branch = self.last.parents[2] / 'second' / self.last.parent.name / 'Annotation_001'
        branch.parent.mkdir(parents=True)
        self.third.rename(branch)
        self.project.history[-1]['path'] = str(branch)
        self.project.save()
        return branch

    def test_split_directories_block_dataset_and_both_readers(self):
        before = self.hashes()
        branch = self.split_history()
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'dataset')
        self.assertFalse((self.root / 'dataset').exists())
        for strict in (True, False):
            with self.subTest(strict=strict), self.assertRaises(ValueError):
                restored_region(self.project, *self.region, strict=strict)
        self.editor.load_button.click()
        self.wait()
        self.ctrl_s()
        self.assertFalse(self.third.exists())
        self.assertTrue(self.editor.recovery_pending)
        self.assertIsNone(self.editor.session)
        self.editor.reopen_annotations(branch)
        self.assertTrue(self.editor.recovery_pending)
        self.assertIsNotNone(self.editor.session)
        self.assertEqual(self.hashes(), before)

    def test_split_after_open_blocks_regional_export_and_save(self):
        self.editor.load_button.click()
        self.wait()
        self.split_history()
        with self.subTest(action='export'), self.assertRaises(ValueError):
            self.editor.session.export(self.root / 'bypass', project=self.project)
        self.assertIsNone(self.editor.save_annotations())
        self.assertFalse((self.root / 'bypass').exists())
        self.assertFalse(self.third.exists())

    def test_split_elsewhere_does_not_block_an_independent_region_or_load_foreign_masks(self):
        self.split_history()
        target = self.region[2]['target']
        region = read_annotation_region(self.project, target, 0, 0, [0, 0, 21, 30])
        session = AnnotationSession(*region)
        path = session.save(self.project)
        with patch.object(np, 'load', wraps=np.load) as load:
            current = restored_region(self.project, *region, strict=True)[3]
            self.assertEqual(Path(current.saved_path), path)
            self.assertEqual(load.call_count, 1)
        self.assertIsNotNone(current.save(self.project))

    def test_foreign_project_and_managed_directories_cannot_receive_either_export(self):
        self.editor.load_button.click()
        self.wait()
        other = Project.create(self.root / 'B' / 'project.json')
        for parent in (Path(other.workspace), Path(self.project.workspace) / 'annotations'):
            with self.subTest(parent=parent):
                with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(parent)):
                    self.editor._export()
                    self.editor._export_dataset()
                    self.wait()
                self.assertFalse((parent / 'Training_export_001').exists())
                self.assertFalse((parent / 'Training_dataset_001').exists())

    def test_private_export_directory_remains_available(self):
        self.editor.load_button.click()
        self.wait()
        parent = Path(self.project.workspace) / 'my-results'
        parent.mkdir()
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(parent)):
            self.editor._export()
            self.editor._export_dataset()
            self.wait()
        for name in ('Training_export_001', 'Training_dataset_001'):
            self.assertTrue((parent / name / 'objects.csv').is_file(), self.editor.status.text())

    def test_changed_project_stops_writing_before_creating_a_version_or_export(self):
        self.editor.load_button.click()
        self.wait()
        other = Project.load(self.project.path)
        other.add_history('update_from_another_handle')
        self.ctrl_s()
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            self.editor._export()
            self.editor._export_dataset()
            self.wait()
        self.assertFalse(self.third.exists())
        self.assertFalse(any(self.root.glob('Training_*')))

    def test_nested_project_refuses_draft_publication(self):
        Project.create(self.last.parent / 'project.json')
        with self.assertRaises(ValueError):
            self.session.save(self.project)
        self.assertFalse(self.third.exists())

    def test_late_revision_change_aborts_dataset_publication(self):
        def change(done, total):
            if done == total:
                Project.load(self.project.path).add_history('concurrent_update')

        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'lost', progress=change)
        self.assertFalse((self.root / 'lost').exists())

    def test_late_revision_change_aborts_new_draft_before_rename(self):
        from src.desktop import training_annotations
        real_write = training_annotations.atomic_json

        def change(path, data):
            real_write(path, data)
            Project.load(self.project.path).add_history('concurrent_update')

        with patch.object(training_annotations, 'atomic_json', side_effect=change):
            with self.assertRaises(ValueError):
                self.session.save(self.project)
        self.assertFalse(self.third.exists())

    def test_late_revision_change_aborts_region_export_before_rename(self):
        from src.desktop import training_annotations
        real_write = training_annotations.atomic_json

        def change(path, data):
            real_write(path, data)
            Project.load(self.project.path).add_history('concurrent_update')

        with patch.object(training_annotations, 'atomic_json', side_effect=change):
            with self.assertRaises(ValueError):
                self.session.export(self.root / 'lost', project=self.project)
        self.assertFalse((self.root / 'lost').exists())

    def test_existing_draft_cannot_be_saved_to_an_unrelated_project(self):
        other = Project.create(self.root / 'B' / 'project.json')
        with self.assertRaises(ValueError):
            self.session.save(other)
        self.assertFalse(any((self.root / 'B').rglob('annotation.json')))

    def test_reload_from_live_project_does_not_become_standalone_import(self):
        other = Project.create(self.root / 'B' / 'project.json')
        before = self.hashes()
        loaded = AnnotationSession.load(self.last)
        with self.assertRaises(ValueError):
            loaded.save(other)
        self.assertFalse(any((self.root / 'B').rglob('annotation.json')))
        self.assertEqual(before, self.hashes())

    def test_removed_target_context_cannot_disguise_damaged_latest_as_standalone(self):
        file = self.last / 'annotation.json'
        doc = json.loads(file.read_text(encoding='utf8'))
        doc['context'] = {}
        file.write_text(json.dumps(doc), encoding='utf8')
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'dataset')
        self.assertFalse((self.root / 'dataset').exists())

    def test_standalone_legacy_context_is_skipped_without_hiding_current_region(self):
        raw = AnnotationSession(self.region[0], context={})
        raw.save(self.project)
        result = export_training_dataset(self.project, self.root / 'dataset')
        self.assertEqual((result['regions'], result['skipped']), (1, 1))
        with (self.root / 'dataset' / 'objects.csv').open(encoding='utf8') as stream:
            self.assertEqual(next(csv.DictReader(stream))['class_id'], '0')
