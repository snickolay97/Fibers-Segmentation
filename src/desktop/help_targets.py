"""Explicit UI destinations for read-only assistance. No model-supplied selectors."""

from dataclasses import dataclass
from typing import Callable

from . import training_controls as training_controls  # Register manual editor captions before opening it.
from .i18n import register_translations, tr
from .parameter_reference import parameter_entry
from .qt import QtCore, QtWidgets


@dataclass(frozen=True)
class Target:
    page: int | None
    find: Callable
    title: str
    tab: int | None = None


PAGES = ('data_page', 'preparation_page', 'tiles_page', 'objects_page',
         'results_page', 'models_page', 'soloimage_page')
_NAMES = ('Data', 'Подготовка', 'Тайлы', 'Objects', 'Результаты', 'Models', 'SoLoImage')
_FIELDS = (
    'channel', 'plane', 'pixel_size_um', 'target_size', 'search_window_end',
    'straight_shift_left', 'straight_shift_right', 'overview_size', 'enable_bilateral',
    'bilateral_d', 'bilateral_sigma_color', 'bilateral_sigma_space', 'enable_tophat',
    'tophat_radius', 'enable_gamma', 'gamma', 'auto_protection', 'otsu_safety_factor',
    'enable_closing', 'bridge_kernel_size', 'enable_dilation', 'buffer_kernel_size',
    'min_corridor_width', 'save_raw_tiles', 'enable_animations', 'save_coverage_masks',
)
_TEXT = {
    'Open Fiber… and choose Show steps inside the window.': (
        'Откройте «Волокно…» и нажмите «Показать шаги» в этом окне.',
        'פתחו סיב… ובחרו בהצגת השלבים בתוך החלון.'),
    'Open “{title}”.': ('Откройте «{title}».', 'פתחו את ״{title}״.'),
    'Locate “{title}”.': ('Найдите «{title}».', 'אתרו את ״{title}״.'),
    'Review “{title}”.': ('Проверьте «{title}».', 'בדקו את ״{title}״.'),
    'Preview source selector': ('Выбор снимка для предпросмотра', 'בחירת מקור לתצוגה מקדימה'),
    'Tile list': ('Список тайлов', 'רשימת האריחים'),
    'Dataset selector': ('Выбор набора', 'בחירת ערכת נתונים'),
    'Calibration mode': ('Режим калибровки', 'מצב כיול'),
    'Manual mask mode': ('Ручной режим масок', 'מצב מסכות ידני'),
    'Automatic mask mode': ('Автоматический режим масок', 'מצב מסכות אוטומטי'),
    'SoLoImage command search': ('Поиск команд SoLoImage', 'חיפוש פקודות SoLoImage'),
}
register_translations({en: ru for en, (ru, he) in _TEXT.items()},
                      hebrew={en: he for en, (ru, he) in _TEXT.items()})


def _button(page, text):
    """A few legacy buttons have no attribute. Match only a unique static caption."""
    def find(window):
        buttons = window.pages.widget(page).findChildren(QtWidgets.QPushButton)
        matches = [b for b in buttons if b.text() == tr(text, language=window.language)]
        return matches[0] if len(matches) == 1 else None
    return Target(page, find, text)


