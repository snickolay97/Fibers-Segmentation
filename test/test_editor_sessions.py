"""Project ownership must outlive edits, save acknowledgements and UI transitions."""

import csv
from importlib import import_module
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback
import unittest
from unittest.mock import patch

import cv2
import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from tools.test_workspace import TemporaryWorkspace
from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service, tile_edit
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtWidgets
from src.desktop.tile_editor import TileEditor
from src.desktop.widgets import image_pool
from src.tile_edits import active_edit_revision, tile_edit_signature

QTest = import_module(f'{BINDING}.QtTest').QTest
Button = QtWidgets.QMessageBox.StandardButton


class EditorSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.old_language = get_language()
        self.addCleanup(set_language, self.old_language)
        self.temp = TemporaryWorkspace()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = self.make('a'), self.make('b')
        self.base = Path(self.a.datasets[0]['path'])
        self.tile = service.tile_records(self.a.datasets[0])[0]['id']
        settings = QtCore.QSettings(str(self.root / 'q.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.a, language='en', preferences=settings)
        self.window.show()
        self.errors, self.choices, self.asked, self.callbacks = [], [], [], []
        self.window._error = lambda message: self.errors.append(str(message))
        self.enterContext(patch.object(sys, 'excepthook', lambda *args:
                                       self.callbacks.append(''.join(traceback.format_exception(*args)))))
        self.enterContext(patch.object(QtWidgets.QMessageBox, 'exec', lambda box: self.respond(box)))
        self.addCleanup(self.cleanup_window)

    def make(self, letter):
        cfg = PipelineSettings(target_size=64, overview_size=112, min_sub_object_area=1)
        project = Project.create(self.root / letter / 'project.json', 'Same', settings=cfg.to_dict())
        image = np.zeros((68, 96), np.uint8)
        image[12:35, 9:36] = 170 if letter == 'a' else 150
        image[19:38, 60:82] = 215
        folder = Path(project.workspace) / 'd'
        SmartSlicer(settings=cfg).slice(image, image, np.ones_like(image), 'x', folder)
        project.datasets.append(dict(id='same', name='x', path=str(folder), labels_dir=None,
                                     reviewed=True, results_current=False, settings=project.settings))
        project.active_dataset_id = 'same'
        project.save()
        service.exclude_black_tiles(project, 'same')
        self.assertEqual(service.extract(project, 'same', 'auto')['objects'], 2)
        return project

    def respond(self, box):
        self.asked.append((box.standardButtons(), box.defaultButton(), box.text()))
        return self.choices.pop(0) if self.choices else Button.Cancel

    def flush(self):
        QTest.qWait(25)
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def wait(self, ready):
        deadline = time.monotonic() + 15
        while not ready() and time.monotonic() < deadline:
            self.flush()
        self.assertTrue(ready(), self.window.log.toPlainText())

    def cleanup_window(self):
        self.choices = [Button.Discard] * 10
        self.wait(lambda: self.window.process is None)
        self.window.close()
        self.window.deleteLater()
        image_pool().waitForDone(5000)
        QtCore.QThreadPool.globalInstance().waitForDone(5000)
        self.flush()
        self.assertEqual(self.callbacks, [])

    def stroke(self, x=21):
        win = self.window
        win.sidebar.setCurrentRow(2)
        win._select_tile_id(self.tile)
        self.wait(lambda: win.process is None and not win.native_view._loading
                  and win.edit_selected_tile_button.isEnabled())
        previous = win.findChildren(TileEditor)
        win.edit_selected_tile_button.click()
        self.wait(lambda: len(win.findChildren(TileEditor)) > len(previous))
        editor, = [e for e in win.findChildren(TileEditor) if e not in previous]
        self.wait(lambda: editor.edit is not None and editor._task is None)
        editor.window().resize(1152, 800)
        editor.mode.setCurrentIndex(editor.mode.findData('freehand'))
        editor.erase_radius.setValue(2)
        view = editor.viewer.view
        view.scale(3, 3)
        self.flush()
        point = view.mapFromScene(QtCore.QPointF(x + .5, 25.5))
        before, prior = editor.edit.pixels.copy(), editor.edit.valid.copy()
        yy, xx = np.indices(before.shape)
        disk = (xx - x) ** 2 + (yy - 25) ** 2 <= 4
        self.assertEqual((prior & disk).sum(), 13)
        QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.wait(lambda: editor._task is None and editor.save_button.isEnabled())
        np.testing.assert_array_equal(editor.edit.valid, prior & ~disk)
        np.testing.assert_array_equal(editor.edit.pixels, np.where(disk, 0, before))
        return editor, editor.edit.valid.copy()

    def retained(self, editor, expected):
        self.assertEqual(self.window.language, 'en')
        self.assertEqual(self.window.language_combo.currentData(), 'en')
        self.assertEqual(self.window.project.path, self.a.path)
        self.assertTrue(self.window._project_lock.isLocked())
        self.assertIn(editor, self.window.findChildren(TileEditor))
        self.assertTrue(editor.window().isVisible())
        self.assertTrue(editor.edit.can_undo)
        np.testing.assert_array_equal(editor.edit.valid, expected)

    def switch(self, project):
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(project.path, '')):
            self.window.open_project()
        self.flush()
        self.wait(lambda: self.window.process is None)

    def language(self):
        combo = self.window.language_combo
        combo.setCurrentIndex(combo.findData('ru'))
        self.flush()
        self.wait(lambda: self.window.process is None)

    def one_version(self, expected):
        active = active_edit_revision(self.base, self.tile)
        self.assertIsNotNone(active)
        self.assertEqual(list(self.base.glob('tile_edits/*/Edit_*')), [self.base / active])
        self.assertEqual(len(tile_edit_signature(self.base)), 1)
        registry = json.loads((self.base / 'active_tile_edits.json').read_bytes())
        self.assertEqual(len(registry['history']), 1)
        np.testing.assert_array_equal(cv2.imread(str(self.base / active / 'valid_mask.png'), -1) > 0,
                                      expected)
        saved = Project.load(self.a.path)
        self.assertFalse(saved.datasets[0]['results_current'])
        events = [h for h in saved.history if h['action'] == 'tile_edit_saved']
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(Path(event['path']), self.base / active)

    def test_busy_target_keeps_original_even_if_discard_was_requested(self):
        editor, expected = self.stroke()
        other = QtCore.QLockFile(self.b.path + '.lock')
        self.assertTrue(other.tryLock(0))
        try:
            self.choices.append(Button.Discard)
            self.switch(self.b)
            self.retained(editor, expected)
            self.assertTrue(self.errors)
            self.assertEqual(self.asked, [])
            self.assertFalse((self.base / 'tile_edits').exists())
        finally:
            other.unlock()

    def test_cancel_language_preserves_stroke_and_original_selection(self):
        editor, expected = self.stroke()
        self.choices.append(Button.Cancel)
        self.language()
        self.retained(editor, expected)
        self.assertEqual(self.asked[0][0], Button.Save | Button.Discard | Button.Cancel)
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_cancel_second_editor_does_not_discard_first(self):
        first, a = self.stroke()
        second, b = self.stroke(69)
        self.choices.extend([Button.Discard, Button.Cancel])
        self.switch(self.b)
        self.retained(first, a)
        self.retained(second, b)
        self.assertEqual(len(self.asked), 2)
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_editor_and_application_close_can_both_be_cancelled(self):
        editor, expected = self.stroke()
        self.choices.extend([Button.Cancel, Button.Cancel])
        self.assertFalse(editor.window().close())
        self.assertFalse(self.window.close())
        self.retained(editor, expected)
        self.assertEqual(len(self.asked), 2)

    def test_discard_language_revokes_old_edit_and_cannot_publish(self):
        editor, _ = self.stroke()
        edit = editor.edit
        self.choices.append(Button.Discard)
        self.language()
        self.assertEqual(self.window.language, 'ru')
        with self.assertRaises(ValueError):
            edit.save()
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_same_id_project_switch_rejects_old_edit_and_late_signal(self):
        editor, _ = self.stroke()
        edit = editor.edit
        self.choices.append(Button.Discard)
        self.switch(self.b)
        self.assertEqual(self.window.project.path, self.b.path)
        original = Path(self.b.path).read_bytes()
        with self.assertRaises(ValueError):
            edit.save()
        self.window.native_view.tile_saved.emit('same', self.tile, self.base / 'old')
        self.assertEqual(Path(self.b.path).read_bytes(), original)
        self.assertEqual(self.window.results_table.table.rowCount(), 2)
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_reopening_same_project_keeps_old_edit_revoked(self):
        editor, _ = self.stroke()
        edit = editor.edit
        self.choices.append(Button.Discard)
        self.switch(self.b)
        self.assertEqual(self.window.project.path, self.b.path)
        self.switch(self.a)
        self.assertEqual(self.window.project.path, self.a.path)
        with self.assertRaises(ValueError):
            edit.save()
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_save_before_project_switch_commits_only_to_original(self):
        _, expected = self.stroke()
        self.choices.append(Button.Save)
        self.switch(self.b)
        self.assertEqual(self.window.project.path, self.b.path)
        self.one_version(expected)
        self.assertEqual(self.window.results_table.table.rowCount(), 2)

    def test_failed_save_stops_language_switch_and_keeps_undo(self):
        editor, expected = self.stroke()
        self.choices.append(Button.Save)
        with patch.object(editor.edit, 'save', side_effect=PermissionError('controlled denial')):
            self.language()
        self.retained(editor, expected)
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_project_lock_required_before_creating_any_version(self):
        editor, _ = self.stroke()
        self.window._project_lock.unlock()
        with self.assertRaises(ValueError):
            editor.edit.save()
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_changed_manifest_denies_edit_before_staging(self):
        editor, _ = self.stroke()
        path = Path(self.a.path)
        new = path.read_bytes() + b'\n'
        path.write_bytes(new)
        with self.assertRaises(ValueError):
            editor.edit.save()
        self.assertFalse((self.base / 'tile_edits').exists())
        self.assertEqual(path.read_bytes(), new)

    def test_inflight_save_blocks_switch_and_language(self):
        editor, expected = self.stroke()
        reached, release = threading.Event(), threading.Event()
        activate = tile_edit.activate_tile_version
        def paused(context, version):
            reached.set()
            if not release.wait(10):
                raise AssertionError('Timed out awaiting the transition')
            activate(context, version)
        with patch.object(tile_edit, 'activate_tile_version', paused):
            editor.save_button.click()
            self.wait(reached.is_set)
            try:
                self.switch(self.b)
                self.language()
                self.retained(editor, expected)
            finally:
                release.set()
            self.wait(lambda: editor._task is None and self.window.process is None)
        self.one_version(expected)

    def test_pointer_failure_and_retry_publish_one_version_only(self):
        self.retry_save('active_tile_edits.json', False)

    def test_lost_acknowledgement_recovers_without_duplicate(self):
        self.retry_save('active_tile_edits.json', True)

    def test_history_failure_and_retry_publish_one_version_only(self):
        self.retry_save('project.json', False)

    def retry_save(self, file, replace_first):
        editor, expected = self.stroke()
        replace, failed = os.replace, []
        def refuse(source, target):
            if Path(target).name == file and not failed:
                failed.append(file)
                if replace_first:
                    replace(source, target)
                raise PermissionError('controlled acknowledgement')
            return replace(source, target)
        with patch.object(os, 'replace', refuse):
            editor.save_button.click()
            self.wait(lambda: editor._task is None and self.window.process is None)
        self.assertEqual(failed, [file])
        if editor.save_button.isEnabled():
            self.retained(editor, expected)
            editor.save_button.click()
            self.wait(lambda: editor._task is None and self.window.process is None)
        self.one_version(expected)

    def test_export_visible_rows_denies_late_collision(self):
        target = self.root / 'selection.csv'
        sentinel = b'other export'
        original = csv.DictWriter.writerows
        def race(writer, rows):
            original(writer, rows)
            target.write_bytes(sentinel)
        with patch.object(csv.DictWriter, 'writerows', race):
            with self.assertRaises((ValueError, OSError)):
                self.window.results_table.export_filtered(target)
        self.assertEqual(target.read_bytes(), sentinel)
        self.assertFalse(list(target.parent.glob('.csv_export_*')))

    def test_worker_request_carries_loaded_revision(self):
        import hashlib
        expected = hashlib.sha256(Path(self.a.path).read_bytes()).hexdigest()
        self.assertEqual(self.window.build_request('add_sources').get('expected_revision'), expected)

    def test_reopen_same_path_reloads_actual_document(self):
        updated = Project.load(self.a.path)
        updated.name = 'Saved by worker'
        updated.save()
        self.switch(self.a)
        self.assertEqual(self.window.project.name, updated.name)
        self.assertTrue(self.window._project_lock.isLocked())


    def test_reopen_after_failed_worker_read_does_not_overwrite_import(self):
        self.check_import(cancelled=False)

    def test_cancelled_worker_with_one_completed_source_keeps_its_record(self):
        self.check_import(cancelled=True)

    def check_import(self, cancelled):
        from src.app_settings import PipelineCancelled
        import tifffile
        files = [self.root / 'one.tif', self.root / 'two.tif']
        for i, item in enumerate(files):
            tifffile.imwrite(item, np.full((16, 20), 10 + i, np.uint8), metadata={'axes': 'YX'})
        path = Path(self.a.path)
        win = self.window
        failures = []
        real_load = Project.load
        def fail_once(filename, **kwargs):
            if Path(filename) == path and not failures:
                failures.append(str(filename))
                raise PermissionError('Project reload unavailable')
            return real_load(filename, **kwargs)
        if cancelled:
            worker = Project.load(path)
            with self.assertRaises(PipelineCancelled):
                service.add_sources(worker, files, cancelled=lambda: len(worker.sources) == 1)
            win.process = QtCore.QProcess(win)
            win._job_action = 'add_sources'
            win._job_result = dict(status='cancelled', summary={'added': 1})
            win._set_busy(True)
            with patch.object(Project, 'load', side_effect=fail_once):
                win._process_finished(2, QtCore.QProcess.ExitStatus.NormalExit)
        else:
            self.assertTrue(win.start_job('add_sources', paths=[str(p) for p in files]))
            with patch.object(Project, 'load', side_effect=fail_once):
                self.wait(lambda: win.process is None)
        self.assertEqual(len(failures), 1)
        after = path.read_bytes()
        count = 1 if cancelled else 2
        self.assertEqual(len(json.loads(after)['sources']), count)
        self.assertTrue(win._project_lock.isLocked())
        win.save_project()
        self.assertEqual(path.read_bytes(), after)
        self.switch(self.a)
        self.assertEqual(len(win.project.sources), count)
        self.assertEqual(win.source_table.rowCount(), count)
        history = [e for e in win.project.history if e['action'] == 'add_sources']
        self.assertEqual(len(history), 1)
        self.assertEqual(Path(win.project.sources[0]['path']).read_bytes(), files[0].read_bytes())

    def test_save_on_editor_close_commits_once_without_transition(self):
        editor, expected = self.stroke()
        self.choices.append(Button.Save)
        editor.window().close()
        self.flush()
        self.wait(lambda: self.window.process is None)
        self.one_version(expected)
        self.assertEqual(self.window.project.path, self.a.path)

    def test_preview_with_earlier_stroke_survives_cancel(self):
        editor, expected = self.stroke()
        editor.mode.setCurrentIndex(editor.mode.findData('gamma'))
        editor.gamma_scope.setCurrentIndex(0)
        editor.gamma_slider.setValue(180)
        self.wait(lambda: editor._gamma_preview is not None and editor._task is None)
        self.assertFalse(editor.save_button.isEnabled())
        self.choices.append(Button.Cancel)
        self.language()
        self.retained(editor, expected)
        self.assertIsNotNone(editor._gamma_preview)
        self.assertEqual(len(self.asked), 1)


    def test_save_button_and_late_repeat_leave_one_version(self):
        editor, expected = self.stroke()
        editor.save_button.click()
        self.wait(lambda: editor._task is None and self.window.process is None)
        self.flush()
        self.wait(lambda: self.window.process is None)
        self.one_version(expected)
        self.assertFalse(editor.save_button.isEnabled())
        active = self.base / active_edit_revision(self.base, self.tile)
        editor.viewer.tile_saved.emit('same', self.tile, active)
        self.one_version(expected)
        self.assertEqual(self.asked, [])

    def test_save_then_switch_does_not_ask_about_clean_window(self):
        editor, expected = self.stroke()
        editor.save_button.click()
        self.wait(lambda: editor._task is None and self.window.process is None)
        self.flush()
        self.wait(lambda: self.window.process is None)
        self.one_version(expected)
        self.switch(self.b)
        self.assertEqual(self.window.project.path, self.b.path)
        self.assertEqual(self.asked, [])

    def test_filtered_rows_create_fresh_readable_csv(self):
        target = self.root / 'filtered.csv'
        count = self.window.results_table.export_filtered(target)
        self.assertEqual(count, 2)
        with target.open(encoding='utf-8-sig', newline='') as handle:
            self.assertEqual(len(list(csv.DictReader(handle))), count)


    def test_cancel_new_project_does_not_create_an_unwanted_project(self):
        editor, expected = self.stroke()
        self.choices.append(Button.Cancel)
        with patch.object(QtWidgets.QInputDialog, 'getText', return_value=('new', True)), \
             patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            self.window.new_project()
        self.retained(editor, expected)
        self.assertFalse((self.root / 'new').exists())

    def test_history_retry_does_not_allow_uncommitted_gestures(self):
        editor, expected = self.stroke()
        original = os.replace
        def no_history(source, target):
            if Path(target) == Path(self.a.path):
                raise PermissionError('controlled refusal')
            original(source, target)
        with patch.object(os, 'replace', no_history):
            editor.save_button.click()
            self.wait(lambda: editor._task is None)
        self.assertTrue(editor.save_button.isEnabled())
        point = editor.viewer.view.mapFromScene(QtCore.QPointF(69.5, 25.5))
        QTest.mouseClick(editor.viewer.view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.wait(lambda: editor._task is None)
        np.testing.assert_array_equal(editor.edit.valid, expected)
        editor.save_button.click()
        self.wait(lambda: editor._task is None and self.window.process is None)
        self.one_version(expected)

    def test_discard_after_switch_closes_every_old_dialog(self):
        first, _ = self.stroke()
        second, _ = self.stroke(69)
        edits = [first.edit, second.edit]
        self.choices.extend([Button.Discard, Button.Discard])
        self.switch(self.b)
        self.assertEqual(self.window.project.path, self.b.path)
        self.assertFalse(self.window.findChildren(TileEditor))
        for old in edits:
            with self.assertRaises(ValueError):
                old.save()
        self.assertFalse((self.base / 'tile_edits').exists())

    def test_late_signal_after_reopen_does_not_duplicate_confirmed_event(self):
        editor, expected = self.stroke()
        self.choices.append(Button.Save)
        self.switch(self.b)
        self.switch(self.a)
        folder = self.base / active_edit_revision(self.base, self.tile)
        self.window.native_view.tile_saved.emit('same', self.tile, folder)
        self.one_version(expected)

    def test_cancel_microscopy_close_keeps_original_draft(self):
        import tifffile
        from src.desktop.training_editor import TrainingEditor, read_annotation_region
        source = self.root / 'small.tif'
        tifffile.imwrite(source, np.ones((24, 32), np.uint8))
        item = service.add_sources(self.a, [source])[0]
        dialog = TrainingEditor(self.a, parent=self.window, microscopy=True, source_id=item['id'])
        dialog.open_region(*read_annotation_region(self.a, dict(kind='source', id=item['id']),
                                                   0, 0, [0, 0, 32, 24], microscopy=True))
        mask = np.zeros((24, 32), bool)
        mask[5:12, 4:9] = True
        dialog.session.create_object(mask)
        dialog._dirty = True
        self.choices.extend([Button.Cancel, Button.Cancel, Button.Cancel, Button.Discard])
        states = []

        def attempt_close():
            states.append(dialog.close())
            states.append(dialog.has_pending_changes())
            dialog.reject()
            states.append(dialog.has_pending_changes())
            QTest.keyClick(dialog, QtCore.Qt.Key.Key_Escape)
            states.append(dialog.has_pending_changes())
            dialog.close()

        timer = QtCore.QTimer(dialog, singleShot=True)
        timer.timeout.connect(dialog.reject)
        timer.start(2000)
        QtCore.QTimer.singleShot(10, attempt_close)
        self.window._run_training_editor(dialog)
        self.assertEqual(states, [False, True, True, True])
        self.assertEqual(len(self.asked), 4)
        self.assertFalse(list(Path(self.a.workspace).rglob('Annotation_*')))

    def test_rc1_both_tables_deny_foreign_projects_when_source_is_foreign(self):
        source = self.a.datasets[0]['last_csv']
        self.switch(self.b)
        for name, table, export in (
                ('rows', self.window.results_table, self.window.export_filtered_results),
                ('analysis', self.window.analytics.table, self.window.export_analysis_filtered)):
            table.load_csv(source)
            target = Path(self.a.workspace) / (name + '.csv')
            with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(target), '')):
                export()
            self.assertFalse(target.exists())
            self.assertFalse(list(target.parent.glob('.csv_export_*')))
        self.assertEqual(len(self.errors), 2)

    def test_rc1_partial_history_cannot_be_discarded_on_switch_or_close(self):
        editor, expected = self.stroke()
        original = os.replace
        def fail(source, target):
            if Path(target) == Path(self.a.path):
                raise PermissionError('controlled history failure')
            original(source, target)
        with patch.object(os, 'replace', fail):
            editor.save_button.click()
            self.wait(lambda: editor._task is None)
        self.assertIsNotNone(active_edit_revision(self.base, self.tile))
        self.assertFalse([e for e in Project.load(self.a.path).history if e['action'] == 'tile_edit_saved'])
        self.choices.extend([Button.Discard, Button.Discard, Button.Discard, Button.Save])
        self.switch(self.b)
        self.retained(editor, expected)
        self.assertFalse(editor.window().close())
        self.assertFalse(self.window.close())
        self.retained(editor, expected)
        self.switch(self.b)
        self.assertEqual(self.window.project.path, self.b.path)
        self.one_version(expected)

    def test_rc1_cancel_close_after_worker_does_not_close_after_next_job(self):
        editor, expected = self.stroke()
        win = self.window
        def finish():
            win.process = QtCore.QProcess(win)
            win._job_action = 'add_sources'
            win._job_result = dict(status='cancelled', summary={})
            win._set_busy(True)
            win._process_finished(2, QtCore.QProcess.ExitStatus.NormalExit)
        win._close_requested = True
        self.choices.append(Button.Cancel)
        finish()
        self.retained(editor, expected)
        self.assertFalse(win._close_requested)
        finish()
        self.assertTrue(win.isVisible())
        self.assertEqual(len(self.asked), 1)

    def test_rc1_failed_close_after_worker_clears_close_request(self):
        editor, expected = self.stroke()
        self.window._close_requested = True
        self.choices.append(Button.Save)
        with patch.object(editor.edit, 'save', side_effect=PermissionError('controlled')):
            self.assertFalse(self.window.close())
        self.retained(editor, expected)
        self.assertFalse(self.window._close_requested)

    def run_annotation_exit(self, exercise):
        import tifffile
        from src.desktop.training_editor import TrainingEditor, read_annotation_region
        source = self.root / 's.tif'
        tifffile.imwrite(source, np.ones((24, 32), np.uint8))
        item = service.add_sources(self.a, [source])[0]
        dialog = TrainingEditor(self.a, parent=self.window, microscopy=True, source_id=item['id'])
        dialog.open_region(*read_annotation_region(self.a, dict(kind='source', id=item['id']),
                                                   0, 0, [0, 0, 32, 24], microscopy=True))
        mask = np.zeros((24, 32), bool)
        mask[5:12, 4:9] = True
        dialog.session.create_object(mask)
        dialog._dirty = True
        results = []
        def execute():
            try:
                results.append(exercise(dialog))
            finally:
                if dialog.isVisible():
                    dialog.done(QtWidgets.QDialog.DialogCode.Rejected)
        QtCore.QTimer.singleShot(25, execute)
        self.window._run_training_editor(dialog)
        self.assertEqual(self.callbacks, [])
        return results[0], list(Path(self.a.workspace).rglob('annotation.json'))

    def test_rc1_contour_save_refuses_close_then_discard_writes_nothing(self):
        def exercise(dialog):
            dialog.start_contour()
            self.choices.extend([Button.Save, Button.Discard])
            refused = not dialog.close()
            active = bool(dialog._contour_effort) and dialog.has_pending_changes()
            if refused:
                dialog.reject()
            return refused, active, not dialog.isVisible()
        status, saved = self.run_annotation_exit(exercise)
        self.assertEqual(status, (True, True, True))
        self.assertEqual(saved, [])

    def test_rc1_contour_discard_escape_does_not_record_or_save(self):
        def exercise(dialog):
            dialog.start_contour()
            self.choices.append(Button.Discard)
            QTest.keyClick(dialog, QtCore.Qt.Key.Key_Escape)
            return not dialog.isVisible(), dialog.has_pending_changes()
        status, saved = self.run_annotation_exit(exercise)
        self.assertEqual(status, (True, False))
        self.assertEqual(saved, [])

    def test_rc1_sam_in_progress_blocks_close_even_without_dirty_flag(self):
        from unittest.mock import Mock
        def exercise(dialog):
            dialog._dirty = False
            dialog._job = task = Mock()
            result = not dialog.close(), dialog._job is task, task.cancel.call_count
            dialog._job = None
            if dialog.isVisible():
                dialog.reject()
            return result
        status, saved = self.run_annotation_exit(exercise)
        self.assertEqual(status, (True, True, 0))
        self.assertEqual(saved, [])

    def test_rc1_recording_prompt_save_commits_one_annotation_only(self):
        def exercise(dialog):
            dialog.record_prompt_effort('point_clear')
            self.choices.append(Button.Save)
            dialog.reject()
            return not dialog.isVisible()
        closed, saved = self.run_annotation_exit(exercise)
        self.assertTrue(closed)
        self.assertEqual(len(saved), 1)



    def assert_detached(self, old):
        from src.desktop.project import ProjectRevisionError
        folder = Path(old.workspace)
        def contents():
            return {p.relative_to(folder): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        before = contents()
        dataset = old.datasets[0]
        row = service.read_results(dataset)[1][0]
        with self.subTest(action='history'):
            with self.assertRaises(ProjectRevisionError):
                old.add_history('detached')
            self.assertEqual(contents(), before)
        with self.subTest(action='class'):
            with self.assertRaises(ProjectRevisionError):
                service.assign_object_class(old, dataset['id'], row['Tile_Name'],
                                            int(row['Object_ID']), 'crossed_tubes')
            self.assertEqual(contents(), before)

    def test_detach_rejects_writes_to_project_now_open_in_second_window(self):
        old = self.window.project
        self.assertTrue(self.window._switch_project(self.b))
        prefs = QtCore.QSettings(str(self.root / 'other.ini'), QtCore.QSettings.Format.IniFormat)
        owner = MainWindow(old, language='en', preferences=prefs)
        try:
            self.assertTrue(owner._project_lock.isLocked())
            self.assert_detached(old)
            owner.project.add_history('current')
            self.assertEqual(Project.load(old.path).history[-1]['action'], 'current')
            self.window.project.add_history('other')
            self.assertEqual(Project.load(self.b.path).history[-1]['action'], 'other')
        finally:
            owner.close()
            owner.deleteLater()
            self.flush()

    def test_detach_same_reference_after_a_b_a_never_revives_original(self):
        old = self.window.project
        self.assertTrue(self.window._switch_project(self.b))
        self.assertTrue(self.window._switch_project(old))
        self.assertIsNot(self.window.project, old)
        self.assert_detached(old)
        self.window.project.add_history('reopened')
        self.assertEqual(Project.load(old.path).history[-1]['action'], 'reopened')

    def test_detach_close_revokes_before_unlock_and_same_reference_reopens(self):
        old = self.window.project
        lock = self.window._project_lock
        seen = []
        original = old.block_writes
        def unsubscribe():
            seen.append(lock.isLocked())
            original()
        with patch.object(old, 'block_writes', unsubscribe):
            self.assertTrue(self.window.close())
        self.assertEqual(seen, [True])
        self.assert_detached(old)
        other = MainWindow(old, language='en', preferences=self.window.preferences)
        try:
            self.assertIsNot(other.project, old)
            other.project.add_history('new owner')
            row = service.read_results(other.project.datasets[0])[1][0]
            service.assign_object_class(other.project, 'same', row['Tile_Name'],
                                        int(row['Object_ID']), 'crossed_tubes')
            self.assertTrue(list(Path(old.workspace).rglob('manual_object_labels.sqlite3')))
        finally:
            other.close()
            other.deleteLater()
            self.flush()

    def test_detach_worker_refresh_revokes_even_identical_manifest(self):
        old = self.window.project
        win = self.window
        win.process = QtCore.QProcess(win)
        win._job_action = 'add_sources'
        win._job_result = dict(status='cancelled', summary={})
        win._set_busy(True)
        win._process_finished(2, QtCore.QProcess.ExitStatus.NormalExit)
        self.assertIsNot(win.project, old)
        self.assertEqual(win.project.revision, old.revision)
        self.assert_detached(old)
        win.project.add_history('worker refreshed')
        self.assertEqual(Project.load(old.path).history[-1]['action'], 'worker refreshed')

    def test_detach_cancel_busy_and_language_preserve_live_project(self):
        live = self.window.project
        editor, expected = self.stroke()
        self.choices.append(Button.Cancel)
        self.switch(self.b)
        self.retained(editor, expected)
        live.add_history('after cancel')
        lock = QtCore.QLockFile(self.b.path + '.lock')
        self.assertTrue(lock.tryLock(0))
        try:
            self.switch(self.b)
            self.retained(editor, expected)
            live.add_history('after busy')
        finally:
            lock.unlock()
        self.choices.append(Button.Discard)
        self.language()
        self.assertIs(self.window.project, live)
        live.add_history('after language')
        events = [e['action'] for e in Project.load(live.path).history]
        self.assertEqual(events[-3:], ['after cancel', 'after busy', 'after language'])
