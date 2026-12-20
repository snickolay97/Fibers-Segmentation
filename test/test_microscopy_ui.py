import csv
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import tifffile

from tools.test_workspace import TemporaryWorkspace
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import QtWidgets
from src.desktop.sam_backend import SamRequest, SamResult
from src.desktop.service import add_sources
from src.desktop.training_editor import TrainingEditor, read_annotation_region
from src.desktop.training_navigation import restored_region


class MicroscopyEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.project = Project.create(self.folder / 'study' / 'project.json')
        self.pixels = (700 + np.arange(20 * 30, dtype=np.uint16)).reshape(20, 30)
        source_path = self.folder / 'field.ome.tif'
        tifffile.imwrite(source_path, self.pixels, ome=True, photometric='minisblack',
                         metadata={'axes': 'YX', 'PhysicalSizeX': 0.3, 'PhysicalSizeY': 0.5})
        self.source = add_sources(self.project, [source_path])[0]
        self.target = {'kind': 'source', 'id': self.source['id']}

    def editor(self, microscopy=True):
        editor = TrainingEditor(self.project, microscopy=microscopy, source_id=self.source['id'])
        self.addCleanup(editor.deleteLater)
        editor.open_region(*read_annotation_region(self.project, self.target, 0, 0, [0, 0, 30, 20], microscopy=microscopy))
        return editor

    def test_microscopy_uses_source_pixels_and_opt_in_contrast(self):
        dialog = self.editor()
        self.assertEqual(dialog.targets.currentData(), self.target)
        self.assertTrue(dialog.microscopy_contrast.isChecked())
        self.assertIn('model_input_normalization', dialog._annotation_sam_context())
        np.testing.assert_array_equal(dialog.session.image, self.pixels)
        self.assertGreater(dialog.viewer._base_image.pixelColor(29, 19).red(), 200)
        dialog.microscopy_contrast.setChecked(False)
        self.assertNotIn('model_input_normalization', dialog._annotation_sam_context())
        self.assertLess(dialog.viewer._base_image.pixelColor(29, 19).red(), 6)
        self.assertFalse(self.editor(microscopy=False)._annotation_sam_context().get('model_input_normalization'))

    def test_import_review_and_export_two_adjacent_instances_from_an_original_source(self):
        dialog = self.editor()
        labels = np.zeros(self.pixels.shape, dtype=np.uint32)
        labels[4:10, 9:13] = 21
        labels[4:10, 13:18] = 42
        input_path = self.folder / 'cells.tif'
        tifffile.imwrite(input_path, labels)
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(input_path), '')):
            dialog.microscopy_import.click()
        self.assertEqual(len(dialog.session.objects), 2)
        self.assertFalse(any(obj['shape_reviewed'] for obj in dialog.session.objects.values()))
        self.assertFalse(dialog.microscopy_export.isEnabled())
        for identity in dialog.session.objects:
            dialog.session.select(identity)
            dialog._confirm_shape()
        dialog.microscopy_kind.setCurrentIndex(dialog.microscopy_kind.findData('cell'))
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.folder)):
            dialog.microscopy_export.click()
        bundle, = self.folder.glob('Microscopy_*')
        outputs = {value.suffix for value in bundle.iterdir()}
        self.assertTrue({'.json', '.csv', '.tif'}.issubset(outputs))
        self.assertTrue(all(obj['class_id'] is None for obj in dialog.session.objects.values()))
        self.assertTrue(any(np.array_equal(tifffile.imread(path) > 0, labels > 0) for path in bundle.glob('*.tif')))
        with (bundle / 'objects.csv').open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([row['object_kind'] for row in rows], ['cell', 'cell'])
        np.testing.assert_allclose([float(row['area_um2']) for row in rows], [3.6, 4.5])

    def test_completed_ais_result_uses_the_selected_contrast_and_accepts_in_one_edit(self):
        dialog = self.editor()
        dialog.sam_mode.addItem('AIS', 'ais')
        dialog.sam_mode.setCurrentIndex(dialog.sam_mode.findData('ais'))
        model = SimpleNamespace(identity=lambda: {'backend': 'micro_sam', 'profile': 'vit_b_lm'})
        request = SamRequest(dialog.session.image, dialog.session.valid, dialog._annotation_sam_context(), mode='ais')
        mask_a = np.zeros(self.pixels.shape, dtype=bool)
        mask_b = mask_a.copy()
        mask_a[4:10, 9:13] = True
        mask_b[4:10, 13:18] = True
        metadata = {'backend': 'micro_sam', 'profile': 'vit_b_lm', 'mode': 'ais'}
        key = request.key(model)
        result = SamResult.from_arrays(key, request, [mask_a, mask_b], [.8, .9], metadata)
        dialog._attempt = dict(request_id='test-ais', request_key=key, mode='ais', parameters={}, provenance=metadata)
        dialog.session.record_attempt(**dialog._attempt, status='started')
        dialog._job = SimpleNamespace(poll=lambda: result)
        dialog._job_generation = dialog._token
        with patch.object(dialog, '_sam_model', return_value=model):
            dialog._poll_sam()
        self.assertTrue(dialog.microscopy_accept.isEnabled(), dialog.status.text())
        dialog.microscopy_accept.click()
        self.assertEqual(len(dialog.session.objects), 2, dialog.status.text())
        self.assertFalse(any(obj['shape_reviewed'] for obj in dialog.session.objects.values()))
        dialog.undo()
        self.assertFalse(dialog.session.objects)
        self.assertEqual(len(dialog.session.pending_proposals), 2)

    def test_changing_region_controls_does_not_confirm_the_old_mask(self):
        dialog = self.editor()
        mask = np.zeros(self.pixels.shape, dtype=bool)
        mask[4:10, 9:13] = True
        identity = dialog.session.create_object(mask)
        dialog.region_fields[0].setValue(1)
        dialog._confirm_shape()
        self.assertFalse(dialog.session.objects[identity]['shape_reviewed'])
        self.assertIn('Apply the selected image region', dialog.status.text())

    def test_reviewed_empty_field_exports_zero_objects(self):
        dialog = self.editor()
        self.assertFalse(dialog.microscopy_export.isEnabled())
        dialog.shape_complete.setChecked(True)
        self.assertTrue(dialog.microscopy_export.isEnabled())
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.folder)):
            dialog.microscopy_export.click()
        bundle, = self.folder.glob('Microscopy_*')
        with (bundle / 'objects.csv').open(encoding='utf-8-sig', newline='') as stream:
            self.assertEqual(list(csv.DictReader(stream)), [])
        self.assertFalse(tifffile.imread(bundle / 'instances.tif').any())
        self.assertTrue(tifffile.imread(bundle / 'known.tif').all())

    def test_two_editor_modes_restore_separate_drafts_on_the_same_tiff_region(self):
        standard = self.editor(microscopy=False)
        cell_editor = self.editor()
        fiber = np.zeros(self.pixels.shape, dtype=bool)
        nucleus = fiber.copy()
        fiber[4:10, 9] = True
        nucleus[6:13, 16:22] = True
        fiber_id = standard.session.create_object(mask=fiber)
        cell_id = cell_editor.session.create_object(mask=nucleus)
        fiber_draft = standard.save_annotations()
        cell_draft = cell_editor.save_annotations()
        self.assertEqual(fiber_draft.parent.name, 'Training')
        self.assertEqual(cell_draft.parent.name, 'Microscopy')
        for microscopy, identity, expected in ((False, fiber_id, fiber), (True, cell_id, nucleus)):
            acquisition = read_annotation_region(self.project, self.target, 0, 0, [0, 0, 30, 20], microscopy=microscopy)
            _, _, _, restored = restored_region(self.project, *acquisition)
            self.assertEqual(list(restored.objects), [identity])
            np.testing.assert_array_equal(restored.objects[identity]['mask'], expected)
        with self.assertRaisesRegex(ValueError, 'editor mode'):
            standard.reopen_annotations(cell_draft)
        with self.assertRaisesRegex(ValueError, 'editor mode'):
            cell_editor.reopen_annotations(fiber_draft)