TARGETS = {
    **{key: Target(None, lambda w: w.sidebar.viewport(), _NAMES[i])
       for i, key in enumerate(PAGES)},
    'project_menu': Target(None, lambda w: w.project_menu_button, 'Project'),
    'save_project': Target(None, lambda w: w.save_button, 'Сохранить'),
    'language': Target(None, lambda w: w.language_combo, 'Language'),
    'dataset': Target(None, lambda w: w.dataset_combo, 'Dataset selector'),
    'dataset_actions': Target(None, lambda w: w.dataset_actions, 'Dataset actions'),
    'add_images': Target(0, lambda w: w.add_images_button, 'Добавить изображения'),
    'open_tiles': Target(0, lambda w: w.open_tiles_button, 'Открыть подготовленные тайлы'),
    'source_table': Target(0, lambda w: w.source_table, 'Source images'),
    'source_masks': _button(0, 'Mask editor…'),
    'microscopy': _button(0, '2D Microscopy…'),
    'calibration_mode': Target(1, lambda w: w.calibration_mode_combo, 'Calibration mode'),
    'preview_source': Target(1, lambda w: w.preview_source_combo, 'Preview source selector'),
    'preview': _button(1, 'Предпросмотр снимка'),
    'preview_filtered': Target(1, lambda w: w.preview_tabs.tabBar(), 'Фильтрация', 1),
    'preview_protection': Target(1, lambda w: w.preview_tabs.tabBar(), 'Защитная маска', 2),
    'whole_image': Target(1, lambda w: w.whole_tiff_button, 'View whole image…'),
    'combine_channels': Target(1, lambda w: w.combine_channels_button, 'Combine channels…'),
    'prepare': _button(1, 'Подготовить выбранные снимки'),
    'tile_list': Target(2, lambda w: w.tile_list, 'Tile list'),
    'tile_filter': Target(2, lambda w: w.tile_filter, 'Исключённые'),
    'tile_restore': _button(2, 'Вернуть'),
    'wall_review': _button(2, 'Review by working area'),
    'tile_preview': Target(2, lambda w: w.tile_preview_button, 'Preview tile'),
    'edit_tile': Target(2, lambda w: w.edit_selected_tile_button, 'Edit tile…'),
    'tile_model': Target(2, lambda w: w.tile_tabs.tabBar(), 'Model grid', 1),
    'tile_native': Target(2, lambda w: w.tile_tabs.tabBar(), 'Source scale', 2),
    'tile_ownership': Target(2, lambda w: w.tile_tabs.tabBar(), 'Valid pixels', 3),
    'boundary_map': Target(2, lambda w: w.detailed_map_button, 'Detailed boundary map…'),
    'objects_masks': Target(3, lambda w: w.object_modes, 'Masks', 0),
    'objects_classes': Target(3, lambda w: w.object_modes, 'Classes', 1),
    'objects_features': Target(3, lambda w: w.object_modes, 'Features', 2),
    'objects_gallery': Target(3, lambda w: w.object_modes, 'Gallery', 3),
    'mask_manual': Target(3, lambda w: w.objects_page.masks.buttons['manual'], 'Manual mask mode'),
    'mask_auto': Target(3, lambda w: w.objects_page.masks.buttons['auto'], 'Automatic mask mode'),
    'mask_sam': Target(3, lambda w: w.objects_page.masks.buttons['deep'], 'SAM'),
    'measure_objects': Target(3, lambda w: w.detect_objects_button, 'Find and measure objects'),
    'mask_draw': Target(3, lambda w: getattr(w.objects_page.masks.editor, 'draw_button', None), 'Draw contour'),
    'mask_class': Target(3, lambda w: getattr(w.objects_page.masks.editor, 'classes', None), 'Class'),
    'mask_confirm': Target(3, lambda w: getattr(w.objects_page.masks.editor, 'confirm_button', None),
                           'Confirm mask and class'),
    'mask_ruler': Target(3, lambda w: getattr(getattr(w.objects_page.masks.editor, 'viewer', None),
                                            'ruler_button', None), 'Ruler'),
    'fiber': Target(3, lambda w: w.objects_page.features.fiber_button, 'Fiber…'),
    'charts': Target(4, lambda w: w.analytics.tabs.tabBar(), 'Charts', 0),
    'feature_table': Target(4, lambda w: w.analytics.tabs.tabBar(), 'Feature table', 1),
    'export_table': _button(4, 'Экспорт всей таблицы'),
    'export_visible': _button(4, 'Экспорт видимых строк'),
    'export_excel': _button(4, 'Export Excel workbook'),
    'export_ml': _button(4, 'Export ML bundle'),
    'model_classes': Target(5, lambda w: w.model_evaluation.workspace.bar, 'Object classes', 0),
    'model_sam': Target(5, lambda w: w.model_evaluation.workspace.bar, 'SAM masks', 1),
    'model_instances': Target(5, lambda w: w.model_evaluation.workspace.bar, 'Instance segmentation', 2),
    'model_pixels': Target(5, lambda w: w.model_evaluation.workspace.bar, 'Pixel map', 3),
    'model_split': Target(5, lambda w: w.model_evaluation.preview, 'Preview 80/20 split'),
    'model_train': Target(5, lambda w: w.model_evaluation.train, 'Train and evaluate'),
    'soloimage_search': Target(6, lambda w: w.soloimage.query, 'SoLoImage command search'),
    'soloimage_open': Target(6, lambda w: w.soloimage.go, 'Open tool'),
}
for _key in _FIELDS:
    TARGETS['tile_size' if _key == 'target_size' else _key] = Target(
        1, lambda w, key=_key: w._settings_fields[key], _key)


