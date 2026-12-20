import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PyQt6.QtTest import QTest

from src.desktop.project import Project
from src.desktop.qt import QtCore, QtGui, QtWidgets
from src.desktop.training_editor import TrainingEditor
from src.desktop.training_gestures import annotation_overlay


class TrainingGestureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.editor = TrainingEditor(Project.create(Path(temp.name) / 'project.json'))
        self.native = np.full((80, 100), 50, np.uint16) * 256
        valid = np.ones(self.native.shape, bool)
        valid[:, -4:] = False
        self.editor.open_region(self.native.copy(), valid, dict(source_id='test'))
        self.editor.resize(1150, 750)
        self.editor.show()
        self.app.processEvents()
        self.view = self.editor.viewer.view
        self.view.scale(3, 3)
        self.viewport = self.view.viewport()
        self.left = QtCore.Qt.MouseButton.LeftButton
        self.editor.brush.setValue(5)
        self.addCleanup(self.dispose_editor)

    def dispose_editor(self):
        self.editor.close()
        self.editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.editor, QtCore.QEvent.Type.DeferredDelete)

    def pos(self, x, y):
        return self.view.mapFromScene(QtCore.QPointF(x + .5, y + .5))

    def rgb(self, x, y):
        image = QtGui.QImage(1, 1, QtGui.QImage.Format.Format_RGB32)
        painter = QtGui.QPainter(image)
        self.editor.viewer.scene.render(painter, QtCore.QRectF(0, 0, 1, 1), QtCore.QRectF(x, y, 1, 1))
        painter.end()
        return image.pixelColor(0, 0).getRgb()[:3]

    def test_right_click_on_one_sam_point_preserves_other_points_and_box(self):
        editor = self.editor
        editor.auto_preview.setChecked(False)
        editor.points = [(20, 27, 1), (32, 32, 0), (50, 40, 1)]
        editor.box = [10, 10, 58, 58]
        editor._set_tool('box')
        editor.prompt_changed()
        QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton, pos=self.pos(32, 32))
        self.assertEqual(editor.points, [(20, 27, 1), (50, 40, 1)])
        self.assertEqual(editor.box, [10, 10, 58, 58])
        self.assertIn('Right-click', editor._tool_actions['box'].toolTip())
        editor.clear_prompts()
        self.assertEqual(editor.points, [])
        self.assertIsNone(editor.box)

    def test_delete_then_keyboard_undo_restores_reviewed_object_with_pending_proposal(self):
        editor = self.editor
        ident = editor.create_contour([(10, 11), (18, 11), (18, 19), (10, 19)])
        editor.classes.setCurrentIndex(editor.classes.findData(1))
        editor.confirm_button.click()
        previous = editor.session.objects[ident]['mask'].copy()
        proposal = np.zeros(self.native.shape, bool)
        proposal[30:37, 32:40] = True
        editor.session.set_proposals([proposal], {'profile': 'test'})
        editor._restore_proposals()
        self.assertIsNotNone(editor._proposal)
        editor.activateWindow()
        editor.delete_button.click()
        self.assertNotIn(ident, editor.session.objects)
        self.view.setFocus()
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Z, QtCore.Qt.KeyboardModifier.ControlModifier)
        self.assertIn(ident, editor.session.objects)
        obj = editor.session.objects[ident]
        np.testing.assert_array_equal(obj['mask'], previous)
        self.assertEqual(obj['class_id'], 1)
        self.assertTrue(obj['reviewed'])
        np.testing.assert_array_equal(editor.session.pending_proposals[0]['mask'], proposal)

    def test_class_color_remains_distinguishable_for_selected_objects(self):
        editor = self.editor
        ident = editor.create_contour([(10, 11), (18, 11), (18, 19), (10, 19)])
        self.assertEqual(editor.session.selected_id, ident)
        unclassified = tuple(annotation_overlay(editor.session, None)[14, 14, :3])
        colors = set()
        for class_id in (0, 1, 2, 3, 4, 5):
            editor.classes.setCurrentIndex(editor.classes.findData(class_id))
            colors.add(tuple(annotation_overlay(editor.session, None)[14, 14, :3]))
        self.assertEqual(len(colors), 6)
        self.assertNotIn(unclassified, colors)

    def test_sam_mask_display_does_not_change_the_proposal(self):
        editor = self.editor
        self.assertFalse(editor.sam_mask_visibility.isEnabled())
        self.assertFalse(editor.sam_mask_opacity.isEnabled())
        underlying = editor.create_contour([(14, 14), (28, 14), (28, 23), (14, 23)])
        editor.points, editor.box = [(5, 5, 1)], [8, 8, 40, 40]
        editor._draw()
        original_pixel = self.rgb(36, 30)
        underlying_pixel = self.rgb(22, 19)

        proposal = np.zeros(self.native.shape, bool)
        proposal[16:36, 20:42] = True
        editor.session.set_proposals([proposal], {'profile': 'vit_b'})
        editor._restore_proposals()
        feedback_count = len(editor.session.feedback.events)
        self.assertTrue(editor.sam_mask_visibility.isEnabled())
        self.assertEqual(editor.sam_mask_opacity.value(), 70)
        editor.sam_mask_opacity.setValue(100)
        self.assertEqual(self.rgb(36, 30), (0, 205, 255))
        editor.sam_mask_opacity.setValue(30)
        faint = self.rgb(36, 30)
        self.assertGreater(faint[2], original_pixel[2])
        self.assertLess(faint[2], 255)

        editor.sam_mask_visibility.click()
        self.assertEqual(editor.sam_mask_visibility.accessibleName(), 'Show SAM mask')
        self.assertFalse(editor.sam_mask_opacity.isEnabled())
        self.assertEqual(self.rgb(36, 30), original_pixel)
        self.assertEqual(self.rgb(22, 19), underlying_pixel)
        self.assertEqual(editor.points, [(5, 5, 1)])
        self.assertEqual(editor.box, [8, 8, 40, 40])
        self.assertEqual(len(editor.session.feedback.events), feedback_count)
        np.testing.assert_array_equal(editor.session.image, self.native)
        np.testing.assert_array_equal(editor.session.pending_proposals[0]['mask'], proposal)

        editor.sam_mask_visibility.click()
        self.assertEqual(editor.sam_mask_visibility.accessibleName(), 'Hide SAM mask')
        self.assertEqual(self.rgb(36, 30), faint)
        self.assertEqual(editor.sam_mask_opacity.value(), 30)
        editor.sam_mask_visibility.click()
        editor.accept_button.click()
        self.assertIn(underlying, editor.session.objects)
        np.testing.assert_array_equal(editor.session.objects[editor.session.selected_id]['mask'], proposal)

    def test_sam_brush_preview_matches_the_selected_opacity(self):
        editor = self.editor
        proposal = np.zeros(self.native.shape, bool)
        proposal[25:36, 24:34] = True
        editor.session.set_proposals([proposal], {'profile': 'vit_b'})
        editor._restore_proposals()
        editor.sam_mask_opacity.setValue(35)
        editor._set_tool('paint')
        point = self.pos(43, 32)

        expected = self.rgb(30, 30)
        self.assertNotEqual(self.rgb(43, 32), expected)
        QTest.mousePress(self.viewport, self.left, pos=point)
        self.assertEqual(self.rgb(43, 32), expected)
        QTest.mouseRelease(self.viewport, self.left, pos=point)
        self.assertEqual(self.rgb(43, 32), expected)
        self.assertTrue(editor.session.pending_proposals[0]['mask'][32, 43])

    def test_effort_counts_removed_prompt_and_ineffective_stroke_after_reopen(self):
        from src.desktop.training_annotations import AnnotationSession

        editor = self.editor
        editor.auto_preview.setChecked(False)
        editor.comparison_key.setText('fiber-a')
        editor._set_tool('positive')
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(20, 27))
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(32, 32))
        QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton, pos=self.pos(32, 32))
        editor._set_tool('negative')
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(50, 40))
        self.assertEqual(editor.points, [(20, 27, 1), (50, 40, 0)])

        effort_id = editor._prompt_effort()
        mask = np.zeros(self.native.shape, bool)
        mask[23:38, 17:32] = True
        editor.session.set_proposals([mask], dict(profile='vit_b', mode='interactive', effort_id=effort_id))
        editor._restore_proposals()
        editor._set_tool('erase')
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(50, 40))
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(25, 29))
        editor.undo()
        editor.accept_button.click()
        ident = editor.session.selected_id
        editor.shape_button.click()
        self.assertEqual(ident, editor.session.selected_id)
        self.assertIsNotNone(ident)

        saved = AnnotationSession.load(Path(editor.session.saved_path))
        events = [event for event in saved.feedback.events if event['kind'] == 'annotation_effort']
        self.assertEqual({event['effort_id'] for event in events}, {effort_id})
        self.assertEqual([event['action'] for event in events],
                         ['started', 'point_add', 'point_add', 'point_remove', 'point_add',
                          'erase', 'erase', 'undo', 'accept', 'confirm_shape'])
        self.assertEqual(events[0]['comparison_key'], 'fiber-a')
        self.assertEqual(events[3]['point_xy'], [32, 32])
        self.assertEqual([events[5]['changed'], events[6]['changed']], [False, True])
        self.assertEqual(events[-1]['object_id'], ident)
        self.assertFalse(events[-1]['mask_changed'])

        from src.desktop.annotation_effort import export_annotation_effort
        from csv import DictReader
        for action, expected in ((editor.undo, 'shape_review_required'), (editor.redo, 'shape_confirmed')):
            action()
            editor.save_annotations()
            path = export_annotation_effort(editor.project, Path(editor.project.workspace) / 'effort.csv')['path']
            with path.open(encoding='utf-8-sig', newline='') as data:
                row, = DictReader(data)
            self.assertEqual(row['status'], expected)

    def test_effort_appends_to_reopened_draft_without_a_managed_target(self):
        editor = self.editor
        editor.auto_preview.setChecked(False)
        path = editor.save_annotations()
        editor._set_tool('positive')
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(20, 27))
        editor.reopen_annotations(path)
        self.assertEqual(editor.points, [])
        editor._set_tool('positive')
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(30, 31))
        events = [event for event in editor.session.feedback.events if event['kind'] == 'annotation_effort']
        self.assertEqual([event['action'] for event in events], ['started', 'point_add'])
        self.assertEqual(tuple(events[1]['point_xy']), (30, 31))

    def test_effort_undo_split_restores_review_for_parent_without_counting_extra_actions(self):
        from csv import DictReader
        from src.desktop.annotation_effort import export_annotation_effort

        editor = self.editor
        mask = np.zeros(self.native.shape, bool)
        mask[20:28, 18:30] = True
        parent = editor.session.create_object(mask)
        editor._refresh()
        editor.shape_button.click()
        first, second = mask.copy(), mask.copy()
        first[:, 24:] = False
        second[:, :24] = False
        editor._feedback_action(editor._replace_effort_objects, [parent], [first, second], 'split')
        editor.undo()
        editor.save_annotations()
        result = export_annotation_effort(editor.project, Path(editor.project.workspace) / 'effort.csv')
        with result['path'].open(encoding='utf-8-sig', newline='') as data:
            rows = list(DictReader(data))
        self.assertEqual({r['object_id']: r['status'] for r in rows}[parent], 'shape_confirmed')
        self.assertEqual([r['status'] for r in rows if r['object_id'] != parent], ['inactive', 'inactive'])
        self.assertEqual(sum(int(r['undo_actions']) for r in rows), 1)

    def test_brush_preview_matches_commit_and_preserves_native_through_undo(self):
        editor = self.editor
        editor._set_tool('paint')
        original = self.rgb(32, 35)
        QTest.mousePress(self.viewport, self.left, pos=self.pos(16, 35))
        QTest.mouseMove(self.viewport, self.pos(62, 35))
        preview = self.rgb(32, 35)
        self.assertNotEqual(preview, original)
        self.assertEqual(len(editor.session.objects), 0)
        QTest.mouseRelease(self.viewport, self.left, pos=self.pos(105, 35))
        m = editor.session.objects[editor.session.selected_id]['mask']
        self.assertTrue(m[35, 16:96].all())
        self.assertFalse(m[35, 96:].any())
        effort = editor.session.feedback_for_object(editor.session.selected_id)['recorded_edit_effort']
        self.assertEqual(effort['brush_strokes'], 1)
        self.assertEqual(effort['timed_strokes'], 1)
        self.assertGreaterEqual(effort['pointer_down_ms'], 0)
        self.assertEqual(self.rgb(32, 35), preview)
        editor.undo()
        self.assertFalse(editor.session.objects)
        self.assertEqual(self.rgb(32, 35), original)
        np.testing.assert_array_equal(editor.session.image, self.native)

    def test_crossing_trace_preserves_both_strands_and_can_be_reopened(self):
        from src.desktop.training_annotations import AnnotationSession
        editor = self.editor
        parent = np.zeros_like(self.native, dtype=bool)
        parent[33:38, 16:80] = True
        parent[15:61, 45:50] = True
        ident = editor.session.create_object(mask=parent)
        editor._changed()
        editor._set_tool('trace_fiber')
        QTest.mousePress(self.viewport, self.left, pos=self.pos(16, 35))
        QTest.mouseMove(self.viewport, self.pos(47, 35))
        self.assertIsNotNone(editor.gestures.line_item)
        QTest.mouseRelease(self.viewport, self.left, pos=self.pos(79, 35))
        self.assertIsNotNone(editor._split_overlay)
        self.assertEqual(list(editor.session.objects), [ident])
        self.assertTrue(editor.apply_split.isEnabled())
        editor.apply_split.click()
        children = list(editor.session.objects)
        self.assertEqual(len(children), 2)
        a, b = (editor.session.objects[i]['mask'] for i in children)
        self.assertTrue(a[35, 46] and not b[35, 46])
        self.assertTrue(b[16, 47] and b[59, 47])
        np.testing.assert_array_equal(a | b, parent)
        self.assertFalse((a & b).any())
        editor.undo()
        self.assertEqual(list(editor.session.objects), [ident])
        editor.redo()
        self.assertEqual(list(editor.session.objects), children)
        for i in children:
            editor.session.select(i)
            editor._confirm_shape()
        reopened = AnnotationSession.load(editor.save_annotations())
        for i in children:
            self.assertTrue(reopened.objects[i]['shape_reviewed'])
            self.assertIsNone(reopened.objects[i]['class_id'])
            np.testing.assert_array_equal(reopened.objects[i]['mask'], editor.session.objects[i]['mask'])
        np.testing.assert_array_equal(reopened.image, self.native)

    def test_marker_preview_adjustment_cancel_confirmation_and_reopening(self):
        from src.desktop.training_annotations import AnnotationSession
        editor = self.editor
        y, x = np.indices(self.native.shape)
        mask = ((x-32)**2 + (y-35)**2 <= 13**2) | ((x-58)**2 + (y-35)**2 <= 13**2)
        ident = editor.session.create_object(mask=mask)
        editor.session.set_class(5)
        editor.session.confirm()
        editor._changed()
        editor._tool_actions['split_markers'].trigger()
        self.app.processEvents()

        def click(x, y):
            QTest.mouseClick(self.viewport, self.left, pos=self.pos(x, y))

        click(20, 20)
        self.assertIsNone(editor._split_preview)
        click(32, 35)
        click(32, 35)
        self.assertEqual(len(editor._split_marks), 1)
        self.assertFalse(editor.apply_split.isEnabled())
        self.assertFalse(editor._can_switch_editing())
        editor.cancel_split.click()
        self.assertIsNone(editor._split_preview)
        self.assertFalse(editor._split_marks)
        click(32, 35)
        click(58, 35)
        self.assertEqual(len(editor._split_marks), 2)
        self.assertTrue(editor.apply_split.isEnabled())
        self.assertIsNotNone(editor._split_overlay)
        self.assertIn(str(int(mask.sum())), editor.status.text())
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Escape)
        self.assertIsNone(editor._split_overlay)
        self.assertIsNone(editor._split_preview)
        self.assertFalse(editor._split_marks)
        self.assertEqual(list(editor.session.objects), [ident])
        self.assertTrue(editor.session.objects[ident]['reviewed'])
        np.testing.assert_array_equal(editor.session.objects[ident]['mask'], mask)

        click(29, 36)
        click(60, 36)
        click(32, 35)
        click(58, 35)
        _, _, expected, geometry = editor._split_preview
        self.assertEqual(geometry['markers_xy'], [[32, 35], [58, 35]])
        self.assertFalse(editor.points)
        editor.apply_split.click()
        self.assertIsNone(editor._split_preview)
        self.assertFalse(editor._split_marks)
        children = list(editor.session.objects)
        self.assertEqual(len(children), 2)
        reloaded = AnnotationSession.load(Path(editor.session.saved_path))
        event, = (e for e in reloaded.feedback.events if e['kind'] == 'split')
        self.assertEqual(event['geometry'], geometry)
        self.assertEqual(event['parents'], [ident])
        self.assertEqual(event['children'], children)
        np.testing.assert_array_equal(reloaded.image, self.native)
        for key, part in zip(children, expected):
            obj = reloaded.objects[key]
            self.assertFalse(obj['shape_reviewed'] or obj['reviewed'])
            self.assertIsNone(obj['class_id'])
            np.testing.assert_array_equal(obj['mask'], part)
        editor.undo()
        self.assertEqual(list(editor.session.objects), [ident])
        self.assertTrue(editor.session.objects[ident]['reviewed'])
        self.assertEqual(editor.session.objects[ident]['class_id'], 5)
        editor.redo()
        self.assertEqual(list(editor.session.objects), children)

    def test_markers_require_an_active_parent_without_exclusions(self):
        editor = self.editor
        editor._set_tool('split_markers')
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(26, 35))
        self.assertIsNone(editor._split_preview)
        mask = np.zeros_like(self.native, bool)
        mask[25:50, 20:75] = True
        ident = editor.session.create_object(mask=mask)
        editor.session.paint([(50, 30)], 1, target='ignore')
        editor._changed()
        QTest.mouseClick(self.viewport, self.left, pos=self.pos(26, 35))
        self.assertFalse(editor._split_marks)
        self.assertFalse(editor.apply_split.isEnabled())
        np.testing.assert_array_equal(editor.session.objects[ident]['mask'], mask)

    def test_separator_preview_can_be_replaced_before_acceptance(self):
        editor = self.editor
        mask = np.zeros_like(self.native, dtype=bool)
        mask[25:50, 20:75] = True
        mask[31:35, 24:28] = False
        ident = editor.session.create_object(mask=mask)
        editor._changed()
        editor._set_tool('split_line')
        for x in (42, 51):
            QTest.mousePress(self.viewport, self.left, pos=self.pos(x, 19))
            QTest.mouseMove(self.viewport, self.pos(x+1, 33))
            QTest.mouseRelease(self.viewport, self.left, pos=self.pos(x, 56))
            self.assertTrue(editor.apply_split.isEnabled())
            self.assertEqual(list(editor.session.objects), [ident])
        _, _, children, geometry = editor._split_preview
        self.assertEqual(geometry['line_xy'][0], [51, 19])
        np.testing.assert_array_equal(children[0] | children[1], mask)
        QTest.keyClick(self.view, QtCore.Qt.Key.Key_Escape)
        self.assertIsNone(editor._split_preview)
        self.assertEqual(list(editor.session.objects), [ident])

    def test_box_reverse_drag_has_live_dimensions_and_notifies_once(self):
        editor = self.editor
        editor._set_tool('box')
        with patch.object(editor, 'prompt_changed', create=True) as callback:
            QTest.mousePress(self.viewport, self.left, pos=self.pos(60, 50))
            QTest.mouseMove(self.viewport, self.pos(20, 15))
            self.assertIsNone(editor.box)
            labels = [item.text() for item in editor.viewer.scene.items()
                      if isinstance(item, QtWidgets.QGraphicsSimpleTextItem)]
            self.assertTrue(any('41' in label and '36' in label for label in labels), labels)
            callback.assert_not_called()
            QTest.mouseRelease(self.viewport, self.left, pos=self.pos(20, 15))
            self.assertEqual(editor.box, [20, 15, 61, 51])
            callback.assert_called_once_with()
            QTest.mouseClick(self.viewport, self.left, pos=self.pos(11, 20))
            self.assertEqual(editor.box, [20, 15, 61, 51])
            self.assertEqual(callback.call_count, 1)

    def test_positive_negative_and_thin_box_use_native_pixels(self):
        editor = self.editor
        with patch.object(editor, 'prompt_changed') as callback:
            editor._set_tool('positive')
            QTest.mouseClick(self.viewport, self.left, pos=self.pos(98, 24))
            self.assertEqual(editor.points, [])
            callback.assert_not_called()
            QTest.mouseClick(self.viewport, self.left, pos=self.pos(32, 24))
            editor._set_tool('negative')
            QTest.mouseClick(self.viewport, self.left, pos=self.pos(32, 43))
            self.assertEqual(editor.points, [(32, 24, 1), (32, 43, 0)])
            editor._set_tool('box')
            QTest.mousePress(self.viewport, self.left, pos=self.pos(80, 45))
            QTest.mouseRelease(self.viewport, self.left, pos=self.pos(81, 22))
            self.assertEqual(editor.box, [80, 22, 82, 46])
            self.assertEqual(callback.call_count, 3)

    def test_right_click_removes_nearest_point_at_screen_distance_in_each_sam_tool(self):
        editor = self.editor
        editor.box = [3, 4, 82, 54]
        for tool, scale in [('positive', .5), ('negative', 1.5), ('box', 5.)]:
            with self.subTest(tool=tool):
                self.view.resetTransform()
                self.view.scale(scale, scale)
                editor._set_tool(tool)
                keep = (12, 32, 1)
                remove = (60, 32, 0)
                editor.points = [keep, remove]
                editor._draw()
                with patch.object(editor, 'prompt_changed') as callback:
                    QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton,
                                     pos=self.pos(60, 32) + QtCore.QPoint(6, 0))
                    self.assertEqual(editor.points, [keep])
                    self.assertEqual(editor.box, [3, 4, 82, 54])
                    callback.assert_called_once_with()
                    QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton,
                                     pos=self.pos(12, 32) + QtCore.QPoint(14, 0))
                    self.assertEqual(editor.points, [keep])
                    self.assertEqual(callback.call_count, 1)

    def test_point_removal_prefers_topmost_on_overlap_and_leaves_paint_tools_alone(self):
        editor = self.editor
        keep = (32, 24, 1)
        remove = (32, 24, 0)
        editor.points = [keep, remove]
        editor._draw()
        with patch.object(editor, 'prompt_changed') as callback:
            editor._set_tool('paint')
            QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton, pos=self.pos(32, 24))
            self.assertEqual(editor.points, [keep, remove])
            self.assertFalse(editor.session.objects)
            callback.assert_not_called()
            editor._set_tool('negative')
            QTest.mouseClick(self.viewport, QtCore.Qt.MouseButton.RightButton, pos=self.pos(32, 24))
            self.assertEqual(editor.points, [keep])
            callback.assert_called_once_with()

    def test_escape_and_tool_change_cancel_pending_stroke(self):
        editor = self.editor
        for tool in ('ignore', 'paint', 'box'):
            with self.subTest(tool=tool):
                editor._set_tool(tool)
                QTest.mousePress(self.viewport, self.left, pos=self.pos(10, 12))
                QTest.mouseMove(self.viewport, self.pos(34, 22))
                if tool == 'ignore':
                    editor._set_tool('erase')
                else:
                    QTest.keyClick(self.view, QtCore.Qt.Key.Key_Escape)
                QTest.mouseRelease(self.viewport, self.left, pos=self.pos(43, 27))
                self.assertTrue(editor.isVisible())
                self.assertFalse(editor.session.objects)
                self.assertFalse(editor.session.ignore.any())
                self.assertIsNone(editor.box)

    def test_eraser_and_unignore_show_underlying_pixels_before_release(self):
        editor = self.editor
        orig = self.rgb(42, 26)
        for tool in ('unignore', 'erase'):
            with self.subTest(tool=tool):
                mask = np.zeros_like(editor.session.valid)
                mask[20:40, 15:80] = True
                if tool == 'unignore':
                    editor.session.ignore[:] = mask
                else:
                    editor.session.set_proposals([mask], {'profile':'fixture'})
                    editor._restore_proposals()
                editor._draw()
                initial = self.rgb(42, 26)
                self.assertNotEqual(initial, orig)
                editor._set_tool(tool)
                QTest.mousePress(self.viewport, self.left, pos=self.pos(20, 26))
                QTest.mouseMove(self.viewport, self.pos(65, 26))
                self.assertEqual(self.rgb(42, 26), orig)
                pending = editor._proposal if tool == 'erase' else editor.session.ignore
                self.assertTrue(pending[26, 42])
                QTest.mouseRelease(self.viewport, self.left, pos=self.pos(65, 26))
                self.assertEqual(self.rgb(42, 26), orig)
                editor.undo()
                self.assertEqual(self.rgb(42, 26), initial)
                editor.session.ignore[:] = False
