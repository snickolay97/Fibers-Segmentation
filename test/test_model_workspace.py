"""Exercise the task boundaries of the Models page on temporary projects."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.pixel_segmentation_ui import PixelSegmentationDialog
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.widgets import image_pool
from test_instance_reports import _pair


class ModelWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = Project.create(self.root / 'project.json')

    def show(self):
        prefs = QtCore.QSettings(str(self.root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.window = MainWindow(self.project, language='ru', preferences=prefs)
        self.addCleanup(self.close)
        self.window.resize(1050, 710)
        self.window.show()
        self.window.sidebar.setCurrentRow(5)
        self.app.processEvents()
        return self.window.model_evaluation.workspace

    def close(self):
        self.window.close()
        image_pool().waitForDone(5000)
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def write_report(self, backend, size=1024, empty=False):
        result, metrics = _pair()
        result.update(backend=backend, size=size)
        metrics['fixture_only'] = True
        if empty:
            metrics['model']['matched'].update(count=0, dice=None, iou=None, boundary_f1=None)
            metrics['model'].update(tp=0, fn=3, f1=0, mask_ap=0, ap50=0, ap75=0)
            result['mask_ap'] = 0
        path = self.root / backend
        path.mkdir()
        for name, data in (('result', result), ('metrics', metrics)):
            (path / (name + '.json')).write_text(json.dumps(data), encoding='utf-8')
        return path

    def test_comparison_rejects_incompatible_runs_and_preserves_rows_on_language_change(self):
        ws = self.show()
        page = self.window.model_evaluation
        page.model_checks['forest'].click()
        page.seed.setValue(17)
        ws.select('instances')
        panel = ws.instances
        first = self.write_report('yolo_seg')
        self.assertTrue(panel.add_report(first / 'metrics.json'))
        self.assertFalse(panel.add_report(first / 'result.json'))
        self.assertIn('уже добавлен', panel.message.text())
        self.assertTrue(panel.add_report(self.write_report('mask_rcnn', empty=True)))
        self.assertFalse(panel.add_report(self.write_report('mask2former', size=512)))
        self.assertIn('размер сетки', panel.message.text())
        self.assertEqual(panel.table.rowCount(), 2)
        self.assertEqual(panel.table.item(1, 2).text(), '0.0000')
        self.assertEqual(panel.table.item(1, 6).text(), '—')
        self.assertIn('Пропущено: 3', panel.detail.text())
        self.assertIn('—', panel.detail.text())
        panel.table.selectRow(0)
        self.assertIn('Пропущено: 1', panel.detail.text())
        self.assertIn('0.6600', panel.detail.text())
        self.window.set_language('en', persist=False)
        page = self.window.model_evaluation
        self.assertEqual(page.selected_models(), ['tree'])
        self.assertEqual(page.seed.value(), 17)
        self.assertEqual(page.workspace.task, 'instances')
        panel = page.workspace.instances
        self.assertIn('Synthetic data', panel.context.text())
        self.assertEqual(panel.table.rowCount(), 2)
        panel.table.selectRow(1)
        panel.remove.click()
        self.assertEqual([row.backend for row in panel.reports], ['yolo_seg'])
        other = Project.create(self.root / 'second' / 'project.json')
        page.workspace.refresh(other)
        self.assertEqual(panel.table.rowCount(), 0)
        self.assertFalse(panel.clear_button.isEnabled())
        self.assertFalse(panel.detail.text())

    def test_sam_opens_training_panel_and_does_not_start_a_job(self):
        ws = self.show()
        ws.select('sam')
        self.assertFalse(any(w.isVisible() for w in self.window._dataset_heading))
        with patch.object(self.window, '_run_training_editor') as run:
            ws.sam_training.click()
        editor = run.call_args.args[0]
        try:
            editor.show()
            self.app.processEvents()
            self.assertTrue(editor.training_panel.isVisible())
            self.assertIsNone(self.window.process)
        finally:
            editor.close()
            editor.deleteLater()

    def test_prediction_target_is_the_selected_tile_and_survives_task_changes(self):
        settings = PipelineSettings(target_size=128, overview_size=200, min_sub_object_area=1)
        pixels = np.zeros((96, 205), np.uint8)
        for x in (8, 29, 130, 155):
            pixels[10:18, x:x+8] = 120
            pixels[40:48, x:x+8] = 210
        path = self.root / 'tiles'
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'sample', path)
        self.project.settings = settings.to_dict()
        self.project.datasets.append(dict(id='one', name='sample', path=str(path), labels_dir=None,
                                          reviewed=True, results_current=False, settings=self.project.settings))
        self.project.active_dataset_id = 'one'
        self.project.save()
        service.extract(self.project, 'one', labels_mode='auto')
        ws = self.show()
        ws.select('pixels')
        self.assertTrue(all(w.isVisible() for w in self.window._dataset_heading))
        self.assertGreater(ws.pixel_tile.count(), 1)
        target = ws.pixel_tile.itemData(1)
        ws.pixel_tile.setCurrentIndex(1)
        ws.pixel_tile.activated.emit(1)
        ws.select('classes')
        ws.select('pixels')
        self.assertEqual(ws.pixel_tile.currentData(), target)
        self.assertEqual(self.window.segmentation_review.record['id'], target)
        visited = []

        def inspect(dialog):
            visited.append(dialog.tabs.currentIndex())
            return QtWidgets.QDialog.DialogCode.Rejected

        with patch.object(PixelSegmentationDialog, 'exec', inspect):
            ws.pixel_apply.click()
            ws.pixel_train.click()
        self.assertEqual(visited, [1, 0])