def catalog(language):
    """Return localized labels only. Never read values from the current form."""
    output = {}
    for key, item in TARGETS.items():
        if key == 'fiber':
            output[key] = tr('Open Fiber… and choose Show steps inside the window.', language=language)
            continue
        if item.title in _FIELDS:
            title = parameter_entry(item.title, language)['title']
            action = 'Review “{title}”.'
        else:
            title = tr(item.title, language=language)
            action = 'Open “{title}”.' if key in PAGES or item.tab is not None else 'Locate “{title}”.'
        output[key] = tr(action, language=language, title=title)
    return output


def target_rect(widget, key):
    """Return widget-local coordinates for a control, single tab or sidebar row."""
    target = TARGETS.get(key)
    if widget is None or target is None:
        return QtCore.QRect()
    if key in PAGES:
        sidebar = widget.parentWidget()
        return sidebar.visualItemRect(sidebar.item(PAGES.index(key))).intersected(widget.rect())
    if target.tab is not None:
        return widget.tabRect(target.tab).intersected(widget.rect())
    return widget.rect()


def _control(window, key):
    target = TARGETS.get(key)
    if target is None or not hasattr(window, 'sidebar'):
        return None
    if target.page is not None and window.pages.currentIndex() != target.page:
        return None
    return target.find(window)


def resolve(window, key):
    """Resolve without navigation. Ignore hidden widgets, including hidden tabs."""
    widget = _control(window, key)
    if widget is None or not widget.isVisible() or target_rect(widget, key).isEmpty():
        return None
    return widget


def _can_navigate(window, page):
    # The normal Tiles transition can start a dataset exclusion worker. Never
    # trigger that, dismiss an editor, or cancel a pending pick on a model hint.
    if (window._busy or window._archiving or window._reload_required or window._close_requested
            or window.process is not None or window._choosing_tile or window._edit_on_load is not None
            or window.objects_page.masks.editor is not None or not window.sidebar.isEnabled()):
        return False
    if page == 2 and (window.selected_dataset() or window._dataset_error):
        return False
    return True


def scroll_to(widget):
    """Scroll only after an explicit step change, including a late dock layout pass."""
    if widget is None or not widget.isVisible():
        return
    parent = widget.parentWidget()
    while parent is not None and not parent.isWindow():
        if isinstance(parent, QtWidgets.QScrollArea) and parent.widget().isAncestorOf(widget):
            parent.ensureWidgetVisible(widget, 15, 35)
        parent = parent.parentWidget()


def reveal(window, key):
    """Navigate only to safe pages, never click buttons or change field values."""
    target = TARGETS.get(key)
    if target is None or not hasattr(window, 'sidebar') or not window.isVisible():
        return None
    if target.page is not None and window.pages.currentIndex() != target.page:
        if not _can_navigate(window, target.page):
            return None
        window.sidebar.setCurrentRow(target.page)
    if key in PAGES:
        window.sidebar.scrollToItem(window.sidebar.item(PAGES.index(key)))
    scroll_to(_control(window, key))
    return resolve(window, key)
