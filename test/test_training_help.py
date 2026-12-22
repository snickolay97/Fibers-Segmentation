"""Training Help preserves review/coverage rules in every interface language."""
import ast
from importlib import import_module
import os
from pathlib import Path
from string import Formatter
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.default_settings import ANNOTATION_DEFAULTS, ANNOTATION_DEFAULTS_VERSION
from src.desktop.i18n import get_language, set_language, tr
from src.desktop import training_text
from src.desktop.training_help import TOPIC_TEXT

try:
    from src.desktop.qt import QtCore, QtWidgets
    from src.desktop.help import help_text, image_help_button
    from src.desktop.help_center import HelpCenter, TOPICS
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False


class TrainingTranslationTests(unittest.TestCase):
    def test_training_controls_and_validation_have_hebrew_without_losing_values(self):
        # Import each catalog owner before checking dynamic translations.
        for module in ('training_annotations', 'training_publication', 'sam_backend'):
            import_module(f'src.desktop.{module}')
        root = Path(__file__).resolve().parents[1] / 'src' / 'desktop'
        keys = set()
        interface_keys = set()
        modules = ['training_text.py', 'training_annotations.py', 'training_publication.py',
                   'sam_backend.py', 'sam_worker.py']
        if QT_AVAILABLE:
            for module in ('mask_guide', 'sam_options', 'tile_pair_text', 'training_controls'):
                import_module(f'src.desktop.{module}')
            modules.extend(('training_editor.py', 'training_gestures.py', 'training_navigation.py'))
        for name in modules:
            tree = ast.parse((root / name).read_text(encoding='utf8'))
            for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
                if (isinstance(call.func, ast.Name) and call.func.id == 'register_translations'
                        and call.args and isinstance(call.args[0], ast.Dict)):
                    keys.update(key.value for key in call.args[0].keys
                                if isinstance(key, ast.Constant) and isinstance(key.value, str))
                if (isinstance(call.func, ast.Name) and call.func.id in ('tr', 'SamError', 'progress')
                        and call.args and isinstance(call.args[0], ast.Constant)
                        and isinstance(call.args[0].value, str)):
                    interface_keys.add(call.args[0].value)
        self.assertTrue(keys)
        self.assertFalse(keys - training_text.HEBREW.keys(), keys - training_text.HEBREW.keys())
        for english in keys:
            hebrew = tr(english, language='he')
            if english != 'SAM: {progress}':
                self.assertNotEqual(hebrew, english, english)
            fields = lambda text: {field for _, field, _, _ in Formatter().parse(text) if field}
            self.assertEqual(fields(english), fields(hebrew), english)
        for english in interface_keys - {'SAM: {progress}'}:
            for language in ('ru', 'he'):
                self.assertNotEqual(tr(english, language=language), english, (language, english))


