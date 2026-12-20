"""Corrected segmentation must preserve pixel evidence and old measurement versions."""
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from src.app_settings import PipelineSettings, PipelineCancelled
from src.block2_slicer import SmartSlicer
from src.block3_feature_extractor import TopologicalFeatureExtractor
from src.desktop import service
from src.desktop.object_merging import merge_objects, undo_merge, exact_objects
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.widgets import image_pool


class SegmentationReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.project = Project.create(self.root/'project.json')
        self.project.settings = PipelineSettings(target_size=64,overview_size=100,min_sub_object_area=1,pixel_size_um=.5).to_dict()
        self.image = np.zeros((80,120),np.uint8)
        self.image[10:20,10:30]=200; self.image[10:20,45:65]=180; self.image[45:55,80:100]=160
        base = self.root/'dataset'
        SmartSlicer(settings=PipelineSettings.from_dict(self.project.settings)).slice(
            self.image,self.image,np.ones_like(self.image),'sample',base)
        self.dataset = dict(id='one',name='sample',path=str(base),labels_dir=None,reviewed=True,
                            results_current=False,settings=self.project.settings)
        self.project.datasets.append(self.dataset); self.project.active_dataset_id='one'; self.project.save()
        service.extract(self.project,'one',labels_mode='auto')
        self.fields,self.rows = service.read_results(self.dataset)
        self.tile = self.rows[0]['Tile_Name']
        self.old_signature = self.dataset['measurement_signature']
        self.old_dir = Path(self.dataset['results_dir'])

    def tearDown(self):
        if hasattr(self,'window'):
            self.window.close(); self.window.deleteLater()
        image_pool().waitForDone(10000); self.app.processEvents()
        self.temp.cleanup()

    def hashes(self,folder):
        return {p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                for p in folder.rglob('*') if p.is_file()}

    def test_manual_contour_creates_reviewable_object_preserves_pixels_and_undo(self):
        import cv2
        from src.desktop.object_corrections import add_object
        from src.tile_edits import tile_artifact_path
        record = next(r for r in service.tile_records(self.dataset) if Path(r['filename']).stem == self.tile)
        valid = cv2.imdecode(np.frombuffer(tile_artifact_path(self.dataset['path'],record,'valid_mask').read_bytes(),np.uint8),0)>0
        occupied = np.zeros(valid.shape,np.uint8)
        for obj in exact_objects(self.dataset,self.tile,self.rows):
            yy,xx=np.nonzero(obj['mask']);x,y=obj['origin'];occupied[yy+y,xx+x]=1
        free=valid & (cv2.dilate(occupied,np.ones((3,3),np.uint8))==0)
        candidates=[(x,y) for y in range(1,free.shape[0]-7) for x in range(1,free.shape[1]-7) if free[y:y+6,x:x+6].all()]
        self.assertTrue(candidates)
        x,y=candidates[0];points=[[x,y],[x+6,y],[x+6,y+6],[x,y+6]]
        original=self.hashes(self.old_dir);tiles=self.hashes(Path(self.dataset['path']))
        result=service.execute_action(self.project,dict(action='add_object',dataset_id='one',tile_name=self.tile,
            expected_signature=self.old_signature,points=points))
        fields,rows=service.read_results(self.dataset)
        self.assertEqual(len(rows),len(self.rows)+1)
        obj=next(o for o in exact_objects(self.dataset,self.tile,rows) if int(o['row']['Object_ID'])==result['object_id'])
        self.assertEqual(float(obj['row']['Area']),36)
        self.assertEqual(float(obj['row']['Area_um2']),9)
        self.assertEqual(float(obj['row']['Euler_Number']),1)
        self.assertEqual(obj['mask'].sum(),obj['manual_added'].sum())
        self.assertNotIn(f"{self.tile}/{result['object_id']}",service.get_object_labels(self.dataset)['labels'])
        self.assertEqual(self.hashes(self.old_dir),original);self.assertEqual(self.hashes(Path(self.dataset['path'])),tiles)
        with self.assertRaises(ValueError):
            add_object(self.project,'one',self.tile,self.dataset['measurement_signature'],points)
        undo_merge(self.project,'one',self.dataset['measurement_signature'])
        self.assertEqual(Path(self.dataset['results_dir']),self.old_dir)

    def test_manual_object_on_empty_tile_is_available_in_review(self):
        from src.desktop.object_corrections import delete_objects, add_object
        from src.desktop.segmentation_review import SegmentationReview
        delete_objects(self.project,'one',self.tile,[int(r['Object_ID']) for r in self.rows],self.old_signature)
        self.window=SegmentationReview()
        self.window.set_context(self.dataset,service.tile_records(self.dataset),[],True)
        image_pool().waitForDone(10000);self.app.processEvents()
        self.assertTrue(self.window.draw_button.isEnabled())
        self.window.tabs.setCurrentWidget(self.window.model_view)
        self.window.draw_button.click()
        self.assertTrue(self.window.tabs.currentWidget().isAncestorOf(self.window.objects_view))
        contour=self.window.objects_view.polygon
        contour.points=[QtCore.QPointF(x,y) for x,y in ((10,10),(30,10),(30,20),(10,20))]
        contour.closed=True;contour._redraw()
        requests=[];self.window.add_requested.connect(lambda *args:requests.append(args))
        self.assertTrue(self.window.add_button.isEnabled())
        from src.desktop.mask_correction_dialog import MaskCorrectionDialog
        with patch.object(MaskCorrectionDialog,'exec',return_value=QtWidgets.QDialog.DialogCode.Rejected):
            self.window.add_button.click()
        self.assertFalse(requests)
        with patch.object(MaskCorrectionDialog,'exec',return_value=QtWidgets.QDialog.DialogCode.Accepted):
            self.window.add_button.click()
        tile,signature,points,operations=requests[0]
        result=add_object(self.project,'one',tile,signature,points,operations=operations)
        self.assertEqual(result['objects'],1)
        self.assertEqual(float(service.read_results(self.dataset)[1][0]['Area']),200)

    def test_new_mask_draft_brush_eraser_replay_and_label_navigation(self):
        from src.desktop.mask_correction_dialog import MaskCorrectionDialog
        from src.desktop.object_corrections import add_object
        from src.desktop.qt import BINDING
        if BINDING == 'PyQt6':
            from PyQt6.QtTest import QTest
        else:
            from PySide6.QtTest import QTest
        points=[[10,30],[30,30],[30,40],[10,40]]
        original=self.hashes(self.old_dir)
        dialog=MaskCorrectionDialog(self.dataset,self.tile,[],self.rows,contour_points=points)
        dialog.show()
        def wait():
            until=time.monotonic()+10
            while time.monotonic()<until and (dialog._task or dialog.viewer._pixmap_item is None):
                self.app.processEvents();time.sleep(.01)
            self.assertIsNone(dialog._task)
        try:
            wait();self.assertTrue(dialog.save.isEnabled())
            self.assertEqual(dialog.tool.currentData(),'paint')
            dialog.viewer.actual_size();dialog.brush.setValue(3)
            for tool,point in [('paint',(30,35)),('erase',(10,35))]:
                dialog.tool.setCurrentIndex(dialog.tool.findData(tool))
                pos=dialog.viewer.view.mapFromScene(QtCore.QPointF(*point))
                QTest.mouseClick(dialog.viewer.view.viewport(),QtCore.Qt.MouseButton.LeftButton,pos=pos)
                wait()
            self.assertTrue(dialog.model.mask[35,31]);self.assertFalse(dialog.model.mask[35,10])
            expected=dialog.model.mask.copy()
            self.assertEqual(self.hashes(self.old_dir),original)
            self.assertEqual(self.dataset['measurement_signature'],self.old_signature)
            dialog.save.click();wait()
            self.assertEqual(dialog.result(),QtWidgets.QDialog.DialogCode.Accepted)
            with self.assertRaises(ValueError):
                add_object(self.project,'one',self.tile,self.old_signature,points,
                           operations=[dict(tool='erase',points=[[20,35]],width=101)])
            self.assertEqual(self.dataset['measurement_signature'],self.old_signature)
            summary=add_object(self.project,'one',self.tile,self.old_signature,points,operations=dialog.operations)
        finally:
            dialog.close();dialog.deleteLater();self.app.processEvents()
        rows=service.read_results(self.dataset)[1]
        obj=next(o for o in exact_objects(self.dataset,self.tile,rows) if int(o['row']['Object_ID'])==summary['object_id'])
        actual=np.zeros(expected.shape,bool);ys,xs=np.nonzero(obj['mask']);x,y=obj['origin'];actual[ys+y,xs+x]=True
        np.testing.assert_array_equal(actual,expected)
        preferences = QtCore.QSettings(str(self.root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project, language='en', preferences=preferences)
        self.window._job_action='add_object'
        self.window._refresh_mask_job(dict(self.dataset),summary,True)
        self.assertEqual(self.window.sidebar.currentRow(), 3)
        self.assertEqual(self.window.object_modes.currentIndex(), 3)
        self.assertEqual(int(self.window.object_gallery.selected_row()['Object_ID']),summary['object_id'])
        self.assertEqual(int(self.window.results_table.selected_row()['Object_ID']),summary['object_id'])

    def test_union_recomputes_features_preserves_versions_and_unaffected_labels(self):
        self.assertEqual(len(self.rows),3)
        for row in self.rows:
            service.assign_object_class(self.project,'one',self.tile,int(row['Object_ID']),'fiber')
        original = self.hashes(self.old_dir); tiles = self.hashes(Path(self.dataset['path']))
        objects = exact_objects(self.dataset,self.tile,self.rows)
        ids = [int(o['row']['Object_ID']) for o in objects[:2]]
        unaffected = int(objects[2]['row']['Object_ID'])
        summary = merge_objects(self.project,'one',self.tile,ids,self.old_signature)
        self.assertTrue(service.results_are_current(self.dataset))
        fields,rows = service.read_results(self.dataset); self.assertEqual(len(rows),2)
        merged = next(r for r in rows if int(r['Object_ID']) == summary['object_id'])
        self.assertEqual(float(merged['Area']),400)
        self.assertEqual(float(merged['Area_um2']),100)
        self.assertEqual(float(merged['Euler_Number']),2)  # No synthetic bridge.
        self.assertLess(float(merged['Solidity']),1)
        self.assertEqual(self.hashes(self.old_dir),original)
        self.assertEqual(self.hashes(Path(self.dataset['path'])),tiles)
        report = service.get_object_labels(self.dataset)
        self.assertEqual(set(report['labels']),{f'{self.tile}/{unaffected}'})
        self.assertNotIn(f"{self.tile}/{summary['object_id']}",report['labels'])
        located = exact_objects(self.dataset,self.tile,rows)
        self.assertEqual(len(located),2)
        union = next(o for o in located if int(o['row']['Object_ID']) == summary['object_id'])
        self.assertEqual(np.count_nonzero(union['mask']),400)
        self.assertAlmostEqual(float(merged['Aspect_Ratio']),TopologicalFeatureExtractor._extract_geometry(union['mask'])['Aspect_Ratio'])
        new_dir = Path(self.dataset['results_dir']); new_hash = self.hashes(new_dir)
        undo_merge(self.project,'one',self.dataset['measurement_signature'])
        self.assertEqual(Path(self.dataset['results_dir']),self.old_dir)
        self.assertTrue(service.results_are_current(self.dataset))
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'],3)
        self.assertEqual(self.hashes(new_dir),new_hash)

    def test_stale_missing_and_cancelled_merges_do_not_publish(self):
        before = dict(self.dataset)
        ids = [int(r['Object_ID']) for r in self.rows[:2]]
        with self.assertRaises(ValueError): merge_objects(self.project,'one',self.tile,ids,'wrong')
        with self.assertRaises(ValueError): merge_objects(self.project,'one',self.tile,[ids[0]],self.old_signature)
        with self.assertRaises(PipelineCancelled):
            merge_objects(self.project,'one',self.tile,ids,self.old_signature,cancelled=lambda:True)
        checks = []
        def cancel_copy():
            checks.append(True)
            return len(checks) > 3
        with self.assertRaises(PipelineCancelled):
            merge_objects(self.project,'one',self.tile,ids,self.old_signature,cancelled=cancel_copy)
        self.assertEqual(self.dataset,before)
        self.assertEqual([p.name for p in self.old_dir.parent.iterdir()],['Measurement_001'])
        (self.old_dir/'verification_masks/object_locations.json').unlink()
        with self.assertRaisesRegex(ValueError,'Recalculate'):
            merge_objects(self.project,'one',self.tile,ids,self.old_signature)
        self.assertEqual(self.dataset,before)

    def test_overlapping_masks_count_pixels_once_and_keep_six_predictors(self):
        labels = self.root/'labels'; labels.mkdir()
        polygons = [(8,8,32,22),(20,8,42,22)]
        lines = []
        for x0,y0,x1,y1 in polygons:
            values = [x0,y0,x1,y0,x1,y1,x0,y1]
            lines.append('0 '+' '.join(str(v/120) for v in values))
        (labels/(self.tile+'.txt')).write_text('\n'.join(lines),encoding='utf8')
        self.dataset['labels_dir'] = str(labels)
        service.extract(self.project,'one',labels_mode='annotations_only')
        fields,rows = service.read_results(self.dataset)
        self.assertEqual(len(rows),2)
        total = sum(float(r['Area']) for r in rows)
        summary = merge_objects(self.project,'one',self.tile,[int(r['Object_ID']) for r in rows],self.dataset['measurement_signature'])
        self.assertEqual(summary['objects'], 1)
        fields,rows = service.read_results(self.dataset)
        self.assertEqual(len(rows),1)
        self.assertEqual(float(rows[0]['Area']),200)
        self.assertLess(float(rows[0]['Area']),total)
        self.assertEqual(float(rows[0]['Euler_Number']),1)
        from src.desktop.object_labels import RF_PREDICTORS
        self.assertEqual(len(RF_PREDICTORS),6)
        self.assertTrue(all(np.isfinite(float(rows[0][f])) for f in RF_PREDICTORS))

    def test_page_order_exact_selection_and_final_charts(self):
        preferences = QtCore.QSettings(str(self.root/'prefs.ini'),QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project,language='en',preferences=preferences)
        self.window.objects_page.masks.select_mode('auto')
        self.window.show(); self.window.sidebar.setCurrentRow(3)
        review = self.window.segmentation_review
        until = time.monotonic()+8
        while time.monotonic() < until and (len(review._objects)!=3 or review.objects_view._pixmap_item is None):
            self.app.processEvents(); time.sleep(.01)
        self.assertEqual(len(review._objects),3)
        self.assertEqual(self.window.pages.count(), 7)
        self.assertEqual(self.window.sidebar.item(6).text(), 'SoLoImage')
        self.assertEqual(self.window.sidebar.item(3).text(), 'Objects')
        self.assertEqual(self.window.sidebar.item(4).text(), 'Results')
        self.assertEqual(self.window.object_modes.tabText(3), 'Gallery')
        self.assertEqual(self.window.object_modes.currentIndex(), 0)
        self.assertEqual(review.objects_view.original_size,(120,80))
        review.tabs.setCurrentIndex(0)
        self.app.processEvents()
        self.assertTrue(review.native_view.isVisible())
        review.tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertTrue(review.objects_view.isVisible())
        self.assertIn([review.tabs.tabText(i) for i in range(review.tabs.count())],
                      (['Source scale', 'Model grid', 'Masks', 'Compare'],
                       ['Source', 'Grid', 'Masks', 'Compare']))
        tiles = self.window.tile_tabs
        self.assertEqual([tiles.tabText(i) for i in range(tiles.count())],
                         ['Overview', 'Model grid', 'Source scale', 'Valid pixels'])
        review.tabs.setCurrentIndex(review.tabs.count() - 1)
        self.app.processEvents()
        self.assertTrue(review.native_view.isVisible())
        self.assertTrue(review.objects_view.isVisible())
        self.assertTrue(review.comparison.isAncestorOf(review.native_view))
        self.assertTrue(review.comparison.isAncestorOf(review.objects_view))
        review.tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertFalse(review.comparison.isAncestorOf(review.objects_view))
        self.assertTrue(review.objects_view.isVisible())
        for obj in review._objects[:2]:
            ys,xs=np.nonzero(obj['mask']); x,y=obj['origin']
            review._clicked(x+int(xs[0]),y+int(ys[0]))
        self.assertEqual(len(review.selected_ids()),2)
        self.assertTrue(review.merge_button.isEnabled())
        review.merge_requested.disconnect(self.window.merge_segmented_objects)
        emitted=[]; review.merge_requested.connect(lambda *args:emitted.append(args)); review.merge_button.click()
        self.assertEqual(len(emitted),1)
        self.window.sidebar.setCurrentRow(4); self.app.processEvents()
        self.assertIs(self.window.pages.currentWidget(), self.window.analytics)
        self.assertIsNotNone(self.window.analytics._plot)
        self.assertEqual(len(self.window.analytics.table.rows),3)

    def test_mask_result_keeps_the_base_frame_and_reloads_overlays(self):
        preferences = QtCore.QSettings(str(self.root/'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project, language='en', preferences=preferences)
        self.window.show()
        self.window.objects_page.masks.select_mode('auto')
        self.window.sidebar.setCurrentRow(3)
        review = self.window.segmentation_review
        image_pool().waitForDone(10000)
        self.app.processEvents()
        frame = review.objects_view._pixmap_item
        self.assertIsNotNone(frame)
        ids = [int(row['Object_ID']) for row in self.rows[:2]]
        self.window.merge_segmented_objects(self.tile, ids, self.old_signature)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline and (self.window.process is not None or len(review._objects) != 2):
            self.app.processEvents()
            time.sleep(.01)
        self.assertIsNone(self.window.process, self.window.log.toPlainText())
        self.assertIsNone(self.window._job_error, self.window.log.toPlainText())
        summary = self.window._job_result['summary']
        self.assertIs(review.objects_view._pixmap_item, frame)
        self.assertEqual(len(review._objects), 2)
        self.assertEqual(review.selected_ids(), [summary['object_id']])

    def test_ctrl_z_after_deletion_restores_the_exact_mask_and_reviewed_label(self):
        from src.desktop.qt import BINDING
        if BINDING == 'PyQt6':
            from PyQt6.QtTest import QTest
        else:
            from PySide6.QtTest import QTest

        original = exact_objects(self.dataset, self.tile, self.rows)[0]
        object_id = int(original['row']['Object_ID'])
        object_key = f'{self.tile}/{object_id}'
        service.assign_object_class(self.project, 'one', self.tile, object_id, 'fiber')
        label = service.get_object_labels(self.dataset)['labels'][object_key]

        preferences = QtCore.QSettings(str(self.root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project, language='en', preferences=preferences)
        self.window.objects_page.masks.select_mode('auto')
        self.window.sidebar.setCurrentRow(3)
        self.window.show()
        self.window.activateWindow()
        review = self.window.segmentation_review
        image_pool().waitForDone(10000)
        self.app.processEvents()
        review.select_ids([object_id])
        self.assertTrue(review.delete_button.isEnabled())

        def wait_for_worker():
            deadline = time.monotonic() + 25
            while self.window.process is not None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertIsNone(self.window.process, self.window.log.toPlainText())
            self.assertIsNone(self.window._job_error, self.window.log.toPlainText())

        review.delete_button.setFocus()
        review.delete_button.click()
        wait_for_worker()
        deleted = self.window.project.get_dataset('one')
        self.assertNotEqual(deleted['measurement_signature'], self.old_signature)
        self.assertNotIn(object_key, service.get_object_labels(deleted)['labels'])
        self.assertTrue(review.undo_button.isEnabled())
        self.assertTrue(review.isAncestorOf(self.app.focusWidget()))

        control, key_z = QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.Key.Key_Z
        tile_search = review.tiles.lineEdit()
        tile_search.setFocus()
        previous_text = tile_search.text()
        QTest.keyClicks(tile_search, ' x')
        QTest.keyClick(tile_search, key_z, control)
        self.app.processEvents()
        self.assertEqual(tile_search.text(), previous_text)
        QTest.keyClick(tile_search, key_z, control)
        self.app.processEvents()
        self.assertIsNone(self.window.process)

        review.list.setFocus()
        QTest.keyClick(review.list, key_z, control)
        wait_for_worker()
        restored = self.window.project.get_dataset('one')
        self.assertEqual(restored['measurement_signature'], self.old_signature)
        self.assertEqual(service.get_object_labels(restored)['labels'][object_key], label)
        rows = service.read_results(restored)[1]
        obj = next(obj for obj in exact_objects(restored, self.tile, rows)
                   if int(obj['row']['Object_ID']) == object_id)
        self.assertEqual(obj['origin'], original['origin'])
        np.testing.assert_array_equal(obj['mask'], original['mask'])

    def test_compact_review_keeps_labeling_and_status_inside_the_workspace(self):
        preferences = QtCore.QSettings(str(self.root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project, language='ru', preferences=preferences)
        self.window.objects_page.masks.select_mode('auto')
        self.window.sidebar.setCurrentRow(3)
        self.window.show()
        self.window.show_log.setChecked(False)
        self.window.resize(1050, 710)
        review = self.window.segmentation_review
        workspace = self.window._workspaces['segmentation']
        image_pool().waitForDone(10000)
        for _ in range(4):
            self.app.processEvents()
        self.assertTrue(review._objects)
        for control in (review.label_button, review.status):
            bounds = control.rect().translated(control.mapTo(workspace, control.rect().topLeft()))
            self.assertTrue(workspace.rect().contains(bounds), (control.text(), bounds, workspace.rect()))


if __name__=='__main__': unittest.main()
