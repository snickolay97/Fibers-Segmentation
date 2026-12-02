"""Native annotation workflows through the editor's public actions."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.desktop.qt import QtCore, QtWidgets
from src.desktop.project import Project
from src.desktop.service import add_sources
from src.desktop.training_editor import TrainingEditor, read_annotation_region


class TrainingEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self._existing_windows = set(self.app.topLevelWidgets())

    def tearDown(self):
        # close() hides a dialog; destroy this test's widgets while Qt is alive.
        for widget in list(self.app.topLevelWidgets()):
            if isinstance(widget, TrainingEditor) and widget not in self._existing_windows:
                widget.close()
                widget.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(widget, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_single_tile_check_matches_full_list_including_exclusions(self):
        from src.desktop.service import tile_records
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'excluded_tiles').mkdir()
            (root / 'first.png').touch()
            (root / 'excluded_tiles' / 'second.png').touch()
            dataset = dict(path=folder)
            manifest = dict(tiles=[dict(id=1, filename='first.png'), dict(id=2, filename='second.png')])
            records = tile_records(dataset, manifest=manifest)
            self.assertEqual([record['excluded'] for record in records], [False, True])
            self.assertEqual(tile_records(dataset, filename='second.png', manifest=manifest), records[1:])
            self.assertEqual(tile_records(dataset, filename='missing.png', manifest=manifest), [])

    def test_dataset_button_saves_dirty_region_and_exports_confirmed_mask(self):
        import json
        from unittest.mock import patch
        from PyQt6.QtTest import QTest

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            img = np.full((32, 40), 512, np.uint16)
            tifffile.imwrite(root / 'tile.tif', img)
            project = Project.create(root / 'Study' / 'project.json')
            source = add_sources(project, [root / 'tile.tif'])[0]
            region = read_annotation_region(project, dict(kind='source', id=source['id']), 0, 0, [0, 0, 40, 32])
            editor = TrainingEditor(project)
            editor.open_region(*region)
            ident = editor.create_contour([(5, 5), (20, 5), (20, 17), (5, 17)])
            editor.session.set_class(0)
            editor.confirm_object()
            editor.complete.setChecked(True)
            expected_area = int(editor.session.objects[ident]['mask'].sum())
            with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(root)):
                editor.dataset_export_button.click()
            self.assertFalse(editor.dataset_export_button.isEnabled())
            timer = QtCore.QElapsedTimer()
            timer.start()
            while editor._export_task is not None and timer.elapsed() < 15000:
                QTest.qWait(10)
            self.assertIsNone(editor._export_task, editor.status.text())
            self.assertTrue(editor.dataset_export_button.isEnabled())
            self.assertTrue(editor.export_progress.isHidden())
            result = root / 'Training_dataset_001' / 'coco' / 'instances.json'
            self.assertTrue(result.is_file(), editor.status.text())
            coco = json.loads(result.read_text(encoding='utf-8'))
            self.assertEqual([obj['area'] for obj in coco['annotations']], [expected_area])
            editor.close()

    def test_source_can_be_annotated_without_yolo_or_measurements_and_reopened(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pixels = np.arange(48 * 64, dtype=np.uint16).reshape(48, 64)
            tifffile.imwrite(root / 'sample.tif', pixels)
            project = Project.create(root / 'Study' / 'project.json')
            source = add_sources(project, [root / 'sample.tif'])[0]
            image, valid, context = read_annotation_region(project, dict(kind='source', id=source['id']),
                                                           0, 0, [10, 8, 42, 40])
            editor = TrainingEditor(project)
            editor.open_region(image, valid, context)
            ident = editor.create_contour([(2, 2), (20, 2), (20, 20), (2, 20)])
            editor.session.paint([(10, 10)], 5, erase=True)
            editor.session.paint([(28, 28)], 3, target='ignore')
            editor.session.set_class(0)
            editor.confirm_object()
            saved = editor.save_annotations()
            expected = editor.session.objects[ident]['mask'].copy()
            editor.reopen_annotations(saved)
            self.assertEqual([field.value() for field in editor.region_fields],[10,8,32,32])
            np.testing.assert_array_equal(editor.session.objects[ident]['mask'], expected)
            self.assertFalse(expected[10, 10], 'An erased hole must survive reopening')
            self.assertTrue(editor.session.ignore[28, 28])
            np.testing.assert_array_equal(image, pixels[8:40, 10:42])
            np.testing.assert_array_equal(tifffile.imread(source['path']), pixels)
            self.assertEqual(project.datasets, [])
            editor.close()

    def test_scene_coordinates_follow_zoom_and_native_crop(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Project.create(Path(folder) / 'project.json')
            editor = TrainingEditor(project)
            editor.open_region(np.zeros((60, 80), np.uint16), np.ones((60, 80), bool),
                               dict(source_id='example', channel=0, plane=2, bounds=[100, 200, 180, 260]))
            editor.resize(1200, 800)
            editor.show()
            self.app.processEvents()
            editor.viewer.view.scale(2.5, 2.5)
            scene_point = QtCore.QPointF(17.5, 23.5)
            viewport = editor.viewer.view.mapFromScene(scene_point)
            x, y = editor.native_point(viewport)
            self.assertLessEqual(abs(x - 17), 1)
            self.assertLessEqual(abs(y - 23), 1)
            self.assertEqual(editor.source_point((17, 23)), (117, 223))
            editor.close()

    def test_small_request_does_not_decode_an_entire_large_compressed_tiff(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/'large_compressed.tif'
            tifffile.imwrite(source,np.zeros((8193,8193),np.uint8),compression='deflate')
            project=Project.create(root/'Study'/'project.json')
            item=add_sources(project,[source])[0]
            with self.assertRaisesRegex(ValueError,'64 MiB'):
                read_annotation_region(project,dict(kind='source',id=item['id']),0,0,[0,0,32,32])

    def test_native_tile_displays_its_recorded_source_channel_and_plane(self):
        from src.app_settings import PipelineSettings
        from src.block2_slicer import SmartSlicer
        from src.desktop.service import tile_records
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            project=Project.create(root/'project.json')
            settings=PipelineSettings(target_size=64,channel=2,plane=3)
            image=np.full((30,40),100,np.uint8)
            SmartSlicer(settings=settings).slice(image,image,np.zeros_like(image),'sample',root/'dataset')
            dataset=dict(id='native',name='sample',path=str(root/'dataset'),settings=settings.to_dict())
            project.datasets.append(dataset)
            record=tile_records(dataset)[0]
            editor=TrainingEditor(project,dataset,record)
            self.assertEqual(editor.channel.value(),2)
            self.assertEqual(editor.plane.value(),3)
            self.assertFalse(editor.channel.isEnabled())
            self.assertFalse(editor.plane.isEnabled())
            editor.close()

    def test_brush_action_on_zoomed_native_grid_supports_undo_redo(self):
        from PyQt6.QtTest import QTest
        with tempfile.TemporaryDirectory() as folder:
            project = Project.create(Path(folder) / 'project.json')
            editor = TrainingEditor(project)
            valid = np.ones((60, 80), bool)
            valid[:, 40:] = False
            editor.open_region(np.zeros((60, 80), np.uint16), valid, dict(source_id='sample'))
            editor.resize(1200, 850); editor.show(); self.app.processEvents()
            editor.new_object()
            editor.brush.setValue(2)
            editor.viewer.view.scale(2, 2)
            point = editor.viewer.view.mapFromScene(QtCore.QPointF(25.5, 25.5))
            QTest.mouseClick(editor.viewer.view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
            mask = editor.session.objects[editor.session.selected_id]['mask']
            self.assertTrue(mask[25, 25], 'A brush click must paint at the selected native pixel')
            ident = editor.session.selected_id
            editor.undo()
            self.assertFalse(editor.session.objects[ident]['mask'].any())
            editor.redo()
            self.assertTrue(editor.session.objects[ident]['mask'][25,25])
            self.assertFalse(editor.session.objects[ident]['mask'][:,40:].any())
            editor.close()

    def test_reopened_proposal_can_be_refined_undone_and_accepted_only_as_draft(self):
        from PyQt6.QtTest import QTest
        with tempfile.TemporaryDirectory() as folder:
            project = Project.create(Path(folder) / 'project.json')
            editor = TrainingEditor(project)
            editor.open_region(np.zeros((60,80),np.uint16), np.ones((60,80),bool), dict(source_id='example'))
            proposal = np.zeros((60,80),bool); proposal[10:40,10:40] = True
            editor.session.set_proposals([proposal], dict(origin='model', profile='fixture', reviewed=False))
            saved=editor.save_annotations()
            editor.reopen_annotations(saved)
            editor.resize(1200,850); editor.show(); self.app.processEvents()
            editor.tools.setCurrentIndex(editor.tools.findData('erase'))
            point=editor.viewer.view.mapFromScene(QtCore.QPointF(25.5,25.5))
            QTest.mouseClick(editor.viewer.view.viewport(),QtCore.Qt.MouseButton.LeftButton,pos=point)
            self.assertFalse(editor.session.pending_proposals[0]['mask'][25,25])
            editor.undo()
            self.assertTrue(editor.session.pending_proposals[0]['mask'][25,25])
            editor.redo()
            editor.accept_proposal()
            obj=next(iter(editor.session.objects.values()))
            self.assertFalse(obj['mask'][25,25])
            self.assertFalse(obj['reviewed'])
            self.assertIsNone(obj['class_id'])
            self.assertTrue(obj['provenance']['manually_modified'])
            self.assertEqual(editor.session.pending_proposals,[])
            editor.close()

    def test_model_change_keeps_saved_proposals_visible_and_new_brush_targets_new_object(self):
        from PyQt6.QtTest import QTest
        with tempfile.TemporaryDirectory() as folder:
            project=Project.create(Path(folder)/'project.json')
            editor=TrainingEditor(project)
            editor.open_region(np.zeros((60,80),np.uint8),np.ones((60,80),bool),dict(source_id='example'))
            proposal=np.zeros((60,80),bool);proposal[10:20,10:20]=True
            editor.session.set_proposals([proposal],dict(profile='vit_b',origin='model'))
            path=editor.save_annotations();editor.reopen_annotations(path)
            editor.sam_profile.setCurrentIndex(2)
            self.assertEqual(editor.proposal_list.count(),1)
            editor.resize(1200,850);editor.show();self.app.processEvents()
            editor.new_object()
            point=editor.viewer.view.mapFromScene(QtCore.QPointF(40.5,40.5))
            QTest.mouseClick(editor.viewer.view.viewport(),QtCore.Qt.MouseButton.LeftButton,pos=point)
            self.assertTrue(editor.session.objects[editor.session.selected_id]['mask'][40,40])
            np.testing.assert_array_equal(editor.session.pending_proposals[0]['mask'],proposal)
            editor.close()


if __name__ == '__main__':
    unittest.main()
