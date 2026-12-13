"""Cover native tile identity and the two pixel model entry points."""
import json
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.pixel_segmentation_ui import PixelSegmentationDialog
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class PixelModelActionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = Project.create(self.root / 'project.json')
        self.dataset = dict(id='first', name='Calibration', path=str(self.root / 'tiles'),
                            labels_dir=None, reviewed=True, results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.datasets.append(dict(id='last', name='Other', results_current=False))
        self.tile = dict(id=7, native_filename='native.png', valid_mask='valid.png',
                         transform=dict(native_crop_shape=[20, 40]))

    def dialog(self, record, **options):
        dialog = PixelSegmentationDialog(self.project, self.dataset, record, **options)
        self.addCleanup(self.dispose, dialog)
        dialog.show()
        self.app.processEvents()
        return dialog

    def dispose(self, dialog):
        dialog.close()
        dialog.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(dialog, QtCore.QEvent.Type.DeferredDelete)

    def test_train_then_apply_uses_the_selected_dataset_and_tile(self):
        settings = PipelineSettings(target_size=128, overview_size=200, min_sub_object_area=1)
        self.project.settings = self.dataset['settings'] = settings.to_dict()
        pixels = np.zeros((96, 205), np.uint8)
        for x in (8, 29, 130, 155):
            pixels[10:18, x:x+8] = 120
            pixels[40:48, x:x+8] = 210
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'sample', Path(self.dataset['path']))
        self.project.active_dataset_id = self.dataset['id']
        self.project.save()
        service.extract(self.project, self.dataset['id'], labels_mode='auto')
        first, second = service.tile_records(self.dataset)
        for ident, target in [(1, 'particle'), (2, 'fiber')]:
            service.assign_object_class(self.project, 'first', Path(first['filename']).stem, ident, target)
        train = self.dialog(first)
        self.assertEqual(train.tabs.currentIndex(), 0)
        train.trees.setValue(3)
        train.train.click()
        action, options = train.request
        self.assertEqual(action, 'train_pixel_segmentation')
        self.assertEqual(options['dataset_ids'], ['first'])
        model = service.execute_action(self.project, dict(action=action, **options))

        # The inference target has no dependency on training dataset checkboxes.
        apply = self.dialog(second, initial_tab='apply')
        self.assertEqual(apply.tabs.currentIndex(), 1)
        self.assertTrue(apply.apply_button.isEnabled())
        apply.apply_button.click()
        action, options = apply.request
        self.assertEqual(action, 'apply_pixel_segmentation')
        self.assertEqual(options, dict(dataset_id='first', tile_id=second['id'], model_path=model['path']))
        result = service.execute_action(self.project, dict(action=action, **options))
        metadata = json.loads(Path(result['metadata']).read_text(encoding='utf8'))
        self.assertEqual(metadata['tile']['tile_id'], second['id'])

    def test_missing_model_and_tile_have_separate_localized_explanations(self):
        for language, missing_model, missing_tile in (
                ('en', 'No saved pixel model', 'Objects'),
                ('ru', 'нет сохранённой модели', 'Объекты'),
                ('he', 'אין מודל פיקסלים שמור', 'עצמים')):
            with self.subTest(language=language):
                set_language(language)
                dialog = self.dialog(None, initial_tab='apply')
                text = ' '.join(label.text() for label in dialog.tabs.currentWidget().findChildren(
                    QtWidgets.QLabel) if label.isVisible())
                self.assertIn(missing_model, text)
                self.assertIn(missing_tile, text)
                self.assertFalse(dialog.apply_button.isEnabled())
                dialog.apply_button.click()
                self.assertIsNone(dialog.request)

    def test_cannot_apply_an_incomplete_model_or_use_an_ineligible_tile(self):
        folder = self.root / 'pixel_segmentation' / 'Model_001'
        folder.mkdir(parents=True)
        (folder / 'model.joblib').touch()
        dialog = self.dialog(self.tile, initial_tab='apply')
        self.assertFalse(dialog.apply_button.isEnabled())
        (folder / 'metadata.json').touch()
        for tile in (None, dict(self.tile, excluded=True), dict(self.tile, valid_mask=None),
                     dict(self.tile, native_filename=None), dict(self.tile, transform={}),
                     dict(self.tile, transform=dict(native_crop_shape=[8000, 8000]))):
            with self.subTest(tile=tile):
                dialog = self.dialog(tile, initial_tab='apply')
                self.assertEqual(dialog.model.count(), 1)
                self.assertFalse(dialog.apply_button.isEnabled())
                dialog.apply_button.click()
                self.assertIsNone(dialog.request)


if __name__ == '__main__':
    unittest.main()
