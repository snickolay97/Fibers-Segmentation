"""Exercise the Objects page with real native tiles and an isolated project."""
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtWidgets
from tools.test_workspace import TemporaryWorkspace
from src.desktop.widgets import image_pool

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


class MaskWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        # Python's cleanup must reach long paths, even when the project uses ordinary names.
        temp = TemporaryWorkspace()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        project = Project.create(root / 'project.json')
        settings = PipelineSettings(target_size=128, overview_size=200, min_sub_object_area=1)
        project.settings = settings.to_dict()
        pixels = np.zeros((96, 205), np.uint8)
        pixels[10:40, 10:40] = pixels[10:40, 135:165] = 180
        for name in ('one', 'two'):
            base = root / name
            SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, name, base)
            project.datasets.append(dict(id=name, name=name, source_id='source', path=str(base),
                                         labels_dir=None, reviewed=True, results_current=False,
                                         settings=project.settings))
        project.active_dataset_id = 'one'
        project.save()
        prefs = QtCore.QSettings(str(root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        prefs.setValue('appearance/scale', '100')
        self.window = w = MainWindow(project, language='ru', preferences=prefs)
        self.addCleanup(self.close_window)
        w.resize(1050, 710)
        w.show()
        w.sidebar.setCurrentRow(3)
        self.wait_for_editor()

    def close_window(self):
        with patch('src.desktop.editor_sessions.ask', return_value=QtWidgets.QMessageBox.StandardButton.Discard):
            self.window.close()
        image_pool().waitForDone(10000)
        self.app.processEvents()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)

    def wait_until(self, ready, timeout=10):
        limit = time.monotonic() + timeout
        while not ready():
            self.assertLess(time.monotonic(), limit, self.window.objects_page.masks.note.text())
            QTest.qWait(15)
        self.app.processEvents()

    def wait_for_editor(self):
        m = self.window.objects_page.masks
        self.wait_until(lambda: m.editor is not None and m.editor.session is not None)
        return m.editor

    def test_export_size_changes_without_reopening_or_switching_the_annotation_grid(self):
        import tifffile
        e = self.wait_for_editor()
        session = e.session
        e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        session.set_class(0)
        e.confirm_object()
        e.complete.setChecked(True)

        def export(number, shape):
            root = Path(self.window.project.path).parent
            with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(root)):
                e.dataset_export_button.click()
            self.wait_until(lambda: e._export_task is None)
            region = root / f'Training_dataset_{number:03d}' / 'regions' / '000001'
            self.assertTrue(region.exists(), e.status.text())
            for layer in ('image', 'instances', 'valid', 'unknown', 'foreground', 'ignore'):
                self.assertEqual(tifffile.imread(region / (layer+'.tif')).shape, shape)

        export(1, (128, 128))

        def toggle_export():
            dialog = self.app.activeModalWidget()
            dialog.tabs.setCurrentWidget(dialog._tabs['mask'])
            dialog._rows['mask']['export_native_dataset'][-1].click()
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, toggle_export)
        self.window.open_settings()
        self.assertIs(e.session, session)
        self.assertEqual(e.sam_grid.currentData(), 'model')
        export(2, session.image.shape)

    def test_native_setting_switches_open_draft_and_persists_until_reset(self):
        w = self.window
        e = self.wait_for_editor()
        session = e.session
        self.assertEqual(e.viewer._base_image.size(), QtCore.QSize(128, 128))
        e._set_tool('paint')
        viewport = e.viewer.view.viewport()
        for xy in [(20, 110), (20, 20)]:
            pos = e.viewer.view.mapFromScene(QtCore.QPointF(*xy))
            QTest.mouseClick(viewport, QtCore.Qt.MouseButton.LeftButton, pos=pos)
            self.assertEqual(len(session.objects), int(xy[1] == 20))
        mask = session.objects[session.selected_id]['mask'].copy()
        self.assertTrue(mask[20, 20])

        def toggle_native():
            dialog = self.app.activeModalWidget()
            dialog.tabs.setCurrentWidget(dialog._tabs['mask'])
            dialog._rows['mask']['annotate_native_tiles'][-1].click()
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, toggle_native)
        w.open_settings()
        self.assertIs(e.session, session)
        self.assertEqual(e.viewer._base_image.size(), QtCore.QSize(*session.image.shape[::-1]))
        self.assertTrue(session.can_undo)
        np.testing.assert_array_equal(session.objects[session.selected_id]['mask'], mask)
        e.save_annotations()
        w.objects_page.masks.select_mode('auto')
        w.objects_page.masks.select_mode('manual')
        reopened = self.wait_for_editor()
        self.assertIsNot(reopened, e)
        self.assertEqual(reopened.sam_grid.currentData(), 'native')
        np.testing.assert_array_equal(reopened.session.objects[session.selected_id]['mask'], mask)
        QtCore.QTimer.singleShot(0, toggle_native)
        w.open_settings()
        self.assertEqual(reopened.sam_grid.currentData(), 'model')
        reopened.next_tile_button.click()
        self.wait_until(lambda: reopened.session is not None and reopened.session.image.shape != mask.shape)
        self.assertEqual(reopened.viewer._base_image.size(), QtCore.QSize(128, 128))

    def erase_in_tile_editor(self, *, notify=True):
        from src.desktop.tile_edit import TileEdit
        w = self.window
        dataset, record = w.selected_dataset(), w.segmentation_review.record
        context = w._tile_edit_context(dataset, record, 'native')
        edit = TileEdit(Path(dataset['path']) / record['native_filename'], context)
        self.assertTrue(edit.erase([(15, 15)], 3, 'erase'))
        path = edit.save()
        if notify:
            context.session.confirm(context, path)

    def test_same_tile_edit_reloads_validity_and_preserves_old_draft(self):
        from src.desktop.training_annotations import AnnotationSession
        e = self.wait_for_editor()
        original = e.session
        ident = e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        original.set_class(0)
        e.confirm_object()
        self.assertTrue(original.objects[ident]['mask'][15, 15])
        self.erase_in_tile_editor()
        self.wait_until(lambda: e.session is not None and e.session is not original)
        self.assertTrue(e._active_image_matches())
        self.assertFalse(e.session.valid[15, 15])
        self.assertFalse(e.session.objects)
        previous = AnnotationSession.load(original.saved_path)
        self.assertIsNone(previous.context['active_edit'])
        self.assertTrue(previous.objects[ident]['mask'][15, 15])
        self.assertTrue(previous.objects[ident]['reviewed'])
        e.gestures._apply_stroke('paint', [(15, 15)], 3, 10)
        self.assertFalse(e.session.objects)

    def test_same_tile_reload_waits_for_a_pending_split(self):
        e = self.wait_for_editor()
        original = e.session
        e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        e._set_tool('split_markers')
        e._place_split_marker((18, 18))
        self.erase_in_tile_editor()
        QTest.qWait(50)
        self.assertIs(e.session, original)
        self.assertIsNotNone(e._split_preview)
        e.cancel_split.click()
        self.wait_until(lambda: e.session is not None and e.session is not original)
        self.assertTrue(e._active_image_matches())
        self.assertFalse(e.session.valid[15, 15])

    def test_same_tile_save_error_protects_old_draft_until_retry(self):
        e = self.wait_for_editor()
        original = e.session
        ident = e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        with patch.object(original, 'save', side_effect=OSError('disk full')):
            self.erase_in_tile_editor()
            self.app.processEvents()
            self.assertIs(e.session, original)
            self.assertIn(ident, e.session.objects)
            self.assertTrue(e.recovery_pending)
            self.assertIn('disk full', e.status.text())
            self.assertFalse(e.viewer.view.isEnabled())
        e.retry_button.click()
        self.wait_until(lambda: e.session is not None and e.session is not original)
        self.assertTrue(e._active_image_matches())
        self.assertFalse(e.session.valid[15, 15])
        self.assertTrue(Path(original.saved_path).is_dir())

    def test_region_export_rechecks_active_edit_after_choosing_destination(self):
        e = self.wait_for_editor()
        e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        e.session.set_class(0)
        e.confirm_object()
        destination = Path(self.window.project.workspace) / 'review'

        def choose(*_):
            # An edit has already been activated by the writer. Its UI signal is still queued.
            self.erase_in_tile_editor(notify=False)
            return str(destination)

        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', side_effect=choose):
            e._export()
        self.assertFalse((destination / 'Training_export_001').exists())

    def test_manual_first_and_continuous_draft_in_both_windows(self):
        w = self.window
        m = w.objects_page.masks
        e = m.editor
        self.assertEqual(m.mode, 'manual')
        self.assertIs(e.window(), w)
        self.assertTrue(e.draw_button.isVisible())
        self.assertFalse(e.sam_panel.isVisible())
        self.assertFalse(w.detect_objects_button.isVisible())
        self.assertFalse(w.objects_page.settings.isVisible())
        self.assertFalse(w.objects_page.search_dock.isVisible())
        e.next_tile_button.click()
        self.wait_until(lambda: e.session is not None and e.targets.currentIndex() == 1)
        tile = e.current_tile_name
        self.assertEqual(w.segmentation_review.record['filename'], tile)
        ident = e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        session = e.session
        m.buttons['deep'].click()
        self.assertTrue(e.tabs.isTabVisible(1))
        m.detach.click()
        self.app.processEvents()
        self.assertIs(e.window(), m.dialog)
        m.buttons['manual'].click()
        m.dialog.close()
        self.app.processEvents()
        self.assertIsNone(m.dialog)
        self.assertIs(m.editor.window(), w)
        self.assertIs(m.editor.session, session)
        self.assertIn(ident, session.objects)
        with patch('src.desktop.editor_sessions.ask', return_value=QtWidgets.QMessageBox.StandardButton.Save):
            m.buttons['auto'].click()
        self.assertTrue(w.detect_objects_button.isVisible())
        self.assertEqual(w.segmentation_review.record['filename'], tile)
        self.assertIsNone(w.process)
        self.assertFalse(w.selected_dataset().get('results_dir'))
        m.buttons['manual'].click()
        restored = self.wait_for_editor()
        self.assertEqual(restored.current_tile_name, tile)
        np.testing.assert_array_equal(restored.session.objects[ident]['mask'], session.objects[ident]['mask'])

    def test_unsaved_edits_veto_navigation_and_worker_then_switch_cleanly(self):
        w = self.window
        m = w.objects_page.masks
        e = m.editor
        ident = e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        with patch('src.desktop.editor_sessions.ask', return_value=QtWidgets.QMessageBox.StandardButton.Cancel):
            m.buttons['auto'].click()
            self.assertTrue(m.buttons['manual'].isChecked())
            self.assertFalse(m.buttons['auto'].isChecked())
            w.object_modes.setCurrentIndex(1)
            self.assertEqual(w.object_modes.currentIndex(), 0)
            w.sidebar.setCurrentRow(2)
            self.assertEqual(w.sidebar.currentRow(), 3)
            w.dataset_combo.setCurrentIndex(w.dataset_combo.findData('two'))
            self.assertEqual(w.selected_dataset()['id'], 'one')
            self.assertFalse(w.start_job('extract', dataset_id='one'))
            self.assertFalse(w.close())
        self.assertIs(m.editor, e)
        self.assertIn(ident, e.session.objects)
        with patch('src.desktop.editor_sessions.ask', return_value=QtWidgets.QMessageBox.StandardButton.Discard):
            w.dataset_combo.setCurrentIndex(w.dataset_combo.findData('two'))
        other = self.wait_for_editor()
        self.assertEqual(other.session.context['dataset_id'], 'two')
        self.assertFalse(other.session.objects)
        m.buttons['deep'].click()
        w.set_language('en', persist=False)
        translated = self.wait_for_editor()
        self.assertEqual(w.objects_page.masks.mode, 'deep')
        self.assertTrue(translated.tabs.isTabVisible(1))
        self.assertEqual(translated.session.context['dataset_id'], 'two')

    def test_classic_search_then_explicit_transfer_on_same_tile(self):
        w = self.window
        m = w.objects_page.masks
        m.buttons['auto'].click()
        with patch.object(w, '_error') as error:
            self.assertTrue(w.start_job('extract', dataset_id='one', labels_mode='auto'))
            self.wait_until(lambda: w.process is None, timeout=45)
            error.assert_not_called()
        w.segmentation_review.tiles.setCurrentIndex(1)
        tile = w.segmentation_review.record['filename']
        self.assertTrue(m.to_dataset.isVisible())
        m.to_dataset.click()
        e = self.wait_for_editor()
        self.assertEqual(e.current_tile_name, tile)
        self.assertEqual(e.tabs.currentIndex(), 2)
        self.assertFalse(e.session.objects)
        self.assertTrue(e.import_button.isVisible())
        e.import_button.click()
        self.assertEqual(len(e.session.objects), 1, e.status.text())
        self.assertFalse(next(iter(e.session.objects.values()))['reviewed'])

    def test_panel_buttons_fit_when_host_scale_changes_with_editor_open(self):
        w = self.window
        e = self.wait_for_editor()
        w.show_log.setChecked(False)
        for percentage, width, height in ((150, 1600, 1100), (200, 2120, 1450), (100, 1050, 710)):
            with self.subTest(percentage=percentage):
                w.preferences.setValue('appearance/scale', str(percentage))
                w.resize(width, height)
                w._update_interface_scale()
                QTest.qWait(80)
                self.assertEqual(w._ui_scale, percentage / 100)
                self.assertIs(w.objects_page.masks.editor, e)
                self.assertGreater(e.viewer.view.width(), e.tabs.width())
                for button in (e.draw_button, e.new_button, e.guide.show_button, e.save_button):
                    self.assertTrue(button.visibleRegion().contains(button.rect()), button.text())

    def test_save_project_includes_draft_and_failed_job_preparation_keeps_editor(self):
        w = self.window
        m = w.objects_page.masks
        e = m.editor
        ident = e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        self.assertTrue(e.has_pending_changes())
        w.save_project()
        self.assertFalse(e.has_pending_changes())
        e.session.set_class(0)
        e._changed()
        with patch('src.desktop.editor_sessions.ask', return_value=QtWidgets.QMessageBox.StandardButton.Discard), \
                patch.object(w, 'build_request', side_effect=ValueError('invalid request')), patch.object(w, '_error'):
            self.assertFalse(w.start_job('extract', dataset_id='one'))
        self.assertIs(m.editor, e)
        self.assertTrue(e.has_pending_changes())
        self.assertIn(ident, e.session.objects)

    def test_features_from_reviewed_mask(self):
        from src.desktop.help_targets import resolve
        w = self.window
        e = w.objects_page.masks.editor
        self.assertIsNotNone(resolve(w, 'mask_ruler'))
        e.create_contour([(30, 30), (36, 30), (36, 36), (30, 36)])
        e.session.set_class(1)
        e.session.confirm()
        e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        area = int(e.session.objects[e.session.selected_id]['mask'].sum())
        e.session.set_class(1)
        e.session.confirm()
        e._changed()
        self.assertIsNotNone(e.save_annotations())
        buttons = QtWidgets.QMessageBox.StandardButton
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=buttons.Cancel):
            w.object_modes.setCurrentIndex(2)
        self.assertEqual(w.object_modes.currentIndex(), 0)
        self.assertFalse(service.results_are_current(w.selected_dataset()))
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=buttons.Yes):
            w.object_modes.setCurrentIndex(2)
            self.wait_until(lambda: w.process is None and w.object_modes.currentIndex() == 2, timeout=45)
        self.wait_until(w.objects_page.features.fiber_button.isEnabled)
        self.assertEqual(float(w.objects_page.current_row()['Area']), area)
        self.assertEqual(len(w.objects_page.available), 2)
        self.assertTrue(w.objects_page.features.values['Area'].text())

    def test_publish_detached_draft_through_measurement_worker(self):
        w = self.window
        m = w.objects_page.masks
        m.detach.click()
        e = m.editor
        ident = e.create_contour([(12, 12), (26, 12), (26, 26), (12, 26)])
        e.session.set_class(0)
        e.session.confirm()
        e._changed()
        area = int(e.session.objects[ident]['mask'].sum())
        with patch.object(w, '_error') as failure, patch.object(e, '_error') as invalid:
            e.publish_annotations()
            self.wait_until(lambda: invalid.called or failure.called or
                            (m.editor is None and w.process is None), timeout=45)
            invalid.assert_not_called()
            failure.assert_not_called()
        self.assertIsNone(m.dialog)
        self.assertEqual(m.mode, 'auto')
        self.assertEqual(w._job_action, 'publish_training_annotations')
        self.assertTrue(service.results_are_current(w.selected_dataset()))
        rows = service.read_results(w.selected_dataset())[1]
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0]['Area']), area)
        self.assertFalse(w.project.get_dataset('two').get('results_dir'))
