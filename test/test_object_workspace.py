"""Cross-mode regression checks with real measured masks and the label ledger."""
import os
from pathlib import Path
import tempfile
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
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.widgets import image_pool

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


class ObjectWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        project = Project.create(root / 'project.json')
        settings = PipelineSettings(target_size=128, overview_size=200, min_sub_object_area=1)
        project.settings = settings.to_dict()
        # Two synthetic tiles with independent, overlapping ID ranges 1–12.
        pixels = np.zeros((96, 205), np.uint8)
        for x in (8, 29, 50, 71, 130, 151, 172, 193):
            for y in (10, 30, 50):
                pixels[y:y+7, x:x+8] = 205
        base = root / 'tiles'
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'sample', base)
        dataset = dict(id='one', name='sample', path=str(base), labels_dir=None, reviewed=True,
                       results_current=False, settings=project.settings)
        project.datasets.append(dataset)
        project.active_dataset_id = dataset['id']
        project.save()
        service.extract(project, dataset['id'], labels_mode='auto')
        prefs = QtCore.QSettings(str(root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        prefs.setValue('appearance/scale', '100')
        self.window = MainWindow(project, language='ru', preferences=prefs)
        self.addCleanup(self.close_window)
        self.window.resize(1050, 710)
        self.window.show()
        self.window.objects_page.masks.select_mode('auto')
        self.window.sidebar.setCurrentRow(3)
        self.review = self.window.segmentation_review
        self.dataset = self.window.selected_dataset()
        self.assertEqual(self.review.tiles.count(), 2)
        self.tiles = [Path(self.review.tiles.itemData(i)['filename']).stem for i in range(2)]
        self.review.select_tile(self.tiles[0])
        self.wait_for_masks()

    def close_window(self):
        self.window.close()
        image_pool().waitForDone(10000)
        self.app.processEvents()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.window, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def wait_for_masks(self):
        deadline = time.monotonic() + 10
        while self.review.list.count() != 12 or self.review.objects_view._pixmap_item is None:
            self.assertLess(time.monotonic(), deadline, self.review.status.text())
            QTest.qWait(10)
        QTest.qWait(30)

    def open_classes(self, *identifiers):
        self.review.select_ids(identifiers)
        self.review.label_button.click()
        QTest.qWait(30)
        self.assertEqual(self.window.sidebar.currentRow(), 3)
        self.assertEqual(self.window.object_modes.currentIndex(), 1)

    def assert_target(self, tile, ident):
        row = self.window.classifier._row
        self.assertIsNotNone(row)
        self.assertEqual((row['Tile_Name'], int(row['Object_ID'])), (tile, ident))
        self.assertEqual(self.review.selected_ids(), [ident])

    def test_class_is_saved_to_the_selected_mask_instead_of_the_first_gallery_card(self):
        csv = Path(self.dataset['last_csv'])
        before = csv.read_bytes()
        first, second = self.tiles
        self.window.object_gallery.select_object(first, 1)
        self.review.select_tile(second)
        self.wait_for_masks()
        self.open_classes(10)
        self.assert_target(second, 10)
        self.window.classifier.class_buttons['fiber'].click()
        labels = service.get_object_labels(self.dataset)['labels']
        self.assertEqual(set(labels), {f'{second}/10'})
        self.assertEqual(labels[f'{second}/10']['Manual_Class'], 'fiber')
        self.assertEqual(csv.read_bytes(), before)

    def test_manual_zoom_and_selected_mask_survive_mode_changes(self):
        viewer = self.review.objects_view
        original_scale = viewer.view.transform().m11()
        viewer.zoom(1.5)
        scale = viewer.view.transform().m11()
        self.assertGreater(scale, original_scale)
        self.review.select_ids([10])
        for index in (1, 2, 0, 2, 1, 3, 0):
            with self.subTest(index=index):
                self.window.object_modes.setCurrentIndex(index)
                QTest.qWait(25)
                self.assertEqual(viewer.isVisible(), index != 3)
                self.assertAlmostEqual(viewer.view.transform().m11(), scale)
                self.assertEqual(Path(self.review.record['filename']).stem, self.tiles[0])
                self.assertEqual(self.review.selected_ids(), [10])
                if index == 1:
                    self.assert_target(self.tiles[0], 10)

    def test_previous_and_next_stay_in_the_selected_group(self):
        self.open_classes(3, 7, 10)
        panel = self.window.classifier
        self.assert_target(self.tiles[0], 3)
        panel.class_buttons['fiber'].click()
        self.assert_target(self.tiles[0], 7)
        panel.next_button.click()
        self.assert_target(self.tiles[0], 10)
        panel.next_button.click()
        self.assert_target(self.tiles[0], 10)
        panel.previous_button.click()
        self.assert_target(self.tiles[0], 7)
        self.window.object_modes.setCurrentIndex(0)
        self.assertEqual(self.review.selected_ids(), [3, 7, 10])

    def test_filtered_gallery_reveals_the_exact_target(self):
        first, second = self.tiles
        gallery = self.window.object_gallery
        gallery.search.setText(second)
        self.window.results_table.search.setText(second)
        self.assertFalse(gallery.select_object(first, 10))
        self.open_classes(10)
        self.assert_target(first, 10)
        self.window.classifier.auto_advance.setChecked(False)
        self.window.classifier.class_buttons['fiber'].click()
        self.assertEqual(set(service.get_object_labels(self.dataset)['labels']), {f'{first}/10'})
        self.window.object_modes.setCurrentIndex(3)
        QTest.qWait(30)
        for view in (gallery, self.window.results_table):
            row = view.selected_row()
            self.assertIsNotNone(row)
            self.assertEqual((row['Tile_Name'], int(row['Object_ID'])), (first, 10))
        self.window.classifier.class_buttons['particle'].click()
        labels = service.get_object_labels(self.dataset)['labels']
        self.assertEqual(set(labels), {f'{first}/10'})
        self.assertEqual(labels[f'{first}/10']['Manual_Class'], 'particle')
        self.assertTrue(gallery.select_object(second, 10))
        self.window.object_modes.setCurrentIndex(1)
        self.wait_for_masks()
        self.assert_target(second, 10)

    def test_tile_and_stale_measurement_invalidate_the_previous_target(self):
        self.open_classes(10)
        self.assert_target(self.tiles[0], 10)
        button = self.window.classifier.class_buttons['fiber']
        self.review.select_tile(self.tiles[1])
        # The previous tile cannot remain writable while new masks load.
        self.assertFalse(button.isEnabled())
        button.click()
        self.wait_for_masks()
        if button.isEnabled():
            self.assertEqual(self.window.classifier._row['Tile_Name'], self.tiles[1])
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 0)
        self.window.object_modes.setCurrentIndex(0)
        self.open_classes(10)
        self.assert_target(self.tiles[1], 10)
        self.dataset['results_current'] = False
        self.window.refresh_results(quiet=True)
        self.app.processEvents()
        self.assertEqual(self.review.selected_ids(), [])
        self.assertIsNone(self.window.classifier._row)
        self.assertFalse(button.isEnabled())
        button.click()
        self.dataset['results_current'] = True
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 0)

    def test_all_six_class_buttons_are_visible_at_the_minimum_window_size(self):
        self.open_classes(10)
        self.assertEqual(self.window.size(), QtCore.QSize(1050, 710))
        buttons = self.window.classifier.class_buttons
        self.assertEqual(len(buttons), 6)
        for button in buttons.values():
            with self.subTest(button=button.text()):
                self.assertTrue(button.isEnabled())
                hidden = QtGui.QRegion(button.rect()).subtracted(button.visibleRegion())
                self.assertTrue(hidden.isEmpty(), (button.rect(), button.visibleRegion().boundingRect()))
                self.assertLessEqual(button.sizeHint().width(), button.width())
                self.assertLessEqual(button.sizeHint().height(), button.height())

    def test_analysis_opens_exact_object_and_preserves_filtered_table(self):
        window, tile = self.window, self.tiles[1]
        window.analytics.tabs.setCurrentIndex(1)
        window.sidebar.setCurrentRow(4)
        table = window.analytics.table
        table.search.setText(tile)
        self.assertTrue(table.select_object(tile, 10))
        window.open_analysis_object.click()
        self.wait_for_masks()
        self.assertEqual(window.sidebar.currentRow(), 3)
        self.assertEqual(window.object_modes.currentIndex(), 2)
        self.assertEqual(self.review.selected_ids(), [10])
        self.assertEqual(window.objects_page.current_row()['Tile_Name'], tile)
        self.assertTrue(window.objects_page.features.values['Area'].text())
        window.object_modes.setCurrentIndex(1)
        self.assert_target(tile, 10)
        window.sidebar.setCurrentRow(4)
        self.assertEqual(table.search.text(), tile)
        self.assertEqual(int(table.selected_row()['Object_ID']), 10)

    def test_language_change_preserves_class_target_and_layer(self):
        self.open_classes(10)
        self.review.class_colors.setChecked(True)
        self.window.classifier.auto_advance.setChecked(False)
        self.window.set_language('he', persist=False)
        self.review = self.window.segmentation_review
        self.wait_for_masks()
        self.assertTrue(self.review.class_colors.isChecked())
        self.assert_target(self.tiles[0], 10)
        self.window.classifier.class_buttons['fiber'].click()
        self.assert_target(self.tiles[0], 10)
        self.assertEqual(self.window.objects_page.current_row()['Manual_Class'], 'fiber')
        self.assertEqual(set(service.get_object_labels(self.dataset)['labels']), {f'{self.tiles[0]}/10'})

    def test_repeat_search_is_explicit_and_cancellation_preserves_measurement(self):
        signature = self.dataset['measurement_signature']
        dialog = QtWidgets.QMessageBox
        with patch.object(self.window, 'start_job') as start, patch.object(
                dialog, 'question', return_value=dialog.StandardButton.No) as question:
            self.window.detect_objects_button.click()
            start.assert_not_called()
            self.assertIn('(2)', question.call_args.args[2])
            self.assertEqual(question.call_args.args[-1], dialog.StandardButton.No)
            self.assertEqual(self.dataset['measurement_signature'], signature)
            question.return_value = dialog.StandardButton.Yes
            self.window.detect_objects_button.click()
            start.assert_called_once()
            self.assertEqual(start.call_args.args, ('extract',))

    def test_gallery_and_class_tools_fit_and_search_dock_recovers(self):
        workspace = self.window.objects_page
        workspace.settings.click()
        self.assertTrue(workspace.search_dock.isVisible())
        self.open_classes(10)
        self.assertFalse(workspace.search_dock.isVisible())
        self.assertFalse(self.window.detect_objects_button.isVisible())
        self.assertTrue(workspace.predictions.isVisible())
        self.window.object_modes.setCurrentIndex(3)
        QTest.qWait(60)
        self.assertTrue(self.window.object_gallery.isVisible())
        for button in self.window.classifier.class_buttons.values():
            self.assertTrue(QtGui.QRegion(button.rect()).subtracted(button.visibleRegion()).isEmpty())
        self.window.object_modes.setCurrentIndex(0)
        QTest.qWait(30)
        self.assertTrue(workspace.search_dock.isVisible())
        self.assertFalse(workspace.predictions.isVisible())


if __name__ == '__main__':
    unittest.main()