@unittest.skipUnless(QT_AVAILABLE, 'Qt binding is not installed')
class TrainingHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.language = get_language()
        self.help = HelpCenter(current_settings={'gamma': 7.0}, language='en')

    def tearDown(self):
        set_language(self.language)
        self.help.close()
        self.help.deleteLater()
        self.app.processEvents()

    def test_articles_render_complete_translations_and_context_routes(self):
        for language in ('en', 'ru', 'he'):
            set_language(language)
            self.help.retranslate(language)
            for key, (title, *paragraphs) in TOPIC_TEXT.items():
                with self.subTest(language=language, topic=key):
                    self.assertIn(key, TOPICS)
                    for strings in (title, *paragraphs):
                        translated = tr(strings[0], language=language)
                        self.assertEqual(translated, strings[('en', 'ru', 'he').index(language)])
                    button = image_help_button(self.help, key, language)
                    self.assertEqual(button.property('helpKey'), key)
                    self.assertEqual(button.toolTip(), help_text(key, language))
                    self.help.open_parameter(button.property('helpKey'))
                    self.assertEqual(self.help._current_topic, key)
                    # Help isolates Latin identifiers for the Hebrew reader;
                    # those directional controls do not alter article content.
                    plain = lambda value: value.translate(dict.fromkeys(map(ord, '\u2066\u2067\u2068\u2069')))
                    text = plain(self.help.browser.toPlainText())
                    self.assertIn(tr(title[0], language=language), text)
                    for strings in paragraphs:
                        self.assertTrue(plain(tr(strings[0], language=language)) in text,
                                        (language, key, paragraphs.index(strings)))
                    self.assertEqual(self.help.layoutDirection(),
                                     QtCore.Qt.LayoutDirection.RightToLeft if language == 'he'
                                     else QtCore.Qt.LayoutDirection.LeftToRight)
                    button.deleteLater()

    def test_review_coverage_export_and_publication_are_discoverable(self):
        for language, queries in (
            ('en', ('unknown', 'uint32', 'holes', 'Ctrl+Shift+Z', '8-connected', '64 MiB')),
            ('ru', ('неизвестными', 'uint32', 'отверстиями', 'Ctrl+Shift+Z', '8-связной', '64 MiB')),
            ('he', ('לא ידוע', 'uint32', 'חורים', 'Ctrl+Shift+Z', 'שכנות 8', '64 MiB')),
        ):
            self.help.retranslate(language)
            for query in queries:
                self.help.search.setText(query)
                self.assertIn(('topic', 'training_annotations'), self.help._nav_items, (language, query))
            self.help.search.setText('local_sam')
            self.assertIn(('topic', 'local_sam'), self.help._nav_items)
            self.help.open_topic('local_sam')
            self.assertIn('href="topic:training_annotations"', self.help.browser.toHtml())
            self.help._follow_link(QtCore.QUrl('topic:training_annotations'))
            self.assertEqual(self.help._current_topic, 'training_annotations')
            self.assertIn('href="topic:local_sam"', self.help.browser.toHtml())

    def test_marker_separation_is_searchable_and_matches_the_commands(self):
        import_module('src.desktop.segmentation_ui_text')
        for language in ('en', 'ru', 'he'):
            self.help.retranslate(language)
            label = tr('Split by markers', language=language)
            self.help.search.setText(label)
            for topic in ('mask_start', 'microscopy_2d', 'training_annotations', 'segmentation_feedback_training'):
                self.assertIn(('topic', topic), self.help._nav_items, (language, topic))
                self.help.open_topic(topic)
                text = self.help.browser.toPlainText()
                for key in ('Split by markers', 'Confirm separation', 'Cancel separation'):
                    self.assertIn(tr(key, language=language), text, (language, key))
                self.assertIn('Esc', text)
                self.assertIn('100', text)

    def test_pair_controls_match_help_in_all_languages(self):
        from src.desktop.tile_pair_text import TILE_SETTINGS, _TEXT
        import_module('src.desktop.training_controls')
        for index, language in enumerate(('en', 'ru', 'he')):
            for key in _TEXT:
                value = tr(key, language=language)
                self.assertEqual(value, (key, *_TEXT[key])[index])
            text = ' '.join(row[index] for row in TOPIC_TEXT['training_annotations'])
            for label, _ in TILE_SETTINGS.values():
                self.assertIn(tr(label, language=language).lower(), text.lower())
            for key in ('Save selected mask on both tiles', 'Edit the other tile',
                        'Show all masks', 'Hide all masks'):
                self.assertIn(tr(key, language=language).lower(), text.lower())

    def test_sam_grid_example_and_training_scope_in_each_language(self):
        for lang, grid, native, prompts, training in (
            ('en', 'Model grid', 'Native', 'Interactive prompts', 'known native pixels'),
            ('ru', 'Сетка модели', 'Исходная', 'Интерактивные подсказки', 'размеченных исходных пикселях'),
            ('he', 'רשת המודל', 'מקורית', 'הנחיות אינטראקטיביות', 'בפיקסלים המקוריים שסומנו'),
        ):
            with self.subTest(language=lang):
                self.help.retranslate(lang)
                self.help.open_topic('local_sam')
                text = self.help.browser.toPlainText()
                padding = {'en': 'Black padding', 'ru': 'Чёрные поля', 'he': 'השוליים השחורים'}
                self.assertIn(padding[lang], text)
                for term in (grid, native, prompts, 'AMG', 'AIS', '1024 × 768', '512 × 384', training):
                    self.assertIn(term, text)
                self.help.open_topic('training_annotations')
                text = self.help.browser.toPlainText()
                self.assertIn(grid, text)
                self.assertIn(training, text)
                for topic in ('settings', 'mask_start', 'training_annotations', 'local_sam'):
                    self.help.open_topic(topic)
                    if topic in ('settings', 'training_annotations'):
                        self.assertIn(tr('Export dataset at native size', language=lang),
                                      self.help.browser.toPlainText())
                        self.assertIn('241 × 956', self.help.browser.toPlainText())
                    self.assertIn(tr('Annotate at native tile size', language=lang),
                                  self.help.browser.toPlainText())
                self.help.open_topic('segmentation_feedback_training')
                self.assertIn(training, self.help.browser.toPlainText())

    def test_factory_help_uses_annotation_catalog_not_current_form(self):
        self.help.open_topic('training_annotations')
        text = self.help.browser.toPlainText()
        self.assertIn(f'factory catalog v{ANNOTATION_DEFAULTS_VERSION}', text)
        self.assertIn(f'{ANNOTATION_DEFAULTS["region_size"]} × {ANNOTATION_DEFAULTS["region_size"]}', text)
        self.assertIn(f'{ANNOTATION_DEFAULTS["max_region_side"]}', text)
        self.assertIn(f'brush {ANNOTATION_DEFAULTS["brush_width"]} native px', text)
        self.help.refresh_settings({'gamma': 1.2, 'brush_width': 99, 'region_size': 1})
        self.help.open_topic('training_annotations')
        self.assertEqual(self.help.browser.toPlainText(), text)
        self.help.open_topic('local_sam')
        sam_text = self.help.browser.toPlainText()
        self.assertIn(f'factory {ANNOTATION_DEFAULTS["amg_points_per_side"]}', sam_text)
        self.assertIn(f'factory {ANNOTATION_DEFAULTS["amg_points_per_batch"]}', sam_text)
        budget = ANNOTATION_DEFAULTS['max_proposal_pixels'] // (1024 ** 2)
        self.assertIn(f'min({ANNOTATION_DEFAULTS["max_proposals"]}, floor({budget} MiB / N))', sam_text)

    def test_saving_sam_masks_guide_links_to_each_command(self):
        from src.desktop.training_controls import action_button

        workflow = 'save_sam_masks_for_training'
        commands = {'Add to draft': 'sam_accept_as_object', 'Confirm mask': 'sam_confirm_shape'}
        for language in ('en', 'ru', 'he'):
            set_language(language)
            self.help.retranslate(language)
            for source in ('training_annotations', 'local_sam', 'segmentation_feedback_training'):
                self.help.open_topic(source)
                self.assertIn(f'href="topic:{workflow}"', self.help.browser.toHtml())
            self.help.browser.anchorClicked.emit(QtCore.QUrl(f'topic:{workflow}'))
            self.assertEqual(self.help._current_topic, workflow)
            for command, topic in commands.items():
                with self.subTest(language=language, command=command):
                    button = action_button(self.help, command, lambda: None)
                    self.assertEqual(button.accessibleName(), tr(command, language=language))
                    self.assertEqual(button.property('helpKey'), topic)
                    button.deleteLater()
                    self.assertIn(f'href="topic:{topic}"', self.help.browser.toHtml())
                    self.help.browser.anchorClicked.emit(QtCore.QUrl(f'topic:{topic}'))
                    self.assertEqual(self.help._current_topic, topic)
                    self.assertEqual(tr(TOPICS[topic]['title'], language=language), tr(command, language=language))
                    self.assertIn(f'href="topic:{workflow}"', self.help.browser.toHtml())
                    self.help.browser.anchorClicked.emit(QtCore.QUrl(f'topic:{workflow}'))

    def test_editor_features_can_be_found_by_name_in_all_languages(self):
        for language, rename, back, preview in (
            ('en', 'Rename', 'Previous region', 'Preview after each prompt'),
            ('ru', 'Переименовать', 'Предыдущая область', 'Маска после каждой подсказки'),
            ('he', 'שינוי שם', 'האזור הקודם', 'תצוגת מסכה לאחר כל הנחיה'),
        ):
            self.help.retranslate(language)
            for topic, queries in (('training_annotations', (rename, 'F2', back, 'U-Net', 'Mask R-CNN')),
                                   ('local_sam', ('EfficientSAM', preview))):
                for query in queries:
                    self.help.search.setText(query)
                    self.assertIn(('topic', topic), self.help._nav_items, (language, query))

    def test_exclusion_tools_and_point_removal_are_documented(self):
        for language, right_click, nearest in (
            ('en', 'right-click', 'only the nearest point'),
            ('ru', 'правой кнопкой', 'только ближайшая точка'),
            ('he', 'בלחצן העכבר הימני', 'רק את הנקודה הקרובה ביותר'),
        ):
            index = ('en', 'ru', 'he').index(language)
            masks = ' '.join(row[index] for row in TOPIC_TEXT['training_annotations'])
            sam = ' '.join(row[index] for row in TOPIC_TEXT['local_sam'])
            for action in ('Exclude pixels from training', 'Clear pixel exclusion'):
                label = tr(action, language=language)
                self.assertIn(label, masks, (language, action))
                if language != 'en':
                    self.assertNotEqual(label, action)
            self.assertIn(right_click, sam.lower())
            self.assertIn(nearest, sam)
            self.assertIn(tr('Clear prompts', language=language), sam)


if __name__ == '__main__':
    unittest.main()
