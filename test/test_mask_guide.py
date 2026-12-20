"""Exercise the task guide on a synthetic region without loading a model."""
import os
from pathlib import Path
import unittest

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from tools.test_workspace import TemporaryWorkspace
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.service import add_sources
from src.desktop.training_editor import TrainingEditor, read_annotation_region


class MaskGuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        tmp = TemporaryWorkspace()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.project = Project.create(root / 'study' / 'project.json')
        tifffile.imwrite(root / 'synthetic.tif', np.zeros((100, 120), np.uint8))
        source = add_sources(self.project, [root / 'synthetic.tif'])[0]
        self.region = read_annotation_region(self.project, dict(kind='source', id=source['id']),
                                             0, 0, [0, 0, 120, 100])

    def editor(self, language='ru', *, opened=True):
        set_language(language)
        editor = TrainingEditor(self.project)
        self.addCleanup(self.dispose, editor)
        editor.resize(1050, 710)
        editor.show()
        if opened:
            editor.open_region(*self.region)
        self.app.processEvents()
        return editor

    def dispose(self, editor):
        editor.close()
        editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(editor, QtCore.QEvent.Type.DeferredDelete)

    def reveal(self, e, target):
        self.assertIs(e.guide.target, target, e.guide.hint.text())
        e.guide.show_button.click()
        self.app.processEvents()
        self.app.processEvents()
        self.assertTrue(e.guide.highlight.isVisible(), e.guide.hint.text())
        self.assertIs(e.guide.highlight.parentWidget(), target)
        self.assertFalse(target.visibleRegion().isEmpty())

    def test_region_contour_review_save_and_export_are_distinct(self):
        for language in ('ru', 'en', 'he'):
            with self.subTest(language=language):
                e = self.editor(language, opened=False)
                self.assertEqual(e.help_button.property('helpKey'), 'mask_start')
                self.assertEqual(e.guide.task.count(), 5)
                self.assertFalse(e.model_options.isVisible())
                self.assertFalse(e.classes.isVisible())
                e.region_toggle.setChecked(False)
                self.reveal(e, e.load_button)
                self.assertIsNone(e.session)
                e.open_region(*self.region)
                self.reveal(e, e.draw_button)
                self.assertFalse(e._dirty)
                e.draw_button.click()
                self.reveal(e, e.viewer.view)
                e.viewer.polygon.set_active(False)
                e.create_contour([(5, 3), (45, 3), (45, 43), (5, 43)])
                self.reveal(e, e.shape_button)
                self.assertTrue(e.classes.isVisible())
                e.classes.setCurrentIndex(1)
                self.reveal(e, e.confirm_button)
                obj = e.session.objects[e.session.selected_id]
                self.assertFalse(obj['reviewed'])
                e.confirm_button.click()
                self.reveal(e, e.save_button)
                self.assertTrue(e._dirty)
                e.save_button.click()
                self.reveal(e, e.dataset_export_button)
                self.assertEqual(e.tabs.currentIndex(), 2)
                self.assertIn(e.tabs.tabText(2), e.guide.hint.text())
                self.assertFalse(e._dirty)
                self.assertEqual(e.guide.step.text(), tr('Step {n} of 4', n=4))
                e.guide.toggle.click()
                self.assertFalse(e.guide.hint.isVisible())
                self.assertTrue(e.guide.task.isVisible())

    def test_proposal_review_is_explicit_and_reveal_never_accepts_it(self):
        e = self.editor()
        e.guide.select('sam')
        self.assertTrue(e.model_options.isVisible())
        e.sam_checkpoint.setText('synthetic-checkpoint')
        self.reveal(e, e.guide.tools['positive'])
        e.guide.tools['positive'].click()
        self.assertTrue(e.sam_panel.isVisible())
        self.assertFalse(e.proposal_actions.isVisible())
        proposal = np.zeros((100, 120), bool)
        proposal[15:25, 10:35] = True
        e.session.set_proposals([proposal], dict(origin='model', profile='fixture', reviewed=False))
        e._restore_proposals()
        e.sam_mask_visibility.click()
        self.reveal(e, e.sam_mask_visibility)
        self.assertTrue(e.sam_mask_visibility.isChecked())
        e.sam_mask_visibility.click()
        e.tabs.setCurrentIndex(2)
        self.reveal(e, e.accept_button)
        self.assertFalse(e.session.objects)
        self.assertEqual(len(e.session.pending_proposals), 1)
        e.accept_button.click()
        self.assertEqual(len(e.session.objects), 1)
        self.assertFalse(e.session.objects[e.session.selected_id]['shape_reviewed'])
        self.reveal(e, e.shape_button)
        e.shape_button.click()
        self.assertFalse(e.session.objects[e.session.selected_id]['reviewed'])
        self.reveal(e, e.classes)

    def test_correction_and_automatic_guidance_preserve_existing_objects(self):
        e = self.editor()
        e.new_button.click()
        self.reveal(e, e.guide.tools['paint'])
        e.gestures._apply_stroke('paint', [(10, 10)], 7, 20)
        self.reveal(e, e.shape_button)
        e.guide.select('correct')
        self.reveal(e, e.guide.tools['paint'])
        e.gestures._apply_stroke('erase', [(10, 10)], 3, 20)
        self.reveal(e, e.shape_button)
        before = e.session.objects[e.session.selected_id]['mask'].copy()
        e.guide.select('auto')
        self.assertTrue(e.model_options.isVisible())
        self.reveal(e, e.sam_mode if e.sam_mode.count() > 1 else e.sam_profile)
        self.assertIsNone(e._job)
        np.testing.assert_array_equal(e.session.objects[e.session.selected_id]['mask'], before)
        self.assertFalse(e.ambiguous.isVisible())
        e.extra_toggle.click()
        self.assertTrue(e.ambiguous.isVisible())
        self.assertTrue(e.comparison_key.isVisible())
