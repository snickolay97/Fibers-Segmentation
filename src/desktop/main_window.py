"""SoLoData desktop workflow; expensive operations run in a worker process."""

import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

from .qt import QtCore, QtGui, QtWidgets, configure_font, show_centered_window
from .table_style import configure_table, table_stylesheet
from .widgets import CsvTable, ImageViewer, MAX_NATIVE_VIEW_PIXELS, image_pool
from .source_viewer import ReadTiffViewTask, SourceViewer
from .branding import app_icon
from .input_safety import install_parameter_wheel_guard
from .parameter_inputs import ParameterSpinBox, ParameterDoubleSpinBox
from .source_options import calibration_mode
from .calibration_text import UINT16_NOTICE
from .i18n import tr, set_language, register_translations
from .help import attach_help, help_label
from .channel_composite_dialog import ChannelCompositeDialog
from .image_comparison import add_comparison
from .image_controls import size_action, tool_icon
from .object_classifier import ObjectClassifier
from .object_review import ObjectReviewGallery
from .workspace import DockWorkspace
from src import __version__
from src.app_settings import PipelineSettings, search_window_end_range, straight_shift_limits
from src.default_settings import FACTORY_DEFAULTS, STRAIGHT_SHIFT_FIELDS, TIFF_VIEW_DEFAULTS, TILE_VIEW_DEFAULTS
from src.image_io import SOURCE_SUFFIXES, fit_image_size
from .settings_safety import recover_project_settings
from .project_display import dataset_display_name, source_display_name
from .dataset_controls import DatasetActions, dataset_choices, source_links, linked_status
from .help_center import HelpCenter
from .parameter_reference import parameter_entry
from .model_evaluation_ui import ModelEvaluationPage
from .object_prediction_ui import PredictionReviewDialog, PredictionSetupDialog
from .segmentation_review import SegmentationReview
from .contour_import import ContourImportDialog, annotation_status
from .analysis_page import AnalysisPage
from .mask_measurement_tab import MeasurementTab
from .soloimage import SoLoImage, open_layers, current_tile
from .object_workspace import (ObjectWorkspace, MASKS, CLASSES, FEATURES, GALLERY,
                               OBJECTS, RESULTS, MODELS, row_key)
from . import black_tile_text as black_tile_text  # Register automatic tile exclusion messages.
from .tile_edit import TileEditContext
from .editor_sessions import EditorSession, confirm_tile, prepare_transition, retire_editors
from .image_ruler import measurement_ruler_scale, tile_ruler_scale
from .editor_preferences import read_factory_profile, read_profile, write_factory_profile, write_profile
from .settings_dialog import SettingsDialog, help_settings
from .button_colors import action_stylesheet, button_colors_enabled
from .sam_prompt_style import AnnotationToolStyle
from .database_dialog import DatabaseDialog
from .project_archive import restore_project_archive, save_project_archive
from .project_archive_dialog import ArchiveProgress
from .storage_names import readable_name, version_file, version_path
from .pixel_segmentation_ui import PixelSegmentationDialog, overlay_legend
from src.tile_edits import tile_artifact_path

_STALE_RESULTS = ('Check the measurement CSV, annotations and active tiles. '
                  'Restore the complete version or measure again.')

_PREVIEW_TEXT = {
    'Delete image…': ('Удалить изображение…', 'הסרת תמונה…'),
    'Restore image…': ('Восстановить изображение…', 'שחזור תמונה…'),
    'Choose an image to restore': ('Выберите изображение для восстановления', 'בחרו תמונה לשחזור'),
    'Move “{name}” to image trash? Files, annotations and prepared datasets will be kept.': (
        'Переместить «{name}» в корзину изображений? Файлы, разметка и подготовленные наборы сохранятся.',
        'להעביר את ״{name}״ לסל המחזור של התמונות? הקבצים, התיוגים והמערכים המוכנים יישמרו.'),
    'No tiles changed. Check the selected IDs and filter.': (
        'Состав тайлов не изменился. Проверьте выбранные номера и фильтр.',
        'לא חל שינוי באריחים. בדקו את המזהים שנבחרו ואת המסנן.'),
    'Create a new dataset version?': ('Создать новую версию набора?', 'ליצור גרסה חדשה של המערך?'),
    'Added IDs ({count}) — {ids}': ('Добавленные ID ({count}) — {ids}', 'מזהים שנוספו ({count}) — {ids}'),
    'Removed IDs ({count}) — {ids}': ('Убранные ID ({count}) — {ids}', 'מזהים שהוסרו ({count}) — {ids}'),
    'The active tile IDs differ from the previous import. Previously active tiles — {old}. Now active — {new}.': (
        'Состав активных тайлов изменился со времени импорта. Раньше было активно тайлов — {old}. Сейчас — {new}.',
        'מזהי האריחים הפעילים השתנו מאז הייבוא הקודם. מספר האריחים הפעילים הקודם היה {old}. כעת פעילים {new}.'),
    'The previous import did not record the selection. Now active — {new}.': (
        'При прошлом импорте отбор тайлов не был записан. Сейчас активно тайлов — {new}.',
        'בחירת האריחים לא נשמרה בייבוא הקודם. כעת פעילים {new} אריחים.'),
    'Import as a new version? The existing local copy and your edits will be kept.': (
        'Импортировать как новую версию? Локальная копия и ваши правки сохранятся.',
        'לייבא כגרסה חדשה? העותק המקומי הקיים והעריכות שלכם יישמרו.'),
    _STALE_RESULTS: (
        'Проверьте CSV измерений, разметку и активные тайлы. Восстановите версию целиком или повторите измерение.',
        'בדקו את קובץ ה־CSV של המדידה, את הסימונים ואת האריחים הפעילים. שחזרו את הגרסה המלאה או מדדו שוב.'),
    'Preview tile': ('Просмотр тайла', 'תצוגה מקדימה של האריח'),
    'Saved pixels': ('Пиксели файла', 'פיקסלים מהקובץ'),
    'Automatic': ('Авто', 'אוטומטי'),
    'Measurement settings': ('Настройки измерений', 'הגדרות מדידה'),
    'Measure objects': ('Измерить объекты', 'מדידת עצמים'),
    'Choose a prepared dataset to measure objects.': (
        'Выберите подготовленный набор, чтобы измерить объекты.', 'בחרו מערך מוכן למדידת עצמים.'),
    'View at source resolution…': ('Просмотр в исходном разрешении…', 'תצוגה ברזולוציית המקור…'),
    'Exact ownership · white pixels belong to the selected tile': (
        'Точная принадлежность · белые пиксели принадлежат выбранному тайлу',
        'שיוך מדויק · פיקסלים לבנים שייכים לאריח הנבחר'),
    'White: belongs to this tile. Black: outside its active area.': (
        'Белое — область этого тайла. Чёрное — за пределами его активной области.',
        'לבן — פיקסלים של האריח. שחור — מחוץ לשטח הפעיל שלו.'),
    'Owned pixels: {valid} of {total} ({percent}%)': (
        'Пикселей в области тайла: {valid} из {total} ({percent}%)',
        'פיקסלים השייכים לאריח: {valid} מתוך {total} ({percent}%)'),
    'This tile owns its entire native crop.': (
        'Тайлу принадлежит весь native-фрагмент.', 'כל חיתוך המקור שייך לאריח זה.'),
    'No saved ownership mask for this tile.': (
        'Для этого тайла нет сохранённой маски принадлежности.', 'אין מסכת שיוך שמורה לאריח זה.'),
    'Select an image to view its source channel.': (
        'Выберите изображение, чтобы увидеть исходный канал.', 'בחרו תמונה כדי להציג את ערוץ המקור.'),
    'Click Preview selected image to see filtering and the protective mask.': (
        'Нажмите «Предпросмотр снимка», чтобы увидеть фильтрацию и защитную маску.',
        'לחצו על ״תצוגה מקדימה של התמונה שנבחרה״ כדי לראות את הסינון ואת מסכת ההגנה.'),
    'Saved preview. Recalculate after changing the channel, plane or filters.': (
        'Сохранённый предпросмотр. После смены канала, плоскости или фильтров пересчитайте его.',
        'תצוגה מקדימה שמורה. חשבו אותה מחדש לאחר שינוי הערוץ, המישור או המסננים.'),
    'Calculate the preview to apply the selected display resolution.': (
        'Рассчитайте предпросмотр, чтобы применить выбранное разрешение просмотра.',
        'חשבו תצוגה מקדימה כדי להחיל את רזולוציית התצוגה שנבחרה.'),
    'Channel {channel}, plane {plane}': (
        'Канал {channel}, плоскость {plane}', 'ערוץ {channel}, מישור {plane}'),
    'Click a tile to edit it': ('Щёлкните по тайлу для правки', 'לחצו על אריח לעריכה'),
    'Choose a tile on the map or in the list': ('Выберите тайл на карте или в списке', 'בחרו אריח במפה או ברשימה'),
    'Cancel selection': ('Отменить выбор', 'ביטול הבחירה'),
    'Turn off the ruler or contour to pick a tile': (
        'Для выбора тайла отключите линейку или контур', 'כבו את הסרגל או את קו המתאר כדי לבחור אריח'),
    'Edit tile {number}…': ('Править тайл {number}…', 'עריכת אריח {number}…'),
    'No ownership mask for this tile': ('Для этого тайла нет маски принадлежности', 'אין מסכת שיוך לאריח זה'),
    'Cannot open tile pixels': ('Не удалось открыть изображение тайла', 'לא ניתן לפתוח את תמונת האריח'),
    'Map · click to select, drag to move, scroll to zoom': (
        'Карта · щелчок выбирает тайл, перетаскивание двигает карту, колесо меняет масштаб',
        'מפה · לחיצה לבחירת אריח, גרירה להזזת המפה, גלילה לשינוי קנה המידה'),
}
register_translations({key: text[0] for key, text in _PREVIEW_TEXT.items()},
                      hebrew={key: text[1] for key, text in _PREVIEW_TEXT.items()})

_PREVIEW_QUALITY_KEY = 'workspaces/preparation/display_resolution'
_TILE_QUALITY_KEY = 'workspaces/tiles/display_resolution'

register_translations({
    'Overview predates the active edits. Choose Rebuild overview.': 'Карта создана до активных правок. Нажмите «Обновить карту».',
    'Native source pixels for editing': 'Исходные native-пиксели для редактирования',
    'Use saved edit…': 'Использовать сохранённую правку…',
    'Restore prepared tile': 'Вернуть подготовленный тайл',
    'Active edit: {version}. Recalculate measurements after changing it.': 'Активная правка — {version}. После изменения пересчитайте измерения.',
    'Tile edits changed during measurement. Recalculate the features.': 'Правки тайлов изменились во время измерения. Пересчитайте признаки.',
    'Tile saved for measurement. Recalculate the features.': 'Тайл сохранён для измерений. Пересчитайте признаки.',
    'Help': 'Справка',
    'Application guide · F1': 'Руководство по приложению · F1',
    'Parameter reference': 'Справочник параметров',
    'Settings and recovery': 'Настройки и восстановление',
    'Restore factory defaults': 'Восстановить заводские настройки',
    'Restore saved settings': 'Вернуть сохранённые настройки',
    'Explain': 'Объяснить', 'Dismiss notice': 'Скрыть уведомление',
    'Open help': 'Открыть справку', 'Explain this parameter': 'Объяснить параметр',
    'Use factory default': 'Вернуть заводское значение',
    'Invalid setting: {name}. Allowed: {allowed}. Factory default: {default}.':
        'Недопустимая настройка: {name}. Допустимо: {allowed}. Заводское значение: {default}.',
    'Invalid saved settings were restored safely. The original project was backed up.':
        'Недопустимые настройки восстановлены. Сохранена резервная копия исходного проекта.',
    'Settings recovery backup: {path}': 'Резервная копия настроек: {path}',
    'Factory defaults restored. They apply to future processing.':
        'Заводские значения восстановлены. Они применятся при последующей обработке.',
    'Saved settings restored.': 'Сохранённые настройки восстановлены.',
    'Invalid settings were not saved. The previous saved values were kept.':
        'Недопустимые настройки не сохранены. Оставлены ранее сохранённые значения.',
    'Settings need correction before processing.': 'Исправьте настройки перед запуском обработки.',
})

register_translations({}, hebrew={
    'Overview predates the active edits. Choose Rebuild overview.': 'המפה נוצרה לפני העריכות הפעילות. בחרו בנייה מחדש של המפה.',
    'Native source pixels for editing': 'פיקסלי מקור לעריכה',
    'Use saved edit…': 'שימוש בעריכה שמורה…',
    'Restore prepared tile': 'שחזור האריח המוכן',
    'Active edit: {version}. Recalculate measurements after changing it.': 'העריכה הפעילה היא {version}. חשבו מחדש את המדידות לאחר שינוי.',
    'Tile edits changed during measurement. Recalculate the features.': 'עריכות האריחים השתנו במהלך המדידה. חשבו מחדש את התכונות.',
    'Tile saved for measurement. Recalculate the features.': 'האריח נשמר למדידה. חשבו מחדש את התכונות.',
})

register_translations({
    'Project': 'Проект',
    'No project selected': 'Проект не выбран',
    'Automatic tube protection · regions: {count}': 'Автозащита трубочек · участков: {count}',
    'Create or open a project to add images or prepared tiles.':
        'Чтобы добавить изображения или готовые тайлы, создайте или откройте проект.',
    'Project saved': 'Проект сохранён',
    'Edit tile…': 'Править тайл…',
    'Tile mask': 'Маска тайла',
    'Show hidden panels or reset the layout for this stage.':
        'Вернуть скрытые панели или восстановить расположение панелей этого этапа.',
}, hebrew={
    'Project': 'פרויקט',
    'No project selected': 'לא נבחר פרויקט',
    'Automatic tube protection · regions: {count}': 'הגנה אוטומטית על צינוריות · אזורים: {count}',
    'Create or open a project to add images or prepared tiles.':
        'כדי להוסיף תמונות או אריחים מוכנים, צרו פרויקט או פתחו פרויקט קיים.',
    'Project saved': 'הפרויקט נשמר',
    'Edit tile…': 'עריכת אריח…',
    'Tile mask': 'מסכת אריח',
    'Show hidden panels or reset the layout for this stage.':
        'הצגת לוחות מוסתרים או איפוס פריסת הלוחות בשלב זה.',
})

register_translations({
    'Straight corridor search': 'Поиск прямого коридора',
    'Initial search window end': 'Конец исходного окна поиска',
    'Window shift left / up': 'Сдвиг окна влево / вверх',
    'Window shift right / down': 'Сдвиг окна вправо / вниз',
    'Automatic': 'Автоматически',
    'Automatic or {range}': 'Автоматически или {range}',
})

register_translations({
    'Edit object mask…': 'Править маску объекта…',
    'Recalculate measurements before editing object masks.': 'Пересчитайте измерения перед правкой масок объектов.',
    'The measurement changed. Reopen the object before editing its mask.':
        'Измерение изменилось. Снова откройте объект перед правкой его маски.',
    'Adjusted filters to show the edited object for class review.':
        'Фильтры, скрывавшие исправленный объект, изменены для повторной проверки класса.',
    'SAM masks…': 'Маски с SAM…',
    'SAM data and fine-tuning…': 'Данные и дообучение SAM…',
    '2D Microscopy…': '2D-микроскопия…',
    'Add an image to open 2D Microscopy.': 'Добавьте изображение, чтобы открыть 2D-микроскопию.',
}, hebrew={
    'Edit object mask…': 'עריכת מסכת האובייקט…',
    'Recalculate measurements before editing object masks.': 'חשבו מחדש את המדידות לפני עריכת מסכות אובייקטים.',
    'The measurement changed. Reopen the object before editing its mask.':
        'המדידה השתנתה. פתחו שוב את האובייקט לפני עריכת המסכה שלו.',
    'Adjusted filters to show the edited object for class review.':
        'המסננים הותאמו להצגת האובייקט שנערך לבדיקה חוזרת של המחלקה.',
    'SAM masks…': 'מסכות עם SAM…',
    'SAM data and fine-tuning…': 'נתונים וכוונון SAM…',
    '2D Microscopy…': 'מיקרוסקופיה דו־ממדית…',
    'Add an image to open 2D Microscopy.': 'הוסיפו תמונה כדי לפתוח מיקרוסקופיה דו־ממדית.',
})


_STAGES = {
    'measure_masks': 'Measuring saved masks',
    'export_mask_measurements': 'Exporting mask measurements',
    'exclude_black': 'Checking black tiles',
    'merge_objects': 'Merging objects',
    'correct_objects': 'Saving mask correction',
    'delete_objects': 'Deleting selected masks',
    'add_object': 'Create object from contour',
    'publish_training_annotations': 'Publish reviewed masks to measurements',
    'undo_object_merge': 'Restoring previous segmentation',
    'tile_edit': 'Edit tile…',
    'model_evaluation': 'Model training',
    'object_prediction': 'Class predictions…',
    'train_pixel_segmentation': 'Train pixel model',
    'apply_pixel_segmentation': 'Apply pixel model',
    'pixel_segmentation': 'Pixel class map…',
    'add_sources': 'Adding images', 'sources': 'Adding images',
    "prepare": tr("Подготовка"), "extract": tr("Измерения"), "overview": tr("Обзорная карта"),
    "preview": tr("Предпросмотр"), "connect": tr("Подключение набора"), "pick_tile": tr("Выбор тайла"),
    "import_labels": tr("Импорт разметки"), "discard_pending_labels": "Discard import", "loading": tr("Чтение изображения"),
    "preprocessing": tr("Фильтрация"), "slicing": tr("Нарезка"),
    "preprocess": tr("Фильтрация"), "load": tr("Чтение изображения"), "features": tr("Измерения"),
    "validation": tr("Проверка набора"), "proposals": tr("Поиск границ"), "components": tr("Защитные компоненты"),
    "export": tr("Сохранение тайлов"), "loading_tiles": tr("Чтение тайлов"),
    "filter": tr("Фильтрация"), "slice": tr("Нарезка"), "dataset": tr("Набор"),
    "validate": tr("Проверка набора"), "pipeline": tr("Обработка"),
}
_PAGE_TITLES = ("Data", "Подготовка", "Тайлы", "Objects", "Результаты", "Models", "SoLoImage")
_PAGE_ICONS = ('open', 'levels', 'grid', 'contour', 'chart', 'model', 'compare')
_PAGE_HELP = ("sources", "preparation", "tiles", "object_workspace", "results", "models_workspace", "soloimage")
_PAGE_WORKSPACE = ('sources', 'preparation', 'tiles', 'segmentation', None, None, None)
_MINIMUM_WINDOW_SIZE = (1050, 710)
_STATUS = {
    "complete": tr("Готов"), "completed": tr("Готов"), "prepared": tr("Готов к проверке"),
    "running": tr("Выполняется"), "cancelled": tr("Остановлен"), "failed": tr("Ошибка"),
    "connected": tr("Подключён"), "pending": tr("Ожидает"), "partial": tr("Незавершён"),
    "needs_review": tr("Нужна проверка"), "ready": tr("Готов"), "new": tr("Новый"),
    "awaiting_review": tr("Нужна проверка"), "awaiting_annotations": tr("Ожидает разметку"),
    "interrupted": tr("Прерван"), "error": tr("Ошибка"),
}


def stage_name(key, default=None):
    return tr(_STAGES.get(key, default or key))


def status_name(key, default=None):
    return tr(_STATUS.get(key, default or key))


def _display(value):
    if isinstance(value, (list, tuple)):
        return " × ".join(str(part) for part in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value) if value is not None else "—"


class ProjectLockError(RuntimeError):
    """The project cannot be acquired for this window."""


