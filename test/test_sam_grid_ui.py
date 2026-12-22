"""Exercise both coordinate systems through the embedded editor and Qt events."""
import os
from pathlib import Path
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from tools.test_workspace import TemporaryWorkspace
from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.sam_backend import SamResult
from src.desktop.training_editor import TrainingEditor
from src.desktop.widgets import image_pool

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class SamGridUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('ru')
        tmp = TemporaryWorkspace()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        project = Project.create(root / 'project.json')
        settings = PipelineSettings(target_size=64, overview_size=100)
        pixels = np.full((48, 96), 180, np.uint8)
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'sample', root / 'tiles')
        dataset = dict(id='one', name='sample', path=str(root / 'tiles'), source_id='s1',
                       settings=settings.to_dict(), labels_dir=None, results_current=False)
        project.datasets.append(dataset)
        project.save()
        records = service.tile_records(dataset)
        self.host = QtWidgets.QWidget()
        self.host.resize(1150, 780)
        e = self.editor = TrainingEditor(project, dataset, records[0], self.host, embedded=True, records=records)
        QtWidgets.QVBoxLayout(self.host).addWidget(e)
        self.addCleanup(self.dispose)
        self.host.show()
        deadline = time.monotonic() + 5
        while e.session is None and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNotNone(e.session, e.status.text())
        self.assertEqual(e.annotation_mode, 'manual')
        self.assertEqual(e.sam_grid.currentData(), 'model')
        self.assertEqual(e.viewer._base_image.size(), QtCore.QSize(64, 64))
        self.assertTrue(e.set_annotation_mode('deep'))
        self.assertEqual(e.sam_grid.currentData(), 'model')
        self.weights = root / 'controlled.pt'
        self.weights.write_bytes(b'controlled')
        e.sam_checkpoint.setText(str(self.weights))
        e.auto_preview.setChecked(False)
        self.view = e.viewer.view
        self.viewport = self.view.viewport()
        self.assertEqual(e.session.image.shape, (48, 96))
        self.assertEqual(e._grid.image.shape, (64, 64))

    def dispose(self):
        self.editor.cancel_sam()
        self.editor.discard_pending_changes()
        self.editor.close()
        image_pool().waitForDone(5000)
        self.host.close()
        self.host.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def switch(self, grid):
        combo = self.editor.sam_grid
        combo.setCurrentIndex(combo.findData(grid))
        self.app.processEvents()
        self.assertEqual(combo.currentData(), grid)

    def pos(self, x, y):
        return self.view.mapFromScene(QtCore.QPointF(x, y))

    def submit(self):
        e = self.editor
        worker = Mock()
        with patch('src.desktop.sam_backend.SamWorkerSession', return_value=worker):
            e.run_sam()
        e.timer.stop()
        self.assertIsNotNone(e._job, e.status.text())
        model, request, _ = worker.start.call_args.args
        mask = np.zeros((64, 64), bool)
        mask[8:12, 16:20] = True
        mask[40:] = True
        e._job.poll.return_value = SamResult.from_arrays(
            request.key(model), request, [mask], [.98],
            dict(origin='model', points=request.points, box=request.box))
        return request

    def test_scaled_brush_box_and_mask_share_one_native_draft(self):
        e = self.editor
        session = e.session
        self.assertTrue(e.pair.compare.isEnabled())
        self.assertEqual(e.viewer.ruler.scale, (1.5, 1.5, None))
        e._set_tool('paint')
        QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=self.pos(16.3, 8.3))
        obj = session.objects[session.selected_id]
        self.assertTrue(obj['mask'][12, 24])
        self.assertAlmostEqual(e._items[0].scale(), 2/3)
        before = obj['mask'].copy()
        e._set_tool('box')
        QTest.mousePress(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=self.pos(16.3, 8.3))
        QTest.mouseRelease(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=self.pos(19.7, 11.7))
        self.assertEqual(e.box, [24, 12, 30, 18])
        self.assertEqual(e._sam_request().box, [16, 8, 20, 12])
        self.assertTrue(e.set_annotation_mode('manual'))
        self.assertAlmostEqual(e.annotation_scale, 2/3)
        self.assertTrue(e.pair.compare.isEnabled())
        self.assertTrue(e.set_annotation_mode('deep'))
        self.assertEqual(e.sam_grid.currentData(), 'model')
        self.switch('native')
        self.assertIs(e.session, session)
        self.assertEqual(e._sam_request().image.shape, before.shape)
        np.testing.assert_array_equal(session.objects[session.selected_id]['mask'], before)
        self.assertTrue(session.can_undo)

    def test_manual_grid_switch_keeps_the_reference_and_native_brush_aligned(self):
        e = self.editor
        self.assertTrue(e.set_annotation_mode('manual'))
        e.region_toggle.click()
        e.show_reference.click()
        self.app.processEvents()
        self.assertTrue(e.sam_grid.isVisible())
        self.assertEqual(e.viewer._base_image, e.reference_viewer._base_image)
        self.assertEqual(e.reference_viewer.ruler.scale, (1.5, 1.5, None))
        e._set_tool('paint')
        QTest.mousePress(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=self.pos(56.3, 12.3))
        self.assertEqual(len(e.gestures.patches), 1)
        self.assertFalse(e.gestures.patches[0].pixmap().isNull())
        QTest.mouseRelease(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=self.pos(56.3, 12.3))
        mask = e.session.objects[e.session.selected_id]['mask'].copy()
        self.assertTrue(mask[18, 84])
        self.switch('native')
        self.assertEqual(e.viewer._base_image, e.reference_viewer._base_image)
        self.assertEqual(e.reference_viewer.ruler.scale, (1, 1, None))
        np.testing.assert_array_equal(e.session.objects[e.session.selected_id]['mask'], mask)

    def test_marker_separation_uses_native_pixels_on_model_grid_and_in_manual_mode(self):
        e = self.editor
        mask = np.zeros_like(e.session.valid)
        mask[6:24, 12:62] = True
        e.session.create_object(mask=mask)
        e._changed()
        for mode, scale in [('deep', 2/3), ('manual', 2/3), ('manual', 1.0)]:
            self.assertTrue(e.set_annotation_mode(mode))
            if scale == 1.0:
                self.switch('native')
            e._tool_actions['split_markers'].trigger()
            self.app.processEvents()
            self.assertTrue(e.apply_split.isVisible())
            self.assertEqual(e._tool_actions['split_markers'].text(), 'Разделить по маркерам')
            self.assertEqual(e.annotation_scale, scale)
            for x in (24, 51):
                QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.LeftButton,
                                 pos=self.pos((x+.5)*scale, 12.5*scale))
            self.assertIsNotNone(e._split_preview, e.status.text())
            _, _, (a, b), geometry = e._split_preview
            self.assertEqual(geometry['markers_xy'], [[24, 12], [51, 12]])
            self.assertEqual(e._split_overlay.scale(), scale)
            self.assertEqual(e._split_marks[0].pos(), QtCore.QPointF(24.5*scale, 12.5*scale))
            np.testing.assert_array_equal(a | b, mask)
            self.assertIsNone(e._job)
            self.assertFalse(e.points)
            e.cancel_split.click()

    def test_worker_result_is_native_before_accept_and_save(self):
        e = self.editor
        e.points = [(24, 12, 1)]
        request = self.submit()
        self.assertEqual(request.points, [(16, 8, 1)])
        self.assertEqual(request.image.shape, (64, 64))
        e.sam_grid.setCurrentIndex(0)
        self.assertEqual(e.sam_grid.currentData(), 'model')
        e._poll_sam()
        self.assertIsNotNone(e._proposal, e.status.text())
        expected = np.zeros((48, 96), bool)
        expected[12:18, 24:30] = True
        np.testing.assert_array_equal(e._proposal, expected)
        metadata = e._proposal_provenance
        self.assertEqual(metadata['sam_input_grid'], 'model_tile_YX')
        self.assertEqual(metadata['mask_grid'], 'native_region_YX')
        self.assertEqual(tuple(metadata['points'][0]), (24, 12, 1))
        self.assertEqual(tuple(metadata['model_points'][0]), (16, 8, 1))
        self.switch('native')
        e.accept_proposal()
        np.testing.assert_array_equal(e.session.objects[e.session.selected_id]['mask'], expected)
        self.assertIsNotNone(e.save_annotations(), e.status.text())

    def test_right_click_while_running_consumes_windows_context_menu_and_drops_late_result(self):
        e = self.editor
        e._set_tool('positive')
        point = self.pos(16.3, 8.3)
        QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=self.pos(16.3, 44))
        self.assertFalse(e.points)
        QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(e.points, [(24, 12, 1)])
        self.submit()
        self.viewport.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        menus = []
        self.viewport.customContextMenuRequested.connect(menus.append)
        with patch.object(QtWidgets.QMessageBox, 'question') as question:
            QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton, pos=point)
            event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, point,
                                            self.viewport.mapToGlobal(point))
            QtWidgets.QApplication.sendEvent(self.viewport, event)
            self.assertTrue(event.isAccepted())
            self.assertFalse(menus)
            question.assert_not_called()
            self.assertIsNone(self.app.activePopupWidget())
            self.assertIsNone(self.app.activeModalWidget())
        self.assertEqual(e.points, [])
        self.assertEqual(e._prompt_items, [])
        self.assertEqual(e.status.text(), 'Точка удалена.')
        e._poll_sam()
        self.assertIsNone(e._proposal)
        self.assertFalse(e.session.pending_proposals)

    def test_switching_to_automatic_hides_interactive_prompts_and_resets_the_hint(self):
        e = self.editor
        e.points = [(24, 12, 0)]
        e.prompt_changed()
        self.assertIn('положительную', e.status.text())
        e.sam_mode.setCurrentIndex(e.sam_mode.findData('amg'))
        self.assertNotIn('положительную', e.status.text())
        self.assertFalse(e._prompt_items)
        self.assertFalse(e.clear_prompts_button.isVisible())
        self.assertFalse(e._sam_request().points)
        e.sam_mode.setCurrentIndex(e.sam_mode.findData('interactive'))
        self.assertEqual(e._sam_request().points, [(16, 8, 0)])
        self.assertTrue(e._prompt_items)

    def test_explanations_follow_mode_and_fallback_after_decoder_change(self):
        e = self.editor
        e.sam_profile.setCurrentIndex(next(i for i in range(e.sam_profile.count())
                                           if e.sam_profile.itemData(i)[1] == 'vit_b_lm'))
        e.sam_decoder.setText(str(self.weights))
        for mode, word in [('interactive', 'внутри'), ('amg', 'Плотность'), ('ais', 'декодера')]:
            e.sam_mode.setCurrentIndex(e.sam_mode.findData(mode))
            self.assertTrue(e.sam_mode_hint.isVisible())
            self.assertIn(word, e.sam_mode_hint.text())
            self.assertEqual(e.sam_mode_hint.text(), e.sam_mode.currentData(QtCore.Qt.ItemDataRole.ToolTipRole))
        e.sam_decoder.clear()
        self.assertEqual(e.sam_mode.currentData(), 'interactive')
        self.assertIn('внутри', e.sam_mode_hint.text())

    def test_empty_amg_result_suggests_density_instead_of_interactive_box(self):
        e = self.editor
        e.sam_mode.setCurrentIndex(e.sam_mode.findData('amg'))
        self.assertIn('Сетка точек', e.sam_mode.currentText())
        request = self.submit()
        e._job.poll.return_value = SamResult.from_arrays(e._attempt['request_key'], request, [], [], {})
        e._poll_sam()
        self.assertIn('плотность', e.status.text())
        self.assertFalse(e.session.pending_proposals)
