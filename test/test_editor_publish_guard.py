"""Exercise the editor-to-measurement handoff on a disposable native tile."""
from pathlib import Path
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets, configure_font
from tools.test_workspace import TemporaryWorkspace
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import TrainingEditor, read_annotation_region
from src.desktop.training_gestures import annotation_overlay
from src.desktop.widgets import image_pool


class EditorPublishGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.addClassCleanup(cls.app.setFont, cls.app.font())
        cls.addClassCleanup(cls.app.setStyle, cls.app.style().objectName())
        configure_font()

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        # Python's cleanup must reach long paths, even when the project uses ordinary names.
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.project = Project.create(root / 'project.json')
        settings = PipelineSettings(target_size=64, overview_size=100, min_sub_object_area=1)
        self.project.settings = settings.to_dict()
        native = np.full((32, 40), 12800, np.uint16)
        SmartSlicer(settings=settings).slice((native >> 8).astype(np.uint8), native,
            np.ones(native.shape, np.uint8), 'sample', root / 'tiles')
        self.dataset = dict(id='one', name='sample', source_id='source', path=str(root / 'tiles'),
                            labels_dir=None, reviewed=True, results_current=False, settings=self.project.settings)
        self.project.datasets.append(self.dataset)
        self.project.save()

    def open_editor(self):
        editor = TrainingEditor(self.project, initial_tab='dataset')
        self.addCleanup(self.dispose_editor, editor)
        editor.open_region(*read_annotation_region(self.project, editor.targets.currentData(), 0, 0, [0, 0, 40, 32]))
        editor.show()
        self.app.processEvents()
        return editor

    def dispose_editor(self, editor):
        editor.close()
        editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(editor, QtCore.QEvent.Type.DeferredDelete)

    def confirm(self, editor, xy=2):
        ident = editor.create_contour([(xy, xy), (xy+5, xy), (xy+5, xy+5), (xy, xy+5)])
        editor.classes.setCurrentIndex(editor.classes.findData(0))
        editor.confirm_button.click()
        self.assertTrue(editor.session.objects[ident]['reviewed'])
        return ident

    def wait_for_check(self, editor):
        self.assertTrue(image_pool().waitForDone(5000))
        self.app.processEvents()
        self.assertIsNone(editor._publication_task)

    def test_only_confirmed_masks_with_a_class_on_a_native_tile_count(self):
        editor = self.open_editor()
        self.assertIn('0 of 0', editor.publication_status.text())
        self.assertIn('Create a mask', editor.publication_status.text())
        self.assertFalse(editor.publish_button.isEnabled())
        editor.create_contour([(3, 3), (8, 3), (8, 8), (3, 8)])
        editor.shape_button.click()
        self.assertFalse(editor.confirm_button.isEnabled())
        editor.classes.setCurrentIndex(editor.classes.findData(0))
        self.assertIn('0 of 1', editor.publication_status.text())
        self.assertFalse(editor.publish_button.isEnabled())
        editor.publish_annotations()
        self.assertIn('Confirm mask and class', editor.status.text())
        self.assertTrue(editor.isVisible())
        self.assertIsNone(editor.request)
        editor.confirm_button.click()
        self.assertTrue(editor.publish_button.isEnabled())
        editor.classes.setCurrentIndex(editor.classes.findData(1))
        self.assertFalse(editor.publish_button.isEnabled())
        editor.undo()
        self.assertTrue(editor.publish_button.isEnabled())
        image = editor.session.image
        editor.open_region(image, np.ones_like(image, bool), dict(source_id='source'))
        self.confirm(editor)
        self.assertFalse(editor.publish_button.isEnabled())
        self.assertIn('active native tile', editor.publication_status.text())

    def test_check_preserves_pending_proposals_and_drafts_and_only_the_worker_publishes(self):
        editor = self.open_editor()
        reviewed = self.confirm(editor)
        draft = editor.create_contour([(20, 20), (26, 20), (26, 26), (20, 26)])
        mask = np.zeros_like(editor.session.image, bool)
        mask[12:16, 12:16] = True
        editor.session.set_proposals([mask], {'profile': 'test'})
        editor._restore_proposals()
        self.assertIn('1 of 2', editor.publication_status.text())
        editor.publish_button.click()
        task = editor._publication_task
        self.assertIsNotNone(task)
        editor.publish_annotations()
        self.assertIs(editor._publication_task, task)
        editor.reject()
        self.assertTrue(editor.isVisible())
        self.wait_for_check(editor)
        self.assertFalse(editor.isVisible(), editor.status.text())
        self.assertFalse(self.dataset.get('results_dir'))
        action, parameters = editor.request
        saved = AnnotationSession.load(parameters['session_path'])
        self.assertIn(draft, saved.objects)
        np.testing.assert_array_equal(saved.pending_proposals[0]['mask'], mask)
        result = service.execute_action(self.project, dict(action=action, **parameters))
        self.assertEqual(set(result['annotation_ids']), {reviewed})
        self.assertEqual(len(service.read_results(self.dataset)[1]), 1)

    def test_touching_masks_leave_editor_open_and_allow_retry(self):
        editor = self.open_editor()
        self.confirm(editor)
        conflict = self.confirm(editor, xy=7)
        editor.publish_button.click()
        self.wait_for_check(editor)
        self.assertIn('touches or overlaps', editor.status.text())
        self.assertTrue(editor.isVisible() and editor.isEnabled())
        self.assertIsNone(editor.request)
        self.assertFalse(self.dataset.get('results_dir'))
        self.assertIn(conflict, AnnotationSession.load(editor.session.saved_path).objects)
        editor.delete_button.click()
        editor.publish_button.click()
        self.wait_for_check(editor)
        self.assertIsNotNone(editor.request, editor.status.text())
        self.assertFalse(self.dataset.get('results_dir'))

    def test_conflict_with_an_existing_measurement_preserves_its_version(self):
        first = self.open_editor()
        self.confirm(first)
        first.publish_button.click()
        self.wait_for_check(first)
        action, parameters = first.request
        service.execute_action(self.project, dict(action=action, **parameters))
        previous = self.dataset['results_dir']
        second = self.open_editor()
        # A previous mask ends at (6, 6), just outside this region.
        second.open_region(*read_annotation_region(self.project, second.targets.currentData(),
                                                   0, 0, [7, 7, 40, 32]))
        self.confirm(second, xy=0)
        second.publish_button.click()
        self.wait_for_check(second)
        self.assertIn('touches or overlaps', second.status.text())
        self.assertTrue(second.isVisible() and second.isEnabled())
        self.assertIsNone(second.request)
        self.assertEqual(self.dataset['results_dir'], previous)

    def test_replacements_show_prior_ids_and_cancel_keeps_the_saved_draft(self):
        first = self.open_editor()
        self.confirm(first)
        self.assertEqual(first.publish_button.accessibleName(), 'Publish reviewed objects (1)')
        first.publish_button.click()
        self.wait_for_check(first)
        action, parameters = first.request
        service.execute_action(self.project, dict(action=action, **parameters))
        previous = self.dataset['measurement_signature']
        second = self.open_editor()
        restored = AnnotationSession.load(parameters['session_path'])
        second.open_region(restored.image, restored.valid, restored.context, restored=restored)
        self.confirm(second, xy=15)
        self.assertEqual(second.publish_button.accessibleName(), 'Publish reviewed objects (2)')
        dialog = QtWidgets.QMessageBox
        shown = []

        def cancel(message):
            shown.append(message.informativeText())
            return dialog.StandardButton.No

        with patch.object(dialog, 'exec', cancel):
            second.publish_button.click()
            self.wait_for_check(second)
        self.assertEqual(len(shown), 1, second.status.text())
        self.assertIn('#1 → ', shown[0])
        self.assertIn('New objects', shown[0])
        self.assertTrue(second.isVisible() and second.isEnabled())
        self.assertIsNone(second.request)
        self.assertEqual(self.dataset['measurement_signature'], previous)
        self.assertEqual(len(AnnotationSession.load(second.session.saved_path).objects), 2)
        with patch.object(dialog, 'exec', return_value=dialog.StandardButton.Yes):
            second.publish_button.click()
            self.wait_for_check(second)
        self.assertIsNotNone(second.request)
        self.assertNotIn('plan', second.request[1])

    def test_disconnected_object_and_changed_pixels_are_checked_before_closing(self):
        editor = self.open_editor()
        self.confirm(editor)
        editor.session.paint([[16, 16]], 3)
        editor.confirm_button.click()
        editor.publish_button.click()
        self.wait_for_check(editor)
        self.assertIn('single connected region', editor.status.text())
        self.assertIsNone(editor.request)
        self.assertTrue(editor.isVisible())
        editor.delete_button.click()
        self.confirm(editor)
        path = Path(editor.session.context['image_path'])
        changed = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
        changed[3, 3] += 1
        path.write_bytes(cv2.imencode('.png', changed)[1].tobytes())
        editor.publish_button.click()
        self.wait_for_check(editor)
        self.assertIn('no longer matches', editor.status.text())
        self.assertIsNone(editor.request)
        self.assertTrue(editor.isVisible() and editor.isEnabled())
        self.assertFalse(self.dataset.get('results_dir'))

    def test_cyan_proposal_is_named_in_both_themes_and_all_languages(self):
        for lang, title, name in [('en', 'Mask editor', 'Temporary SAM proposal'),
                                  ('ru', 'Редактор масок', 'Временное предложение SAM'),
                                  ('he', 'עורך המסכות', 'הצעת SAM זמנית')]:
            set_language(lang)
            editor = self.open_editor()
            self.assertEqual(editor.windowTitle(), title)
            self.assertFalse(editor.proposal_legend.isVisible())
            mask = np.zeros_like(editor.session.image, bool)
            mask[3:8, 3:8] = True
            editor.session.set_proposals([mask], {'profile': 'test'})
            editor._restore_proposals()
            for background, foreground in [('#171d26', '#eef1f5'), ('#f3f5f8', '#172334')]:
                with self.subTest(lang=lang, background=background):
                    editor.setStyleSheet(f'QWidget {{background:{background};color:{foreground};}}')
                    self.app.processEvents()
                    self.assertTrue(editor.proposal_legend.isVisible())
                    self.assertIn(name, editor.proposal_legend.text())
                    self.assertIn('#00cdff', editor.proposal_legend.text())
                    layer = annotation_overlay(editor.session, editor._proposal)
                    self.assertEqual(tuple(layer[4, 4, :3]), (0, 205, 255))
                    self.assertFalse(editor.publish_button.isEnabled())
            editor.proposal_list.setCurrentIndex(-1)
            self.assertFalse(editor.proposal_legend.isVisible())
