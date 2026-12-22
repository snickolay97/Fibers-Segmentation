"""Regression tests for localized measurement answers and the last illustrated action."""

import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_examples, help_retrieval, help_screens, help_targets
from src.desktop.help_safety import review_answer
from src.desktop.qt import QtWidgets


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def review(self, question, answer, steps, lang='en'):
        catalog = help_targets.catalog(lang)
        result = review_answer(question, answer, steps, lang, catalog)
        self.assertEqual(result, review_answer(question, *result, lang, catalog))
        self.assertLessEqual(len(result[1]), 8)
        self.assertTrue(set(result[1]).issubset(catalog))
        return result[0], help_examples.sequence(result[1], question)

    def test_fiber_evidence_even_without_semantic_hits(self):
        for lang, question, expected in (
                ('ru', 'Почему manual_added исключил все сечения?', '0/48'),
                ('en', 'How do I export my saved fiber axis?', 'summary.csv'),
                ('he', 'איך מודדים רוחב סיב במסכה ידנית?', 'L²/A')):
            with self.subTest(lang=lang), patch.object(help_retrieval.help_hybrid, 'rerank', return_value=[]):
                body, _ = help_retrieval.prepare(question, lang, ('topic', 'getting_started'), embed=True)
                self.assertIn(expected, json.loads(body)['input'])

    def test_reviewed_mask_and_no_use_of_automatic(self):
        a, steps = self.review('My reviewed manual mask is missing in Features',
                               'Open Masks → Automatic. Mean width is based on accepted sections for the fiber.',
                               ['objects_features', 'mask_auto', 'fiber'])
        for token in ('Yes', 'A/L', 'L²/A', 'all reviewed objects'):
            self.assertIn(token, a)
        self.assertNotIn('mask_auto', steps)
        self.assertLess(steps.index('publish'), steps.index('fiber'))
        self.assertLess(steps.index('calculate'), steps.index('length'))
        self.assertEqual(steps[-3:], ['save_button', 'confirm_path', 'return_card'])

    def test_legacy_sections_and_object_estimate(self):
        a, _ = self.review('Fiber width 0/48 manual_added', 'The section itself was manually drawn.', ['fiber'])
        self.assertIn('mask pixels', a)
        self.assertIn('Recalculate', a)
        a, route = self.review('Where is fiber width directly in Objects?', 'You must open Fiber.', ['fiber'])
        self.assertIn('automatic estimate', a)
        self.assertEqual(route, ['objects_page', 'objects_features', 'dimensions'])

    def test_export_has_its_own_route(self):
        a, route = self.review('Compare my saved axis with a reference and export CSV',
                               'Open Results and export measurements.xlsx', ['results_page', 'export_table'])
        self.assertIn('sections.csv', a)
        self.assertNotIn('results_page', route)
        self.assertLess(route.index('restore_version'), route.index('reference'))
        self.assertEqual(route[-1], 'export_fiber')
        self.assertEqual(self.review('Export visible rows in the fiber table', 'OK', ['export_visible'])[1],
                         ['export_visible'])

    def test_tiles_and_manual_controls(self):
        for question, steps, final in (
                ('Как вернуть исключённый тайл?', ['tiles_page', 'tile_preview'], 'tile_restore'),
                ('Toggle a tile candidate in my work area', ['tiles_page', 'tile_list'], 'apply_tiles'),
                ('Как показать границы всех тайлов?', ['boundary_map'], 'boundaries'),
                ('Draw a manual mask and confirm class', ['mask_manual'], 'mask_confirm'),
                ('Where is the polyline ruler?', ['mask_ruler'], 'polyline'),
                ('How do I add a TIFF and prepare tiles?', [], 'tiles_page')):
            with self.subTest(question=question):
                self.assertEqual(self.review(question, 'OK', steps)[1][-1], final)
        self.assertEqual(self.review('Restore an excluded tile, no steps', 'OK', ['tile_preview'])[1], [])
        self.assertEqual(self.review('Restore excluded tile', 'OK', ['unknown'])[1], [])

    def test_all_example_bounds_and_languages(self):
        for lang in ('ru', 'en', 'he'):
            captions = help_examples.captions(lang)
            self.assertFalse(set(captions).intersection(help_targets.TARGETS))
            for key in (*captions, 'fiber', 'mask_confirm', 'tile_restore', 'wall_review'):
                with self.subTest(lang=lang, key=key):
                    image, rect = help_examples.example(lang, key)
                    self.assertTrue(image.rect().contains(rect.toRect()))
                    self.assertGreater(rect.width(), 5)
        self.assertIsNone(help_examples.example('../en', 'fiber'))
        self.assertIsNone(help_examples.example('en', '../../unknown'))

    def test_modal_examples_reach_last_picture_and_release_it(self):
        window = QtWidgets.QMainWindow()
        window.show()
        self.addCleanup(window.close)
        for lang in ('ru', 'en', 'he'):
            guide = help_screens.show_guide(window, ['objects_features', 'fiber', 'canvas'], lang, lambda: None)
            self.assertEqual(guide.ids.count('canvas'), 1)
            self.assertEqual(guide.ids[-1], 'return_card')
            for i in range(1, len(guide.ids)):
                guide.next.click()
                self.assertEqual(guide.picture.number, i + 1)
                self.assertIsNotNone(guide.picture.image)
                self.assertEqual(guide.status.text(), guide.text('example'))
                self.assertEqual(guide.destination, guide.ids[i])
            self.assertFalse(guide.next.isEnabled())
            guide.back.click()
            self.assertEqual(guide.destination, 'confirm_path')
            guide.reject()
            self.assertIsNone(guide.picture.image)
