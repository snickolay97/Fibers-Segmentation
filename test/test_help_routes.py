"""Offline checks for proposed UI paths. No credentials or live windows."""

import unittest

from src.desktop.help_routes import validate_steps
from src.desktop.help_targets import TARGETS


class RouteTests(unittest.TestCase):
    def check(self, question, proposed, expected=None):
        steps = tuple(proposed.split())
        self.assertTrue(set(steps) <= TARGETS.keys())
        result = validate_steps(question, steps, TARGETS)
        self.assertIsInstance(result, tuple)
        self.assertEqual(result, steps if expected is None else tuple(expected.split()))
        self.assertEqual(validate_steps(question, result, TARGETS), result)

    def test_decoder_boundary(self):
        self.assertEqual(validate_steps('?', (), TARGETS), ())
        self.assertEqual(validate_steps('?', ('language', 'unknown'), TARGETS), ())
        self.assertEqual(validate_steps('?', ('language',), {}), ())
        self.assertEqual(validate_steps('?', ([],), TARGETS), ())
        self.assertEqual(validate_steps('?', ('language',) * 9, TARGETS), ())
        self.assertEqual(validate_steps('?', ['language', 'language'], TARGETS), ('language',))

    def test_keep_current_view_when_exporting_overlays(self):
        for question in ('В просмотрщике как сохранить контур?', 'Save overlay from the viewer',
                         'איך לשמור תמונה מהמציג?'):
            self.check(question, 'preparation_page preview_source channel plane whole_image', '')
        self.check('Open whole image viewer and save an illustration', 'preview_source whole_image')

    def test_tonal_edits_use_intensity_views(self):
        for question in ('Где настроить яркость тайла?', 'Edit tile contrast', 'שינוי בהירות'):
            self.check(question, 'edit_tile tile_native tile_ownership', 'edit_tile tile_native')
        self.check('Check the valid mask after erasing and gamma', 'edit_tile tile_native tile_ownership')

    def test_independent_header_controls(self):
        for question in ('Как включить английский?', 'Switch to Hebrew', 'איפה מחליפים שפה?'):
            self.check(question, 'project_menu language', 'language')
        self.check('Create a project and set its language', 'project_menu language')
        self.check('Покажи сохранение', 'project_menu save_project')

    def test_composite_is_not_a_single_channel(self):
        self.check('איך משלבים ערוצים?', 'preparation_page preview_source channel plane combine_channels',
                   'preparation_page preview_source plane combine_channels')
        self.check('First preview a single channel and then combine channels',
                   'channel plane preview combine_channels')
        self.check('Как посмотреть канал?', 'preview_source channel plane preview')

    def test_filter_before_result_check(self):
        self.check('Чем закрыть разрыв в маске?',
                   'preview_source preview preview_protection enable_closing bridge_kernel_size',
                   'preview_source enable_closing bridge_kernel_size')
        self.check('Изменить расширение', 'enable_dilation buffer_kernel_size preview preview_protection')
        self.check('Show the mask before changing the threshold', 'preview preview_protection otsu_safety_factor')
        self.check('Где поставить гамму 1?', 'gamma channel plane preview_source preview preview_filtered')
        self.check('איפה שומרים מסכות כיסוי?', 'save_coverage_masks tiles_page tile_ownership')

    def test_measured_masks_are_not_new_drafts(self):
        self.check('Как поправить контур в галерее?',
                   'objects_page objects_gallery objects_masks mask_manual', 'objects_page objects_gallery')
        self.check('How do I correct a measured mask?', 'objects_masks mask_manual objects_classes', 'objects_masks')
        self.check('לתקן מסכה שנמדדה', 'objects_masks mask_manual', 'objects_masks')
        self.check('Как исправить измеренный контур?', 'objects_masks mask_auto objects_features')
        self.check('Создать черновик до измерения', 'objects_masks mask_manual')

    def test_editor_choice(self):
        for question in ('Обвести без модели', 'Draw without a model', 'לצייר ללא מודל'):
            self.check(question, 'objects_page objects_masks mask_sam', 'objects_page objects_masks')
            self.check(question, 'objects_masks mask_manual')
        self.check('Поиск без нейросети', 'objects_masks mask_auto measure_objects')
        self.check('How do I confirm a SAM proposal?', 'mask_sam mask_auto model_sam', 'mask_sam model_sam')
        self.check('Compare mask modes in SAM', 'mask_sam mask_auto')

    def test_object_classes_and_model_classes(self):
        route = 'objects_page objects_classes models_page model_classes model_split model_train'
        self.check('Обучить дерево и лес', route, 'models_page model_classes model_split model_train')
        self.check('Assign labels and then train a classifier', route)
        self.check('Отобрать маски для прогноза', 'objects_page objects_classes model_classes',
                   'objects_page objects_classes')
        self.check('Show the split chart', 'models_page model_split charts', 'models_page model_split')
        self.check('Compare model and results', 'model_classes results_page charts')
        self.check('Show results', 'charts')

    def test_model_controls_and_explanations(self):
        self.check('Show the SAM section', 'models_page model_sam model_train', 'models_page model_sam')
        self.check('איפה מפת הפיקסלים?', 'model_pixels model_split model_train', 'model_pixels')
        self.check('Only one slide. Can a model generalize?', 'models_page model_sam model_train', '')
        self.check('Почему исчез график?', 'models_page model_classes model_split model_train charts', '')
        self.check('Почему так? Покажи где обучить', 'models_page model_classes model_split model_train')
        self.check('Можно ли показать план?', 'model_split')
        self.check('Можно ли открыть маску?', 'objects_masks')
        self.check('הסבר ללא שלבים', 'language', '')

    def test_export_alternatives_and_partial_routes(self):
        for question in ('Книга Excel без импорта CSV', 'Save as XLSX', 'ייצוא לאקסל'):
            self.check(question, 'results_page feature_table export_excel export_visible',
                       'results_page feature_table export_excel')
        self.check('Export both Excel and CSV', 'export_excel export_visible')
        self.check('ZIP с признаками и классами', 'objects_page objects_classes dataset', '')
        self.check('ZIP of training features', 'results_page feature_table')
        self.check('ZIP of training features', 'results_page export_ml')
        self.check('Choose classes for a dataset', 'objects_page objects_classes dataset')
