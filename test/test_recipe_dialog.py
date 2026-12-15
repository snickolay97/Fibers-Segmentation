"""Offscreen recipe recording, controls, selected rows and explicit review."""
import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import recipe_dialog as ui, recipe_text
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.qt import QtCore, QtWidgets as Q
from src.desktop.recipe_format import read_recipe
from test.test_recipes import RecipeFixture


class RecipeDialogTests(RecipeFixture):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        super().setUp()
        self.addCleanup(self.app.processEvents)
        self.addCleanup(QtCore.QCoreApplication.sendPostedEvents, None, QtCore.QEvent.Type.DeferredDelete)
        self.addCleanup(set_language, get_language())
        set_language('ru')
        self.dialog = ui.RecipeDialog(None, self.project, channel=1)
        self.addCleanup(self.dialog.deleteLater)
        self.addCleanup(self.dialog.close)
        warning = patch.object(ui, '_warning')
        self.warning = warning.start()
        self.addCleanup(warning.stop)

    def _record(self):
        path = self.root / 'recipe.json'
        with patch.object(Q.QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
            ui.save_classic_recipe(self.dialog, 'ru', dict(self.recipe.params), 1, 0, self.recipe.bounds)
        self.assertEqual(read_recipe(path), self.recipe)
        with patch.object(Q.QFileDialog, 'getOpenFileName', return_value=(str(path), '')):
            self.dialog._load()
        self.assertEqual(self.dialog._recipe(), self.recipe)

    def test_record_check_approve_skip_stop_and_resume(self):
        self._record()
        d = self.dialog
        d.inspect.click()
        self.warning.assert_not_called()
        self.assertTrue(d.run.isEnabled())
        self.assertIn('Канал', d.table.item(3, 1).text())
        folder = patch.object(Q.QFileDialog, 'getExistingDirectory', return_value=str(self.out))
        with folder, patch.object(d, '_review', side_effect=[[2], False, None]):
            d.run.click()
        self.assertEqual([r['status'] for r in d.results], ['saved', 'skipped', 'stopped', 'unavailable'])
        with patch.object(Q.QFileDialog, 'getExistingDirectory', return_value=str(self.out)), patch.object(
                d, '_review', side_effect=[[1], [2]]):
            d.run.click()
        self.assertEqual([r['status'] for r in d.results], ['reused', 'saved', 'saved', 'unavailable'])
        self.assertEqual(len(list(self.out.iterdir())), 3)
        path = self.root / 'report.json'
        with patch.object(Q.QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
            d.report.click()
        self.assertEqual(json.loads(path.read_bytes())['files'][0]['result'], 'Recipe_001')
        d.classic.set_parameters(dict(filter='median'))
        self.assertFalse(d.run.isEnabled())
        self.assertEqual(d._recipe().params['filter'], 'median')
        d.switches['filter'].setChecked(False)
        self.assertEqual(d._recipe().params['filter'], 'none')
        d.review.setChecked(False)
        self.assertFalse(d._recipe().review)
        self.warning.assert_not_called()

    def test_no_review_and_partial_file_selection(self):
        d = self.dialog
        d.review.setChecked(False)
        for row in (0, 1):
            d.table.item(row, 0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        d.inspect.click()
        with patch.object(Q.QFileDialog, 'getExistingDirectory', return_value=str(self.out)), patch.object(
                d, '_review') as review:
            d.run.click()
        review.assert_not_called()
        self.assertEqual([r['status'] for r in d.results], ['ready', 'ready', 'saved', 'unavailable'])
        self.assertEqual(len(list(self.out.iterdir())), 1)

    def test_classic_preview_replays_the_same_roi_pixels(self):
        import numpy as np
        from src.desktop.classic_dialog import ClassicDialog
        from src.desktop.classic_io import load_source

        data = load_source(self.project.sources[0], 1, 0, project=self.project)
        classic = ClassicDialog(**data)
        self.addCleanup(classic.deleteLater)
        classic.region.set_box(self.recipe.bounds)
        classic.controls.set_parameters(dict(method='manual', low=120, filter='gaussian'))
        classic.calculate.click()
        self.assertTrue(classic.record.isEnabled())
        path = self.root / 'classic.json'
        with patch.object(Q.QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
            classic.record.click()
        recipe = read_recipe(path)
        self.assertEqual(recipe.bounds, self.recipe.bounds)
        draft = self._prepare(self._check(recipe))
        np.testing.assert_array_equal(draft.labels, classic.result_layers.labels[3:12, 4:15])
        self.assertGreater(draft.labels.max(), 0)

    def test_review_identifies_mask_and_explicitly_checks_approved_ids(self):
        draft = self._prepare(self._check())
        dialog = ui.ReviewDialog(self.dialog, draft)
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(dialog.submit.isEnabled())
        dialog._locate(5, 5)
        self.assertEqual(dialog.items.currentRow(), 1)
        self.assertEqual(dialog.viewer._object_highlight['origin'], (5, 5))
        dialog._mark(QtCore.Qt.CheckState.Checked)
        self.assertEqual(dialog.approved(), [1, 2])
        self.assertTrue(dialog.submit.isEnabled())
        dialog.items.item(1).setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertEqual(dialog.approved(), [1])
        dialog._skip()
        self.assertTrue(dialog.skipped)


class RecipeTranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def test_labels_are_localized(self):
        for lang in ('ru', 'he'):
            for label, values in recipe_text._TEXT.items():
                self.assertEqual(tr(label, lang), values[lang == 'he'])

    def test_help_search_and_context_link(self):
        from src.desktop.help import help_text
        from src.desktop.help_center import HelpCenter
        from src.desktop.recipe_help import HINT

        guide = HelpCenter(language='en')
        self.addCleanup(self.app.processEvents)
        self.addCleanup(guide.deleteLater)
        self.addCleanup(guide.close)
        for num, lang in enumerate(('en', 'ru', 'he')):
            self.assertEqual(help_text('recipes', lang), HINT[num])
            guide.retranslate(lang)
            guide.search.setText(tr('Check files', lang))
            self.assertIn(('topic', 'recipes'), guide._nav_items)
            guide.open_topic('recipes')
            self.assertIn('href="topic:classic_layers"', guide.browser.toHtml())
            rendered = guide.browser.toPlainText()
            for token in ('instances.tif', 'measurements.csv', 'manifest.json', '10000',
                          tr('Run checked…', lang), tr('Open recipe…', lang)):
                self.assertIn(token.casefold(), rendered.casefold())