class MainWindow(QtWidgets.QMainWindow):
    """Coordinate stage views, project settings and one active worker job."""

    def __init__(self, project, parent=None, *, language=None, preferences=None, project_selected=True):
        super().__init__(parent)
        self.setWindowIcon(app_icon())
        install_parameter_wheel_guard(self)
        # Keep the existing namespace when changing the displayed product name.
        self.preferences = preferences if preferences is not None else QtCore.QSettings("FiberLab", "Desktop")
        selected_language = language or str(self.preferences.value("language", "en"))
        self.language = selected_language if selected_language in ("en", "ru", "he") else "en"
        set_language(self.language)
        self._apply_language_direction()
        self._font_family = configure_font()
        # The entry point constructs the durable project before opening the UI.
        from .project import Project, ProjectRevisionError
        from . import service
        self.Project, self.service, self.project = Project, service, project
        self._project_selected = project_selected
        self._project_lock = self._lock_project(project)
        self._training_dialog = None
        self._transitioning = False
        self._reload_required = False
        try:
            # A caller may reopen a project by handing back the detached object.
            # Only a fresh read under this lock can supply new write authority.
            try:
                project.require_current()
            except ProjectRevisionError:
                self.project = project = Project.load(project.path)
            self._editor_session = EditorSession(self)
            self._recovery_report = recover_project_settings(project)
        except Exception:
            self._project_lock.unlock()
            raise
        project.recover_interrupted()
        self._storage_report = self._migrate_storage(project)
        self.process = None
        self.request_path = None
        self._stdout_buffer = b""
        self._stderr_buffer = b""
        self._job_result = None
        self._job_error = None
        self._job_action = None
        self._job_settings_draft = None
        self._cancel_requested = False
        self._close_requested = False
        self._refreshing = False
        self._dark = self.preferences.value('appearance/dark', False, type=bool)
        self._ui_scale = 1.0
        self._scale_timer = QtCore.QTimer(self, singleShot=True, interval=100)
        self._scale_timer.timeout.connect(self._update_interface_scale)
        self._native_preview_request = None
        self._job_buttons = []
        self._tile_records = []
        self._dataset_error = None
        self._selected_tile = None
        self._manual_report = {}
        self._elapsed_timer = QtCore.QElapsedTimer()
        self._elapsed_update = QtCore.QTimer(self)
        self._elapsed_update.setInterval(1000)
        self._elapsed_update.timeout.connect(self._update_elapsed)
        self._manifest = None
        self._result_tile_dialog = None
        self._mask_label_return = None
        self._feature_annotation = None
        self._settings_fields = {}
        self._loaded_setting_values = {}
        self._workspaces = {}
        self._syncing_object = False
        self._busy = False
        self._archiving = False
        self._black_scan_attempts = set()
        self._overview_repair_attempts = set()
        self._overview_inclusion_stale = False
        self._settings_loading = False
        self._editor_profile = read_profile(self.preferences)
        self._factory_profile = read_factory_profile(self.preferences)
        self._help_center = None
        self._source_pixel_size = None
        self._settings_notice_dismissed = False
        self._saved_settings_snapshot = (dict(project.settings), calibration_mode(project))
        self._draft_settings = PipelineSettings.from_dict(project.settings).to_dict()
        self._calibration_mode = calibration_mode(project)
        self._manual_calibration = project.settings.get('pixel_size_um')
        self._preview_source_id = None
        self._has_preparation_cache = False
        self._quick_preview_task = None
        self._quick_preview_key = None
        self.setMinimumSize(*_MINIMUM_WINDOW_SIZE)
        self.resize(1380, 960)
        self._build_ui()
        self._apply_theme()
        geometry = self.preferences.value("main/geometry")
        if isinstance(geometry, QtCore.QByteArray):
            self.restoreGeometry(geometry)
        self.refresh_project()
        self._show_recovery_notice()
        if self._storage_report.get('changed'):
            self._log(tr('Folder names updated. Original project backup: {path}', path=self._storage_report['backup']))
        elif self._storage_report.get('error'):
            self._log(tr('Folder rename postponed: {error}', error=self._storage_report['error']))

    @staticmethod
    def _migrate_storage(project):
        from .storage_migration import migrate_storage_names
        try:
            return migrate_storage_names(project)
        except (OSError, ValueError, KeyError, TypeError) as error:
            return dict(changed=False, error=str(error))

    def _apply_language_direction(self):
        locale = {"en": "en_US", "ru": "ru_RU", "he": "he_IL"}[self.language]
        self.setLocale(QtCore.QLocale(locale))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if self.language == "he"
                                else QtCore.Qt.LayoutDirection.LeftToRight)

    def _button(self, text, callback, primary=False, job_sensitive=True, *, button_role=None):
        button = QtWidgets.QPushButton(text)
        button.clicked.connect(callback)
        if primary:
            button.setProperty("primary", True)
        icon = {
            'new_project': 'new', 'open_project': 'open', 'save_project': 'save', 'open_settings': 'levels',
            'add_sources': 'new', 'connect_dataset': 'open', 'preview_source': 'zoom_in',
            'open_channel_composite': 'compare', 'open_preparation_resolution': 'enlarge',
            'edit_selected_tile': 'edit', 'preview_selected_tile': 'zoom_in',
            'open_source_viewer': 'enlarge', 'prepare_sources': 'run', 'extract_features': 'run',
            'open_pixel_segmentation': 'edit', 'open_result_tile': 'enlarge',
            'edit_result_mask': 'edit',
            'use_saved_tile_edit': 'open', 'restore_prepared_tile': 'undo', 'open_detailed_map': 'enlarge',
            'finish_review': 'apply',
            'export_results': 'export', 'export_analysis_filtered': 'export',
            'export_excel': 'export', 'export_ml': 'export',
        }.get(getattr(callback, '__name__', ''))
        role = button_role or {'new': 'add', 'apply': 'add', 'save': 'save',
                               'export': 'save', 'edit': 'draw'}.get(icon)
        if role:
            button.setProperty('buttonRole', role)
        if icon:
            button.setProperty('workflowIcon', icon)
            button.setIcon(tool_icon(button, icon))
            size_action(button, self.width())
        if job_sensitive:
            self._job_buttons.append(button)
        return button

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_scale_timer'):
            self._scale_timer.start()
        for button in self.findChildren(QtWidgets.QPushButton):
            if button.property('workflowIcon'):
                size_action(button, self.width())

    def set_language(self, language, persist=True):
        """Change presentation only; scientific settings and identifiers stay stable."""
        if language not in ("en", "ru", "he") or language == self.language or self.process is not None:
            return
        editors = prepare_transition(self)
        if editors is None:
            return
        try:
            if not self._reload_required:
                self._persist_settings(skip_invalid=True)
        except Exception as error:
            self._error(error)
            return
        source_checks = {self.source_table.item(row, 0).data(QtCore.Qt.ItemDataRole.UserRole):
                         self.source_table.item(row, 0).checkState() for row in range(self.source_table.rowCount())}
        state = dict(page=self.sidebar.currentRow(), tile_search=self.tile_search.text(),
                     image_tools=self.soloimage.capture(),
                     models=self.model_evaluation.capture_options(),
                     class_colors=self.segmentation_review.class_colors.isChecked(),
                     mask_mode=self.objects_page.masks.mode,
                     object_mode=self.object_modes.currentIndex(), advance=self.classifier.auto_advance.isChecked(),
                     object_queue=list(self.objects_page.queue),
                     segmentation_tile=self.segmentation_review.record['id'] if self.segmentation_review.record else None,
                     segmentation_ids=self.segmentation_review.selected_ids(), segmentation_tab=self.segmentation_review.tabs.currentIndex(),
                     analysis_tab=self.analytics.tabs.currentIndex(), analysis_search=self.analytics.table.search.text(),
                     measurements=self.measurements.capture(),
                     analysis_class=self.analytics.table.class_filter.currentData(),
                     tile_filter=self.tile_filter.currentData(), tile_tab=self.tile_tabs.currentIndex(),
                     gallery=self.object_gallery.filter_state(), review_tab=self.review_tabs.currentIndex(),
                     manual_calibration=self._manual_calibration,
                     preview_tab=self.preview_tabs.currentIndex(),
                     preview_source=self.preview_source_combo.currentData(),
                     preview_files=[(view.filename, view.ruler.scale)
                                    for view in (self.input_preview, self.filtered_preview, self.protective_preview)],
                     result_search=self.results_table.search.text(), result_class=self.results_table.class_filter.currentData(),
                     object=self.results_table.selected_row(), pending_class=self.classifier.class_combo.currentData(),
                     tile=self._selected_tile.get("id") if self._selected_tile else None,
                     draft=self.collect_settings(), source_row=self.source_table.currentRow(), log=self.log.toPlainText(),
                     log_visible=self.show_log.isChecked(), elapsed=self.elapsed_label.text())
        retire_editors(self, editors)
        self._editor_session = EditorSession(self)
        self._save_panel_layouts(dispose=True)
        self.language = language
        status = self.findChild(QtWidgets.QStatusBar)
        if status:
            status.clearMessage()
        set_language(language)
        self._apply_language_direction()
        if persist:
            self.preferences.setValue("language", language)
            self.preferences.sync()
        self._job_buttons, self._settings_fields, self._workspaces = [], {}, {}
        self._loaded_setting_values = {}
        old = self.takeCentralWidget()
        old.deleteLater()
        self._build_ui()
        self._apply_theme()
        self.refresh_project()
        self._load_settings(state["draft"])
        self._manual_calibration = state['manual_calibration']
        self.objects_page.masks.select_mode(state['mask_mode'])
        self.sidebar.setCurrentRow(state["page"])
        self.model_evaluation.restore_options(state['models'])
        self.analytics.tabs.setCurrentIndex(state['analysis_tab'])
        self.measurements.restore(state['measurements'])
        self.analytics.table.search.setText(state['analysis_search'])
        self.analytics.table.class_filter.setCurrentIndex(max(0,self.analytics.table.class_filter.findData(state['analysis_class'])))
        self.tile_search.setText(state["tile_search"])
        self.tile_filter.setCurrentIndex(max(0, self.tile_filter.findData(state["tile_filter"])))
        if state["tile"] is not None:
            self._select_tile_id(state["tile"], clear_filter=False)
        self.tile_tabs.setCurrentIndex(state["tile_tab"])
        self.results_table.search.setText(state["result_search"])
        self.results_table.class_filter.setCurrentIndex(max(0, self.results_table.class_filter.findData(state["result_class"])))
        self.object_gallery.set_filter_state(state["gallery"])
        self.review_tabs.setCurrentIndex(state["review_tab"])
        self.preview_tabs.setCurrentIndex(state["preview_tab"])
        if state["object"]:
            self.results_table.select_object(state["object"].get("Tile_Name"), state["object"].get("Object_ID"))
            self.classifier.class_combo.setCurrentIndex(max(0, self.classifier.class_combo.findData(state["pending_class"])))
        for row in range(self.source_table.rowCount()):
            item = self.source_table.item(row, 0)
            if item.data(QtCore.Qt.ItemDataRole.UserRole) in source_checks:
                item.setCheckState(source_checks[item.data(QtCore.Qt.ItemDataRole.UserRole)])
        if state["source_row"] >= 0:
            self.source_table.selectRow(state["source_row"])
        if self.preview_source_combo.currentData() == state['preview_source']:
            # A language rebuild can restore a file already shown outside the
            # saved preview registry, provided the same source is selected.
            for view, (filename, scale) in zip(
                    (self.input_preview, self.filtered_preview, self.protective_preview), state['preview_files']):
                if filename and not view.filename and Path(filename).is_file():
                    view.set_image(filename, ruler_scale=scale)
        self.log.setPlainText(state["log"])
        self.show_log.setChecked(state["log_visible"])
        self.elapsed_label.setText(state["elapsed"])
        if state['segmentation_tile'] is not None:
            self.segmentation_review.select_tile(state['segmentation_tile'])
            self.segmentation_review.select_ids(state['segmentation_ids'])
        self.segmentation_review.tabs.setCurrentIndex(state['segmentation_tab'])
        self.segmentation_review.class_colors.setChecked(state['class_colors'])
        self.object_modes.setCurrentIndex(state['object_mode'])
        self.classifier.auto_advance.setChecked(state['advance'])
        if state['object_mode'] in (CLASSES, FEATURES):
            self.objects_page.queue = state['object_queue']
            self.objects_page._populate()
            context = self.objects_page._identity()
            if state['segmentation_ids'] and context:
                ident = state['segmentation_ids'][0]
                if ident in self.objects_page.available:
                    self.objects_page.pick(context[2], ident)
                else:
                    self.objects_page.pending = (*context, ident)
        self.soloimage.restore(state['image_tools'])
        if self._help_center is not None:
            self._help_center.retranslate(language)
            self._help_center.refresh_settings(self._help_settings())

    def _language_changed(self, *_):
        language = self.language_combo.currentData()
        if language and language != self.language:
            self.set_language(language)
            if self.language != language:
                with QtCore.QSignalBlocker(self.language_combo):
                    self.language_combo.setCurrentIndex(self.language_combo.findData(self.language))

    def _form_row(self, form, title, field, key):
        label = QtWidgets.QWidget()
        label_layout = QtWidgets.QHBoxLayout(label)
        label_layout.setContentsMargins(0, 0, 0, 0)
        label_layout.addWidget(QtWidgets.QLabel(tr(title)), 1)
        label_layout.addWidget(help_label(key))
        attach_help(field, key)
        field.setProperty("parameterTitle", tr(title))
        form.addRow(label, field)

    @staticmethod
    def _lock_project(project):
        # Hold the project lock while workers write on behalf of this window.
        # Reject a second open immediately so the UI does not block.
        lock = QtCore.QLockFile(str(project.path) + ".lock")
        if not lock.tryLock(0):
            raise ProjectLockError(tr("Этот проект уже открыт в другом окне SoLoData. Закройте его или выберите другой проект."))
        return lock

    def _switch_project(self, project, *, editors=None):
        """Acquire and validate the next project before releasing the current one."""
        from .project import LAST_PROJECT_KEY
        if self.process is not None or self._transitioning:
            return False
        same = Path(project.path).resolve() == Path(self.project.path).resolve()
        candidate_lock = self._project_lock if same else self._lock_project(project)
        try:
            if editors is None:
                editors = prepare_transition(self)
            if editors is None:
                if not same:
                    candidate_lock.unlock()
                return False
            if not same and not self._reload_required:
                self._persist_settings(skip_invalid=True)
            # A same-path retry must use the bytes on disk under the retained lock.
            project = self.Project.load(project.path)
            recovery_report = recover_project_settings(project)
            project.recover_interrupted()
            storage_report = self._migrate_storage(project)
            project.require_current()
        except Exception:
            if not same:
                candidate_lock.unlock()
            raise
        retire_editors(self, editors)
        self.project.block_writes()
        if not same:
            self._project_lock.unlock()
        self.project, self._project_lock = project, candidate_lock
        self._project_selected = True
        self._editor_session = EditorSession(self)
        self._reload_required = False
        self.pages.setEnabled(True)
        self.archive_action.setEnabled(True)
        self.statusBar().clearMessage()
        self._black_scan_attempts.clear()
        self._overview_repair_attempts.clear()
        self._recovery_report = recovery_report
        self._recovery_logged = False
        self._saved_settings_snapshot = (dict(project.settings), calibration_mode(project))
        self._draft_settings = PipelineSettings.from_dict(project.settings).to_dict()
        self._calibration_mode = calibration_mode(project)
        self.calibration_mode_combo.blockSignals(True)
        self.calibration_mode_combo.setCurrentIndex(self.calibration_mode_combo.findData(self._calibration_mode))
        self.calibration_mode_combo.blockSignals(False)
        self._settings_notice_dismissed = False
        self._storage_report = storage_report
        self._reset_preparation_previews()
        self.refresh_project()
        self._show_recovery_notice()
        self.preferences.setValue(LAST_PROJECT_KEY, self.project.path)
        self._set_busy(False)
        return True

    @staticmethod
    def _note(text):
        label = QtWidgets.QLabel(text)
        label.setWordWrap(True)
        label.setObjectName("muted")
        return label

    def _build_ui(self):
        central = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(central)
        outer.setContentsMargins(15, 10, 15, 6)
        outer.setSpacing(10)
        header = QtWidgets.QFrame()
        header.setObjectName('workspaceHeader')
        top = QtWidgets.QHBoxLayout(header)
        top.setContentsMargins(6, 2, 6, 10)
        top.setSpacing(8)
        mark = QtWidgets.QLabel()
        mark.setPixmap(self.windowIcon().pixmap(34, 34))
        top.addWidget(mark)
        identity = QtWidgets.QVBoxLayout()
        identity.setSpacing(0)
        brand = QtWidgets.QLabel("SoLoData")
        brand.setObjectName("brand")
        identity.addWidget(brand)
        self.project_name = QtWidgets.QLabel()
        self.project_name.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.project_name.setObjectName("projectName")
        self.project_name.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        identity.addWidget(self.project_name)
        for label in (brand, self.project_name):
            label.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
            label.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight if self.language == 'he'
                               else QtCore.Qt.AlignmentFlag.AlignLeft)
        top.addLayout(identity, 1)

        self.project_menu_button = QtWidgets.QToolButton()
        self.project_menu_button.setObjectName('projectMenu')
        self.project_menu_button.setText(tr('Project'))
        self.project_menu_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.project_menu_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        project_menu = QtWidgets.QMenu(self.project_menu_button)
        project_menu.addAction(tr("Новый проект"), self.new_project)
        project_menu.addAction(tr("Открыть") + '…', self.open_project)
        self.project_save_action = project_menu.addAction(tr("Сохранить"), self.save_project)
        project_menu.addSeparator()
        self.archive_action = project_menu.addAction(tr('Save project to archive…'), self.save_project_to_archive)
        self.archive_action.setObjectName('archiveProject')
        self.project_menu_button.setMenu(project_menu)
        top.addWidget(self.project_menu_button)
        self.save_button = self._button(tr("Сохранить"), self.save_project)
        top.addWidget(self.save_button)
        top.addWidget(self._button(tr('Settings…'), self.open_settings))
        self.theme_button = self._button(tr("Тёмная тема"), self.toggle_theme, job_sensitive=False)
        top.addWidget(self.theme_button)
        self.help_button = QtWidgets.QToolButton()
        self.help_button.setText(tr("Help"))
        self.help_button.setObjectName("applicationHelp")
        self.help_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.help_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.help_button.clicked.connect(lambda: self.show_help())
        self.help_menu = QtWidgets.QMenu(self.help_button)
        self.help_menu.addAction(tr("Application guide · F1"), lambda: self.show_help("getting_started"))
        self.help_menu.addAction(tr("Find a command · Ctrl+Shift+P"), self.find_command)
        self.help_menu.addAction(tr("Parameter reference"), lambda: self.show_help("parameters"))
        self.help_menu.addAction(tr("Settings and recovery"), lambda: self.show_help("recovery"))
        self.database_action = self.help_menu.addAction(tr('Project database…'), self.open_project_database)
        self.help_menu.addSeparator()
        self.restore_defaults_action = self.help_menu.addAction(tr("Restore factory defaults"), self.restore_factory_settings)
        self.restore_saved_action = self.help_menu.addAction(tr("Restore saved settings"), self.restore_saved_settings)
        self.help_button.setMenu(self.help_menu)
        top.addWidget(self.help_button)
        top.addWidget(QtWidgets.QLabel(tr("Language")))
        self.language_combo = QtWidgets.QComboBox()
        # Qt clips the Hebrew label beside an item icon in a mirrored combo.
        # Keep the multilingual picker stable while the header itself mirrors.
        self.language_combo.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.language_combo.addItem("English", "en")
        self.language_combo.addItem("Русский", "ru")
        self.language_combo.addItem("עברית", "he")
        self.language_combo.setCurrentIndex(self.language_combo.findData(self.language))
        attach_help(self.language_combo, "language")
        self.language_combo.currentIndexChanged.connect(self._language_changed)
        top.addWidget(self.language_combo)
        top.addWidget(help_label("language"))
        outer.addWidget(header)

        self.project_prompt = QtWidgets.QFrame()
        self.project_prompt.setObjectName('projectPrompt')
        prompt = QtWidgets.QHBoxLayout(self.project_prompt)
        prompt.setContentsMargins(12, 6, 12, 6)
        message = QtWidgets.QLabel(tr('Create or open a project to add images or prepared tiles.'))
        message.setWordWrap(True)
        prompt.addWidget(message, 1)
        prompt.addWidget(self._button(tr('Новый проект'), self.new_project, True))
        prompt.addWidget(self._button(tr('Открыть') + '…', self.open_project))
        outer.addWidget(self.project_prompt)

        self.settings_feedback = QtWidgets.QFrame()
        feedback_layout = QtWidgets.QHBoxLayout(self.settings_feedback)
        feedback_layout.setContentsMargins(8, 5, 8, 5)
        self.settings_feedback_text = QtWidgets.QLabel()
        self.settings_feedback_text.setWordWrap(True)
        feedback_layout.addWidget(self.settings_feedback_text, 1)
        self.settings_feedback_help = QtWidgets.QPushButton(tr("Explain"))
        self.settings_feedback_help.clicked.connect(self._explain_setting_issue)
        feedback_layout.addWidget(self.settings_feedback_help)
        self.settings_feedback_restore = QtWidgets.QPushButton(tr("Restore saved settings"))
        self.settings_feedback_restore.clicked.connect(self.restore_saved_settings)
        feedback_layout.addWidget(self.settings_feedback_restore)
        self.settings_feedback_close = QtWidgets.QToolButton()
        self.settings_feedback_close.setText("×")
        self.settings_feedback_close.setAccessibleName(tr("Dismiss notice"))
        self.settings_feedback_close.clicked.connect(self._dismiss_settings_notice)
        feedback_layout.addWidget(self.settings_feedback_close)
        outer.addWidget(self.settings_feedback)
        self.settings_feedback.hide()

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(14)
        self.sidebar = QtWidgets.QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setIconSize(QtCore.QSize(18, 18))
        self.sidebar.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label in _PAGE_TITLES:
            self.sidebar.addItem(tr(label))
        self.sidebar.setSpacing(3)
        self.sidebar.currentRowChanged.connect(self._change_page)
        body.addWidget(self.sidebar)
        content = QtWidgets.QWidget()
        content_layout = QtWidgets.QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)
        heading = QtWidgets.QHBoxLayout()
        self.page_title = QtWidgets.QLabel(tr("Data"))
        self.page_title.setObjectName("pageTitle")
        heading.addWidget(self.page_title, 1)
        self.panels_button = QtWidgets.QToolButton()
        self.panels_button.setText(tr("Panels"))
        self.panels_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.panels_menu = QtWidgets.QMenu(self.panels_button)
        self.panels_menu.aboutToShow.connect(self._populate_panels_menu)
        self.panels_button.setMenu(self.panels_menu)
        self.panels_button.setToolTip(tr('Show hidden panels or reset the layout for this stage.'))
        dataset_label = QtWidgets.QLabel(tr("Набор:"))
        dataset_label.setObjectName("muted")
        heading.addWidget(dataset_label)
        self.dataset_combo = QtWidgets.QComboBox()
        self.dataset_combo.setMinimumWidth(205)
        self.dataset_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.dataset_combo.setMinimumContentsLength(30)
        self.dataset_combo.setPlaceholderText(tr("No prepared datasets"))
        attach_help(self.dataset_combo, "dataset")
        dataset_label.setBuddy(self.dataset_combo)
        self.dataset_combo.currentIndexChanged.connect(self._dataset_changed)
        heading.addWidget(self.dataset_combo)
        self.dataset_actions = DatasetActions(self)
        heading.addWidget(self.dataset_actions)
        project_menu.addMenu(self.dataset_actions.menu())
        dataset_help = help_label("dataset")
        heading.addWidget(dataset_help)
        open_tiles = self._button(tr("Открыть тайлы…"), self.connect_dataset)
        attach_help(open_tiles, "open_tiles")
        heading.addWidget(open_tiles)
        self.open_tiles_in_header = open_tiles
        self.open_tiles_in_header.setAccessibleName(tr('Открыть тайлы…'))
        self._heading_layout = heading
        self._dataset_heading = (dataset_label, self.dataset_combo, self.dataset_actions, dataset_help)
        heading.addWidget(self.panels_button)
        content_layout.addLayout(heading)
        self.dataset_status = self._note(tr("Добавьте изображения или подключите готовую нарезку"))
        content_layout.addWidget(self.dataset_status)
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self._sources_page())
        self.pages.addWidget(self._prepare_page())
        self.pages.addWidget(self._tiles_page())
        self.objects_page = ObjectWorkspace(self, self._labels_page(), self._results_page())
        self.object_modes = self.objects_page.modes
        self.pages.addWidget(self.objects_page)
        self.analytics = AnalysisPage()
        self.measurements = MeasurementTab(self)
        self.pages.addWidget(self.analytics)
        self.model_evaluation = ModelEvaluationPage(self)
        self.segmentation_review.tiles.currentIndexChanged.connect(self.model_evaluation.workspace.sync_tiles)
        self.pages.addWidget(self.model_evaluation)
        self.soloimage = SoLoImage(self)
        self.pages.addWidget(self.soloimage)
        self.segmentation_review.tile_changing.connect(self._update_layer_actions)
        self.open_analysis_object = self._button(tr('Open object'), self.objects_page.open_result)
        self.open_analysis_object.setEnabled(False)
        self.analytics.table.table.itemSelectionChanged.connect(self._update_analysis_target)
        self.analytics.tabs.currentChanged.connect(self._update_analysis_target)
        self.analytics.table.layout().addWidget(attach_help(self.open_analysis_object, 'object_features'))
        self.analytics.table.table.itemDoubleClicked.connect(self.objects_page.open_result)
        for label, callback, key in (
                ('Обновить результаты', self.refresh_results, 'refresh_results'),
                ('Экспорт всей таблицы', self.export_results, 'results'),
                ('Экспорт видимых строк', self.export_analysis_filtered, 'results'),
                ('Export Excel workbook', self.export_excel, 'excel_export'),
                ('Export ML bundle', self.export_ml, 'ml_bundle')):
            self.analytics.actions.addWidget(attach_help(self._button(tr(label),callback),key))
        content_layout.addWidget(self.pages, 1)
        body.addWidget(content, 1)
        outer.addLayout(body, 1)

        footer = QtWidgets.QFrame()
        footer.setObjectName('workspaceFooter')
        job_line = QtWidgets.QHBoxLayout(footer)
        job_line.setContentsMargins(6, 5, 6, 0)
        self.job_status = QtWidgets.QLabel(tr("Готов к работе"))
        self.job_status.setObjectName('jobStatus')
        self.job_status.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        job_line.addWidget(self.job_status, 1)
        self.save_feedback = self._note(tr('Project saved'))
        self.save_feedback.hide()
        job_line.addWidget(self.save_feedback)
        self._save_feedback_timer = QtCore.QTimer(self.save_feedback, singleShot=True, interval=4500)
        self._save_feedback_timer.timeout.connect(self.save_feedback.hide)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setMaximumWidth(330)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.hide()
        job_line.addWidget(self.progress)
        self.cancel_button = QtWidgets.QPushButton(tr("Остановить"))
        self.cancel_button.setEnabled(False)
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self.cancel_job)
        job_line.addWidget(self.cancel_button)
        self.elapsed_label = QtWidgets.QLabel("")
        self.elapsed_label.setObjectName("muted")
        job_line.addWidget(self.elapsed_label)
        self.show_log = QtWidgets.QCheckBox(tr("Журнал"))
        self.show_log.setChecked(self.preferences.value('main/log-visible', False, type=bool))
        job_line.addWidget(self.show_log)
        outer.addWidget(footer)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(140)
        self.log.setMinimumHeight(65)
        self.log.document().setMaximumBlockCount(1800)
        self.log.setVisible(self.show_log.isChecked())
        self.show_log.toggled.connect(self.log.setVisible)
        self.show_log.toggled.connect(lambda visible: self.preferences.setValue('main/log-visible', visible))
        outer.addWidget(self.log)
        self.setCentralWidget(central)
        self.sidebar.setCurrentRow(0)
        self._watch_settings()
        for badge in central.findChildren(QtWidgets.QLabel, "helpBadge"):
            badge.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            badge.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
            badge.setAccessibleName(tr("Open help"))
            badge.installEventFilter(self)
        if not hasattr(self, "_help_shortcut"):
            self._command_shortcut = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Shift+P"), self)
            self._command_shortcut.activated.connect(self.find_command)
            self._help_shortcut = QtGui.QShortcut(QtGui.QKeySequence("F1"), self)
            self._help_shortcut.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
            self._help_shortcut.activated.connect(self._contextual_help)
            # An owned floating dock can match the same contextual F1 action.
            self._help_shortcut.activatedAmbiguously.connect(self._contextual_help)
        self._apply_reading_directions()

    def find_command(self):
        self.sidebar.setCurrentRow(self.pages.indexOf(self.soloimage))
        if self.pages.currentWidget() is self.soloimage:
            self.soloimage.query.setFocus()
            self.soloimage.query.selectAll()

    def _update_layer_actions(self, *_):
        ready = self._project_selected and not (self._busy or self._reload_required or self._archiving)
        self.source_layers.setEnabled(ready and self._preview_source_id is not None)
        self.tile_layers.setEnabled(ready and bool(current_tile(self)[1]))
        if self.pages.currentWidget() is self.soloimage:
            self.soloimage.refresh()

    def open_source_layers(self):
        source = next((s for s in self.project.sources if s['id'] == self._preview_source_id), None)
        if source:
            settings = self.collect_settings()
            open_layers(self, source=source, channel=settings['channel'], plane=settings['plane'], settings=settings)

    def _workspace(self, key):
        workspace = DockWorkspace(key, self.preferences)
        self._workspaces[key] = workspace
        return workspace

    def _update_analysis_target(self, *_):
        self.open_analysis_object.setEnabled(not self._busy and bool(self.results_table.source_path)
                                             and bool(row_key(self.analytics.table.selected_row())))

    def _workspace_key(self, row):
        # Preserve the persisted gallery docks under their original key.
        if row == OBJECTS and self.object_modes.currentIndex() == GALLERY:
            return 'results'
        if row == OBJECTS and self.objects_page.stack.currentWidget() is self.objects_page.masks:
            return None
        return _PAGE_WORKSPACE[row]

    def _populate_panels_menu(self):
        key = self._workspace_key(self.pages.currentIndex())
        if key in self._workspaces:
            self._workspaces[key].populate_menu(self.panels_menu)

    def _save_panel_layouts(self, dispose=False):
        self.preferences.setValue('workspaces/tiles/vertical_split', self.tile_splitter.saveState())
        self.preferences.setValue('workspaces/tiles/vertical_split_scale', self._ui_scale)
        self.preferences.setValue('workspaces/preparation/comparison', self.preview_comparison.saveState())
        self.preferences.setValue('workspaces/segmentation/comparison', self.segmentation_review.comparison.saveState())
        for workspace in self._workspaces.values():
            workspace.dispose() if dispose else workspace.save_layout()
        if dispose:
            self.object_gallery.dispose()
            self.classifier.dispose()
        self.preferences.sync()

    def _apply_reading_directions(self):
        """Keep image coordinates, numbers and file identifiers LTR in Hebrew."""
        ltr = QtCore.Qt.LayoutDirection.LeftToRight
        for field in self._settings_fields.values():
            if isinstance(field, QtWidgets.QAbstractSpinBox):
                field.setLayoutDirection(ltr)
        for table in (self.source_table, self.results_table.table):
            table.setLayoutDirection(ltr)
        for viewer in self.findChildren(ImageViewer):
            viewer.view.setLayoutDirection(ltr)
        self.log.setLayoutDirection(ltr)
        self.exclude_specs.setLayoutDirection(ltr)

    def _help_settings(self):
        return help_settings(self.collect_settings(), self._calibration_mode, self._source_pixel_size)

    def show_help(self, key="getting_started"):
        values = self._help_settings()
        if self._help_center is None:
            self._help_center = HelpCenter(parent=self, current_settings=values, language=self.language)
        else:
            self._help_center.refresh_settings(values)
        if key in FACTORY_DEFAULTS:
            self._help_center.open_parameter(key)
        else:
            self._help_center.open_topic(key or "getting_started")
        self._help_center.show()
        self._help_center.raise_()
        self._help_center.activateWindow()

    def _contextual_help(self):
        widget = QtWidgets.QApplication.focusWidget()
        while widget is not None:
            key = widget.property("helpKey")
            if key:
                self.show_help(key)
                return
            widget = widget.parentWidget()
        self.show_help(_PAGE_HELP[self.sidebar.currentRow()])

    def eventFilter(self, watched, event):
        if isinstance(watched, QtWidgets.QLabel) and watched.objectName() == "helpBadge":
            activated = (event.type() == QtCore.QEvent.Type.MouseButtonRelease
                         and event.button() == QtCore.Qt.MouseButton.LeftButton)
            activated |= (event.type() == QtCore.QEvent.Type.KeyPress
                          and event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter, QtCore.Qt.Key.Key_Space))
            if activated:
                key = watched.property("helpKey")
                if not key:
                    key = _PAGE_HELP[self.sidebar.currentRow()]
                self.show_help(key)
                return True
        return super().eventFilter(watched, event)

    def _watch_settings(self):
        for key, field in self._settings_fields.items():
            signal = field.toggled if isinstance(field, QtWidgets.QCheckBox) else field.valueChanged
            signal.connect(self._settings_changed)
            field.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            field.customContextMenuRequested.connect(lambda position, k=key, w=field: self._parameter_menu(w, k, position))
            if isinstance(field, QtWidgets.QAbstractSpinBox):
                editor = field.lineEdit()
                editor.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
                editor.customContextMenuRequested.connect(lambda position, k=key, w=editor: self._parameter_menu(w, k, position))

    def _parameter_menu(self, widget, key, position):
        menu = widget.createStandardContextMenu() if isinstance(widget, QtWidgets.QLineEdit) else QtWidgets.QMenu(widget)
        if menu.actions():
            menu.addSeparator()
        menu.addAction(tr("Explain this parameter"), lambda: self.show_help(key))
        action = menu.addAction(tr("Use factory default"), lambda: self._restore_parameter(key))
        action.setEnabled(not self._busy and self.collect_settings()[key] != self._factory_profile['processing'][key])
        menu.exec(widget.mapToGlobal(position))

    def _restore_parameter(self, key):
        if self._busy:
            return
        values = self.collect_settings()
        values[key] = self._factory_profile['processing'][key]
        self._load_settings(values)

    def _settings_changed(self, *_):
        if not self._settings_loading:
            self._refresh_settings_validation()
            self._request_quick_preview()
            if self._help_center is not None:
                self._help_center.refresh_settings(self._help_settings())

    def _setting_title(self, key):
        try:
            entry = parameter_entry(key, language=self.language)
            return entry['title'] if entry else key
        except (KeyError, TypeError):
            return key

    def _refresh_settings_validation(self):
        if not hasattr(self, "settings_feedback"):
            return []
        from src.app_settings import inspect_settings
        values = self.collect_settings()
        self.restore_defaults_action.setEnabled(not self._busy and (
            values != self._factory_profile['processing']
            or self._calibration_mode != self._factory_profile['calibration_mode']))
        end_range = search_window_end_range(values['target_size'])
        shift_limits = straight_shift_limits(values['target_size'], values['search_window_end'])
        end_field = self._settings_fields['search_window_end']
        # Keep a previously entered value visible after shrinking the tile.
        end_field.setMaximum(max(end_field.value(), min(end_range[1], 2147483647)))
        self._sync_straight_shift_sliders(shift_limits)
        issues = inspect_settings(values)
        invalid = {issue['field'] for issue in issues}
        for key, field in self._settings_fields.items():
            if field.property("invalidSetting") != (key in invalid):
                field.setProperty("invalidSetting", key in invalid)
                field.style().unpolish(field)
                field.style().polish(field)
        self.save_button.setEnabled(not issues and not self._busy and not self._reload_required)
        self.project_save_action.setEnabled(self.save_button.isEnabled())
        if issues:
            self._active_setting_issue = issues[0]['field']
            key = self._active_setting_issue
            entry = parameter_entry(key, language=self.language)
            allowed = entry['valid_range'] if entry else issues[0]['message']
            default = FACTORY_DEFAULTS.get(key, '—')
            if key == 'search_window_end':
                allowed = tr('Automatic or {range}', range=f'{end_range[0]}–{end_range[1]} px')
                default = tr('Automatic')
            if key in shift_limits:
                allowed = f"0–{shift_limits[key]} px"
                if key == 'straight_shift_left':
                    allowed = tr('Automatic or {range}', range=allowed)
                    default = tr('Automatic')
            self.settings_feedback_text.setText(tr(
                'Invalid setting: {name}. Allowed: {allowed}. Factory default: {default}.',
                name=self._setting_title(key), allowed=allowed, default=default))
            self._set_settings_notice_kind("error")
            self.settings_feedback_close.setVisible(False)
            self.settings_feedback_restore.setVisible(True)
            self.settings_feedback.show()
        elif not self._settings_notice_dismissed and self._recovery_report.get('changed'):
            self._show_recovery_notice()
        else:
            self.settings_feedback.hide()
        return issues

    def _explain_setting_issue(self):
        self.show_help(getattr(self, "_active_setting_issue", "recovery"))

    def _set_settings_notice_kind(self, kind):
        if self.settings_feedback.property("noticeKind") != kind:
            self.settings_feedback.setProperty("noticeKind", kind)
            self.settings_feedback.style().unpolish(self.settings_feedback)
            self.settings_feedback.style().polish(self.settings_feedback)

    def _dismiss_settings_notice(self):
        self._settings_notice_dismissed = True
        self.settings_feedback.hide()

    def _show_recovery_notice(self):
        report = self._recovery_report
        if not report.get('changed') or self._settings_notice_dismissed:
            return
        issues = report.get('issues') or []
        self._active_setting_issue = issues[0]['field'] if issues else "recovery"
        self.settings_feedback_text.setText(tr('Invalid saved settings were restored safely. The original project was backed up.'))
        self.settings_feedback_text.setToolTip(str(report.get('backup_path') or ''))
        self._set_settings_notice_kind("recovered")
        self.settings_feedback_close.setVisible(True)
        self.settings_feedback_restore.setVisible(False)
        self.settings_feedback.show()
        if hasattr(self, 'log') and not getattr(self, '_recovery_logged', False):
            self._log(tr('Settings recovery backup: {path}', path=report.get('backup_path', '')))
            self._recovery_logged = True

    def _persist_settings(self, skip_invalid=False):
        try:
            values = PipelineSettings.from_dict(self.collect_settings()).to_dict()
        except ValueError:
            if skip_invalid:
                return False
            raise
        if (skip_invalid and values == PipelineSettings.from_dict(self.project.settings).to_dict()
                and self._calibration_mode == calibration_mode(self.project)):
            return True
        self._save_processing_settings(values, self._calibration_mode)
        return True

    def _save_processing_settings(self, values, mode):
        """Commit the calibration mode with its value, or retain the previous pair."""
        previous = self.project.settings, self.project._extra_fields.copy()
        self.project.settings = values
        self.project._extra_fields['calibration_mode'] = mode
        try:
            self.project.save()
        except Exception:
            self.project.settings, self.project._extra_fields = previous
            raise
        self._saved_settings_snapshot = (dict(values), mode)

    def restore_factory_settings(self):
        if not self._busy:
            self._load_processing_settings(self._factory_profile['processing'],
                                           self._factory_profile['calibration_mode'])
            self.statusBar().showMessage(tr('Factory defaults restored. They apply to future processing.'), 8000)

    def restore_saved_settings(self):
        if not self._busy:
            values, mode = self._saved_settings_snapshot
            self._load_processing_settings(PipelineSettings.from_dict(values).to_dict(), mode)
            self.statusBar().showMessage(tr('Saved settings restored.'), 8000)

    def _load_processing_settings(self, values, mode):
        self._calibration_mode = mode
        with QtCore.QSignalBlocker(self.calibration_mode_combo):
            self.calibration_mode_combo.setCurrentIndex(self.calibration_mode_combo.findData(mode))
        self._load_settings(values)

    def open_settings(self):
        if self._busy:
            return
        profile = read_profile(self.preferences)
        dialog = SettingsDialog(self, self.collect_settings(), self._calibration_mode, profile, self._factory_profile,
                                automatic_pixel_size=self._source_pixel_size)
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        draft, remember = dialog.result_values, dialog.personal.isChecked()
        save_factory = dialog.save_factory.isChecked()
        ui_scale, cursor = dialog.ui_scale.currentData(), dialog.drawing_cursor.currentData()
        button_colors = dialog.button_colors.isChecked()
        dialog.deleteLater()
        if not accepted:
            return
        mode = draft['calibration_mode']
        try:
            self._save_processing_settings(draft['processing'], mode)
        except (OSError, ValueError) as error:
            self._error(error)
            return
        if save_factory:
            write_factory_profile(self.preferences, draft['processing'], mode)
            self._factory_profile = read_factory_profile(self.preferences)
        self._load_processing_settings(draft['processing'], mode)
        native = draft['mask']['annotate_native_tiles']
        editor = self.objects_page.masks.editor
        if editor is not None and native != profile['mask']['annotate_native_tiles']:
            editor.set_native_tiles(native)
        profile.update(tile=draft['tile'], mask=draft['mask'])
        if remember:
            profile.update(processing=draft['processing'], calibration_mode=mode)
        write_profile(self.preferences, profile)
        self._editor_profile = profile
        self.segmentation_review.editor_defaults = profile['mask']
        self.preferences.setValue('appearance/scale', ui_scale)
        self.preferences.setValue('appearance/drawing_cursor', cursor)
        self.preferences.setValue('appearance/button_colors', button_colors)
        self.preferences.sync()
        self._update_interface_scale()
        if self.property('buttonColors') != button_colors:
            self._apply_theme()
        self._log(tr("Проект сохранён: ") + str(self.project.path))

    def mask_editor_button(self, callback):
        button = self._button(tr('Mask editor…'), callback, primary=True)
        button.setProperty('workflowIcon', 'contour')
        button.setProperty('buttonRole', 'draw')
        button.setIcon(tool_icon(button, 'contour'))
        size_action(button, self.width())
        return attach_help(button, 'mask_start')

    def _sources_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(self._note(tr("Исходные изображения остаются на диске. Выберите изображения для подготовки или подключите существующий набор v3.")))
        actions = QtWidgets.QHBoxLayout()
        self.add_images_button = self._button(tr("Добавить изображения"), self.add_sources, True)
        actions.addWidget(self.add_images_button)
        self.open_tiles_button = self._button(tr("Открыть подготовленные тайлы"), self.connect_dataset)
        attach_help(self.open_tiles_button, "open_tiles")
        actions.addWidget(self.open_tiles_button)
        actions.addStretch()
        actions.addWidget(self._button(tr("К подготовке →"), lambda: self.sidebar.setCurrentRow(1)))
        layout.addLayout(actions)
        editors = QtWidgets.QHBoxLayout()
        sam = self.mask_editor_button(lambda: self.open_training_editor(source_id=self._selected_source_id()))
        editors.addWidget(sam)
        sam.setToolTip(tr('Manual drawing and SAM on the selected image'))
        microscopy = self._button(tr('2D Microscopy…'), self.open_microscopy)
        editors.addWidget(attach_help(microscopy, 'microscopy_2d'))
        editors.addWidget(help_label('microscopy_2d'))
        editors.addStretch()
        self.delete_image_button = self._button(tr('Delete image…'), self.delete_image, button_role='clear')
        self.restore_image_button = self._button(tr('Restore image…'), self.restore_image, button_role='add')
        for button in (self.delete_image_button, self.restore_image_button):
            editors.addWidget(attach_help(button, 'source_selection'))
        layout.addLayout(editors)
        self.source_table = QtWidgets.QTableWidget(0, 6)
        configure_table(self.source_table)
        self.source_table.setHorizontalHeaderLabels([tr("Выбор"), tr("Изображение"), tr("Размеры"), tr("Оси"), tr("Тип"), tr("Статус")])
        self.source_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.source_table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.source_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.source_table.verticalHeader().setVisible(False)
        self.source_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.source_table.itemSelectionChanged.connect(self._source_selected)
        self.source_table.itemChanged.connect(self._update_uint16_notice)
        attach_help(self.source_table, "source_selection")
        self.source_table.horizontalHeaderItem(0).setToolTip(self.source_table.toolTip())
        actions.addWidget(help_label("source_selection"))
        workspace = self._workspace("sources")
        workspace.add_panel("images", "Source images", self.source_table)
        workspace.finish_layout()
        layout.addWidget(workspace, 1)
        self.source_details = self._note(tr("Выберите строку, чтобы увидеть путь и свойства изображения. Галочки задают пакет обработки."))
        layout.addWidget(self.source_details)
        return page

    def _spin(self, key, low, high, default, decimal=False):
        field = ParameterDoubleSpinBox() if decimal else ParameterSpinBox()
        field.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.PlusMinus)
        field.setRange(low, high)
        if decimal:
            field.setDecimals(3)
            field.setSingleStep(.1)
        elif key in ("bridge_kernel_size", "buffer_kernel_size"):
            field.setSingleStep(2)
        field.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        field.setValue(default)
        self._settings_fields[key] = field
        attach_help(field, key)
        return field

    def _sync_straight_shift_sliders(self, limits):
        for key, slider in self._straight_shift_sliders.items():
            field = self._settings_fields[key]
            limit = min(limits[key], 2147483647)
            # Keep an out-of-range draft visible when the user shrinks the tile.
            field.setMaximum(max(field.value(), limit))
            with QtCore.QSignalBlocker(slider):
                slider.setMaximum(limit)
                slider.setValue(limit if field.value() == -1 else field.value())
            slider.setEnabled(field.isEnabled() and not field.isReadOnly())

    def _prepare_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        workspace = self._workspace("preparation")
        panel = QtWidgets.QWidget()
        panel_layout = QtWidgets.QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 12, 0)
        form = QtWidgets.QFormLayout()
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        self._form_row(form, tr("Размер модельного тайла"), self._spin("target_size", 64, 6000, 1500), "target_size")
        search = QtWidgets.QGroupBox(tr("Straight corridor search"))
        search_form = QtWidgets.QFormLayout(search)
        search_form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        self._straight_shift_sliders = {}
        factory_size = FACTORY_DEFAULTS['target_size']
        end_field = self._spin('search_window_end', -1, factory_size, -1)
        end_field.setSuffix(' px')
        end_field.setSpecialValueText(tr('Automatic'))
        self._form_row(search_form, 'Initial search window end', end_field, 'search_window_end')
        limits = straight_shift_limits(factory_size)
        for key, title in zip(STRAIGHT_SHIFT_FIELDS, ("Window shift left / up", "Window shift right / down")):
            default = FACTORY_DEFAULTS[key]
            field = self._spin(key, -1 if default is None else 0, limits[key], -1 if default is None else default)
            field.setSuffix(" px")
            if default is None:
                field.setSpecialValueText(tr("Automatic"))
            slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
            slider.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
            slider.setRange(0, limits[key])
            slider.setAccessibleName(tr(title))
            slider.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            slider.customContextMenuRequested.connect(
                lambda position, k=key, w=slider: self._parameter_menu(w, k, position))
            attach_help(slider, key)
            slider.valueChanged.connect(field.setValue)
            self._straight_shift_sliders[key] = slider
            row = QtWidgets.QWidget()
            row_layout = QtWidgets.QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(slider, 1)
            row_layout.addWidget(field)
            self._form_row(search_form, title, row, key)
        form.addRow(search)
        self._form_row(form, tr("Размер обзорной карты"), self._spin("overview_size", 200, 12000, 6000), "overview_size")
        self._form_row(form, tr("Канал (нумерация с 0)"), self._spin("channel", 0, 31, 0), "channel")
        plane = self._spin("plane", 0, 100000, 0)
        self._form_row(form, tr("Slice / frame (0-based)"), plane, "plane")
        pixel = self._spin("pixel_size_um", 0, 100000, 0, True)
        pixel.setDecimals(6)
        pixel.setSpecialValueText(tr("Не задана · исходные px"))
        calibration_row = QtWidgets.QWidget()
        calibration_layout = QtWidgets.QVBoxLayout(calibration_row)
        calibration_layout.setContentsMargins(0,0,0,0)
        self.calibration_mode_combo = QtWidgets.QComboBox()
        self.calibration_mode_combo.addItem(tr('From TIFF metadata'), 'auto')
        self.calibration_mode_combo.addItem(tr('Manual / source pixels'), 'manual')
        self.calibration_mode_combo.setCurrentIndex(self.calibration_mode_combo.findData(self._calibration_mode))
        attach_help(self.calibration_mode_combo, 'pixel_size_um')
        calibration_layout.addWidget(self.calibration_mode_combo)
        calibration_layout.addWidget(pixel)
        self.calibration_note = self._note('')
        calibration_layout.addWidget(self.calibration_note)
        self._form_row(form, tr("Калибровка µm/px"), calibration_row, "pixel_size_um")
        self.calibration_mode_combo.currentIndexChanged.connect(self._calibration_mode_changed)
        self.plane_note = self._note('')
        form.addRow(self.plane_note)
        for key, title in (("save_raw_tiles", tr("Сохранить raw-тайлы")),
                           ("enable_animations", tr("Сохранить анимации поиска")),
                           ("save_coverage_masks", tr("Сохранить модельные маски покрытия"))):
            widget = QtWidgets.QCheckBox(title)
            self._settings_fields[key] = widget
            attach_help(widget, key)
            row = QtWidgets.QWidget()
            row_layout = QtWidgets.QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(widget, 1)
            row_layout.addWidget(help_label(key))
            form.addRow(row)
        panel_layout.addLayout(form)
        panel_layout.addWidget(self._note(tr("Крупные объекты уменьшаются до модельного тайла целиком. Native-фрагменты сохраняют пространственный масштаб для измерений.")))
        advanced = QtWidgets.QGroupBox(tr("Choose filters"))
        advanced_layout = QtWidgets.QVBoxLayout(advanced)
        self._filter_parameter_groups = {}
        parameter_forms = {}
        filter_controls = (
            ("enable_bilateral", "Bilateral denoising", ("bilateral_d", "bilateral_sigma_color", "bilateral_sigma_space")),
            ("enable_tophat", "White top-hat", ("tophat_radius",)),
            ("enable_gamma", "Gamma correction", ("gamma",)),
            ("enable_closing", "Morphological closing", ("bridge_kernel_size",)),
            ("enable_dilation", "Protective dilation", ("buffer_kernel_size",)),
        )
        for key, title, parameter_keys in filter_controls:
            card = QtWidgets.QGroupBox()
            card_form = QtWidgets.QFormLayout(card)
            card_form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
            toggle = QtWidgets.QCheckBox(tr(title))
            toggle.setChecked(True)
            self._settings_fields[key] = toggle
            self._filter_parameter_groups[key] = parameter_keys
            attach_help(toggle, key)
            line = QtWidgets.QWidget()
            line_layout = QtWidgets.QHBoxLayout(line)
            line_layout.setContentsMargins(0, 0, 0, 0)
            line_layout.addWidget(toggle, 1)
            line_layout.addWidget(help_label(key))
            card_form.addRow(line)
            advanced_layout.addWidget(card)
            parameter_forms.update({name: card_form for name in parameter_keys})
            toggle.toggled.connect(self._update_filter_controls)
        routing = QtWidgets.QGroupBox(tr("Protective mask"))
        routing_form = QtWidgets.QFormLayout(routing)
        routing_form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        key = 'auto_protection'
        protection = QtWidgets.QCheckBox(parameter_entry(key)['title'])
        self._settings_fields[key] = protection
        attach_help(protection, key)
        protection.toggled.connect(self._update_filter_controls)
        routing_form.addRow(protection, help_label(key))
        for key, title, lo, hi, value, decimal in (
            ("bilateral_d", tr("Bilateral: размер"), 1, 51, 9, False),
            ("bilateral_sigma_color", tr("Bilateral: интенсивность"), 1, 500, 45, True),
            ("bilateral_sigma_space", tr("Bilateral: пространство"), 1, 500, 15, True),
            ("tophat_radius", tr("Top-hat: радиус"), 1, 1000, 85, False),
            ("gamma", "Gamma", .05, 10, 1.2, True),
            ("otsu_safety_factor", tr("Доля порога Otsu"), .01, 1, .25, True),
            ("bridge_kernel_size", tr("Соединение защитной маски"), 1, 101, 17, False),
            ("buffer_kernel_size", tr("Буфер защитной маски"), 1, 101, 5, False),
            ("min_corridor_width", tr("Минимальная ширина коридора"), 1, 500, 15, False),
        ):
            self._form_row(parameter_forms.get(key, routing_form), title, self._spin(key, lo, hi, value, decimal), key)
        advanced_layout.addWidget(routing)
        panel_layout.addWidget(advanced)
        panel_layout.addWidget(self._note(tr("Changes apply to new preparation. Existing tiles keep their saved filtering settings.")))
        panel_layout.addStretch()
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(330)
        self.preview_tabs = QtWidgets.QTabWidget()
        maximum = max(TIFF_VIEW_DEFAULTS['preview_sides'])
        self.input_preview = ImageViewer(empty_text=tr("Предпросмотр снимка"), maximum=maximum)
        self.filtered_preview = ImageViewer(empty_text=tr("Здесь появится отфильтрованное изображение"), maximum=maximum)
        self.protective_preview = ImageViewer(empty_text=tr("Здесь появится защитная маска"), maximum=maximum)
        self.preview_tabs.addTab(self.input_preview, tr("Исходный канал"))
        self.preview_tabs.addTab(self.filtered_preview, tr("Фильтрация"))
        self.preview_tabs.addTab(self.protective_preview, tr("Защитная маска"))
        self.preparation_views = (self.input_preview, self.filtered_preview, self.protective_preview)
        for field in ('channel', 'plane'):
            self._settings_fields[field].valueChanged.connect(self._preview_plane_changed)
        for index, (view, key) in enumerate(zip(self.preparation_views, ('prep_source', 'prep_filtering', 'prep_mask'))):
            view.set_view_help(key)
            view.resolution_action = lambda i=index: self.open_preparation_resolution(i)
            self.preview_tabs.setTabToolTip(index, view.view.toolTip())
        self.preview_comparison = add_comparison(self.preview_tabs, 0, 1, 'preparation', selectable_indices=(0, 1, 2))
        self._has_preparation_cache = False
        self._quick_preview_key = None
        saved_split = self.preferences.value('workspaces/preparation/comparison')
        if isinstance(saved_split, QtCore.QByteArray):
            self.preview_comparison.restoreState(saved_split)
        workspace.after_reset = lambda: self.preview_comparison.setSizes([1, 1])
        workspace.add_panel("settings", "Processing settings", scroll)
        images = QtWidgets.QWidget()
        images_layout = QtWidgets.QVBoxLayout(images)
        images_layout.setContentsMargins(0, 0, 0, 0)
        preview_actions = QtWidgets.QHBoxLayout()
        self.preparation_preview_note = self._note(tr('Select an image to view its source channel.'))
        preview_actions.addWidget(self.preparation_preview_note, 1)
        self.source_layers = self._button(tr('Layers…'), self.open_source_layers)
        preview_actions.addWidget(attach_help(self.source_layers, 'classic_layers'))
        preview_actions.addWidget(self._button(tr("Предпросмотр снимка"), self.preview_source))
        images_layout.addLayout(preview_actions)
        resolution_row = QtWidgets.QHBoxLayout()
        quality_label = QtWidgets.QLabel(tr('Display resolution'))
        self.preparation_quality = QtWidgets.QComboBox()
        for size in TIFF_VIEW_DEFAULTS['preview_sides']:
            self.preparation_quality.addItem(tr('Up to {size} px', size=size), size)
        default_side = TIFF_VIEW_DEFAULTS['preview_side']
        try:
            saved_side = self.preferences.value(_PREVIEW_QUALITY_KEY, default_side, type=int)
        except (TypeError, ValueError):
            saved_side = default_side
        self.preparation_quality.setCurrentIndex(max(0, self.preparation_quality.findData(saved_side)))
        quality_label.setBuddy(self.preparation_quality)
        self.preparation_quality.setAccessibleName(quality_label.text())
        self.preparation_quality.currentIndexChanged.connect(self._preparation_quality_changed)
        resolution_row.addWidget(quality_label)
        resolution_row.addWidget(attach_help(self.preparation_quality, 'prep_resolution'))
        resolution_row.addStretch()
        self.preparation_resolution = self._button(tr('View at source resolution…'), self.open_preparation_resolution)
        resolution_row.addWidget(attach_help(self.preparation_resolution, 'prep_resolution'))
        images_layout.addLayout(resolution_row)
        images_layout.addWidget(self.preview_tabs, 1)
        workspace.add_panel("images", "Image previews", images, QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        workspace.finish_layout(default_widths={'settings': 355, 'images': 750})
        layout.addWidget(workspace, 1)
        layout.addWidget(self._note(tr('Preview processes the whole selected image before reducing it for display. It can take time; unchanged completed previews are reused.')))
        self.uint16_notice = self._note(tr(UINT16_NOTICE))
        self.uint16_notice.setObjectName('uint16Notice')
        self.uint16_notice.hide()
        layout.addWidget(self.uint16_notice)
        actions = QtWidgets.QHBoxLayout()
        self.preview_source_combo = QtWidgets.QComboBox()
        attach_help(self.preview_source_combo, 'source_selection')
        self.preview_source_combo.currentIndexChanged.connect(self._preview_source_changed)
        actions.addWidget(self.preview_source_combo, 1)
        self.whole_tiff_button = self._button(tr('View whole image…'), self.open_source_viewer)
        actions.addWidget(attach_help(self.whole_tiff_button, 'source_viewer'))
        self.combine_channels_button = self._button(tr('Combine channels…'), self.open_channel_composite)
        actions.addWidget(attach_help(self.combine_channels_button, 'channel_composite'))
        actions.addStretch()
        actions.addWidget(self._button(tr("Подготовить выбранные снимки"), self.prepare_sources, True))
        layout.addLayout(actions)
        return page

    def _tiles_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        self.tile_summary = self._note(tr("Подключите или подготовьте набор, чтобы проверить тайлы"))
        layout.addWidget(self.tile_summary)
        workspace = self._workspace("tiles")
        list_panel = QtWidgets.QWidget()
        list_layout = QtWidgets.QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 8, 0)
        self.tile_search = QtWidgets.QLineEdit()
        self.tile_search.setPlaceholderText(tr("ID или имя тайла"))
        self.tile_search.textChanged.connect(self._filter_tiles)
        attach_help(self.tile_search, "tile_search")
        self.tile_filter = QtWidgets.QComboBox()
        for text, data in ((tr("Все тайлы"), "all"), (tr("Активные"), "active"), (tr("Исключённые"), "excluded"), (tr("Яркие области"), "bright")):
            self.tile_filter.addItem(text, data)
        self.tile_filter.currentIndexChanged.connect(self._filter_tiles)
        attach_help(self.tile_filter, "tile_filter")
        self.tile_list = QtWidgets.QListWidget()
        self.tile_list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tile_list.currentItemChanged.connect(self._tile_selected)
        self.tile_list.itemActivated.connect(self.preview_selected_tile)
        for control, key in ((self.tile_search, "tile_search"), (self.tile_filter, "tile_filter")):
            line = QtWidgets.QHBoxLayout()
            line.addWidget(control, 1)
            line.addWidget(help_label(key))
            list_layout.addLayout(line)
        list_layout.addWidget(self.tile_list, 1)
        self.tile_preview_button = self._button(tr('Preview tile'), self.preview_selected_tile, job_sensitive=False)
        self.tile_preview_button.setEnabled(False)
        list_layout.addWidget(attach_help(self.tile_preview_button, 'tile_native'))
        list_panel.setMinimumWidth(175)
        self.tile_tabs = QtWidgets.QTabWidget()
        self.tile_tabs.tabBar().setObjectName('tileViewTabs')
        self.tile_tabs.setDocumentMode(True)
        self.tile_tabs.setElideMode(QtCore.Qt.TextElideMode.ElideRight)
        self.tile_tabs.setUsesScrollButtons(False)
        self.overview_view = ImageViewer(empty_text=tr("Обзорная карта ещё не открыта"), pan_past_edges=True)
        self.overview_view.clicked.connect(self._overview_clicked)
        self.model_view = ImageViewer(empty_text=tr("Выберите тайл из списка или нажмите на карту"), full_when_safe=True)
        self.native_view = ImageViewer(empty_text=tr("Native-фрагмент сохраняет исходный пространственный масштаб"), full_when_safe=True)
        self.model_view.tile_saved.connect(self._tile_edit_saved)
        self.native_view.tile_saved.connect(self._tile_edit_saved)
        self.ownership_view = ImageViewer(empty_text=tr("Маска принадлежности пикселей тайлу"),
                                          full_when_safe=True, binary=True)
        self.ownership_view.view.setBackgroundBrush(QtGui.QColor('#34454d'))
        self.ownership_view.view.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, False)
        self._tile_views = (self.overview_view, self.model_view, self.native_view, self.ownership_view)
        for viewer, title in zip(self._tile_views, (tr('Карта'), tr('Model grid'), tr('Source scale'), tr('Valid pixels'))):
            self.tile_tabs.addTab(viewer, title)
        for index, key in enumerate(('tile_overview', 'tile_model', 'tile_native', 'tile_ownership')):
            viewer = self.tile_tabs.widget(index)
            viewer.set_view_help(key)
            self.tile_tabs.setTabToolTip(index, viewer.view.toolTip())
        self.overview_view.resolution_action = self.open_detailed_map
        self.edit_selected_tile_button = self._button(tr('Edit tile…'), self.edit_selected_tile, job_sensitive=False)
        self.edit_selected_tile_button.setEnabled(False)
        self._choosing_tile = False
        self._edit_on_load = None
        self.tile_pick_hint = QtWidgets.QLabel()
        self.tile_pick_hint.setObjectName('muted')
        self.tile_pick_hint.setWordWrap(True)
        self.tile_pick_hint.setAlignment(QtCore.Qt.AlignmentFlag.AlignTrailing | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.native_view.loaded.connect(self._tile_pixels_ready)
        self.native_view.failed.connect(self._update_tile_edit)
        self.overview_view.loaded.connect(self._update_tile_edit)
        self.overview_view.failed.connect(self._update_tile_edit)
        self.overview_view.ruler.changed.connect(self._update_tile_edit)
        self.overview_view.polygon.changed.connect(self._update_tile_edit)
        self.tile_tabs.currentChanged.connect(self._cancel_tile_pick)
        images = QtWidgets.QWidget()
        image_layout = QtWidgets.QVBoxLayout(images)
        image_layout.setContentsMargins(0, 0, 0, 0)
        view_controls = QtWidgets.QHBoxLayout()
        quality_label = QtWidgets.QLabel(tr('Display resolution'))
        self.tile_quality = QtWidgets.QComboBox()
        self.tile_quality.addItem(tr('Automatic'), 'auto')
        for size in TIFF_VIEW_DEFAULTS['preview_sides']:
            self.tile_quality.addItem(tr('Up to {size} px', size=size), size)
        self.tile_quality.addItem(tr('Saved pixels'), 'saved')
        stored = str(self.preferences.value(_TILE_QUALITY_KEY, TILE_VIEW_DEFAULTS['mode']))
        selected = int(stored) if stored.isdecimal() else stored
        self.tile_quality.setCurrentIndex(max(0, self.tile_quality.findData(selected)))
        self.tile_quality.setAccessibleName(quality_label.text())
        quality_label.setBuddy(self.tile_quality)
        self.tile_quality.currentIndexChanged.connect(self._tile_quality_changed)
        self._tile_quality_changed()
        view_controls.addWidget(quality_label)
        view_controls.addWidget(attach_help(self.tile_quality, 'tile_resolution'))
        view_controls.addWidget(self.tile_pick_hint, 1)
        view_controls.addWidget(attach_help(self.edit_selected_tile_button, 'tile_editor'))
        image_layout.addLayout(view_controls)
        image_layout.addWidget(self.tile_tabs, 1)
        workspace.add_panel("browser", "Tile browser", list_panel)
        workspace.add_panel("images", "Tile images", images, QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        self.tile_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.tile_splitter.setChildrenCollapsible(False)
        self.tile_splitter.setHandleWidth(9)
        self.tile_splitter.addWidget(workspace)
        layout.addWidget(self.tile_splitter, 1)
        controls_panel = QtWidgets.QWidget()
        controls_layout = QtWidgets.QVBoxLayout(controls_panel)
        controls_layout.setContentsMargins(4, 4, 4, 4)
        self.tile_details = self._note(tr("На карте выбор определяется точной маской принадлежности пикселей."))
        controls_layout.addWidget(self.tile_details)
        actions = QtWidgets.QHBoxLayout()
        self.exclude_specs = QtWidgets.QLineEdit()
        self._exclusion_scope = None
        self.exclude_specs.textChanged.connect(self._tile_ids_changed)
        self.tile_list.itemSelectionChanged.connect(self._tile_selection_changed)
        self.exclude_specs.setPlaceholderText(tr("ID: 4, 12-18 · или выделите тайлы"))
        attach_help(self.exclude_specs, "tile_ids")
        actions.addWidget(self.exclude_specs, 1)
        actions.addWidget(help_label("tile_ids"))
        actions.addWidget(self._button(tr("Исключить"), lambda: self.change_exclusion(True), button_role='clear'))
        restore = self._button(tr("Вернуть"), lambda: self.change_exclusion(False), button_role='add')
        actions.addWidget(attach_help(restore, 'tile_ids'))
        controls_layout.addLayout(actions)
        self.use_saved_edit_button = self._button(tr('Use saved edit…'), self.use_saved_tile_edit)
        self.restore_tile_button = self._button(tr('Restore prepared tile'), self.restore_prepared_tile)
        for button in (self.use_saved_edit_button, self.restore_tile_button):
            attach_help(button, 'tile_editor')
        self.check_black_button = self._button(tr('Check black tiles'),self.check_black_tiles)
        attach_help(self.check_black_button,'black_tiles')
        wall_review = self._button(tr('Review by working area'), self.open_wall_review)
        attach_help(wall_review, 'wall_review')
        self.detailed_map_button = self._button(tr("Detailed boundary map…"), self.open_detailed_map)
        attach_help(self.detailed_map_button, "detailed_map")
        map_actions = QtWidgets.QGridLayout()
        for index, button in enumerate((
            self.use_saved_edit_button, self.restore_tile_button, self.check_black_button,
            wall_review, self._button(tr("Обновить карту"), self.rebuild_overview), self.detailed_map_button,
            self._button(tr("Проверка завершена"), self.finish_review, True),
        )):
            map_actions.addWidget(button, index // 3, index % 3)
        controls_layout.addLayout(map_actions)
        controls_scroll = QtWidgets.QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setMinimumHeight(45)
        controls_scroll.setWidget(controls_panel)
        self.tile_actions = controls_panel
        self.tile_splitter.addWidget(controls_scroll)
        self.tile_splitter.setStretchFactor(0, 1)
        self.tile_splitter.setStretchFactor(1, 0)
        default_sizes = [650, 155]
        self.tile_splitter.setSizes(default_sizes)
        saved_split = self.preferences.value('workspaces/tiles/vertical_split')
        if isinstance(saved_split, QtCore.QByteArray):
            self.tile_splitter.restoreState(saved_split)
            try:
                stored_scale = float(self.preferences.value('workspaces/tiles/vertical_split_scale', 1))
            except (TypeError, ValueError):
                stored_scale = 1
            if 1 <= stored_scale <= 2:
                self._resize_tile_actions(self._ui_scale / stored_scale)
        workspace.after_reset = lambda: self.tile_splitter.setSizes([650, round(155 * self._ui_scale)])
        workspace.finish_layout(default_widths={'browser': 225, 'images': 890})
        return page

    def _tile_quality_changed(self, *_):
        selected = self.tile_quality.currentData()
        self.preferences.setValue(_TILE_QUALITY_KEY, selected)
        if selected == 'saved':
            maximum = math.isqrt(MAX_NATIVE_VIEW_PIXELS)
        else:
            maximum = TIFF_VIEW_DEFAULTS['preview_side'] if selected == 'auto' else selected
        for viewer in self._tile_views:
            full_when_safe = selected == 'saved' or (selected == 'auto' and viewer is not self.overview_view)
            viewer.set_preview_resolution(maximum, full_when_safe=full_when_safe)

    def _labels_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        workspace = self._workspace("segmentation")
        settings_panel = QtWidgets.QWidget()
        settings_layout = QtWidgets.QVBoxLayout(settings_panel)
        self.segmentation_review = SegmentationReview()
        saved_split = self.preferences.value('workspaces/segmentation/comparison')
        if isinstance(saved_split, QtCore.QByteArray):
            self.segmentation_review.comparison.restoreState(saved_split)
        workspace.after_reset = lambda: self.segmentation_review.comparison.setSizes([1, 1])
        self.segmentation_review.editor_defaults = self._editor_profile['mask']
        self.segmentation_review.merge_requested.connect(self.merge_segmented_objects)
        self.segmentation_review.correct_requested.connect(self.correct_segmented_objects)
        self.segmentation_review.batch_edit_requested.connect(
            lambda *args: self.correct_segmented_objects(*args, keep_separate=True))
        self.segmentation_review.delete_requested.connect(self.delete_segmented_objects)
        self.segmentation_review.add_requested.connect(self.add_segmented_object)
        self.segmentation_review.undo_requested.connect(self.undo_segment_merge)
        self.detect_objects_button = self._button(tr('Find and measure objects'), self.extract_features, True)
        self.measure_txt_button = self._button(tr('Measure from TXT'), self.measure_contours)
        self.discard_txt_button = self._button(tr('Discard import'), self.discard_contours)
        self.scope_label = self._note(tr('Choose a prepared dataset to measure objects.'))
        self.measurement_bar = QtWidgets.QStackedLayout()
        toolbar = QtWidgets.QWidget()
        stack = QtWidgets.QVBoxLayout(toolbar)
        stack.setContentsMargins(0, 0, 0, 0)
        intro = QtWidgets.QHBoxLayout()
        stack.addLayout(intro)
        intro.addWidget(self.scope_label, 1)
        self.tile_layers = self._button(tr('Layers…'), lambda: open_layers(self))
        intro.addWidget(attach_help(self.tile_layers, 'classic_layers'))
        intro.addWidget(attach_help(self.detect_objects_button, 'measure_objects'))
        self.txt_bar = QtWidgets.QWidget()
        txt = QtWidgets.QHBoxLayout(self.txt_bar)
        txt.setContentsMargins(0, 0, 0, 0)
        self.txt_status = self._note('')
        self.txt_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        txt.addWidget(self.txt_status, 1)
        txt.addWidget(attach_help(self.discard_txt_button, 'measure_objects'))
        txt.addWidget(attach_help(self.measure_txt_button, 'measure_objects'))
        stack.addWidget(self.txt_bar)
        self.txt_bar.hide()
        self.measurement_bar.addWidget(toolbar)
        layout.addLayout(self.measurement_bar)
        measurement = QtWidgets.QGroupBox(tr('Measurement settings'))
        form = QtWidgets.QFormLayout(measurement)
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        for key, title, lo, hi, value, decimal in (
            ("min_clean_threshold", tr("Порог очистки объекта"), 0, 255, 25, False),
            ("tier2_threshold_factor", tr("Локальная доля Otsu"), .01, 2, .7, True),
            ("min_sub_object_area", tr("Минимальная площадь (native px²)"), 1, 100000, 30, False),
        ):
            self._form_row(form, title, self._spin(key, lo, hi, value, decimal), key)
        settings_layout.addWidget(measurement)
        settings_layout.addWidget(self._note(tr(
            'All active tiles · local threshold within saved polygons or automatically detected regions.')))
        self.import_txt_button = self._button(tr('Import YOLO…'), self.import_contours)
        settings_layout.addWidget(attach_help(self.import_txt_button, 'measure_objects'))
        settings_layout.addWidget(self._pixel_map_button())
        settings_layout.addWidget(self._note(tr('Experimental pixel layer. It does not create measured objects.')))
        settings_layout.addStretch()
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(settings_panel)
        dock_content = QtWidgets.QWidget()
        dock_content.setMinimumWidth(280)
        dock_layout = QtWidgets.QVBoxLayout(dock_content)
        dock_layout.setContentsMargins(0, 0, 0, 0)
        dock_layout.addWidget(scroll, 1)
        settings = workspace.add_panel("settings", "Search settings", dock_content)
        self.search_settings_button = QtWidgets.QToolButton()
        self.search_settings_button.setDefaultAction(settings.toggleViewAction())
        self.search_settings_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        intro.insertWidget(1, self.search_settings_button)
        workspace.add_panel("image", "Object workspace", self.segmentation_review, QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        if not self.preferences.contains('workspaces/segmentation'):
            settings.hide()
        workspace.finish_layout(default_widths={'settings': 300, 'image': 900})
        layout.addWidget(workspace, 1)
        return page

    def open_synthetic_tiles(self):
        if self.process is not None:
            return
        from .synthetic_dialog import SyntheticDialog
        try:
            SyntheticDialog(self.project, self).exec()
        except (OSError, ValueError, RuntimeError) as error:
            QtWidgets.QMessageBox.warning(self, tr('Synthetic tiles…'), str(error))

    def open_training_editor(self, *, source_id=None, initial_tab=None, training=False):
        if self.process is not None:
            return
        from .training_editor import TrainingEditor
        dialog = TrainingEditor(self.project, self.selected_dataset(), self.segmentation_review.record, self,
                                source_id=source_id, initial_tab=initial_tab)
        if training:
            # The panel shares the editor's SAM worker, model settings and deployment guards.
            QtCore.QTimer.singleShot(0, dialog._open_training)
        self._run_training_editor(dialog)

    def _selected_source_id(self):
        if self.source_table.rowCount():
            selection = self.source_table.selectedItems()
            row = selection[0].row() if selection else 0
            return self.source_table.item(row, 0).data(QtCore.Qt.ItemDataRole.UserRole)
        return None

    def open_microscopy(self):
        if self.process is not None:
            return
        source_id = self._selected_source_id()
        if source_id is None:
            self._error(tr('Add an image to open 2D Microscopy.'))
            return
        from .training_editor import TrainingEditor
        dialog = TrainingEditor(self.project, parent=self, microscopy=True, source_id=source_id)
        self._run_training_editor(dialog)

    def _run_training_editor(self, dialog):
        def allow_close():
            if prepare_transition(self, only=dialog) is None:
                return False
            if dialog.has_pending_changes():
                dialog.discard_pending_changes()
            return True

        self._training_dialog = dialog
        dialog._session_close_guard = allow_close
        try:
            accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        finally:
            dialog._session_close_guard = None
            self._training_dialog = None
        request = dialog.request
        dialog.deleteLater()
        if accepted and request:
            action, options = request
            self.start_job(action, **options)

    def _pixel_map_button(self):
        button = self._button(tr('Pixel class map…'), self.open_pixel_segmentation)
        attach_help(button, 'pixel_segmentation')
        button.setToolTip(tr('Experimental pixel layer. It does not create measured objects.'))
        return button

    def open_pixel_segmentation(self, *, initial_tab='train'):
        if self.process is not None:
            return
        dialog = PixelSegmentationDialog(self.project, self.selected_dataset(), self.segmentation_review.record, self,
                                         initial_tab=initial_tab)
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        request = dialog.request
        dialog.deleteLater()
        if accepted and request:
            action, options = request
            self.start_job(action, **options)

    def _results_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        self.results_summary = self._note(tr("Признаки ещё не рассчитаны"))
        layout.addWidget(self.results_summary)
        workspace = self._workspace("results")
        self.review_tabs = QtWidgets.QTabWidget()
        self.object_gallery = ObjectReviewGallery()
        self.object_gallery.row_selected.connect(self._gallery_selected)
        self.object_gallery.selection_cleared.connect(self._gallery_selection_cleared)
        self.results_table = CsvTable()
        self.results_table.row_selected.connect(self._result_selected)
        self.results_table.table.itemSelectionChanged.connect(self._update_result_tile_button)
        self.review_tabs.addTab(self.object_gallery, tr("Object gallery"))
        self.review_tabs.addTab(self.results_table, tr("Feature table"))
        self.review_tabs.setTabToolTip(1, tr("AR = большая / малая ось маски. Площади v3 измерены в исходных пикселях; µm² доступны при заданной калибровке. Скелет даёт концы и количество пикселей ветвления."))
        self.object_view = ImageViewer(empty_text=tr("Выберите объект в таблице для проверки маски"))
        self.open_object_tile_button = self._button(tr("Open object's tile"), self.open_result_tile)
        self.open_object_tile_button.setObjectName('openObjectTile')
        self.open_object_tile_button.setToolTip(tr('Open the full tile for the selected object. Native pixels are preferred; the model canvas is a fallback.'))
        self.open_object_tile_button.setProperty('helpKey', 'result_tile')
        self.open_object_tile_button.setEnabled(False)
        self.edit_object_mask_button = self._button(tr('Edit object mask…'), self.edit_result_mask)
        self.edit_object_mask_button.setObjectName('editObjectMask')
        attach_help(self.edit_object_mask_button, 'edit_object_mask')
        self.edit_object_mask_button.setEnabled(False)
        self.classifier = ObjectClassifier()
        # Its dock already names the task; keep narrow panels focused on the
        # object identity and six class buttons rather than a repeated title.
        self.classifier.title.hide()
        self.classifier.apply_class.connect(self.assign_manual_class)
        self.classifier.navigate.connect(self.navigate_objects)
        self.classifier.export_requested.connect(self.export_training_results)
        self.classifier.snapshot_export_requested.connect(self.export_manual_label_snapshot)
        self.classifier.review_selection_changed.connect(self.save_mask_for_review)
        object_panel = QtWidgets.QWidget()
        object_panel.setMinimumWidth(315)
        object_layout = QtWidgets.QVBoxLayout(object_panel)
        object_layout.setContentsMargins(0, 0, 0, 0)
        classifier_scroll = QtWidgets.QScrollArea()
        classifier_scroll.setWidgetResizable(True)
        classifier_scroll.setWidget(self.classifier)
        classifier_scroll.setMinimumHeight(90)
        self.classifier_scroll = classifier_scroll
        self.gallery_class_layout = object_layout
        object_layout.addWidget(classifier_scroll, 1)
        # Keep the main training action visible while the review controls scroll.
        self.classifier.layout().removeWidget(self.classifier.export_button)
        object_layout.addWidget(self.classifier.export_button)
        gallery_dock = workspace.add_panel("objects", "Detected objects", self.review_tabs)
        preview_dock = workspace.add_panel("preview", "Object preview", self.object_view)
        workspace.add_panel("classes", "Object class", object_panel, QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        workspace.tabifyDockWidget(gallery_dock, preview_dock)
        gallery_dock.raise_()
        workspace.finish_layout(default_widths={'objects': 700, 'classes': 350})
        self.classifier.set_shortcut_scope(page)
        self.review_tabs.currentChanged.connect(self._review_mode_changed)
        layout.addWidget(workspace, 1)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(attach_help(self._button(tr("Обновить результаты"), self.refresh_results), 'refresh_results'))
        actions.addStretch()
        actions.addWidget(self.open_object_tile_button)
        actions.addWidget(self.edit_object_mask_button)
        layout.addLayout(actions)
        return page

    def update_model_heading(self):
        if self.sidebar.currentRow() == MODELS:
            for widget in self._dataset_heading:
                widget.setVisible(self.model_evaluation.workspace.task == 'pixels')

    def _change_page(self, row):
        if row >= 0:
            if row != OBJECTS and not self.objects_page.masks.leave():
                with QtCore.QSignalBlocker(self.sidebar):
                    self.sidebar.setCurrentRow(OBJECTS)
                return
            key = self._workspace_key(row)
            for name, workspace in self._workspaces.items():
                workspace.activate() if name == key else workspace.deactivate()
            self.pages.setCurrentIndex(row)
            if row != 2:
                self._cancel_tile_pick()
            if row == OBJECTS:
                self.objects_page.update_search_visibility()
                self.objects_page.masks.schedule()
            self.page_title.setText(tr(_PAGE_TITLES[row]))
            self.panels_button.setVisible(key in self._workspaces)
            if row == MODELS:
                self.update_model_heading()
                self.model_evaluation.workspace.sync_tiles()
            else:
                for widget in self._dataset_heading:
                    widget.show()
            self.open_tiles_in_header.setVisible(row not in (0, MODELS))
            self._fit_dataset_heading()
            self.dataset_status.setVisible(row not in (0, OBJECTS, MODELS))
            if row == 1:
                self._request_quick_preview()
            if row == RESULTS:
                self.analytics.ensure_plot()
            if self.pages.currentWidget() is self.soloimage:
                self.soloimage.refresh()
                self.dataset_status.hide()
            if row == 2:
                if self._dataset_error:
                    self._dataset_changed()
                else:
                    QtCore.QTimer.singleShot(0, self._check_black_tiles_automatically)

    def _fit_dataset_heading(self):
        """Give the selected name priority over the redundant folder button caption."""
        button = self.open_tiles_in_header
        if button.isHidden():
            return
        label = button.accessibleName()
        wanted = self._heading_layout.sizeHint().width()
        if not button.text():
            wanted += button.fontMetrics().horizontalAdvance(label) + 6
        available = self.dataset_combo.parentWidget().contentsRect().width()
        button.setText(label if wanted <= available else '')

    def _apply_theme(self):
        colors = button_colors_enabled(self.preferences)
        self.setProperty('buttonColors', colors)
        if self._dark:
            bg, surface, text, muted = '#171d26', '#1f2732', '#eef1f5', '#afbac9'
            border, accent, alt = '#3b4655', '#77d6c5', '#293341'
            selection, selection_hover, selected_nav, canvas = '#246c62', '#2a786d', '#203a3a', '#11151c'
        else:
            bg, surface, text, muted = '#f3f5f8', '#ffffff', '#172334', '#536479'
            border, accent, alt = '#d5dce6', '#116c62', '#eaf0f5'
            selection, selection_hover, selected_nav, canvas = '#116c62', '#095b53', '#e3f3ef', '#262b34'
        if colors:
            primary, primary_hover, highlight, outline = selection, selection_hover, selected_nav, accent
        elif self._dark:
            primary, primary_hover, highlight, outline = '#505661', '#606773', '#414853', '#e0e4ea'
        else:
            primary, primary_hover, highlight, outline = '#454b55', '#323740', '#e1e4e9', '#3d424a'
        stylesheet = f"""
            QWidget {{ background: {bg}; color: {text}; font-family: '{self._font_family}'; font-size: 13px; }}
            QFrame#workspaceHeader {{ border-bottom: 1px solid {border}; }}
            QFrame#projectPrompt {{ background: {selected_nav}; border: 2px solid {accent}; border-radius: 6px; }}
            QFrame#projectPrompt QLabel {{ background: transparent; color: {accent}; font-weight: 600; }}
            QFrame#workspaceFooter {{ border-top: 1px solid {border}; }}
            QLabel#brand {{ font-size: 20px; font-weight: 700; }}
            QLabel#projectName, QLabel#imageViewReadout, QLabel#muted {{ color: {muted}; }}
            QLabel#uint16Notice {{ color: {accent}; font-weight: 600; }}
            QLabel#pageTitle {{ font-size: 25px; font-weight: 700; }}
            QLabel#jobStatus {{ font-weight: 600; }}
            QLabel#helpBadge {{ color: {accent}; background: {surface}; border: 1px solid {border}; border-radius: 10px; font-weight: 700; }}
            QLabel#sectionTitle {{ font-size: 15px; font-weight: 600; }}
            QPushButton {{ background: {surface}; border: 1px solid {border}; border-radius: 6px; padding: 6px 11px; }}
            QPushButton:enabled:hover, QToolButton:enabled:hover {{ background: {alt}; border-color: {outline}; }}
            QPushButton#imageComparisonMode:checked {{ background: {highlight}; border-color: {outline}; }}
            QPushButton:disabled {{ color: {muted}; background: {alt}; }}
            QPushButton[primary=true] {{ background: {primary}; color: white; border-color: {primary}; font-weight: 600; }}
            QPushButton[primary=true]:enabled:hover {{ background: {primary_hover}; border-color: {primary_hover}; }}
            QPushButton[primary=true]:disabled {{ background: {border}; color: {muted}; border-color: {border}; }}
            QSpinBox[invalidSetting=true], QDoubleSpinBox[invalidSetting=true], QCheckBox[invalidSetting=true] {{ border: 2px solid #c54d42; }}
            QFrame[noticeKind=error] {{ border: 1px solid #c54d42; border-radius: 6px; }}
            QFrame[noticeKind=recovered] {{ border: 1px solid {accent}; border-radius: 6px; }}
            QToolButton {{ background: {surface}; border: 1px solid {border}; border-radius: 6px; padding: 5px 8px; }}
            QToolButton#applicationHelp {{ padding-left: {18 if self.language == 'he' else 8}px; }}
            QPushButton:focus, QToolButton:focus {{ border-color: {outline}; }}
            QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
            QMenu {{ background: {surface}; border: 1px solid {border}; padding: 4px; }}
            QMenu::item {{ padding: 6px 22px; }}
            QMenu::item:selected {{ color: {accent}; background: {selected_nav}; }}
            QMenu::separator {{ height: 1px; background: {border}; margin: 4px 7px; }}
            QWidget#imageActions QToolButton {{ padding: 3px 4px; }}
            QWidget#imageActions QToolButton:hover {{ border-color: {outline}; }}
            QWidget#imageActions QToolButton:checked {{ background: {highlight}; border-color: {outline}; }}
            QWidget#dockTitle {{ background: {alt}; border-bottom: 1px solid {border}; }}
            QLabel#dockTitleText {{ background: transparent; font-weight: 600; }}
            QDockWidget::title {{ background: {alt}; border: 1px solid {border}; padding: 7px 9px; font-weight: 600; }}
            QDockWidget {{ border: 1px solid {border}; }}
            QMainWindow::separator {{ background: {border}; width: 5px; height: 5px; }}
            QMainWindow::separator:hover {{ background: {accent}; }}
            QSplitter::handle {{ background: {border}; }}
            QSplitter::handle:hover {{ background: {accent}; }}
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {surface}; border: 1px solid {border}; border-radius: 5px; padding: 6px; selection-background-color: {accent}; }}
            QSpinBox, QDoubleSpinBox {{ padding-right: 30px; }}
            QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 26px; border-left: 1px solid {border}; border-bottom: 1px solid {border}; background: {alt}; }}
            QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 26px; border-left: 1px solid {border}; background: {alt}; }}
            QAbstractItemView {{ background: {surface}; alternate-background-color: {alt}; border: 1px solid {border}; border-radius: 6px; selection-background-color: {selection}; selection-color: white; }}
            QHeaderView::section {{ background: {alt}; color: {text}; border: none; border-bottom: 1px solid {border}; padding: 8px; font-weight: 600; }}
            QListWidget#sidebar {{ background: {surface}; border: 1px solid {border}; border-radius: 8px; padding: 5px; outline: none; }}
            QListWidget#sidebar::item {{ padding: 10px 7px; border: 1px solid transparent; border-radius: 5px; }}
            QListWidget#sidebar::item:hover {{ background: {alt}; }}
            QListWidget#sidebar::item:selected {{ background: {selected_nav}; border-color: {accent}; color: {accent}; }}
            QListWidget#sidebar::item:focus {{ border-color: {accent}; }}
            QGraphicsView {{ background: {surface}; border: 1px solid {border}; border-radius: 5px; }}
            QGraphicsView#imageCanvas {{ background: {canvas}; }}
            QPlainTextEdit {{ background: {surface}; border: 1px solid {border}; border-radius: 6px; padding: 8px; }}
            QGroupBox {{ border: 1px solid {border}; border-radius: 6px; margin-top: 11px; padding-top: 13px; }}
            QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 5px; font-weight: 600; }}
            QTabWidget::pane {{ border: none; padding-top: 8px; }}
            QTabBar::tab {{ padding: 8px 12px; border-bottom: 2px solid {border}; }}
            QTabBar#segmentationViewTabs::tab {{ padding: 7px 4px; }}
            QTabBar#objectModes::tab, QTabBar#modelTasks::tab {{ padding: 7px 12px; border-radius: 5px; border: 1px solid transparent; }}
            QTabBar#objectModes::tab:selected, QTabBar#modelTasks::tab:selected {{ background: {selected_nav}; color: {accent}; border: 1px solid {accent}; }}
            QToolButton:checked {{ background: {highlight}; color: {outline}; border: 1px solid {outline}; }}
            QTabBar#objectModes::tab:hover, QTabBar#modelTasks::tab:hover {{ border: 1px solid {accent}; }}
            QTabBar::tab:selected {{ border-bottom-color: {accent}; color: {accent}; font-weight: 600; }}
            QTabBar#tileViewTabs::tab {{ padding: 6px 9px; margin: 0 3px; background: {surface}; border: 1px solid {border}; border-radius: 5px; }}
            QTabBar#tileViewTabs::tab:hover {{ border-color: {accent}; }}
            QTabBar#tileViewTabs::tab:selected {{ background: {selected_nav}; border-color: {accent}; }}
            QProgressBar {{ background: {surface}; border: 1px solid {border}; border-radius: 5px; text-align: center; min-height: 18px; }}
            QProgressBar::chunk {{ background: {selected_nav}; border-radius: 4px; }}
            QScrollArea {{ border: none; }}
            QToolTip {{ color: {text}; background: {surface}; border: 1px solid {border}; }}
        """
        stylesheet += table_stylesheet(self._dark)
        if colors:
            stylesheet += action_stylesheet(self._dark)
        self.setStyleSheet(re.sub(r'(\d+)px', lambda match: f'{round(int(match[1]) * self._ui_scale)}px', stylesheet))
        self.sidebar.ensurePolished()
        label_width = max(self.sidebar.fontMetrics().horizontalAdvance(tr(label)) for label in _PAGE_TITLES)
        self.sidebar.setFixedWidth(max(round(156 * self._ui_scale), label_width + round(77 * self._ui_scale)))
        self.objects_page.masks.fit_controls(self.objects_page.width())
        icon_size = round(17 * self._ui_scale)
        self.sidebar.setIconSize(QtCore.QSize(icon_size, icon_size))
        for row, icon in enumerate(_PAGE_ICONS):
            self.sidebar.item(row).setIcon(tool_icon(self.sidebar, icon))
        for button, icon in ((self.project_menu_button, 'open'), (self.help_button, 'help'),
                             (self.theme_button, 'sun' if self._dark else 'moon')):
            button.ensurePolished()
            button.setIconSize(QtCore.QSize(icon_size, icon_size))
            button.setIcon(tool_icon(button, icon))
        self.language_combo.ensurePolished()
        self.language_combo.setIconSize(QtCore.QSize(icon_size, icon_size))
        globe = tool_icon(self.language_combo, 'language')
        for index in range(self.language_combo.count()):
            self.language_combo.setItemIcon(index, globe)
        for workspace in self._workspaces.values():
            for dock in workspace.panels.values():
                dock.titleBarWidget().refresh_icons()
        for style in self.findChildren(AnnotationToolStyle):
            style.refresh()
        for button in self.findChildren(QtWidgets.QAbstractButton):
            icon = button.property('workflowIcon') or button.property('buttonIcon')
            if icon:
                button.ensurePolished()
                button.setIcon(tool_icon(button, icon))
        self.theme_button.setText(tr("Светлая тема") if self._dark else tr("Тёмная тема"))
        if self.pages.currentWidget() is self.soloimage:
            self.soloimage.refresh()

    def _update_interface_scale(self):
        choice = str(self.preferences.value('appearance/scale', 'auto'))
        if choice in ('100', '125', '150', '175', '200'):
            minimum_width, minimum_height = _MINIMUM_WINDOW_SIZE
            available = min(self.width() / minimum_width, self.height() / minimum_height)
            scale = min(int(choice) / 100, max(1.0, math.floor(available * 20) / 20))
        else:
            available = min(self.width() / 1440, self.height() / 880)
            scale = min(1.8, max(1.0, math.floor(available * 10) / 10))
        if scale != self._ui_scale:
            factor = scale / self._ui_scale
            self._ui_scale = scale
            self._apply_theme()
            self.source_table.resizeColumnsToContents()
            editor = self.objects_page.masks.editor
            if editor is not None:
                editor.update_embedded_scale(scale)
            self._resize_tile_actions(factor)
        self._fit_dataset_heading()

    def _resize_tile_actions(self, factor):
        if factor != 1:
            top, bottom = self.tile_splitter.sizes()
            if bottom:
                actions = round(bottom * factor)
                self.tile_splitter.setSizes([max(160, top + bottom - actions), actions])

    def toggle_theme(self):
        self._dark = not self._dark
        self.preferences.setValue('appearance/dark', self._dark)
        self._apply_theme()

    def _log(self, message):
        self.log.appendPlainText(f"{datetime.now():%H:%M:%S}  {message}")

    def _update_elapsed(self):
        seconds = max(0, self._elapsed_timer.elapsed() // 1000)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        self.elapsed_label.setText(f"{hours:02d}:{minutes:02d}:{seconds:02d}")

    def _error(self, message):
        if getattr(message, 'issues', None):
            self._refresh_settings_validation()
            self._log(tr('Settings need correction before processing.') + ' ' + str(message))
            self.statusBar().showMessage(tr('Settings need correction before processing.'), 10000)
            return
        message = tr(str(message))
        self._log(tr("Ошибка: ") + message)
        self.statusBar().showMessage(message, 15000)
        QtWidgets.QMessageBox.warning(self, "SoLoData", message)

    def selected_dataset(self):
        dataset_id = self.dataset_combo.currentData()
        if dataset_id is None:
            return None
        return self.project.get_dataset(dataset_id)

    def _require_dataset(self, *, allow_unavailable=False):
        dataset = self.selected_dataset()
        if dataset is None:
            self._error(tr("Сначала подготовьте снимок или подключите готовую нарезку."))
        elif self._dataset_error and not allow_unavailable:
            self._error(self._dataset_error)
            return None
        return dataset

    def _update_import_buttons(self):
        enabled = self._project_selected and not self._busy and not self._reload_required
        for button in (self.add_images_button, self.open_tiles_button, self.open_tiles_in_header):
            button.setEnabled(enabled)
        self.delete_image_button.setEnabled(enabled and bool(self.source_table.selectedItems()))
        self.restore_image_button.setEnabled(enabled and any(s.get('trashed_at') for s in self.project.sources))
        self.dataset_actions.sync()

    def refresh_project(self, *, preserve_overview=False, preserve_settings=False):
        """Rebuild selectors from persisted state while retaining source checks by ID."""
        self._refreshing = True
        selected_sources = {
            self.source_table.item(row, 0).data(QtCore.Qt.ItemDataRole.UserRole):
            self.source_table.item(row, 0).checkState()
            for row in range(self.source_table.rowCount())
            if self.source_table.item(row, 0) is not None
        }
        title = tr(self.project.name) if self._project_selected else tr('No project selected')
        self.setWindowTitle(f"{title} — SoLoData {__version__}")
        self.project_name.setText(title)
        self.project_name.setToolTip(f"{title}\n{self.project.path}")
        self.project_prompt.setVisible(not self._project_selected)
        self._update_import_buttons()
        sources = self.project.active_sources
        self.source_table.setRowCount(len(sources))
        links = source_links(self.project.datasets)
        for row, source in enumerate(sources):
            checked = QtWidgets.QTableWidgetItem()
            checked.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            source_id = source.get("id", source.get("path"))
            checked.setCheckState(selected_sources.get(source_id, QtCore.Qt.CheckState.Checked))
            checked.setData(QtCore.Qt.ItemDataRole.UserRole, source_id)
            self.source_table.setItem(row, 0, checked)
            numbers = links.get(source_id)
            status = (linked_status(numbers, compact=True) if numbers and source.get('status', 'new') == 'new'
                      else status_name(source.get("status", "new"), source.get("status", tr("Новый"))))
            values = [source_display_name(source, row + 1),
                      _display(source.get("shape")), source.get("axes", "—"),
                      source.get("dtype", "—"), status]
            for column, value in enumerate(values, 1):
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setToolTip(linked_status(numbers) if numbers and column == 5 else source.get("path", ""))
                self.source_table.setItem(row, column, item)
        self.source_table.resizeColumnsToContents()
        self.source_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.preview_source_combo.blockSignals(True)
        self.preview_source_combo.clear()
        for number, source in enumerate(sources, 1):
            self.preview_source_combo.addItem(source_display_name(source, number), source['id'])
        index = self.preview_source_combo.findData(self._preview_source_id)
        self.preview_source_combo.setCurrentIndex(max(0,index))
        self._set_preview_source(self.preview_source_combo.currentData())
        self.preview_source_combo.blockSignals(False)
        self.preview_source_combo.setEnabled(bool(sources) and not self._busy)
        self.dataset_combo.blockSignals(True)
        self.dataset_combo.clear()
        choices = dataset_choices(self.project.datasets, status_name)
        for dataset, (label, details) in zip(self.project.datasets, choices):
            self.dataset_combo.addItem(label, dataset["id"])
            self.dataset_combo.setItemData(self.dataset_combo.count()-1, details, QtCore.Qt.ItemDataRole.ToolTipRole)
        wanted = self.project.active_dataset_id
        selected_index = self.dataset_combo.findData(wanted)
        if selected_index >= 0:
            self.dataset_combo.setCurrentIndex(selected_index)
        self.dataset_combo.blockSignals(False)
        self.dataset_combo.setEnabled(bool(self.project.datasets) and self.process is None)
        self._fit_dataset_heading()
        if not preserve_settings:
            self._load_settings()
        self._refreshing = False
        self._update_uint16_notice()
        self._restore_preparation_previews()
        self._dataset_changed(preserve_overview=preserve_overview)
        self.model_evaluation.refresh(self.project)
        self._update_layer_actions()

    def _load_settings(self, values=None):
        """Populate editors while retaining exact loaded values alongside rendered ones."""
        values = PipelineSettings.from_dict(self.project.settings).to_dict() if values is None else dict(values)
        self._draft_settings = dict(FACTORY_DEFAULTS)
        self._draft_settings.update(values)
        self._settings_loading = True
        try:
            for key, field in self._settings_fields.items():
                if key not in values:
                    continue
                value = values[key]
                if isinstance(field, QtWidgets.QCheckBox):
                    field.setChecked(bool(value))
                else:
                    number = 0 if key == "pixel_size_um" and value is None else value
                    if key in ('search_window_end', 'straight_shift_left') and value is None:
                        number = -1
                    integral = isinstance(field, QtWidgets.QSpinBox)
                    representable = (-2147483648 <= number <= 2147483647) if integral else (math.isfinite(number) and abs(number) <= 1e12 and (number == 0 or abs(number) >= 1e-12))
                    field.setReadOnly(not representable)
                    field.setProperty('unrepresentableSetting', not representable)
                    if representable:
                        if number < field.minimum():
                            field.setMinimum(number)
                        if number > field.maximum():
                            field.setMaximum(number)
                        if not integral and number > 0:
                            field.setDecimals(max(field.decimals(), min(15, max(0, -math.floor(math.log10(number))) + 3)))
                        field.setValue(number)
                    else:
                        # Keep the imported value in the snapshot and display it
                        # as text when the spin box cannot represent it.
                        field.lineEdit().setText(str(number) if integral else format(number, '.8g'))
                rendered = field.isChecked() if isinstance(field, QtWidgets.QCheckBox) else field.value()
                self._loaded_setting_values[key] = (value, rendered)
        finally:
            self._settings_loading = False
        self._update_filter_controls()
        self._manual_calibration = values.get('pixel_size_um')
        self._update_source_context()
        self._refresh_settings_validation()
        self._preview_plane_changed()

    def _update_filter_controls(self, *_):
        busy = self._busy
        self._settings_fields['otsu_safety_factor'].setEnabled(
            not busy and not self._settings_fields['auto_protection'].isChecked())
        for toggle_key, parameter_keys in self._filter_parameter_groups.items():
            enabled = self._settings_fields[toggle_key].isChecked() and not busy
            for key in parameter_keys:
                if key in self._settings_fields:
                    self._settings_fields[key].setEnabled(enabled)

    def collect_settings(self):
        """Snapshot the draft, mapping editor sentinel values back to JSON null."""
        values = dict(self._draft_settings)
        for key, field in self._settings_fields.items():
            value = field.isChecked() if isinstance(field, QtWidgets.QCheckBox) else field.value()
            loaded = self._loaded_setting_values.get(key)
            # Reuse the exact imported value if the displayed value still matches.
            if loaded is not None and value == loaded[1]:
                value = loaded[0]
            if key == "pixel_size_um" and value == 0:
                value = None
            if key in ('search_window_end', 'straight_shift_left') and value == -1:
                value = None
            values[key] = value
        if self._calibration_mode == 'auto':
            values['pixel_size_um'] = None
        return values

    def save_project(self):
        try:
            editor = self.objects_page.masks.editor
            if editor and editor.has_pending_changes() and not editor.save_active_draft():
                return
            self._persist_settings()
            self._log(tr("Проект сохранён: ") + str(self.project.path))
            self.save_feedback.setText(tr('Project saved'))
            self.save_feedback.show()
            self._save_feedback_timer.start()
        except Exception as exc:
            self._error(exc)

    def _run_archive_operation(self, title, operation):
        dialog = ArchiveProgress(title, operation, self)
        self._archiving = True
        try:
            result = dialog.run()
            if result is None:
                self._log(tr('Project archive operation cancelled.'))
            return result
        finally:
            self._archiving = False
            dialog.deleteLater()

    def save_project_to_archive(self):
        if self._busy or self._archiving:
            return
        root = Path(self.project.workspace)
        suggested = version_file(root.parent, readable_name(root.name) + '_archive', '.zip')
        title = tr('Save project to archive…')
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, title, str(suggested), tr('SoLoData project archive (*.zip)'),
            options=QtWidgets.QFileDialog.Option.DontConfirmOverwrite)
        if not filename:
            return
        destination = Path(filename)
        if destination.suffix.casefold() != '.zip':
            destination = destination.with_name(destination.name + '.zip')
        try:
            # Save valid edits to the current settings before snapshotting the project.
            if not self._persist_settings(skip_invalid=True):
                self._persist_settings()
            path = self.project.path
            count = self._run_archive_operation(title, lambda **callbacks:
                                                save_project_archive(path, destination, **callbacks))
            if count is not None:
                message = tr('Project archive verified and saved to {path}', path=destination)
                self._log(message)
                self.statusBar().showMessage(message, 15000)
                QtWidgets.QMessageBox.information(self, title, message)
        except Exception as exc:
            self._error(exc)

    def open_project_database(self):
        """Inspect saved metadata while the project lock excludes other writers."""
        if self.process is not None or self._busy:
            return
        dialog = DatabaseDialog(self.project, self)
        dialog.exec()
        dialog.deleteLater()

    def new_project(self):
        name, accepted = QtWidgets.QInputDialog.getText(self, tr("Создать проект"), tr("Project folder name"))
        name = name.strip()
        if not accepted or not name:
            return
        if name in ('.', '..') or any(c in name for c in '\\/:*?"<>|') or name.endswith(('.', ' ')):
            self._error(tr("Choose a valid folder name without path separators."))
            return
        parent = QtWidgets.QFileDialog.getExistingDirectory(self, tr("Choose the parent folder for the new project"),
            str(Path(__file__).resolve().parents[2] / 'data' / 'projects'))
        if not parent:
            return
        try:
            folder = Path(parent) / name
            if folder.exists():
                raise FileExistsError(tr('A folder with this name already exists. Choose another project name.'))
            editors = prepare_transition(self)
            if editors is None:
                return
            profile = read_profile(self.preferences)
            project = self.Project.create(folder / 'project.json', name, settings=profile['processing'],
                                          calibration_mode=profile['calibration_mode'])
            if self._switch_project(project, editors=editors):
                self._log(tr("Создан проект ") + self.project.name)
        except Exception as exc:
            self._error(exc)

    def open_project(self):
        if self._busy or self._archiving:
            return
        projects_directory = Path(__file__).resolve().parents[2] / 'data' / 'projects'
        title = tr("Открыть проект")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, title, str(projects_directory), tr('SoLoData projects and archives (*.json *.zip)'))
        if path:
            try:
                editors = None
                if Path(path).suffix.casefold() == '.zip':
                    archive = Path(path)
                    parent = QtWidgets.QFileDialog.getExistingDirectory(
                        self, tr('Choose where to unpack the project'), str(archive.parent))
                    if not parent:
                        return
                    if Path(parent).resolve().is_relative_to(Path(self.project.workspace)):
                        raise ValueError(tr('Unpack the archive outside the current project folder.'))
                    name = readable_name(archive.stem)
                    destination = Path(parent) / name
                    if destination.exists():
                        destination = version_path(parent, name)
                    editors = prepare_transition(self)
                    if editors is None:
                        return
                    path = self._run_archive_operation(title, lambda **callbacks:
                                                       restore_project_archive(archive, destination, **callbacks))
                    if path is None:
                        return
                    self._log(tr('Project archive opened from {path}', path=path.parent))
                if self._switch_project(self.Project.load(path, recover_labels=False), editors=editors):
                    self._log(tr("Открыт проект ") + self.project.name)
            except Exception as exc:
                self._error(exc)

    def add_sources(self):
        if not self._project_selected:
            return
        patterns = ' '.join('*' + suffix for ext in SOURCE_SUFFIXES for suffix in (ext, ext.upper()))
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, tr("Добавить изображения"), "", f"{tr('Изображение')} ({patterns})")
        if paths:
            self.start_job('add_sources', paths=paths)

    def delete_image(self):
        if not self.delete_image_button.isEnabled() or not self.source_table.selectedItems():
            return
        row = self.source_table.selectedItems()[0].row()
        name = self.source_table.item(row, 1).text()
        source_id = self._selected_source_id()
        buttons = QtWidgets.QMessageBox.StandardButton
        if QtWidgets.QMessageBox.question(self, tr('Delete image…'), tr(
                'Move “{name}” to image trash? Files, annotations and prepared datasets will be kept.', name=name),
                buttons.Yes | buttons.No, buttons.No) == buttons.Yes:
            self._change_image_state(source_id, True)

    def restore_image(self):
        if not self.restore_image_button.isEnabled():
            return
        choices = {source_display_name(s, i): s['id'] for i, s in enumerate(self.project.sources, 1)
                   if s.get('trashed_at')}
        label, ok = QtWidgets.QInputDialog.getItem(self, tr('Restore image…'), tr('Choose an image to restore'),
                                                   list(choices), 0, False)
        if ok and label in choices:
            self._change_image_state(choices[label], False)

    def _change_image_state(self, source_id, trashed):
        try:
            self.project.set_source_trashed(source_id, trashed)
        except (OSError, ValueError, RuntimeError) as error:
            self._error(error)
            return
        self.source_table.setCurrentItem(None)
        self.source_details.setText(tr("Выберите строку, чтобы увидеть путь и свойства изображения. Галочки задают пакет обработки."))
        self.refresh_project(preserve_settings=True, preserve_overview=True)
        if not trashed:
            self.source_table.selectRow(self.preview_source_combo.findData(source_id))
        self._update_source_context()
        self._update_import_buttons()

    def _source_selected(self):
        if self._refreshing:
            return
        self._update_import_buttons()
        row = self.source_table.currentRow()
        sources = self.project.active_sources
        if 0 <= row < len(sources):
            source = sources[row]
            self.source_details.setText(tr('{v0}\nОси: {v1} · Размеры: {v2} · Тип: {v3}', v0=source.get('path', ''), v1=source.get('axes', '—'), v2=_display(source.get('shape')), v3=source.get('dtype', '—')))
            self._set_preview_source(source['id'])
            if hasattr(self, 'preview_source_combo'):
                self.preview_source_combo.blockSignals(True)
                self.preview_source_combo.setCurrentIndex(self.preview_source_combo.findData(source['id']))
                self.preview_source_combo.blockSignals(False)
                self._update_source_context()

    def _preview_source_changed(self, *_):
        self._set_preview_source(self.preview_source_combo.currentData())
        index = self.preview_source_combo.currentIndex()
        if index >= 0:
            self.source_table.selectRow(index)
        self._update_source_context()

    def _set_preview_source(self, source_id):
        changed = source_id != self._preview_source_id
        self._preview_source_id = source_id
        if changed:
            self._update_uint16_notice()
            self._reset_preparation_previews()
            if not self._refreshing:
                self._restore_preparation_previews()
        if hasattr(self, 'whole_tiff_button'):
            self.source_layers.setEnabled(source_id is not None and self._project_selected and not self._busy)
            self.whole_tiff_button.setEnabled(source_id is not None)
            self.combine_channels_button.setEnabled(source_id is not None)
            self.preparation_resolution.setEnabled(source_id is not None and self.process is None)
            self.preparation_quality.setEnabled(source_id is not None and self.process is None)

    def _update_uint16_notice(self):
        """The selected preview and checked batch can contain different TIFFs."""
        if self._refreshing:
            return
        relevant = set(self.selected_source_ids())
        relevant.add(self._preview_source_id)
        self.uint16_notice.setVisible(any(s['id'] in relevant and s.get('dtype') == 'uint16'
                                          for s in self.project.sources))

    def _reset_preparation_previews(self):
        self._has_preparation_cache = False
        self._quick_preview_key = None
        self.input_preview.clear(tr('Select an image to view its source channel.'))
        message = tr('Click Preview selected image to see filtering and the protective mask.')
        self.filtered_preview.clear(message)
        self.protective_preview.clear(message)

    def _preview_plane_changed(self, *_):
        if not self._settings_loading and not self._refreshing:
            self._restore_preparation_previews()

    def _preview_plane_matches(self, cached):
        current = self.collect_settings()
        settings = cached.get('settings')
        return (isinstance(settings, dict)
                and all(settings.get(key) == current[key] for key in ('channel', 'plane')))

    def _restore_preparation_previews(self):
        source = next((s for s in self.project.sources if s['id'] == self._preview_source_id), None)
        cached = (source or {}).get('last_preview') or {}
        try:
            root = (Path(self.project.workspace) / 'previews').resolve()
            paths = [Path(cached[key]).resolve() for key in ('input_path', 'filtered_path', 'mask_path')]
            complete = (cached.get('source_id', self._preview_source_id) == self._preview_source_id
                        and self._preview_plane_matches(cached)
                        and all(root in path.parents and path.is_file() for path in paths))
        except (OSError, KeyError, TypeError, ValueError, RuntimeError):
            complete = False
        if complete:
            self._show_preparation_previews(cached, reveal=False)
        else:
            if self._has_preparation_cache:
                self._reset_preparation_previews()
            self.preparation_preview_note.setText(tr('Click Preview selected image to see filtering and the protective mask.'
                                                     if source else 'Select an image to view its source channel.'))
            self._request_quick_preview()

    def _quick_input_key(self):
        source = next((s for s in self.project.sources if s['id'] == self._preview_source_id), None)
        if source is None or self._has_preparation_cache:
            return None
        settings = self.collect_settings()
        calibration = source.get('calibration', {})
        pixel_um = settings.get('pixel_size_um') if self._calibration_mode == 'manual' else (
            calibration.get('pixel_size_um') if calibration.get('status') == 'valid' else None)
        return (source['id'], source['path'], settings['channel'], settings['plane'], pixel_um,
                self.preparation_quality.currentData())

    def _request_quick_preview(self):
        if (not hasattr(self, 'preparation_preview_note') or not self.isVisible() or self.sidebar.currentRow() != 1
                or self._quick_preview_task is not None or self._close_requested):
            return
        key = self._quick_input_key()
        if key is None or key == self._quick_preview_key:
            return
        self._quick_preview_key = key
        self.input_preview.clear(tr('Loading preview…'))
        task = ReadTiffViewTask(key[1], key[2], key[3], maximum=key[5])
        self._quick_preview_task = task
        task.signals.ready.connect(self._show_quick_preview)
        task.signals.failed.connect(self._quick_preview_failed)
        image_pool().start(task)

    def _finish_quick_preview(self):
        self._quick_preview_task = None
        key = self._quick_preview_key
        if self._close_requested or not self.isVisible() or key is None or key != self._quick_input_key():
            self._request_quick_preview()
            return None
        return key

    def _show_quick_preview(self, result):
        key = self._finish_quick_preview()
        if key is not None:
            pixels, (width, height) = result
            caption = tr('Overview · {width} × {height} source px · channel {channel}, plane {plane}',
                         width=width, height=height, channel=key[2], plane=key[3])
            dh, dw = pixels.shape
            self.input_preview.set_grayscale_pixels(pixels, caption, ruler_scale=(width / dw, height / dh, key[4]))

    def _quick_preview_failed(self, error):
        if self._finish_quick_preview() is not None:
            self.input_preview.clear(tr('Could not open image: {message}', message=error))

    def _calibration_mode_changed(self, *_):
        if self._settings_loading:
            return
        if self._calibration_mode == 'manual':
            self._manual_calibration = self._settings_fields['pixel_size_um'].value() or None
        self._calibration_mode = self.calibration_mode_combo.currentData()
        field = self._settings_fields['pixel_size_um']
        if self._calibration_mode == 'manual':
            field.setValue(self._manual_calibration or 0)
        self._update_source_context()
        self._settings_changed()

    def _update_source_context(self):
        """Show the selected TIFF's plane and calibration context in Preparation."""
        if not hasattr(self, 'preview_source_combo'):
            return
        source = next((s for s in self.project.sources if s['id'] == self._preview_source_id), None)
        if source and 'calibration' not in source:
            try:
                from src.image_io import inspect_tiff
                info = inspect_tiff(source['path'])
                source.update(calibration=info['calibration'], plane_axis=info['plane_axis'], plane_count=info['plane_count'])
            except (OSError, ValueError):
                pass
        plane = self._settings_fields['plane']
        single = source is not None and source.get('plane_count',1) == 1
        plane.setReadOnly(bool(plane.property('unrepresentableSetting')) or (single and plane.value() == 0))
        self.plane_note.setText(tr('This image has one 2D plane. Slice/frame is not used (0).') if single else
            tr('Slice/frame selects one Z, time or image plane; it does not combine the stack.'))
        field = self._settings_fields['pixel_size_um']
        calibration = (source or {}).get('calibration', {})
        self._source_pixel_size = calibration.get('pixel_size_um') if calibration.get('status') == 'valid' else None
        if self._calibration_mode == 'auto':
            value = self._source_pixel_size
            field.blockSignals(True)
            precision = len(format(value or 0, '.12f').rstrip('0').partition('.')[2])
            field.setDecimals(max(6, precision))
            if value and value > field.maximum():
                field.setMaximum(value)
            field.setValue(value or 0)
            field.setReadOnly(True)
            field.blockSignals(False)
            self.calibration_note.setText(tr('TIFF: {value} µm/px · {origin}', value=format(value,'.12g'), origin=calibration.get('source','')) if value else
                tr('No supported isotropic TIFF calibration. Measurements use source pixels.'))
        else:
            field.setReadOnly(bool(field.property('unrepresentableSetting')))
            self.calibration_note.setText(tr('Manual calibration applies to the processing batch. Set 0 to keep pixel units.'))
        if self._help_center is not None:
            self._help_center.refresh_settings(self._help_settings())

    def selected_source_ids(self):
        """Return the checked processing batch independently of the preview selector."""
        return [self.source_table.item(row, 0).data(QtCore.Qt.ItemDataRole.UserRole)
                for row in range(self.source_table.rowCount())
                if self.source_table.item(row, 0).checkState() == QtCore.Qt.CheckState.Checked]

    def preview_source(self):
        sources = self.project.active_sources
        row = next((i for i,s in enumerate(sources) if s['id'] == self._preview_source_id), self.source_table.currentRow())
        if row < 0 and sources:
            row = 0
        if row < 0 or row >= len(sources):
            self._error(tr("Добавьте изображение для предпросмотра."))
            return
        source = sources[row]
        self._native_preview_request = None
        size = self.preparation_quality.currentData()
        if self.start_job('preview', source_id=source['id'], settings=self.collect_settings(), display_limit=size,
                          native_resolution=size > TIFF_VIEW_DEFAULTS['preview_side']):
            if self.preview_tabs.currentIndex() == 0:
                self.preview_tabs.setCurrentIndex(1)

    def _preparation_quality_changed(self, *_):
        size = self.preparation_quality.currentData()
        self.preferences.setValue(_PREVIEW_QUALITY_KEY, size)
        if not self._has_preparation_cache:
            self._request_quick_preview()
            return
        source = next((item for item in self.project.sources if item['id'] == self._preview_source_id), None)
        if source is None or self.process is not None:
            return
        cached = source.get('last_preview') or {}
        if not self._preview_resolution_matches(cached):
            self._native_preview_request = None
            self.start_job('preview', source_id=source['id'], display_limit=size, display_only=True,
                           native_resolution=size > TIFF_VIEW_DEFAULTS['preview_side'])

    def _preview_resolution_matches(self, cached):
        try:
            height, width = cached['source_shape']
            dh, dw = cached['display_shape']
            return (dw, dh) == fit_image_size(width, height, self.preparation_quality.currentData())
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return False

    def open_source_viewer(self):
        source = next((s for s in self.project.sources if s['id'] == self._preview_source_id), None)
        if source:
            settings = self.collect_settings()
            calibration = source.get('calibration') or {}
            pixel_um = settings.get('pixel_size_um') if self._calibration_mode == 'manual' else (
                calibration.get('pixel_size_um') if calibration.get('status') == 'valid' else None)
            viewer = SourceViewer(self, source['path'], settings['channel'], settings['plane'], pixel_um=pixel_um)
            show_centered_window(viewer)

    def open_channel_composite(self):
        from src.image_io import inspect_tiff
        source = next((item for item in self.project.sources if item['id'] == self._preview_source_id), None)
        if source is None:
            return
        try:
            info = inspect_tiff(source['path'])
        except (OSError, ValueError) as error:
            self._error(error)
            return
        dialog = ChannelCompositeDialog(self, info, self.collect_settings()['plane'])
        show_centered_window(dialog)

    def open_preparation_resolution(self, index=None):
        source = next((item for item in self.project.sources if item['id'] == self._preview_source_id), None)
        if source is None:
            return
        if type(index) is not int:
            index = self.preview_tabs.currentIndex()
        cached = source.get('last_preview') or {}
        settings = self.collect_settings()
        if index not in (1, 2):
            if self._has_preparation_cache:
                settings = cached.get('settings') or settings
            pixel_um = settings.get('pixel_size_um')
            if not self._has_preparation_cache and self._calibration_mode == 'auto':
                calibration = source.get('calibration') or {}
                if calibration.get('status') == 'valid':
                    pixel_um = calibration.get('pixel_size_um')
            viewer = SourceViewer(self, source['path'], settings.get('channel', 0), settings.get('plane', 0),
                                  pixel_um=pixel_um, title=tr('Source channel'))
            show_centered_window(viewer)
        elif not self._open_processed_resolution(source, index):
            if self.start_job('preview', source_id=source['id'], settings=settings, native_resolution=True,
                              display_limit=self.preparation_quality.currentData(),
                              display_only=self._has_preparation_cache and bool(cached.get('settings'))):
                self._native_preview_request = source['id'], index

    def _open_processed_resolution(self, source, index):
        cached = source.get('last_preview') or {}
        if not self._preview_plane_matches(cached):
            return False
        key = 'native_filtered_path' if index == 1 else 'native_mask_path'
        filename = Path(cached.get(key) or '').resolve()
        root = (Path(self.project.workspace) / 'previews').resolve()
        if root not in filename.parents or not filename.is_file():
            return False
        title = tr('Filtering' if index == 1 else 'Protective mask')
        pixel_um = (cached.get('settings') or {}).get('pixel_size_um')
        viewer = SourceViewer(self, filename, 0, 0, pixel_um=pixel_um, title=title, binary=index == 2)
        show_centered_window(viewer)
        return True

    def prepare_sources(self):
        ids = self.selected_source_ids()
        if not ids:
            self._error(tr("Check at least one image on the Data page."))
            return
        self.start_job("prepare", source_ids=ids, settings=self.collect_settings())

    def connect_dataset(self):
        if not self._project_selected or self._busy or self._archiving or self._reload_required:
            return
        dataset = self.selected_dataset()
        folder = Path(dataset['path']) if dataset and dataset.get('path') else None
        initial = folder if folder and folder.is_dir() else Path(self.project.workspace)
        path = QtWidgets.QFileDialog.getExistingDirectory(self,
            tr("Open prepared tile dataset — select a dataset folder, not its parent"), str(initial))
        if path:
            self.start_job("connect", dataset_path=path)

    def _confirm_changed_selection(self, summary):
        old = summary.get('previous_active_count')
        new = summary['active_count']
        details = (tr('The previous import did not record the selection. Now active — {new}.', new=new)
                   if old is None else tr(
                       'The active tile IDs differ from the previous import. Previously active tiles — {old}. Now active — {new}.',
                       old=old, new=new))
        for key, label in (('added', 'Added IDs ({count}) — {ids}'), ('removed', 'Removed IDs ({count}) — {ids}')):
            ids = summary.get(key + '_ids', [])
            if ids:
                count = summary[key + '_count']
                listed = ', '.join(map(str, ids)) + ('…' if count > len(ids) else '')
                details += '\n' + tr(label, count=count, ids=listed)
        question = QtWidgets.QMessageBox(self)
        question.setWindowTitle(tr('Create a new dataset version?'))
        question.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        question.setText(details + '\n' + summary['dataset_path'])
        question.setInformativeText(tr(
            'Import as a new version? The existing local copy and your edits will be kept.'))
        buttons = QtWidgets.QMessageBox.StandardButton
        question.setStandardButtons(buttons.Yes | buttons.No)
        question.setDefaultButton(buttons.No)
        question.button(buttons.Yes).setText(tr('Yes'))
        question.button(buttons.No).setText(tr('No'))
        # Defer automatic tile scans while the modal dialog processes events.
        self._transitioning = True
        try:
            answer = question.exec()
        finally:
            self._transitioning = False
            question.deleteLater()
        if answer == buttons.Yes:
            self.start_job('connect', dataset_path=summary['dataset_path'], check_selection=True,
                           selection_token=summary['selection_token'])
        elif self.sidebar.currentRow() == 2:
            QtCore.QTimer.singleShot(0, self._check_black_tiles_automatically)

    def _dataset_changed(self, selected_index=None, *, preserve_overview=False):
        if self._refreshing:
            return
        dataset = self.selected_dataset()
        previous_id = self.project.active_dataset_id
        if previous_id != (dataset['id'] if dataset else None) and not self.objects_page.masks.leave():
            with QtCore.QSignalBlocker(self.dataset_combo):
                self.dataset_combo.setCurrentIndex(self.dataset_combo.findData(previous_id))
            return
        self.project.active_dataset_id = dataset["id"] if dataset else None
        scope = (self.project.path, self.project.active_dataset_id)
        if scope != self._exclusion_scope:
            self.exclude_specs.clear()
            self._exclusion_scope = scope
        self.dataset_actions.sync()
        details = self.dataset_combo.currentData(QtCore.Qt.ItemDataRole.ToolTipRole)
        self.dataset_combo.setToolTip(details or self.dataset_combo.whatsThis())
        if dataset:
            reviewed = tr("Tiles reviewed") if dataset.get("reviewed") else tr("Нужна проверка тайлов")
            self.dataset_status.setText(reviewed)
            self.dataset_status.setToolTip(dataset.get('path', ''))
        else:
            self.dataset_status.setText(tr("Create a tile dataset on Preparation, or open a folder prepared earlier."))
            self.dataset_status.setToolTip("")
        if selected_index is not None and previous_id != self.project.active_dataset_id:
            try:
                self.project.save()
            except Exception as exc:
                self._log(tr("Не удалось обновить набор: ") + str(exc))
        try:
            self.refresh_tiles(preserve_overview=preserve_overview)
            self.refresh_results(quiet=True)
            if self.sidebar.currentRow() == 2 and not self._dataset_error:
                QtCore.QTimer.singleShot(0,self._check_black_tiles_automatically)
        except Exception as exc:
            self._log(tr("Не удалось обновить набор: ") + str(exc))

    def refresh_tiles(self, *, preserve_overview=False):
        dataset = self.selected_dataset()
        previous_error, self._dataset_error = self._dataset_error, None
        self._manifest = None
        self._tile_records = []
        self._selected_tile = None
        self._cancel_tile_pick()
        self.tile_actions.setEnabled(True)
        self.tile_details.setText(tr("На карте выбор определяется точной маской принадлежности пикселей."))
        for viewer in self._tile_views:
            if not (preserve_overview and dataset and viewer is self.overview_view):
                viewer.clear()
        if not dataset:
            self.tile_list.clear()
            self.tile_summary.setText(tr("Подключите или подготовьте набор, чтобы проверить тайлы"))
            return
        try:
            self._manifest = self.service.dataset_manifest(dataset)
            self._tile_records = self.service.tile_records(dataset)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._manifest = None
            self.overview_view.clear()
            self._black_scan_attempts.discard(dataset['id'])
            self._dataset_error = tr("Набор недоступен или незавершён: ") + str(exc)
            self.tile_list.clear()
            self.tile_actions.setEnabled(False)
            self.tile_summary.setText(self._dataset_error)
            self.dataset_status.setText(self._dataset_error)
            if self._dataset_error != previous_error:
                self._log(self._dataset_error)
            return
        try:
            excluded = sum(bool(record.get("excluded")) for record in self._tile_records)
            bright = sum(bool(record.get("quality", {}).get("review_bright_region")) for record in self._tile_records)
            self.tile_summary.setText(tr('Тайлов: {v0} · Активных: {v1} · Исключённых: {v2} · Ярких областей: {v3}', v0=len(self._tile_records), v1=len(self._tile_records) - excluded, v2=excluded, v3=bright))
            self._filter_tiles()
            self._refresh_overview(dataset, reload_image=not preserve_overview)
            self._update_tile_edit()
        except Exception as exc:
            self.tile_list.clear()
            self.tile_summary.setText(tr("Набор недоступен или незавершён: ") + str(exc))
            self._log(tr("Проверка набора: ") + str(exc))

    def _refresh_overview(self, dataset, *, reload_image=True, preserve_view=False):
        from src.partition_geometry import png_shape
        from src.tile_edits import active_tile_edits

        self._overview_inclusion_stale = False
        images = sorted((Path(dataset['path']) / 'overview').glob('*_TILE_INDEX_MAP_*px.png'),
                        key=lambda path: path.stat().st_mtime)
        if not images:
            self.overview_view.clear(tr("Карта отсутствует. Нажмите «Обновить карту»."))
            return
        image = images[-1]
        marker = image.with_suffix('.edits.json')
        recorded = json.loads(marker.read_text(encoding='utf-8')) if marker.is_file() else {}
        caption = tr('Map · click to select, drag to move, scroll to zoom')
        if any(record['excluded'] for record in self._tile_records):
            caption += '\n' + tr('EXCLUDED labels mark excluded tiles; Restore returns a selected tile to measurement.')
        # This caption compares saved version identities. Scientific operations
        # still verify file hashes before using a version for measurement.
        if recorded != active_tile_edits(dataset['path']):
            caption += '\n' + tr('Overview predates the active edits. Choose Rebuild overview.')
        inclusion = image.with_suffix('.inclusion.json')
        active = sorted(record['id'] for record in self._tile_records if not record['excluded'])
        recorded_active = json.loads(inclusion.read_text(encoding='utf-8')) if inclusion.is_file() else None
        if recorded_active != active and (recorded_active is not None or len(active) != len(self._tile_records)):
            self._overview_inclusion_stale = True
            caption += '\n' + tr('Overview predates tile exclusions. Choose Rebuild overview.')
        if not reload_image and self.overview_view.filename == str(image):
            self.overview_view.set_caption(caption)
        else:
            scale = None
            try:
                source_h, source_w = self._manifest['image_shape'][:2]
                display_h, display_w = png_shape(image)
                scale = (source_w / display_w, source_h / display_h, tile_ruler_scale(dataset, {}, 'native')[2])
            except (OSError, ValueError, ZeroDivisionError):
                # The preview decoder reports an unreadable overview. Tile
                # selection remains available independently of that image.
                pass
            self.overview_view.set_image(image, caption, ruler_scale=scale, preserve_view=preserve_view)

    def _filter_tiles(self, *_):
        previous = self._selected_tile.get("id") if self._selected_tile else None
        self.tile_list.clear()
        query = self.tile_search.text().strip().casefold()
        mode = self.tile_filter.currentData()
        for record in self._tile_records:
            excluded = bool(record.get("excluded"))
            bright = bool(record.get("quality", {}).get("review_bright_region"))
            if mode == "active" and excluded or mode == "excluded" and not excluded or mode == "bright" and not bright:
                continue
            if query and query not in f"{record['id']} {record.get('filename', '')}".casefold():
                continue
            label = f"{record['id']:04d}"
            if excluded:
                label += (tr(' · excluded automatically (black)') if record.get('exclusion_reason') == 'black'
                          else tr("  · исключён"))
            if bright:
                label += tr("  · яркая область")
            item = QtWidgets.QListWidgetItem(label)
            if excluded and record.get('exclusion_reason') == 'black':
                item.setToolTip(tr('Automatically excluded: all valid native pixels are zero.'))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, record)
            self.tile_list.addItem(item)
            if record["id"] == previous:
                self.tile_list.setCurrentItem(item)

    def _tile_selected(self, item, previous=None, *, preserve_view=False):
        """Open the model, native and ownership views for a tile."""
        self.tile_preview_button.setEnabled(item is not None)
        self._choosing_tile = False
        self._edit_on_load = None
        if item is None:
            self._selected_tile = None
            for viewer in (self.model_view, self.native_view, self.ownership_view):
                viewer.clear()
            self.tile_details.setText(tr("На карте выбор определяется точной маской принадлежности пикселей."))
            self._update_tile_edit()
            return
        dataset = self.selected_dataset()
        if dataset is None:
            return
        record = item.data(QtCore.Qt.ItemDataRole.UserRole)
        self._selected_tile = record
        self.edit_selected_tile_button.setEnabled(False)
        base = Path(dataset["path"])
        model = base / record["filename"]
        if record.get("excluded"):
            model = base / "excluded_tiles" / record["filename"]
        if record.get('edit_reference'):
            model = tile_artifact_path(base, record, 'filename')
        native = tile_artifact_path(base, record, 'native_filename') if record.get('native_filename') else model
        mask = tile_artifact_path(base, record, 'valid_mask') if record.get('valid_mask') else None
        transform = record.get("transform", {})
        factor = transform.get("source_pixels_per_output_pixel", 1)
        self.tile_details.setText(tr('Тайл {v0} · {v1} · Native: {v2} px · Исходных px / модельный px: {v3:.4f} · Принадлежащих пикселей: {v4}', v0=record['id'], v1=tr('исключён') if record.get('excluded') else tr('активен'), v2=_display(transform.get('native_crop_shape')), v3=float(factor), v4=record.get('valid_pixels', '—')))
        if record.get('edit_reference'):
            self.tile_details.setText(self.tile_details.text() + '\n' + tr(
                'Active edit: {version}. Recalculate measurements after changing it.', version=Path(record['edit_reference']).name))
        model_editor = self._tile_edit_context(dataset, record, 'model')
        native_editor = self._tile_edit_context(dataset, record, 'native' if record.get('native_filename') else 'model')
        native_space = 'native' if record.get('native_filename') else 'model'
        self.model_view.set_image(model, tile_editor=model_editor, ruler_scale=tile_ruler_scale(dataset, record, 'model'),
                                  preserve_view=preserve_view)
        self.native_view.set_image(native, tr("Native · исходный пространственный масштаб"), tile_editor=native_editor,
                                   ruler_scale=tile_ruler_scale(dataset, record, native_space), preserve_view=preserve_view)
        self._update_tile_edit()
        if mask and mask.is_file():
            caption = tr('White: belongs to this tile. Black: outside its active area.')
            shape = transform.get('native_crop_shape')
            if not shape:
                shape = [record['y2'] - record['y1'], record['x2'] - record['x1']]
            total, valid = math.prod(shape[:2]), record.get('valid_pixels')
            if total > 0 and isinstance(valid, int):
                locale = self.locale()
                caption += '\n' + tr('Owned pixels: {valid} of {total} ({percent}%)',
                                     valid=locale.toString(valid), total=locale.toString(total),
                                     percent=locale.toString(100 * valid / total, 'f', 2))
                if valid == total:
                    caption += ' · ' + tr('This tile owns its entire native crop.')
            self.ownership_view.set_image(mask, caption, ruler_scale=tile_ruler_scale(dataset, record, native_space),
                                          preserve_view=preserve_view)
        else:
            self.ownership_view.clear(tr('No saved ownership mask for this tile.'))
        if not preserve_view:
            self.segmentation_review.select_tile(record['id'])

    def preview_selected_tile(self):
        if self.tile_list.currentItem() is not None:
            panel = self._workspaces['tiles'].panels['images']
            self.tile_tabs.setCurrentWidget(self.native_view)
            panel.show()
            panel.raise_()

    def _tile_edit_context(self, dataset, record, space):
        if record.get('valid_mask'):
            return TileEditContext(self.project.workspace, dataset.get('id', ''), dataset['path'], record, space,
                                   expected_revision=record.get('edit_reference'),
                                   editor_defaults=self._editor_profile['tile'], session=self._editor_session)
        return None

    def _cancel_tile_pick(self):
        self._choosing_tile = False
        self._edit_on_load = None
        self._update_tile_edit()

    def _update_tile_edit(self):
        button = self.edit_selected_tile_button
        record = self._selected_tile
        native = self.native_view
        hint = ''
        if record is None:
            label = tr('Cancel selection') if self._choosing_tile else tr('Edit tile…')
            has_masks = any(r.get('valid_mask') for r in self._tile_records)
            ready = has_masks and self.overview_view._pixmap_item is not None and not self.overview_view._loading
            if self._tile_records:
                hint = tr('Click a tile to edit it') if self._choosing_tile else tr('Choose a tile on the map or in the list')
                if self.overview_view.ruler.active or self.overview_view.polygon.active:
                    hint = tr('Turn off the ruler or contour to pick a tile')
                elif not has_masks:
                    hint = tr('No ownership mask for this tile')
        else:
            label = tr('Edit tile {number}…', number=f"{record['id']:04d}")
            ready = False
            if not record.get('valid_mask'):
                hint = tr('No ownership mask for this tile')
            elif native._loading:
                hint = tr('Loading preview…')
            elif native._error or native._tile_editor is None:
                hint = tr('Cannot open tile pixels')
            else:
                ready = True
        button.setText(label)
        button.setAccessibleName(label)
        button.setEnabled(ready and not self._busy)
        self.tile_pick_hint.setText(hint)

    def _tile_pixels_ready(self):
        self._update_tile_edit()
        requested, self._edit_on_load = self._edit_on_load, None
        if requested is not None and requested == self.native_view._token and self.sidebar.currentRow() == 2:
            self.edit_selected_tile()

    def edit_selected_tile(self):
        if self._busy or not self.edit_selected_tile_button.isEnabled():
            return
        if self._selected_tile is not None:
            self.native_view.open_original(start_editor=True)
        else:
            self.tile_tabs.setCurrentWidget(self.overview_view)
            self._choosing_tile = not self._choosing_tile
            self._update_tile_edit()

    def _tile_edit_saved(self, dataset_id, tile_id, directory):
        try:
            dataset = confirm_tile(self, dataset_id, tile_id, directory)
        except (ValueError, OSError, RuntimeError) as error:
            self._log(tr('Tile editor: {error}', error=error))
            return False
        if dataset is None:
            return False
        if dataset is False:
            return True
        self.model_evaluation.refresh(self.project)
        if self.selected_dataset() and self.selected_dataset()['id'] == dataset_id:
            # A result-window editor remains usable after its old object list clears.
            self._result_tile_dialog = None
            self._refresh_edited_tile(dataset, tile_id)
        self._log(tr('Tile saved for measurement. Recalculate the features.'))
        return True

    def _refresh_edited_tile(self, dataset, tile_id):
        """Update the edited revision in place and retire its old measurements."""
        from src.tile_edits import effective_tile_record

        original = next((record for record in (self._manifest or {}).get('tiles', [])
                         if record['id'] == tile_id), None)
        if original is None:
            self.refresh_tiles()
            self._select_tile_id(tile_id)
        else:
            try:
                revised = effective_tile_record(dataset['path'], original)
                for index, previous in enumerate(self._tile_records):
                    if previous['id'] == tile_id:
                        revised.update(excluded=previous['excluded'],
                                       exclusion_reason=previous.get('exclusion_reason'))
                        self._tile_records[index] = revised
                        break
                for index in range(self.tile_list.count()):
                    item = self.tile_list.item(index)
                    if item.data(QtCore.Qt.ItemDataRole.UserRole)['id'] == tile_id:
                        item.setData(QtCore.Qt.ItemDataRole.UserRole, revised)
                        if self.tile_list.currentItem() is item:
                            self._tile_selected(item, preserve_view=True)
                        break
                self._refresh_overview(dataset, reload_image=False)
            except (OSError, ValueError, KeyError) as exc:
                self._log(tr("Проверка набора: ") + str(exc))
                self.refresh_tiles()
        self.refresh_results(quiet=True)
        self._black_scan_attempts.discard(dataset['id'])
        if self.sidebar.currentRow() == 2 and not self._transitioning:
            QtCore.QTimer.singleShot(0, self._check_black_tiles_automatically)

    def use_saved_tile_edit(self):
        dataset, record = self.selected_dataset(), self._selected_tile
        if not dataset or not record:
            return
        workspace = Path(self.project.workspace).resolve()
        roots = [workspace] + [p for p in Path(dataset['path']).resolve().parents if workspace in p.parents]
        folder = Path(dataset['path']) / 'tile_edits' / Path(record['filename']).stem
        for root in roots:
            legacy = root / 'tile_edits' / Path(record['filename']).stem
            if legacy.is_dir():
                folder = legacy
                break
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, tr('Use saved edit…'), str(folder), 'Edit record (edit.json)')
        if path:
            self.start_job('tile_edit', dataset_id=dataset['id'], tile_id=record['id'], metadata_file=path)

    def restore_prepared_tile(self):
        dataset, record = self.selected_dataset(), self._selected_tile
        if dataset and record and record.get('edit_reference'):
            self.start_job('tile_edit', dataset_id=dataset['id'], tile_id=record['id'], restore=True)

    def _overview_clicked(self, x, y):
        dataset = self.selected_dataset()
        if dataset is None or self._manifest is None:
            return
        width, height = self.overview_view.original_size
        source_h, source_w = self._manifest["image_shape"][:2]
        if width <= 0 or height <= 0:
            return
        if self.process is not None:
            self.statusBar().showMessage(tr("Дождитесь текущей операции"), 3000)
            return
        # Native valid masks can have hundreds of millions of pixels; decode in
        # the isolated worker, never in the GUI thread or a bounding-box guess.
        self.start_job("pick_tile", dataset_id=dataset["id"],
                       x=x * source_w / width, y=y * source_h / height)

    def _select_tile_id(self, tile_id, clear_filter=True):
        if tile_id is None:
            self._log(tr("В выбранном пикселе нет тайла"))
            return
        if clear_filter:
            self.tile_search.clear()
            self.tile_filter.setCurrentIndex(0)
        self._filter_tiles()
        for index in range(self.tile_list.count()):
            item = self.tile_list.item(index)
            if item.data(QtCore.Qt.ItemDataRole.UserRole)["id"] == tile_id:
                self.tile_list.setCurrentItem(item)
                self.tile_list.scrollToItem(item)
                break

    def _tile_ids_changed(self, text):
        if text.strip():
            self.tile_list.clearSelection()
            self.tile_list.setCurrentItem(None)

    def _tile_selection_changed(self):
        if self.tile_list.selectedItems():
            self.exclude_specs.clear()

    def change_exclusion(self, excluded):
        dataset = self._require_dataset()
        if dataset is None:
            return
        specs = self.exclude_specs.text().strip()
        if not specs:
            specs = [item.data(QtCore.Qt.ItemDataRole.UserRole)["id"] for item in self.tile_list.selectedItems()]
        if not specs:
            self._error(tr("Выделите тайлы или введите их ID/диапазоны."))
            return
        try:
            result = self.service.exclusion(self.project, dataset["id"], specs, excluded=excluded)
            self._log((tr("Исключение: ") if excluded else tr("Возврат: ")) + _display(result))
            self.exclude_specs.clear()
            self._refresh_after_exclusion(result)
        except Exception as exc:
            self._error(exc)

    def _refresh_after_exclusion(self, result):
        self._dataset_changed()
        if result['count'] or self._overview_inclusion_stale:
            self.rebuild_overview()
        else:
            self.statusBar().showMessage(tr('No tiles changed. Check the selected IDs and filter.'), 8000)

    def open_wall_review(self):
        from .wall_review import WallReviewDialog
        dataset = self._require_dataset()
        if dataset is None:
            return
        try:
            dialog = WallReviewDialog(self, self.project, dataset)
            try:
                if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                    return
                result = self.service.exclusion(self.project, dataset['id'], dialog.result_ids, excluded=True)
            finally:
                dialog.deleteLater()
            self._log(tr('Confirmed tile exclusions: {count}', count=result['count']))
            self._refresh_after_exclusion(result)
        except (OSError, ValueError, RuntimeError) as error:
            self._error(error)

    def rebuild_overview(self):
        dataset = self._require_dataset()
        if dataset:
            self._overview_repair_attempts.add(dataset['id'])
            self.start_job("overview", dataset_id=dataset["id"])

    def _check_black_tiles_automatically(self):
        dataset = self.selected_dataset()
        if (not self.isVisible() or self.process is not None or self._archiving or self._transitioning
                or self.sidebar.currentRow() != 2 or not dataset
                or self._dataset_error or dataset['id'] in self._black_scan_attempts):
            return
        base = Path(dataset.get('path','')).resolve()
        if Path(self.project.workspace).resolve() not in base.parents:
            return
        try:
            from src.black_tiles import black_scan_needed
            if black_scan_needed(base):
                self._black_scan_attempts.add(dataset['id'])
                self.start_job('exclude_black',dataset_id=dataset['id'])
            elif self._overview_inclusion_stale and dataset['id'] not in self._overview_repair_attempts:
                # Older versions could restore the files without refreshing the map.
                # Limit automatic attempts so a cancelled rebuild stays cancelled.
                self.rebuild_overview()
        except (OSError,ValueError,KeyError) as error:
            self._log(tr('Ошибка: ')+str(error))

    def check_black_tiles(self):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('exclude_black',dataset_id=dataset['id'])

    def open_detailed_map(self):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('overview', dataset_id=dataset['id'], full_resolution=True)

    def finish_review(self):
        dataset = self._require_dataset()
        if dataset:
            try:
                self.service.mark_reviewed(self.project, dataset["id"])
                self._dataset_changed()
                self._open_objects(MASKS)
                self._log(tr("Проверка тайлов завершена: ") + dataset_display_name(dataset, self.dataset_combo.currentIndex() + 1))
            except Exception as exc:
                self._error(exc)

    def _open_objects(self, mode):
        self.sidebar.setCurrentRow(OBJECTS)
        self.object_modes.setCurrentIndex(mode)

    def import_contours(self):
        dataset = self._require_dataset()
        if not dataset or self._busy:
            return
        source = QtWidgets.QFileDialog.getExistingDirectory(
            self, tr('Select a folder of YOLO polygon TXT files'), str(self.project.workspace))
        if not source:
            return
        dialog = ContourImportDialog(dataset, source, self)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and dialog.profile:
                self.start_job('import_labels', dataset_id=dataset['id'], labels_source=source,
                               polygon_profile=dialog.profile, expected_signature=dialog.signature)
        finally:
            dialog.deleteLater()

    def discard_contours(self):
        dataset = self._require_dataset(allow_unavailable=True)
        if not dataset or not dataset.get('pending_labels'):
            return
        buttons = QtWidgets.QMessageBox.StandardButton
        if QtWidgets.QMessageBox.question(self, tr('Discard import'),
                tr('Discard this draft? Current measurements and all saved files will stay in the project.'),
                buttons.Yes | buttons.No, buttons.No) == buttons.Yes:
            self.start_job('discard_pending_labels', dataset_id=dataset['id'])

    def measure_contours(self):
        self.extract_features(labels_mode='annotations_only')

    def extract_features(self, *, labels_mode='auto'):
        dataset = self._require_dataset()
        if dataset:
            contours = annotation_status(dataset)
            if contours:
                prompt = tr('Measure only active tiles with TXT files? Tiles without TXT files will be skipped.'
                            if labels_mode == 'annotations_only' else
                            'Use TXT contours and detect objects automatically on tiles without TXT files?')
                if dataset.get('pending_labels'):
                    prompt += '\n' + tr('A new version will use this draft. Earlier mask edits and manual classes stay in the previous version.')
                elif dataset.get('results_dir'):
                    prompt += '\n' + tr('Earlier mask edits and manual classes stay in the previous version.')
                buttons = QtWidgets.QMessageBox.StandardButton
                if QtWidgets.QMessageBox.question(self, contours, prompt, buttons.Yes | buttons.No, buttons.No) != buttons.Yes:
                    return
            elif dataset.get('results_dir'):
                buttons = QtWidgets.QMessageBox.StandardButton
                answer = QtWidgets.QMessageBox.question(self, tr('Find and measure again'),
                    tr('Recalculate all {count} active tiles? A new measurement version will be created. '
                       'Earlier mask edits and manual classes will stay in the previous version.',
                       count=sum(not r.get('excluded') for r in self._tile_records)),
                    buttons.Yes | buttons.No, buttons.No)
                if answer != buttons.Yes:
                    return
            self.start_job('extract', dataset_id=dataset['id'], labels_mode=labels_mode, settings=self.collect_settings())

    def refresh_results(self, checked=False, quiet=False, *, preferred_tile=None, select_first=True):
        """Expose measurements and manual labels only while their inputs still match."""
        self._close_result_tile_window()
        self.open_object_tile_button.setEnabled(False)
        self.edit_object_mask_button.setEnabled(False)
        dataset = self.selected_dataset()
        self.classifier.set_object(None)
        self.classifier.set_progress(0, 0)
        self.classifier.set_enabled_current(False)
        self._manual_report = {}
        self.object_gallery.set_rows([], None)
        self.object_view.clear(tr("Выберите объект в таблице для проверки маски"))
        self.results_summary.setToolTip("")
        if self._dataset_error:
            self.results_table.clear()
            self.results_summary.setText(self._dataset_error)
            self._sync_segmentation_and_analysis(preferred_tile)
            return
        csv_path = dataset.get("last_csv") if dataset else None
        if not csv_path or not Path(csv_path).is_file():
            self.results_table.clear()
            if dataset and dataset.get("results_dir"):
                self.results_summary.setText(tr(_STALE_RESULTS))
            else:
                self.results_summary.setText(tr("Признаки ещё не рассчитаны") if dataset else tr("Выберите набор для просмотра результатов"))
            self._sync_segmentation_and_analysis(preferred_tile)
            return
        status = self.service.measurement_status(dataset)
        if status == 'stale':
            self.results_table.clear()
            self.results_summary.setText(tr(_STALE_RESULTS))
            self._sync_segmentation_and_analysis(preferred_tile)
            return
        try:
            if status == 'historical':
                self.results_table.clear()
                notice = tr(self.service.HISTORICAL_TABLE)
                self.results_summary.setText(notice)
                self._sync_segmentation_and_analysis(preferred_tile, history_notice=notice)
                return
            self.results_table.load_measurement(dataset)
            self.object_gallery.set_rows(self.results_table.rows, dataset)
            self.refresh_manual_labels(current=True)
            if select_first and self.object_gallery.visible_rows:
                first = self.object_gallery.visible_rows[0]
                self.object_gallery.select_object(first['Tile_Name'], first['Object_ID'])
            self.results_summary.setText(tr('{v0} объектов · {v1}', v0=len(self.results_table.rows), v1=Path(csv_path).name))
            self.results_summary.setToolTip(csv_path)
            self._sync_segmentation_and_analysis(preferred_tile)
            if not quiet:
                self._log(tr("Результаты обновлены"))
        except Exception as exc:
            self.results_table.clear()
            self.object_gallery.set_rows([], None)
            self.results_summary.setText(tr("Не удалось открыть CSV: ") + str(exc))
            self._sync_segmentation_and_analysis(preferred_tile)
            if not quiet:
                self._error(exc)

    def _sync_segmentation_and_analysis(self, preferred_tile=None, *, history_notice=None):
        dataset = self.selected_dataset()
        current = bool(self.results_table.source_path)
        rows = self.results_table.rows if current else []
        caption = tr('Choose a prepared dataset to measure objects.')
        if dataset:
            active = sum(not r.get('excluded') for r in self._tile_records)
            caption = tr('Active tiles: {n}', n=active)
            if current:
                caption += ' · ' + tr('Objects: {n}', n=len(rows)) + ' · ' + Path(dataset['results_dir']).name
            elif dataset.get('results_dir'):
                caption += ' · ' + self.results_summary.text()
        self.scope_label.setText(caption)
        contours = annotation_status(dataset or {})
        self.txt_status.setText(contours)
        self.txt_bar.setVisible(bool(contours))
        self.discard_txt_button.setVisible(bool(dataset and dataset.get('pending_labels')))
        self.detect_objects_button.setText(tr('Find and measure again' if dataset and dataset.get('results_dir')
                                               else 'Find and measure objects'))
        self.detect_objects_button.setProperty('primary', not current)
        self.detect_objects_button.style().polish(self.detect_objects_button)
        self.segmentation_review.set_context(dataset, self._tile_records, rows, current, preferred_tile=preferred_tile)
        self.model_evaluation.workspace.sync_tiles()
        self.analytics.set_data(dataset, self.results_table.headers if current else [], rows, self._manual_report,
                                project_datasets=self.project.datasets, history_notice=history_notice)
        self.measurements.sync()

    def merge_segmented_objects(self, tile_name, identifiers, signature):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('merge_objects',dataset_id=dataset['id'],tile_name=tile_name,
                           object_ids=identifiers,expected_signature=signature)

    def undo_segment_merge(self, signature):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('undo_object_merge',dataset_id=dataset['id'],expected_signature=signature)

    def correct_segmented_objects(self, tile_name, identifiers, signature, operations, *, keep_separate=False):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('correct_objects',dataset_id=dataset['id'],tile_name=tile_name,
                           object_ids=identifiers,expected_signature=signature,operations=operations,
                           keep_separate=keep_separate)

    def add_segmented_object(self, tile_name, signature, points, operations):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('add_object',dataset_id=dataset['id'],tile_name=tile_name,
                           expected_signature=signature,points=points,operations=operations)

    def delete_segmented_objects(self, tile_name, identifiers, signature):
        dataset = self._require_dataset()
        if dataset:
            self.start_job('delete_objects',dataset_id=dataset['id'],tile_name=tile_name,
                           object_ids=identifiers,expected_signature=signature)

    def export_analysis_filtered(self):
        dataset = self._require_dataset()
        if not dataset or not self.analytics.table.source_path:
            return
        if not self.results_table.source_path:
            self._error(self.analytics.summary.text())
            return
        path,_ = QtWidgets.QFileDialog.getSaveFileName(self,tr('Экспорт результатов'),
                    f"{dataset.get('name','fibers')}_visible.csv",'CSV (*.csv)')
        if path:
            try:
                if not self.service.results_are_current(dataset):
                    raise ValueError(tr('No current measurements to export.'))
                self.analytics.table.export_filtered(path, project=self.project)
            except Exception as error:
                self._error(error)

    def _result_selected(self, row):
        if self._syncing_object:
            return
        self._syncing_object = True
        try:
            self.object_gallery.select_object(row.get("Tile_Name"), row.get("Object_ID"))
        finally:
            self._syncing_object = False
        dataset = self.selected_dataset()
        self.classifier.set_object(row)
        self._update_result_tile_button()
        if not dataset or not dataset.get("results_dir"):
            return
        folder = Path(dataset["results_dir"]) / "verification_masks" / row.get("Tile_Name", "")
        try:
            object_id = int(row.get("Object_ID", 0))
            files = sorted(folder.glob(f"obj_{object_id:03d}_*.png"))
            if files:
                scale = measurement_ruler_scale(dataset["results_dir"], row.get('Measurement_Space'))
                self.object_view.set_image(files[0], str(row.get('Tile_Name', '')) + ' · ' + tr('Объект {v0} · {v1} · {v2}', v0=object_id, v1=tr(row.get('Class_Name', 'Unknown')), v2=tr(row.get('Measurement_Space', 'source_pixels'))),
                                           ruler_scale=scale)
            else:
                self.object_view.clear(tr("Сохранённая маска объекта отсутствует"))
        except (ValueError, TypeError):
            self.object_view.clear(tr("Некорректный идентификатор объекта"))

    def _update_result_tile_button(self):
        button = getattr(self, 'open_object_tile_button', None)
        if button is not None:
            button.setEnabled(not self._busy and self.process is None and bool(self.selected_dataset())
                              and self.results_table.selected_row() is not None)
            current = self._manual_report.get('current', False)
            self.edit_object_mask_button.setEnabled(button.isEnabled() and current)
            dialog = self._result_tile_dialog
            if dialog is not None and hasattr(dialog, 'edit_object_mask_button'):
                dialog.edit_object_mask_button.setEnabled(not self._busy and self.process is None and current)

    def edit_result_mask(self, checked=False, *, dataset_id=None, tile_name=None, object_id=None,
                         expected_signature=None):
        """Correct the selected binary object while preserving native intensities and other labels."""
        if self.process is not None or self._busy:
            return
        dataset, row = self.selected_dataset(), self.results_table.selected_row()
        if dataset is None or (dataset_id is not None and dataset['id'] != dataset_id):
            return
        if tile_name is None or object_id is None:
            if row is None:
                return
            tile_name, object_id = row['Tile_Name'], int(row['Object_ID'])
        dialog = None
        try:
            if not self.service.results_are_current(dataset):
                raise ValueError(tr('Recalculate measurements before editing object masks.'))
            if expected_signature is not None and dataset.get('measurement_signature') != expected_signature:
                raise ValueError(tr('The measurement changed. Reopen the object before editing its mask.'))
            review = dict(dataset_id=dataset['id'], tile_name=tile_name, object_id=int(object_id),
                          gallery=self.object_gallery.capture_review_state(),
                          table=dict(search=self.results_table.search.text(),
                                     class_filter=self.results_table.class_filter.currentData()),
                          review_tab=self.review_tabs.currentIndex())
            from .mask_correction_dialog import MaskCorrectionDialog
            dialog = MaskCorrectionDialog(dataset, tile_name, [int(object_id)], self.results_table.rows, self,
                                          keep_separate=True, defaults=self._editor_profile['mask'])
            dialog.setWindowTitle(tr('Edit object mask…'))
            if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted or not dialog.operations:
                return
            self._mask_label_return = review
            if not self.start_job('correct_objects', dataset_id=dataset['id'], tile_name=tile_name,
                                  object_ids=dialog.identifiers, expected_signature=dialog.signature,
                                  operations=dialog.operations, keep_separate=True):
                self._mask_label_return = None
        except Exception as exc:
            self._mask_label_return = None
            self._error(exc)
        finally:
            if dialog is not None:
                dialog.deleteLater()

    def _close_result_tile_window(self):
        dialog, self._result_tile_dialog = getattr(self, '_result_tile_dialog', None), None
        if dialog is not None:
            try:
                dialog.close()
            except RuntimeError:
                pass

    def open_result_tile(self):
        dataset, row = self.selected_dataset(), self.results_table.selected_row()
        if not dataset or row is None or self.process is not None:
            self._update_result_tile_button()
            return None
        try:
            from .result_tile import find_result_tile_record, resolve_tile_image, ObjectHighlightTask
            record = find_result_tile_record(row, self.service.tile_records(dataset))
            filename, space = resolve_tile_image(dataset, record)
            space_text = tr('Native crop · source-pixel scale') if space == 'native' else tr('Model tile · resized/padded canvas')
            caption = tr('Tile {tile} · Object {object} · {space}',
                         tile=row.get('Tile_Name', ''), object=row.get('Object_ID', ''), space=space_text)
            caption += '\n' + tr('Locating the selected object…')
            self._close_result_tile_window()
            dialog = ImageViewer.open_image_window(filename, parent=self, language=self.language,
                                                  caption=caption, original=True,
                                                  ruler_scale=tile_ruler_scale(dataset, record, space))
            self._result_tile_dialog = dialog
            if dialog is not None:
                if hasattr(dialog, 'viewer'):
                    # Object review edits segmentation, not the TIFF-derived
                    # image. Pixel editing belongs to the Tiles page, where it
                    # explicitly invalidates measurements of those inputs.
                    target = dict(dataset_id=dataset.get('id'), tile_name=row['Tile_Name'],
                                  object_id=int(row['Object_ID']),
                                  expected_signature=dataset.get('measurement_signature'))
                    dialog.edit_object_mask_button = QtWidgets.QPushButton(tr('Edit object mask…'), dialog)
                    dialog.edit_object_mask_button.setObjectName('editObjectMask')
                    dialog.edit_object_mask_button.setIcon(tool_icon(dialog.edit_object_mask_button, 'edit'))
                    attach_help(dialog.edit_object_mask_button, 'edit_object_mask')
                    dialog.edit_object_mask_button.setEnabled(self._manual_report.get('current', False))
                    dialog.edit_object_mask_button.clicked.connect(
                        lambda _checked=False, item=target: self.edit_result_mask(**item))
                    dialog.layout().addWidget(dialog.edit_object_mask_button)
                    task = ObjectHighlightTask(dict(dataset), dict(row), dict(record), space)
                    dialog._object_highlight_task = task
                    dialog._object_highlight_label = str(row.get('Object_ID', ''))
                    task.signals.ready.connect(lambda result, current=dialog: self._show_result_highlight(current, caption, result))
                    QtCore.QThreadPool.globalInstance().start(task)
                dialog.finished.connect(lambda _result, current=dialog: self._result_tile_closed(current))
            return dialog
        except Exception as exc:
            self._error(exc)
            return None

    def _show_result_highlight(self, dialog, caption, result):
        if self._result_tile_dialog is not dialog:
            return
        viewer = dialog.viewer
        message = ('The exact measured mask is highlighted.' if result and not result['recovered'] else
                   'Located by a unique exact match of the saved crop.' if result else
                   'This older result cannot be located unambiguously. Recalculate to save object positions.')
        text = caption.split('\n')[0] + '\n' + tr(message)
        # The image decode and location task may finish in either order.
        def show(*_):
            viewer.caption.setText(text)
            if result:
                result['label'] = '#' + dialog._object_highlight_label
                viewer.set_object_highlight(result)
        if viewer._loading:
            viewer.loaded.connect(show)
        else:
            show()

    def _result_tile_closed(self, dialog):
        if self._result_tile_dialog is dialog:
            self._result_tile_dialog = None

    def _gallery_selected(self, row):
        if self._syncing_object:
            return
        self._syncing_object = True
        try:
            if not self.results_table.select_object(row.get("Tile_Name"), row.get("Object_ID")):
                # Gallery and table have independent filters. Reveal the selected
                # object in the scientific table so saving always targets it.
                self.results_table.search.clear()
                self.results_table.class_filter.setCurrentIndex(0)
                self.results_table.select_object(row.get("Tile_Name"), row.get("Object_ID"))
        finally:
            self._syncing_object = False
        self._result_selected(row)

    def _gallery_selection_cleared(self):
        if self.review_tabs.currentIndex() == 0 and not self._syncing_object:
            self.results_table.table.clearSelection()
            self._update_result_tile_button()
            self.classifier.set_object(None)
            self.object_view.clear(tr("No objects match these filters"))

    def _review_mode_changed(self, index):
        if index == 0:
            row = self.object_gallery.selected_row()
            if row is not None:
                self._gallery_selected(row)
            elif self.object_gallery.visible_rows:
                first = self.object_gallery.visible_rows[0]
                self.object_gallery.select_object(first['Tile_Name'], first['Object_ID'])
            else:
                self._gallery_selection_cleared()
        elif index == 1:
            row = self.results_table.selected_row()
            if row is not None:
                self._result_selected(row)
            else:
                self.classifier.set_object(None)
                self.object_view.clear(tr("Выберите объект в таблице для проверки маски"))

    def refresh_manual_labels(self, *, current=None):
        dataset = self.selected_dataset()
        if not dataset or not self.results_table.source_path:
            self.classifier.set_enabled_current(False)
            return
        try:
            report = self.service.get_object_labels(dataset, current=current, project=self.project)
            self._manual_report = report
            self.results_table.set_manual_labels(report)
            self.object_gallery.set_manual_labels(report)
            self.classifier.set_progress(report.get("assigned", 0), report.get("total", 0))
            self.classifier.set_enabled_current(report.get("current", True) and self.process is None)
            self.classifier.set_object(self.results_table.selected_row())
            self.refresh_review_selection()
        except Exception as exc:
            self.classifier.set_enabled_current(False)
            self._log(tr("Ошибка: ") + tr(str(exc)))

    def refresh_review_selection(self):
        from .object_review_selection import load_review_selection
        dataset = self.selected_dataset()
        try:
            keys = load_review_selection(dataset)['object_keys'] if dataset else []
            self.classifier.set_review_selection(keys)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.classifier.set_review_selection([], available=False)
            self._log(tr(str(error)))

    def save_mask_for_review(self, selected):
        from .object_review_selection import save_review_selection
        if (self.objects_page.mode == CLASSES and
                row_key(self.objects_page.current_row()) != row_key(self.classifier._row)):
            self.refresh_review_selection()
            return
        dataset, row = self.selected_dataset(), self.classifier._row
        if dataset is None or row is None or self.process is not None:
            self.refresh_review_selection()
            return
        try:
            document = save_review_selection(self.project, dataset['id'], row['Tile_Name'], row['Object_ID'], selected)
            self.classifier.set_review_selection(document['object_keys'])
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.refresh_review_selection()
            self._error(error)

    def assign_manual_class(self, class_key, save_and_next=False):
        dataset = self.selected_dataset()
        compact = self.objects_page.mode == CLASSES
        row = self.objects_page.current_row() if compact else self.results_table.selected_row()
        if dataset is None or self.process is not None:
            return
        key = row_key(row)
        gallery = self.objects_page.mode == GALLERY and self.review_tabs.currentIndex() == 0
        if (not key or key != row_key(self.classifier._row)
                or (gallery and key != row_key(self.object_gallery.selected_row()))):
            self.classifier.set_object(None)
            self.statusBar().showMessage(tr('Select the object again in the current measurement.'), 8000)
            return
        try:
            delta = self.service.assign_object_class(self.project, dataset["id"],
                row["Tile_Name"], row["Object_ID"], class_key, compact=True)
            report = self._manual_report
            if report.get('measurement_reference') != delta['measurement_reference'] or 'labels' not in report:
                report = self.service.get_object_labels(dataset, project=self.project)
            labels = report['labels']
            key, label = delta['object_key'], delta['label']
            if label:
                labels[key] = label
            else:
                labels.pop(key, None)
            report.update({name: value for name, value in delta.items() if name not in ('label', 'audit_event')})
            self._manual_report = report
            previous = dict(row)
            self.results_table.update_manual_label(key, label)
            if self.segmentation_review.class_colors.isChecked():
                self.segmentation_review.refresh_class_colors()
            self.object_gallery.update_manual_label(key, label, report['assigned'])
            self.classifier.set_progress(report.get("assigned", 0), report.get("total", 0))
            selected = self.results_table.selected_row()
            self.analytics.update_manual_label(report, key, label)
            if compact:
                self.objects_page._show_target()
                self.save_feedback.setText(tr('Object #{id} · class saved', id=previous['Object_ID']))
                self.save_feedback.show()
                self._save_feedback_timer.start()
                if save_and_next:
                    self.objects_page.navigate('next')
                return
            self.classifier.set_object(selected)
            if selected is None:
                self.object_view.clear(tr("Выберите объект в таблице для проверки маски"))
            self._log(tr("Manual class saved"))
            if save_and_next:
                if self.review_tabs.currentIndex() == 0 and self.object_gallery.visible_rows:
                    # If the unclassified filter removed this object, its next
                    # visible neighbour is already selected by the gallery.
                    if self.object_gallery.select_object(previous["Tile_Name"], previous["Object_ID"]):
                        self.navigate_objects("next")
                    elif self.object_gallery.selected_row() is None:
                        first = self.object_gallery.visible_rows[0]
                        self.object_gallery.select_object(first["Tile_Name"], first["Object_ID"])
                else:
                    self.navigate_objects("next")
        except Exception as exc:
            self._error(exc)
            self.classifier.set_enabled_current(self.service.results_are_current(dataset))

    def export_manual_label_snapshot(self):
        dataset = self._require_dataset()
        if not dataset or self.process is not None:
            return
        if not self.service.results_are_current(dataset):
            self._error(tr('Пересчитайте признаки перед экспортом обучающей таблицы.'))
            return
        destination, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, tr('Export label snapshot (JSON)…'),
            str(Path(self.project.workspace)/'manual_object_labels.json'), 'JSON (*.json)')
        if destination:
            try:
                from .object_labels import export_label_snapshot
                if Path(destination).resolve() == Path(self.project.path).resolve():
                    raise ValueError(tr('Export must not overwrite measurement data, object masks, or manual labels'))
                export_label_snapshot(dataset, destination, project=self.project)
                self._log(tr('Manual label snapshot saved: {path}', path=destination))
            except Exception as error:
                self._error(error)

    def navigate_objects(self, direction):
        if self.objects_page.mode == CLASSES:
            self.objects_page.navigate(direction)
            return
        target = self.object_gallery if self.review_tabs.currentIndex() == 0 else self.results_table
        row = target.navigate(direction)
        if row is None and direction == "unlabeled":
            self.statusBar().showMessage(tr("No unclassified objects match the current filters"), 8000)

    def show_feature_statistics(self):
        dataset = self._require_dataset()
        if not dataset:
            return
        try:
            from .result_statistics import StatisticsDialog
            from .object_labels import RF_PREDICTORS
            fields, rows = self.service.read_results(dataset)
            if not rows or not set(fields).intersection(RF_PREDICTORS):
                raise ValueError(tr('No current objects to plot.'))
            dialog = StatisticsDialog(fields, rows, self, dataset=dataset, labels=self._manual_report,
                                      project_datasets=self.project.datasets)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except Exception as exc:
            self._error(exc)

    def export_excel(self):
        from .result_exports import export_workbook
        self._export_result_copy(export_workbook, 'Export Excel workbook', 'xlsx', 'measurements')

    def export_ml(self):
        from .result_exports import export_ml_bundle
        self._export_result_copy(export_ml_bundle, 'Export ML bundle', 'zip', 'ml')

    def _export_result_copy(self, exporter, title, extension, suffix):
        dataset = self._require_dataset()
        if not dataset:
            return
        dialog = QtWidgets.QFileDialog(self, tr(title))
        dialog.setAcceptMode(QtWidgets.QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter(f'{extension.upper()} (*.{extension})')
        dialog.setDefaultSuffix(extension)
        dialog.selectFile(f"{dataset.get('name', 'fibers')}_{suffix}.{extension}")
        if not dialog.exec():
            dialog.deleteLater()
            return
        path = dialog.selectedFiles()[0]
        dialog.deleteLater()
        try:
            if Path(path).suffix.lower() != f'.{extension}':
                raise ValueError(tr('Use the .{extension} file extension.', extension=extension))
            count = exporter(dataset, path, project=self.project)
            self._log(tr("Exported {rows} objects to {path}", rows=count, path=path))
        except Exception as exc:
            self._error(exc)

    def export_training_results(self):
        dataset = self._require_dataset()
        if dataset is None:
            return
        path, selected_filter = QtWidgets.QFileDialog.getSaveFileName(self, tr("Export training data"),
            f"{dataset.get('name', 'fibers')}_training", "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        try:
            if not Path(path).suffix:
                path += ".xlsx" if "xlsx" in selected_filter else ".csv"
            if Path(path).suffix.lower() == ".xlsx":
                from .result_exports import export_training_workbook
                result = export_training_workbook(dataset, path, project=self.project)
            elif Path(path).suffix.lower() == ".csv":
                result = self.service.export_training_csv(dataset, path, only_labeled=True, project=self.project)
            else:
                raise ValueError(tr("Choose a .xlsx or .csv training table."))
            self._log(tr("Exported {rows} objects to {path}", rows=result["rows"], path=result["path"]))
        except Exception as exc:
            self._error(exc)

    def _open_folder(self, path):
        if path and Path(path).is_dir():
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(Path(path).resolve())))
        else:
            self._error(tr("Папка ещё не создана."))

    def open_results_folder(self):
        dataset = self._require_dataset(allow_unavailable=True)
        if dataset:
            self._open_folder(dataset.get("results_dir"))

    def export_results(self):
        dataset = self._require_dataset()
        if dataset is None:
            return
        if not self.results_table.source_path:
            self._error(tr("Сначала рассчитайте признаки."))
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, tr("Экспорт результатов"), f"{dataset.get('name', 'fibers')}_features.csv", "CSV (*.csv)")
        if path:
            try:
                self.service.export_csv(dataset, path, project=self.project)
                self._log(tr("CSV сохранён: ") + path)
            except Exception as exc:
                self._error(exc)

    def export_filtered_results(self):
        if not self.results_table.source_path:
            self._error(tr("Сначала рассчитайте признаки."))
            return
        dataset = self.selected_dataset()
        if not dataset or not self.service.results_are_current(dataset):
            self.refresh_results(quiet=True)
            self._error(tr("Разметка или состав тайлов изменились. Пересчитайте признаки перед экспортом."))
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, tr("Экспорт видимых строк"), "fibers_selection.csv", "CSV (*.csv)")
        if path:
            try:
                count = self.results_table.export_filtered(path, project=self.project)
                self._log(tr('Экспортировано объектов: {v0} · {v1}', v0=count, v1=path))
            except Exception as exc:
                self._error(exc)

    def open_prediction_review(self):
        if self.process is not None:
            return
        page = self.model_evaluation
        selected = (str(page.current_result_path), page.models.currentData()) if page.current_result_path else None
        dialog = PredictionSetupDialog(self.project, self, preferred_model=selected)
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        request, review_path = dialog.request, dialog.review_path
        dialog.deleteLater()
        if accepted and review_path:
            self._show_prediction_review(review_path)
        elif accepted and request:
            self.start_job('object_prediction', **request)

    def _show_prediction_review(self, path):
        try:
            dialog = PredictionReviewDialog(self.project, path, self)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self._error(error)
            return
        dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()

    def build_request(self, action, **kwargs):
        if action == 'connect':
            kwargs['check_selection'] = True
        return {"project_path": str(self.project.path), "action": action, "language": self.language,
                **kwargs, "expected_revision": self.project.require_current()}

    def start_job(self, action, **kwargs):
        """Save a worker request and suspend conflicting edits while it runs."""
        if action in ('add_sources', 'connect') and not self._project_selected:
            return False
        if self._archiving or self._transitioning or self._reload_required or not self._project_lock.isLocked():
            return False
        from .tile_editor import TileEditor
        if any(editor._task is not None for editor in self.findChildren(TileEditor)):
            self.statusBar().showMessage(tr('Wait for the tile operation to finish before continuing.'), 10000)
            return False
        if self.process is not None:
            self._error(tr("Дождитесь завершения текущей задачи или остановите её."))
            return False
        masks = self.objects_page.masks
        if masks.editor is not None and prepare_transition(self, only=masks.editor) is None:
            return False
        try:
            # Corrections use the saved measurement's settings, independently
            # of an unfinished draft for a future extraction.
            independent = action in ('add_sources','merge_objects','undo_object_merge','correct_objects','delete_objects','add_object',
                                     'overview','exclude_black','pick_tile','publish_training_annotations','import_labels','discard_pending_labels')
            display_only = action == 'preview' and kwargs.get('display_only')
            self._job_settings_draft = None
            if independent or display_only:
                self._job_settings_draft = self.collect_settings(), self._calibration_mode, self._manual_calibration
            if independent:
                # Keep the saved processing settings intact, including inferred legacy modes.
                self.project.save()
            elif not display_only and action not in ('model_evaluation', 'object_prediction', 'train_pixel_segmentation',
                                                     'apply_pixel_segmentation', 'measure_masks', 'export_mask_measurements'):
                options = kwargs.get("settings", self.collect_settings())
                self._save_processing_settings(PipelineSettings.from_dict(options).to_dict(), self._calibration_mode)
            folder = Path(self.project.workspace) / "jobs"
            folder.mkdir(parents=True, exist_ok=True)
            self.request_path = version_file(folder, 'Job_' + action)
            request = self.build_request(action, **kwargs)
            self.request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
            # A failed request must not discard a draft or detach its editor.
            masks.release()
            self._stdout_buffer = self._stderr_buffer = b""
            self._job_result = self._job_error = None
            self._job_action = action
            if action == 'apply_pixel_segmentation':
                # The selection can change before the worker returns the overlay.
                dataset, record = self.selected_dataset(), self.segmentation_review.record
                self._pixel_job_scale = (
                    tile_ruler_scale(dataset, record, 'native')
                    if dataset and record and dataset['id'] == kwargs.get('dataset_id')
                    and record['id'] == kwargs.get('tile_id') else None)
            self._cancel_requested = False
            self._elapsed_timer.start()
            self._elapsed_update.start()
            self._update_elapsed()
            self.process = QtCore.QProcess(self)
            self.process.setWorkingDirectory(str(Path(__file__).resolve().parents[2]))
            self.process.setProgram(sys.executable)
            self.process.setArguments(["-u", "-m", "src.desktop.worker", "--request", str(self.request_path)])
            environment = QtCore.QProcessEnvironment.systemEnvironment()
            environment.insert("PYTHONIOENCODING", "utf-8")
            environment.insert("PYTHONUNBUFFERED", "1")
            self.process.setProcessEnvironment(environment)
            self.process.readyReadStandardOutput.connect(self._read_stdout)
            self.process.readyReadStandardError.connect(self._read_stderr)
            self.process.errorOccurred.connect(self._process_error)
            self.process.finished.connect(self._process_finished)
            self._set_busy(True)
            self.progress.setRange(0, 0)
            self.job_status.setToolTip('')
            self.job_status.setText(stage_name(action, action) + tr(" · запуск…"))
            self._log(tr("Запуск: ") + stage_name(action, action))
            self.process.start()
            return True
        except Exception as exc:
            self.process = None
            self._set_busy(False)
            self._error(exc)
            return False

    def _set_busy(self, busy):
        self._busy = bool(busy)
        self.objects_page.masks.schedule()
        self.segmentation_review.set_busy(busy)
        self.measurements.set_busy(busy)
        from .tile_editor import TileEditor
        for editor in self.findChildren(TileEditor):
            editor.setEnabled(not busy)
        self.model_evaluation.set_busy(busy)
        for button in self._job_buttons:
            button.setEnabled(not busy)
        self._update_import_buttons()
        self._update_analysis_target()
        self.project_menu_button.setEnabled(not busy)
        self._update_layer_actions()
        self.preparation_resolution.setEnabled(not busy and self._preview_source_id is not None)
        self.preparation_quality.setEnabled(not busy and self._preview_source_id is not None)
        self.combine_channels_button.setEnabled(not busy and self._preview_source_id is not None)
        self._update_tile_edit()
        self.dataset_combo.setEnabled(not busy and bool(self.project.datasets))
        self.language_combo.setEnabled(not busy)
        self.classifier.setEnabled(not busy)
        self._update_result_tile_button()
        self.classifier.set_enabled_current(not busy and self._manual_report.get("current", False))
        self.classifier.export_button.setEnabled(
            not busy and self._manual_report.get("current", False)
            and self._manual_report.get("assigned", 0) > 0)
        self.source_table.setEnabled(not busy)
        self.preview_source_combo.setEnabled(not busy and bool(self.project.active_sources))
        self.calibration_mode_combo.setEnabled(not busy)
        for field in self._settings_fields.values():
            field.setEnabled(not busy)
        self._update_filter_controls()
        self.restore_saved_action.setEnabled(not busy)
        self.database_action.setEnabled(not busy)
        self.settings_feedback_restore.setEnabled(not busy)
        self._refresh_settings_validation()
        self.progress.setVisible(busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy and not self._cancel_requested)

    def _read_stdout(self):
        if self.process is None:
            return
        self._stdout_buffer += bytes(self.process.readAllStandardOutput())
        # QProcess reads arbitrary byte chunks. Frame each JSON line first so
        # a multibyte UTF-8 character can span two reads safely.
        while b"\n" in self._stdout_buffer:
            line, self._stdout_buffer = self._stdout_buffer.split(b"\n", 1)
            self._handle_line(line.decode("utf-8", errors="replace").rstrip("\r"))

    def _read_stderr(self):
        if self.process is None:
            return
        self._stderr_buffer += bytes(self.process.readAllStandardError())
        while b"\n" in self._stderr_buffer:
            line, self._stderr_buffer = self._stderr_buffer.split(b"\n", 1)
            self._log(line.decode("utf-8", errors="replace").rstrip("\r"))

    def _handle_line(self, line):
        if not line.strip():
            return
        try:
            event = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            self._log(line)
            return
        if not isinstance(event, dict) or "type" not in event:
            self._log(line)
            return
        self.handle_worker_event(event)

    def handle_worker_event(self, event):
        event_type = event.get("type")
        if event_type == "progress":
            stage = stage_name(event.get("stage"), event.get("stage", tr("Обработка")))
            message = event.get("message", "")
            current, total = event.get("current", event.get("completed")), event.get("total")
            if isinstance(total, (int, float)) and total > 0 and isinstance(current, (int, float)):
                self.progress.setRange(0, 100)
                self.progress.setValue(max(0, min(100, int(current * 100 / total))))
                suffix = f" · {int(current)} / {int(total)}"
            else:
                self.progress.setRange(0, 0)
                suffix = ""
            self.job_status.setText(tr("Останавливается…") if self._cancel_requested else stage + suffix)
            if message:
                self._log(tr(message))
        elif event_type == "result":
            self._job_result = event
            if event.get("status") in ("error", "failed"):
                self._job_error = event.get("message") or _display(event.get("summary", tr("Задача завершилась ошибкой")))
            self._log(tr("Результат: ") + _display(event.get("summary", event.get("status", ""))))
        elif event_type == "error":
            self._job_error = str(event.get("message", tr("Неизвестная ошибка")))
            self._log(tr("Ошибка: ") + self._job_error)
            if event.get("details"):
                self._log(str(event["details"]))
            self.job_status.setText(tr("Ошибка · подробности в журнале"))
        elif event_type == "log":
            self._log(str(event.get("message", "")))

    def _process_error(self, error):
        if self.process is None:
            return
        self._job_error = self.process.errorString()
        self._log(tr("Ошибка процесса: ") + self._job_error)
        # FailedToStart does not reliably emit finished across Qt bindings.
        if error == QtCore.QProcess.ProcessError.FailedToStart:
            self._process_finished(1, QtCore.QProcess.ExitStatus.CrashExit)

    def _show_preparation_previews(self, result, *, reveal=True):
        paths = result.get('paths') or result.get('summary') or result
        if not isinstance(paths, dict):
            paths = result
        caption = scale = None
        try:
            height, width = paths['source_shape']
            dh, dw = paths['display_shape']
            if any(type(value) is not int or value <= 0 for value in (height, width, dh, dw)):
                raise ValueError('Invalid saved preview dimensions')
            calibration = paths.get('calibration') or {}
            pixel_um = calibration.get('pixel_size_um')
            if type(pixel_um) not in (int, float) or not math.isfinite(pixel_um) or pixel_um <= 0:
                pixel_um = None
            scale = (width / dw, height / dh, pixel_um)
        except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError):
            # The display PNGs remain usable without historical size metadata.
            pass
        else:
            caption = tr('Whole image · {name} · source {width} × {height} px · display {dw} × {dh} px',
                         name=paths.get('source_name', ''), width=width, height=height, dw=dw, dh=dh)
            settings = paths.get('settings') or {}
            if isinstance(settings, dict) and 'channel' in settings and 'plane' in settings:
                caption += ' · ' + tr('Channel {channel}, plane {plane}', channel=settings['channel'], plane=settings['plane'])
        self._has_preparation_cache = True
        self._quick_preview_key = None
        self.preparation_preview_note.setText(tr('Saved preview. Recalculate after changing the channel, plane or filters.'
                                                 if self._preview_resolution_matches(paths) else
                                                 'Calculate the preview to apply the selected display resolution.'))
        for key, viewer in (('input_path', self.input_preview), ('filtered_path', self.filtered_preview),
                            ('mask_path', self.protective_preview)):
            filename = result.get(key) or paths.get(key)
            if filename and (str(filename) != viewer.filename or viewer._error):
                if key == 'mask_path' and caption and isinstance(paths.get('auto_protection'), dict):
                    caption += ' · ' + tr('Automatic tube protection · regions: {count}',
                                          count=len(paths['auto_protection'].get('regions', [])))
                viewer.set_image(filename, caption, ruler_scale=scale, preserve_view=bool(viewer.filename))
        if reveal:
            self.sidebar.setCurrentRow(1)

    def _restore_labeling_review(self, review):
        """Restore the corrected stable ID and only relax filters that hide it."""
        tile_name, object_id = review['tile_name'], review['object_id']
        row = next((item for item in self.results_table.rows
                    if item.get('Tile_Name') == tile_name and str(item.get('Object_ID')) == str(object_id)), None)
        if row is None:
            return
        table = self.results_table
        saved = review['table']
        chosen, query = saved.get('class_filter'), saved.get('search', '')
        if isinstance(chosen, (list, tuple)) and len(chosen) == 2 and chosen[0] == 'manual':
            if (row.get('Manual_Class') or None) != chosen[1]:
                chosen = None
        elif chosen is not None and row.get('Class_Name') != chosen:
            chosen = None
        words = ' '.join(str(value) for value in row.values())
        words += ' ' + table._manual_name(row.get('Manual_Class')) + ' ' + tr(str(row.get('Class_Name', '')))
        if str(query).strip().casefold() not in words.casefold():
            query = ''
        relaxed = chosen != saved.get('class_filter') or query != saved.get('search', '')
        previous_guard, self._syncing_object = self._syncing_object, True
        try:
            with QtCore.QSignalBlocker(table.search), QtCore.QSignalBlocker(table.class_filter):
                table.search.setText(query)
                table.class_filter.setCurrentIndex(max(0, table.class_filter.findData(chosen)))
            table.apply_filter()
            table.select_object(tile_name, object_id)
            _found, gallery_relaxed = self.object_gallery.restore_review_state(review['gallery'], tile_name, object_id)
            relaxed = relaxed or gallery_relaxed
            self.review_tabs.setCurrentIndex(review.get('review_tab', 0))
        finally:
            self._syncing_object = previous_guard
        self._result_selected(row)
        if relaxed:
            self.statusBar().showMessage(tr('Adjusted filters to show the edited object for class review.'), 10000)

    def _refresh_mask_job(self, previous_dataset, summary, succeeded):
        """Apply a published measurement without reloading the unchanged tile views."""
        labeling_target, self._mask_label_return = self._mask_label_return, None
        annotation, self._feature_annotation = self._feature_annotation, None
        dataset = self.selected_dataset()
        self._job_settings_draft = None
        if not succeeded and previous_dataset == dataset:
            return
        return_to_labeling = bool(succeeded and labeling_target and dataset
                                 and labeling_target['dataset_id'] == dataset['id']
                                 and self._job_action == 'correct_objects')
        previous_guard, self._syncing_object = self._syncing_object, bool(return_to_labeling or self._syncing_object)
        try:
            self.refresh_results(quiet=True, preferred_tile=summary.get('tile_name'), select_first=not return_to_labeling)
        finally:
            self._syncing_object = previous_guard
        self.model_evaluation.refresh(self.project)
        if succeeded:
            selected = summary.get('changed_object_ids', [])
            if 'object_id' in summary:
                selected = [summary['object_id']]
                self._log(tr('Object #{id}', id=selected[0]) + ' · ' + tr('Objects') + ' → ' + tr('Classes'))
                if self._job_action == 'add_object':
                    self.segmentation_review.objects_view.polygon.clear()
            elif self._job_action == 'delete_objects':
                self._log(tr('Deleted masks: {count}. Undo restores the previous version.', count=summary.get('deleted_count', 0)))
            elif selected:
                self._log(tr('Objects: {n}', n=len(selected)) + ' · ' + tr('Objects') + ' → ' + tr('Classes'))
            feature_id = summary.get('annotation_ids', {}).get(annotation)
            if feature_id is not None and self._job_action == 'publish_training_annotations':
                self.objects_page.masks.select_mode('auto')
                self.segmentation_review.select_ids([feature_id])
                self._open_objects(FEATURES)
                self.objects_page.show_key(summary['tile_name'], feature_id)
                return
            self.segmentation_review.select_ids(selected)
            if return_to_labeling:
                self._open_objects(GALLERY)
                self._restore_labeling_review(labeling_target)
            else:
                self.objects_page.masks.select_mode('auto')
                self._open_objects(MASKS)
            if self._job_action == 'add_object' and selected:
                tile_name, object_id = summary['tile_name'], selected[0]
                self.object_gallery.search.clear()
                self.object_gallery.tile_filter.setCurrentIndex(0)
                self.results_table.search.clear()
                self.results_table.class_filter.setCurrentIndex(0)
                self.review_tabs.setCurrentIndex(0)
                self.object_gallery.select_object(tile_name,object_id)
                self.results_table.select_object(tile_name,object_id)
                self._open_objects(GALLERY)

    def _process_finished(self, exit_code, exit_status):
        """Drain late events and load the worker's persisted project state."""
        if self.process is None or (isinstance(self.sender(), QtCore.QProcess) and self.sender() is not self.process):
            return
        self._read_stdout()
        self._read_stderr()
        if self._stdout_buffer:
            self._handle_line(self._stdout_buffer.decode("utf-8", errors="replace"))
            self._stdout_buffer = b""
        if self._stderr_buffer:
            self._log(self._stderr_buffer.decode("utf-8", errors="replace"))
            self._stderr_buffer = b""
        result = self._job_result
        cancelled = bool(result and result.get("status") == "cancelled")
        # A clean exit is insufficient by itself. The worker must also have
        # sent a terminal result confirming completion.
        succeeded = exit_code == 0 and exit_status == QtCore.QProcess.ExitStatus.NormalExit and result is not None and not self._job_error and not cancelled
        if cancelled:
            self.job_status.setText(tr("Остановлено · завершённые результаты сохранены"))
        elif succeeded:
            self.job_status.setText(stage_name(self._job_action, tr("Задача")) + tr(" · завершено"))
        else:
            detail = self._job_error or (tr("Обработчик не подтвердил результат") if result is None else tr('Код завершения: {v0}', v0=exit_code))
            self.job_status.setText(tr("Ошибка · подробности в журнале"))
            self._log(tr("Задача не завершена: ") + detail)
            if self._job_action in ('import_labels', 'discard_pending_labels', 'extract'):
                self.job_status.setToolTip(detail)
                self.statusBar().showMessage(detail, 20000)
        self.progress.setRange(0, 100)
        self.progress.setValue(100 if succeeded else 0)
        self._elapsed_update.stop()
        if self._elapsed_timer.isValid():
            self._update_elapsed()
        old_process, self.process = self.process, None
        old_process.deleteLater()
        if result and result.get('catalog_error'):
            self._log(tr('The project was saved, but the search index could not be updated.'))
        if self._job_action in ('measure_masks', 'export_mask_measurements'):
            try:
                if succeeded:
                    self.measurements.finished(result['summary'])
                    if 'report_id' in result['summary']:
                        self.project.accept_saved(self._read_worker_project(result))
                else:
                    self.measurements.sync()
                self._set_busy(False)
            except (OSError, ValueError, KeyError, TypeError) as error:
                self._reload_failed(error)
            if self._close_requested:
                self.close()
            return
        if self._job_action in ('model_evaluation', 'object_prediction',
                                'train_pixel_segmentation', 'apply_pixel_segmentation'):
            self._set_busy(False)
        if self._job_action == 'model_evaluation':
            if succeeded:
                self.model_evaluation.show_result(result['summary'])
            else:
                self.model_evaluation.status.setText(tr('Остановлен') if cancelled else detail)
            if self._close_requested:
                self.close()
            return
        if self._job_action == 'object_prediction':
            if self._close_requested:
                self.close()
            elif succeeded:
                self._show_prediction_review(result['summary']['path'])
            return
        if self._job_action in ('train_pixel_segmentation', 'apply_pixel_segmentation'):
            if succeeded:
                summary = result['summary']
                if self._job_action == 'train_pixel_segmentation':
                    self._log(tr('Pixel model saved: {path}', path=summary['path']))
                else:
                    self._log(tr('Pixel class map saved: {path}', path=summary['path']))
                    if not self._close_requested:
                        dialog = ImageViewer.open_image_window(summary['overlay'], self, language=self.language,
                                                               caption=tr('Pixel segmentation overlay'),
                                                               ruler_scale=self._pixel_job_scale)
                        if dialog is not None and summary.get('overlay_colors_rgb'):
                            dialog.layout().addWidget(overlay_legend(summary['overlay_colors_rgb'], dialog))
            if self._close_requested:
                self.close()
            return
        try:
            previous_dataset = self.selected_dataset()
            saved = self._read_worker_project(result)
            if saved.recover_interrupted():
                self._log(tr('The previous process did not finish. Restart the incomplete stage.'))
            # Even identical bytes do not transfer authority to retained references.
            self.project.block_writes()
            self.project = saved
            self._set_busy(False)
            summary = (result or {}).get('summary', {})
            picked = (succeeded and self._job_action == 'pick_tile' and previous_dataset is not None
                      and previous_dataset['id'] == summary.get('dataset_id') == self.project.active_dataset_id)
            edit_picked = picked and self._choosing_tile and not self._close_requested
            mask_change = self._job_action in ('merge_objects', 'undo_object_merge', 'correct_objects', 'delete_objects', 'add_object', 'publish_training_annotations')
            edited_tile = succeeded and self._job_action == 'tile_edit' and self._manifest is not None
            scanned_unchanged = (succeeded and self._job_action == 'exclude_black'
                                 and summary.get('count') == 0 and self._manifest is not None)
            if mask_change:
                self._refresh_mask_job(previous_dataset, summary, succeeded)
            elif edited_tile:
                self._refresh_edited_tile(self.selected_dataset(), summary.get('tile_id'))
                self.model_evaluation.refresh(self.project)
                self.sidebar.setCurrentRow(2)
            elif scanned_unchanged:
                # The audit may rebuild the overview even if no tile changed
                # inclusion. Keep the current tile and update only that image.
                self._refresh_overview(self.selected_dataset(), preserve_view=True)
                self._job_settings_draft = None
            else:
                self.refresh_project(preserve_overview=picked)
                if self._job_settings_draft is not None:
                    values, mode, manual = self._job_settings_draft
                    self._load_processing_settings(values, mode)
                    self._manual_calibration = manual
                    self._job_settings_draft = None
            if succeeded and self._job_action == 'connect' and summary.get('confirm_changed_selection'):
                if not self._close_requested:
                    self._confirm_changed_selection(summary)
            elif succeeded and self._job_action == "preview":
                self._show_preparation_previews(result)
                requested, self._native_preview_request = self._native_preview_request, None
                if requested and requested[0] == self._preview_source_id:
                    source = next((item for item in self.project.sources if item['id'] == requested[0]), None)
                    if source:
                        self._open_processed_resolution(source, requested[1])
            elif succeeded and self._job_action in ("prepare", "connect", "overview", 'tile_edit','exclude_black'):
                self.sidebar.setCurrentRow(2)
                if self._job_action == 'tile_edit' and not edited_tile:
                    self._black_scan_attempts.discard(self.selected_dataset()['id'])
                    self._select_tile_id(summary.get('tile_id'))
                if self._job_action == 'exclude_black':
                    self._log(tr('Automatically excluded black tiles: {count}',count=summary.get('count',0)))
                if self._job_action == 'overview' and summary.get('full_resolution') and summary.get('path'):
                    ImageViewer.open_image_window(summary['path'], self, language=self.language,
                        caption=tr('Detailed boundary map · source-pixel resolution'), original=True)
            elif succeeded and self._job_action == 'add_sources':
                self._log(tr('Добавлено исходников: {v0}', v0=result.get('summary', {}).get('added', 0)))
            elif succeeded and self._job_action == "extract":
                self.objects_page.masks.select_mode('auto')
                self._open_objects(MASKS)
            elif picked:
                tile_id = summary.get('tile_id')
                self._select_tile_id(tile_id)
                if tile_id is None:
                    self.tile_pick_hint.setText(tr("В выбранном пикселе нет тайла"))
                elif edit_picked and self._selected_tile and self._selected_tile['id'] == tile_id:
                    if self.native_view._loading:
                        self._edit_on_load = self.native_view._token
                    else:
                        self.edit_selected_tile()
        except Exception as exc:
            self._reload_failed(exc)
        if self._close_requested:
            self.close()

    def _read_worker_project(self, result):
        from .project import ProjectRevisionError
        if not self._project_lock.isLocked():
            raise ProjectRevisionError()
        saved = self.Project.load(self.project.path)
        if result and result.get('revision') and result['revision'] != saved.revision:
            raise ProjectRevisionError()
        saved.require_current()
        return saved

    def _reload_failed(self, error):
        self.project.block_writes()
        self._reload_required = True
        self._set_busy(False)
        self.save_button.setEnabled(False)
        self.project_save_action.setEnabled(False)
        self.archive_action.setEnabled(False)
        self.pages.setEnabled(False)
        self.language_combo.setEnabled(False)
        warning = tr('The project could not be reloaded. Reopen it before making changes.')
        self._log(warning + ' ' + str(error))
        self.job_status.setText(warning)
        self.statusBar().showMessage(warning)

    def cancel_job(self):
        if self.process is None or self.request_path is None:
            return
        try:
            Path(str(self.request_path) + ".cancel").write_text("cancel\n", encoding="utf-8")
            self._cancel_requested = True
            self.cancel_button.setEnabled(False)
            self.job_status.setText(tr("Останавливается после текущей операции…"))
            self._log(tr("Запрошена безопасная остановка. Текущая операция может требовать времени."))
        except Exception as exc:
            self._error(exc)

    def closeEvent(self, event):
        # A deferred close is a single attempt, even when the editor vetoes it.
        self._close_requested = False
        if self._archiving:
            event.ignore()
            return
        if self.process is not None:
            question = QtWidgets.QMessageBox(self)
            question.setWindowTitle(tr("Задача выполняется"))
            question.setText(tr("Остановить задачу и закрыть приложение после безопасного завершения текущей операции?"))
            question.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
            question.setDefaultButton(QtWidgets.QMessageBox.StandardButton.No)
            question.button(QtWidgets.QMessageBox.StandardButton.Yes).setText(tr("Yes"))
            question.button(QtWidgets.QMessageBox.StandardButton.No).setText(tr("No"))
            answer = question.exec()
            if answer == QtWidgets.QMessageBox.StandardButton.Yes:
                self._close_requested = True
                self.cancel_job()
                if not self._cancel_requested:
                    self._close_requested = False
            event.ignore()
            return
        editors = prepare_transition(self)
        if editors is None:
            event.ignore()
            return
        try:
            if not self._reload_required and not self._persist_settings(skip_invalid=True):
                self._log(tr('Invalid settings were not saved. The previous saved values were kept.'))
        except Exception as error:
            self._error(error)
            event.ignore()
            return
        retire_editors(self, editors, closing=True)
        self.preferences.setValue("main/geometry", self.saveGeometry())
        self._save_panel_layouts(dispose=True)
        if self._help_center is not None:
            self._help_center.close()
        self._close_result_tile_window()
        for dialog in self.findChildren(ChannelCompositeDialog):
            dialog.close()
        # Let outstanding thumbnail readers finish before Qt objects disappear.
        image_pool().waitForDone(3000)
        self.project.block_writes()
        self._project_lock.unlock()
        event.accept()
