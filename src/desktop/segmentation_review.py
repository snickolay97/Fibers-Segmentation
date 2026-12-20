"""Inspect masks, classes and measurements over one persistent tile canvas."""
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path

import numpy as np

# Register mask tools and review actions.
from . import mask_correction_text as mask_correction_text, segmentation_text as segmentation_text
from .help import attach_help
from .i18n import register_translations, tr
from .image_comparison import add_comparison
from .image_controls import size_action, tool_icon
from .image_ruler import tile_ruler_scale
from .object_merging import UNVERIFIED_MANUAL, exact_objects
from .qt import QtCore, QtGui, QtWidgets, Signal
from .result_tile import resolve_tile_image
from .widgets import ImageViewer, image_pool
from src.object_classes import OBJECT_CLASS_CATALOG
from src.tile_edits import tile_artifact_path


_WORKSPACE_TEXT = {
    'Measured masks': ('Измеренные маски', 'מסכות מדידה'),
    'All': ('Все', 'הכול'),
    'Clear': ('Сброс', 'ניקוי'),
    'Trace new object': ('Обвести новый объект', 'שרטוט עצם חדש'),
    'Compare': ('Сравнить', 'השוואה'),
    'Source-scale image, if available': ('Изображение в исходном масштабе, если доступно', 'תמונה בקנה המידה המקורי, אם זמינה'),
    'Image on the model pixel grid': ('Изображение на пиксельной сетке модели', 'תמונה ברשת הפיקסלים של המודל'),
    'Exact masks from the current measurement': ('Точные маски текущего измерения', 'מסכות מדויקות מהמדידה הנוכחית'),
}
register_translations({key: value[0] for key, value in _WORKSPACE_TEXT.items()},
                      hebrew={key: value[1] for key, value in _WORKSPACE_TEXT.items()})


class _MasksTask(QtCore.QRunnable):
    class Signals(QtCore.QObject):
        ready = Signal(int, object, str)

    def __init__(self, token, dataset, tile, rows):
        super().__init__()
        self.token, self.dataset, self.tile, self.rows = token, dataset, tile, rows
        self.signals = self.Signals()

    def run(self):
        try:
            objects = exact_objects(self.dataset, self.tile, self.rows, allow_unverified_manual=True)
            self.signals.ready.emit(self.token, objects, '')
        except Exception as error:
            self.signals.ready.emit(self.token, [], str(error))


class _MaskTabs(QtWidgets.QTabWidget):
    """Use the full layer names whenever the canvas has enough room."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_labels()

    def fit_labels(self):
        if self.count() < 4:
            return
        full = ('Source scale', 'Model grid', 'Masks', 'Compare')
        compact = ('Source', 'Grid', 'Masks', 'Compare')
        metrics = self.tabBar().fontMetrics()
        required = sum(metrics.horizontalAdvance(tr(name)) + metrics.height() for name in full)
        corner = self.cornerWidget()
        if corner and not corner.isHidden():
            required += corner.sizeHint().width()
        for index, name in enumerate(full if self.width() >= required else compact):
            if self.tabText(index) != tr(name):
                self.setTabText(index, tr(name))


class _MaskActionButton(QtWidgets.QPushButton):
    """Keep the full, translated action visible inside a narrow inspector."""

    def __init__(self, caption):
        self._caption = caption
        super().__init__(caption)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)

    def set_caption(self, caption):
        if caption != self._caption:
            self._caption = caption
            self.setAccessibleName(caption)
            self._wrap_caption()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._wrap_caption()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QtCore.QEvent.Type.FontChange, QtCore.QEvent.Type.StyleChange):
            self._wrap_caption()

    def _wrap_caption(self):
        option = QtWidgets.QStyleOptionButton()
        self.initStyleOption(option)
        contents = self.style().subElementRect(QtWidgets.QStyle.SubElement.SE_PushButtonContents, option, self)
        width = max(1, contents.width() - self.iconSize().width() - 8)
        text = QtGui.QTextLayout(self._caption, self.font())
        text_options = QtGui.QTextOption()
        text_options.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        text.setTextOption(text_options)
        lines = []
        text.beginLayout()
        while (line := text.createLine()).isValid():
            line.setLineWidth(width)
            start = line.textStart()
            lines.append(self._caption[start:start + line.textLength()].strip())
        text.endLayout()
        caption = '\n'.join(lines)
        if self.text() != caption:
            self.setText(caption)
        self.setMinimumHeight(self.sizeHint().height())


class SegmentationReview(QtWidgets.QWidget):
    merge_requested = Signal(str, object, str)
    correct_requested = Signal(str, object, str, object)
    batch_edit_requested = Signal(str, object, str, object)
    delete_requested = Signal(str, object, str)
    add_requested = Signal(str, str, object, object)
    undo_requested = Signal(str)
    labeling_requested = Signal()
    object_picked = Signal(str, int)
    tile_changing = Signal()
    masks_ready = Signal()
    PALETTE = ('#41d6b0', '#ef8a62', '#9cbeff', '#d4a5ff', '#e0d951', '#a1dc76', '#7be0ec')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dataset, self.record, self.rows = None, None, []
        self._rows_by_tile, self._objects, self._tasks = {}, [], {}
        self._token, self._busy, self._native = 0, False, False
        self._items, self._pending_ids = [], []
        self._current, self._can_undo = False, False
        self.editor_defaults = None
        self._preview_dataset_id, self._measurement_pixel_um = None, None
        self._preview_signature = None
        self._user_split = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(5)
        tile_label = QtWidgets.QLabel(tr('Tile'))
        controls.addWidget(tile_label)
        self.tiles = QtWidgets.QComboBox()
        self.tiles.setMinimumWidth(150)
        self.tiles.setAccessibleName(tile_label.text())
        tile_label.setBuddy(self.tiles)
        self.tiles.setEditable(True)
        self.tiles.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self.tiles.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.tiles.completer().setFilterMode(QtCore.Qt.MatchFlag.MatchContains)
        self.tiles.completer().setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        attach_help(self.tiles, 'segmentation_review')
        controls.addWidget(self.tiles, 1)
        for offset in (-1, 1):
            button = QtWidgets.QToolButton()
            button.setObjectName('previousTile' if offset < 0 else 'nextTile')
            button.setArrowType(QtCore.Qt.ArrowType.LeftArrow if offset < 0 else QtCore.Qt.ArrowType.RightArrow)
            button.setFixedWidth(44)
            button.setMinimumHeight(36)
            button.setStyleSheet('QToolButton { padding: 4px; }')
            button.setToolTip(tr('Previous tile' if offset < 0 else 'Next tile'))
            button.setAccessibleName(button.toolTip())
            button.clicked.connect(lambda checked=False, step=offset:self._step(step))
            controls.addWidget(button)
        self.ids = QtWidgets.QCheckBox(tr('Object IDs'))
        self.ids.setToolTip(tr('Show object IDs'))
        self.ids.setChecked(True)
        self.ids.toggled.connect(self._draw)
        controls.addWidget(self.ids)
        self.class_colors = QtWidgets.QCheckBox(tr('By class'))
        self.class_colors.setToolTip(tr('Color masks by manual class. Gray means unclassified.'))
        self.class_colors.toggled.connect(self.refresh_class_colors)
        controls.addWidget(self.class_colors)
        layout.addLayout(controls)
        self.splitter = splitter = QtWidgets.QSplitter()
        splitter.setChildrenCollapsible(False)
        self.tabs = _MaskTabs()
        self.tabs.tabBar().setObjectName('segmentationViewTabs')
        self.tabs.setDocumentMode(True)
        self.tabs.setElideMode(QtCore.Qt.TextElideMode.ElideRight)
        self.tabs.setUsesScrollButtons(False)
        # A hidden image tab can have a taller caption or toolbar than the
        # current view. Give the active view the height available in the dock.
        self.tabs.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Ignored)
        self.native_view = ImageViewer()
        self.model_view = ImageViewer()
        self.objects_view = ImageViewer()
        for viewer, title in [(self.native_view, 'Source scale'), (self.model_view, 'Model grid'),
                              (self.objects_view, 'Masks')]:
            self.tabs.addTab(viewer, tr(title))
        object_index = self.tabs.indexOf(self.objects_view)
        self.tabs.setCurrentIndex(object_index)
        self.comparison = add_comparison(self.tabs, 0, object_index, 'segmentation_review')
        self._objects_page = self.tabs.widget(object_index)
        compare_index = self.tabs.indexOf(self.comparison)
        self.tabs.setTabText(compare_index, tr('Compare'))
        self.tabs.setTabToolTip(compare_index, tr('Compare side by side'))
        self.tabs.currentChanged.connect(self.tabs.fit_labels)
        for index, hint in enumerate(('Source-scale image, if available', 'Image on the model pixel grid',
                                      'Exact masks from the current measurement')):
            self.tabs.setTabToolTip(index, tr(hint))
        splitter.addWidget(self.tabs)

        self.object_panels = QtWidgets.QStackedWidget()
        self.object_panels.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Ignored)
        self.object_panels.setMinimumWidth(230)
        inspector = QtWidgets.QWidget()
        panel = QtWidgets.QVBoxLayout(inspector)
        panel.setContentsMargins(8, 2, 4, 2)
        panel.setSpacing(5)
        masks_heading = self._section_title('Measured masks')
        masks_heading.setWordWrap(True)
        heading = QtWidgets.QHBoxLayout()
        heading.addWidget(masks_heading, 1)
        self.count = QtWidgets.QLabel()
        self.count.setObjectName('muted')
        heading.addWidget(self.count)
        panel.addLayout(heading)
        self.list = QtWidgets.QListWidget()
        self.list.setMinimumHeight(110)
        self.list.setAccessibleName(masks_heading.text())
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        panel.addWidget(attach_help(self.list, 'segmentation_review'), 2)
        self.select_all_button = self._mask_action('Select all masks', 'apply', self.select_all_masks,
                                                   'mask_correction', compact='All', wrap=False,
                                                   hint='Select every measured mask on this tile.')
        self.select_all_shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.SelectAll, self)
        self.select_all_shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.select_all_shortcut.activated.connect(self.select_all_masks)
        self.clear_button = self._mask_action('Clear selection', 'close', lambda: self.select_ids([]),
                                             'segmentation_review', role='clear', compact='Clear', wrap=False,
                                             hint='Deselect the masks without changing measurements.')
        selection = QtWidgets.QHBoxLayout()
        selection.addWidget(self.select_all_button, 1)
        selection.addWidget(self.clear_button, 1)
        panel.addLayout(selection)

        edit_panel = QtWidgets.QWidget()
        edits = QtWidgets.QVBoxLayout(edit_panel)
        edits.setContentsMargins(0, 0, 4, 0)
        edits.setSpacing(4)
        self.merge_button = self._mask_action('Merge without a bridge', 'merge', self._merge, 'merge_objects',
                                              hint='The selected parts become one object using their mask union. Gaps remain unchanged.')
        self.correct_button = self._mask_action('Edit as one object', 'edit', self._correct, 'mask_correction',
                                                role='draw',
                                                hint='Edit or connect the selection into one continuous mask. The new object needs a new ID and class review.')
        self.batch_edit_button = self._mask_action('Edit separately, keep IDs', 'edit',
                                                   lambda: self._correct(keep_separate=True), 'mask_correction',
                                                   role='draw',
                                                   hint='Edit each selected mask separately. IDs stay the same. Check the class of each changed object again.')
        self.draw_button = self._mask_action('Draw missing object', 'contour', self._draw_missing, 'manual_object',
                                             role='draw', compact='Trace new object')
        self.add_button = self._mask_action('Create object from contour', 'apply', self._add_contour,
                                            'manual_object', role='add')
        self.objects_view.polygon.changed.connect(self._update_actions)
        self.delete_button = self._mask_action('Delete selected masks', 'delete', self._delete,
                                               'delete_masks', role='remove')
        self.undo_button = self._mask_action('Undo mask edit', 'undo',
                                             lambda: self.undo_requested.emit(self.dataset['measurement_signature']),
                                             'merge_objects',
                                             hint='Restore the previous measurement version with its masks and manual classes.')
        undo_key = QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Undo)
        self.undo_button.setToolTip(f'{self.undo_button.toolTip()}\n{undo_key.toString()}')
        self.undo_shortcut = QtGui.QShortcut(undo_key, self)
        self.undo_shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.undo_shortcut.setAutoRepeat(False)
        self.undo_shortcut.activated.connect(self.undo_button.click)
        # Keep the contour workflow visible even with a short action viewport.
        panel.addWidget(self.draw_button)
        panel.addWidget(self.add_button)
        edit_buttons = (self.batch_edit_button, self.correct_button, self.merge_button,
                        self.delete_button, self.undo_button)
        for button in edit_buttons:
            edits.addWidget(button)
        edits.addStretch()
        actions = QtWidgets.QScrollArea()
        actions.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        actions.setWidgetResizable(True)
        actions.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        actions.setMinimumWidth(218)
        actions.setMinimumHeight(72)
        actions.setWidget(edit_panel)
        panel.addWidget(actions, 2)
        self.label_button = self._mask_action('Go to gallery', 'open', self.labeling_requested,
                                              'object_workspace', primary=True)
        panel.addWidget(self.label_button)
        self.object_panels.addWidget(inspector)
        splitter.addWidget(self.object_panels)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([750, 250])
        splitter.splitterMoved.connect(self._split_changed)
        layout.addWidget(splitter, 1)
        footer = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel()
        self.status.setObjectName('muted')
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self._class_palette = {}
        self.class_legend = QtWidgets.QWidget()
        self.class_legend.hide()
        footer.addWidget(self.class_legend)
        self.legend = QtWidgets.QWidget()
        keys = QtWidgets.QHBoxLayout(self.legend)
        keys.setContentsMargins(0, 0, 0, 0)
        keys.setSpacing(5)
        for name, color in [('Selection', '#ffc430'), ('Added pixels', '#f541aa')]:
            swatch = QtGui.QPixmap(14, 14)
            swatch.fill(QtCore.Qt.GlobalColor.transparent)
            painter = QtGui.QPainter(swatch)
            painter.setPen(QtGui.QPen(QtGui.QColor(color), 2))
            if name == 'Added pixels':
                painter.setBrush(QtGui.QBrush(QtGui.QColor(color), QtCore.Qt.BrushStyle.BDiagPattern))
            painter.drawRect(1, 1, 12, 12)
            painter.end()
            icon = QtWidgets.QLabel()
            icon.setPixmap(swatch)
            keys.addWidget(icon)
            keys.addWidget(QtWidgets.QLabel(tr(name)))
        self._legend_hint()
        footer.addWidget(self.legend)
        layout.addLayout(footer)
        self.tabs.currentChanged.connect(self._update_mask_status)
        self.tiles.currentIndexChanged.connect(self._tile_changed)
        self.list.itemChanged.connect(self._selection_changed)
        self.objects_view.loaded.connect(self._draw)
        self.objects_view.loaded.connect(self._update_actions)
        self.objects_view.clicked.connect(self._clicked)
        self.set_context(None, [], [], False)

    @staticmethod
    def _section_title(title):
        label = QtWidgets.QLabel(tr(title))
        label.setObjectName('sectionTitle')
        return label

    @staticmethod
    def _mask_action(title, icon, callback, help_key, *, role=None, compact=None, primary=False, wrap=True, hint=None):
        button_type = _MaskActionButton if wrap else QtWidgets.QPushButton
        button = button_type(tr(compact or title))
        button.setAccessibleName(tr(title))
        button.setProperty('primary', primary)
        if role:
            button.setProperty('buttonRole', role)
        button.setProperty('workflowIcon', icon)
        button.setIcon(tool_icon(button, icon))
        button.clicked.connect(callback)
        attach_help(button, help_key)
        if hint:
            button.setToolTip(tr(hint))
            button.setWhatsThis(button.toolTip())
        return button

    def install_object_panels(self, classes_widget, features_widget):
        """Mount the two inspectors without replacing the viewers or their transforms."""
        if self.object_panels.count() != 1:
            raise RuntimeError('Object inspectors already installed')
        self.object_panels.addWidget(classes_widget)
        self.object_panels.addWidget(features_widget)
        self._size_inspector()

    def set_object_mode(self, index):
        """Switch between measurement masks (0), classes (1) and features (2)."""
        if index not in range(self.object_panels.count()):
            raise ValueError('Unknown object inspector')
        if index == self.object_panels.currentIndex():
            return
        # A pending single-click must not edit the selection in another mode.
        self.objects_view._cancel_click()
        self.object_panels.setCurrentIndex(index)
        if index and (len(self.selected_ids()) > 1 or len(self._pending_ids) > 1):
            self.select_ids([])
        self._update_actions()

    def _split_changed(self, *_):
        self._user_split = True

    def _size_inspector(self):
        if self._user_split:
            return
        # All modes use the same width. Keep the canvas wider on a compact screen.
        available = self.width() - self.splitter.handleWidth()
        target = 330 if self.object_panels.count() == 3 else 250
        width = min(round(target * max(1, self.font().pixelSize() / 13)), round(.46 * available))
        self.splitter.setSizes([available - width, width])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for button in (self.select_all_button, self.clear_button):
            size_action(button, self.width())
        self._size_inspector()

    def set_busy(self, busy):
        self._busy = bool(busy)
        # Keep keyboard focus on this tile as the active action is disabled.
        focus = QtWidgets.QApplication.focusWidget()
        if busy and isinstance(focus, QtWidgets.QPushButton) and self.object_panels.widget(0).isAncestorOf(focus):
            self.list.setFocus()
        self._update_actions()

    def set_context(self, dataset, records, rows, current, preferred_tile=None):
        previous = self.tiles.currentData()
        previous_name = previous.get('filename') if previous else None
        self.dataset, self.rows, self._current = deepcopy(dataset), list(rows), bool(current)
        grouped = defaultdict(list)
        for row in rows: grouped[row['Tile_Name']].append(row)
        self._rows_by_tile = grouped
        self._can_undo, self._measurement_pixel_um = False, None
        if dataset and current:
            try:
                run = json.loads((Path(dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
                self._can_undo = (run.get('operation') in ('merge_objects','correct_objects','delete_objects','add_object','publish_training_annotations')
                                  and bool(run.get('parent_measurement')))
                self._measurement_pixel_um = run.get('settings', {}).get('pixel_size_um')
            except (OSError, ValueError): pass
        self.tiles.blockSignals(True); self.tiles.clear()
        for record in records:
            if not record.get('excluded'):
                stem = Path(record['filename']).stem
                self.tiles.addItem(f"{record['id']:04d} · {stem} · {len(grouped[stem])}", record)
        wanted = previous_name if preferred_tile is None else preferred_tile
        for i in range(self.tiles.count()):
            record = self.tiles.itemData(i)
            if wanted in (record['id'], record['filename'], Path(record['filename']).stem):
                self.tiles.setCurrentIndex(i)
                break
        self.tiles.blockSignals(False); self._tile_changed()

    def _step(self, step):
        self.tiles.setCurrentIndex(max(0,min(self.tiles.count()-1,self.tiles.currentIndex()+step)))

    def select_tile(self, tile):
        for i in range(self.tiles.count()):
            record = self.tiles.itemData(i)
            if tile in (record['id'], record['filename'], Path(record['filename']).stem):
                self.tiles.setCurrentIndex(i); return

    def select_ids(self, identifiers):
        identifiers = {int(ident) for ident in identifiers}
        if self.object_panels.currentIndex() and len(identifiers) > 1:
            identifiers.clear()
        self._pending_ids = list(identifiers)
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setCheckState(QtCore.Qt.CheckState.Checked if item.data(QtCore.Qt.ItemDataRole.UserRole) in identifiers
                               else QtCore.Qt.CheckState.Unchecked)
        self.list.blockSignals(False); self._selection_changed()

    def selected_ids(self):
        return [self.list.item(i).data(QtCore.Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == QtCore.Qt.CheckState.Checked]

    def select_all_masks(self):
        if self.select_all_button.isEnabled():
            self.select_ids([self.list.item(i).data(QtCore.Qt.ItemDataRole.UserRole)
                             for i in range(self.list.count())])

    def _tile_changed(self, *_):
        old_record, self.record = self.record, self.tiles.currentData()
        dataset_id = self.dataset.get('id') if self.dataset else None
        signature = self.dataset.get('measurement_signature') if self.dataset and self._current else None
        same_tile = bool(self.record and old_record and dataset_id == self._preview_dataset_id
                         and self.record['id'] == old_record['id'])
        self._preview_dataset_id = dataset_id
        self._token += 1
        self._pending_ids = self.selected_ids() if same_tile and signature and signature == self._preview_signature else []
        self._preview_signature = signature
        self.objects_view._cancel_click()
        self._native = False
        self._unverified_manual = False
        self._objects = []
        with QtCore.QSignalBlocker(self.list):
            self.list.clear()
        self._selection_changed()
        self.tile_changing.emit()
        if not self.dataset or not self.record:
            for viewer in (self.native_view, self.model_view, self.objects_view):
                viewer.clear()
            self.status.setText(tr('Select a tile'))
            self.masks_ready.emit()
            return
        try:
            path, space = resolve_tile_image(self.dataset, self.record); self._native = space == 'native'
            model = tile_artifact_path(self.dataset['path'], self.record, 'filename')
            native_scale = tile_ruler_scale(self.dataset, self.record, space)
            model_scale = tile_ruler_scale(self.dataset, self.record, 'model')
            measurement_scale = (*native_scale[:2], self._measurement_pixel_um) if native_scale else None
            for viewer, filename, caption, scale in (
                (self.native_view, path, tr('Source scale') if self._native else tr('Model grid'), native_scale),
                (self.model_view, model, None, model_scale),
                (self.objects_view, path, None, measurement_scale),
            ):
                if str(filename) != viewer.filename or viewer._error:
                    viewer.set_image(filename, caption, ruler_scale=scale, preserve_view=same_tile)
                else:
                    viewer.set_ruler_scale(*(scale or (None,)))
            tile = Path(self.record['filename']).stem
            if not self._current or not self._rows_by_tile.get(tile):
                self.status.setText(tr('No measured objects on this tile.' if self._current else
                                       'Recalculate measurements to view exact masks and merge parts.'))
                self._update_actions()
                self.masks_ready.emit()
                return
            self.status.setText(tr('Loading object masks…'))
            task = _MasksTask(self._token, self.dataset, tile, self._rows_by_tile[tile])
            task.signals.ready.connect(self._ready); self._tasks[self._token] = task
            image_pool().start(task)
        except (OSError, ValueError) as error:
            for viewer in (self.native_view, self.model_view, self.objects_view):
                viewer.clear()
            self.status.setText(str(error))
            self.masks_ready.emit()

    def _ready(self, token, objects, error):
        self._tasks.pop(token, None)
        if token != self._token: return
        self._objects = objects
        self._unverified_manual = any(not obj.get('manual_verified', True) for obj in objects)
        self.list.blockSignals(True)
        for obj in objects:
            ident, area = int(obj['row']['Object_ID']), float(obj['row']['Area'])
            item = QtWidgets.QListWidgetItem(f'#{ident} · {area:g} px²')
            item.setData(QtCore.Qt.ItemDataRole.UserRole, ident)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            self._set_mask_icon(item, obj['row'])
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.status.setText(error or tr('No measured objects on this tile.'))
        self.select_ids(self._pending_ids)
        self.masks_ready.emit()

    def _legend_hint(self):
        hint = tr('A yellow frame marks the selection. Pink hatching shows additions.')
        hint += ' ' + (self.class_colors.toolTip() if self.class_colors.isChecked() else
                       tr('Each color identifies a mask, independently of its class.'))
        self.legend.setToolTip(hint)
        self.legend.setAccessibleName(hint)

    def _build_class_legend(self):
        # Reuse the editor palette without importing its drawing tools on startup.
        from . import training_gestures
        colors = getattr(training_gestures, 'ANNOTATION_CLASS_COLORS', {})
        keys = QtWidgets.QHBoxLayout(self.class_legend)
        keys.setContentsMargins(0, 0, 0, 0)
        keys.setSpacing(3)
        for entry in (*OBJECT_CLASS_CATALOG, None):
            if entry:
                number = str(entry['id'] + 1)
                name = tr(entry['label_en'])
                rgb = colors.get(entry['id'])
                color = QtGui.QColor(*rgb) if rgb else QtGui.QColor(self.PALETTE[entry['id'] % len(self.PALETTE)])
                self._class_palette[entry['key']] = color
            else:
                number, name = '–', tr('Unclassified')
                color = self._class_palette[None] = QtGui.QColor('#aab2c2')
            label = QtWidgets.QLabel(number)
            label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            label.setToolTip(name)
            label.setAccessibleName(f'{number} · {name}')
            label.setStyleSheet(f'color: #0d1926; background-color: {color.name()}; '
                                'border-radius: 3px; padding: 0 5px; font-weight: bold')
            keys.addWidget(label)

    def _mask_color(self, row):
        if self.class_colors.isChecked():
            return self._class_palette.get(row.get('Manual_Class'), self._class_palette[None])
        return QtGui.QColor(self.PALETTE[int(row['Object_ID']) % len(self.PALETTE)])

    def _set_mask_icon(self, item, row):
        swatch = QtGui.QPixmap(10, 10)
        swatch.fill(self._mask_color(row))
        item.setIcon(QtGui.QIcon(swatch))

    def refresh_class_colors(self, toggled=None):
        """Reflect manual labels in the shared view rows, without reloading images or masks."""
        if toggled is None and not self.class_colors.isChecked():
            return
        if self.class_colors.isChecked() and not self._class_palette:
            self._build_class_legend()
        self._legend_hint()
        self._update_mask_status()
        with QtCore.QSignalBlocker(self.list):
            for index, obj in enumerate(self._objects):
                self._set_mask_icon(self.list.item(index), obj['row'])
        self._draw()

    def _selection_changed(self, *_):
        if self._objects:
            self._pending_ids = self.selected_ids()
        self._update_mask_status()
        self._update_actions()
        self._draw()

    def _update_mask_status(self, *_):
        overlay = self.tabs.currentWidget() in (self._objects_page, self.comparison)
        self.legend.setVisible(overlay and bool(self._objects))
        self.class_legend.setVisible(overlay and bool(self._objects) and self.class_colors.isChecked())
        self.class_colors.setEnabled(overlay and bool(self._objects))
        if not self._objects:
            return
        if self._unverified_manual:
            self.status.setText(tr(UNVERIFIED_MANUAL))
        elif not overlay:
            self.status.setText(tr('Open Masks to select objects on the image.'))
        elif len(self._pending_ids) == 1:
            self.status.setText(tr('Selected object #{id}', id=self._pending_ids[0]))
        elif self._pending_ids:
            self.status.setText(tr('Selected masks: {count}', count=len(self._pending_ids)))
        else:
            self.status.setText(tr('Choose a mask on the tile.'))

    def _update_actions(self, *_):
        if not hasattr(self,'undo_button'):
            return
        masks = self.object_panels.currentIndex() == 0
        editable = masks and self._current and not self._busy and not self._unverified_manual
        ready = bool(editable and self._native and self.record
                     and self.objects_view._pixmap_item is not None and not self.objects_view._loading)
        self.draw_button.setEnabled(ready)
        polygon = self.objects_view.polygon
        closed = polygon.closed and len(polygon.points) >= 3
        self.draw_button.setVisible(not closed)
        self.add_button.setVisible(closed)
        self.add_button.setEnabled(ready and closed)
        selected = self.selected_ids()
        count = len(selected)
        self.count.setText(f'{count} / {self.list.count()}')
        self.count.setToolTip(tr('Selected parts: {count}', count=count))
        self.count.setAccessibleName(self.count.toolTip())
        if count == 1:
            self.label_button.set_caption(tr('Assign a class to #{id}', id=selected[0]))
        elif count > 1:
            self.label_button.set_caption(tr('Review selected ({count})', count=count))
        else:
            self.label_button.set_caption(tr('Go to gallery'))
        self.label_button.setEnabled(masks and not self._busy)
        self.correct_button.set_caption(tr('Connect into one mask' if count > 1 else 'Edit as one object'))
        self.merge_button.setEnabled(editable and self._native and count >= 2)
        self.correct_button.setEnabled(editable and self._native and count > 0)
        self.batch_edit_button.setEnabled(self.correct_button.isEnabled())
        self.select_all_button.setEnabled(editable and bool(self.list.count()))
        self.clear_button.setEnabled(editable and count > 0)
        self.select_all_shortcut.setEnabled(self.select_all_button.isEnabled())
        self.delete_button.setEnabled(editable and count > 0)
        self.undo_button.setEnabled(editable and self._can_undo)
        self.undo_shortcut.setEnabled(self.undo_button.isEnabled())

    def _draw_missing(self):
        if not self.draw_button.isEnabled():
            return
        self.tabs.setCurrentWidget(self._objects_page)
        self.objects_view.polygon.start('path')

    def _add_contour(self):
        if not self.add_button.isEnabled():
            return
        viewer = self.objects_view
        bounds = viewer._pixmap_item.boundingRect()
        width,height = viewer.original_size
        points = [[p.x()*width/bounds.width(),p.y()*height/bounds.height()] for p in viewer.polygon.points]
        from .mask_correction_dialog import MaskCorrectionDialog
        tile=Path(self.record['filename']).stem
        dialog=MaskCorrectionDialog(self.dataset,tile,[],self.rows,self,
                                    contour_points=points,defaults=self.editor_defaults)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                self.add_requested.emit(tile,self.dataset['measurement_signature'],points,dialog.operations)
        finally:
            dialog.deleteLater()

    def _coordinates(self):
        if self._native:
            return tuple(self._objects[0]['entry']['tile_shape'][::-1])
        return tuple(self.record['transform']['padded_native_shape'][::-1])

    def _draw(self, *_):
        viewer = self.objects_view
        for item in self._items:
            try:
                if item.scene() is viewer.scene: viewer.scene.removeItem(item)
            except RuntimeError: pass
        self._items = []
        if viewer._pixmap_item is None or viewer._loading or not self._objects: return
        bounds = viewer._pixmap_item.boundingRect(); cw,ch = self._coordinates()
        sx,sy = bounds.width()/cw,bounds.height()/ch
        selected = set(self.selected_ids())
        by_class = self.class_colors.isChecked()
        for obj in self._objects:
            ident = int(obj['row']['Object_ID']); mask = obj['mask']
            base = self._mask_color(obj['row'])
            color = QtGui.QColor('#ffc430') if ident in selected else base
            fill = base if by_class else color
            h,w = mask.shape
            # Raster overlays are bounded by the existing preview resolution.
            import cv2
            dw,dh = max(1,round(w*sx)),max(1,round(h*sy))
            small = cv2.resize(mask.astype(np.uint8),(dw,dh),interpolation=cv2.INTER_NEAREST)
            rgba = np.zeros((dh,dw,4),np.uint8)
            opacity = 180 if ident in selected else (125 if by_class else 95)
            rgba[small > 0] = (fill.red(), fill.green(), fill.blue(), opacity)
            if obj.get('manual_added') is not None and obj['manual_added'].any():
                manual = cv2.resize(obj['manual_added'].astype(np.uint8),(dw,dh),interpolation=cv2.INTER_NEAREST)
                if not by_class:
                    rgba[manual > 0] = (245,65,170,210)
                # Hatch the additions only in the presentation layer.
                for stripe in range(6):
                    pixels = rgba[stripe::6, stripe::6]
                    pixels[manual[stripe::6, stripe::6] > 0] = (245,65,170,230) if by_class else (255,185,221,220)
            qimage = QtGui.QImage(rgba.tobytes(),dw,dh,dw*4,QtGui.QImage.Format.Format_RGBA8888).copy()
            item = viewer.scene.addPixmap(QtGui.QPixmap.fromImage(qimage))
            x,y = obj['origin']; item.setPos(x*sx,y*sy); item.setZValue(1)
            self._items.append(item)
            ys,xs = np.nonzero(mask)
            if self.ids.isChecked():
                label = viewer.scene.addSimpleText(str(ident)); label.setBrush(color)
                label.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                label.setPos((x+int(xs.min()))*sx,(y+int(ys.min()))*sy-12); label.setZValue(3)
                self._items.append(label)
            if ident in selected:
                pen = QtGui.QPen(color,2); pen.setCosmetic(True)
                frame = viewer.scene.addRect((x+int(xs.min())-3)*sx,(y+int(ys.min())-3)*sy,
                    (int(xs.max()-xs.min())+7)*sx,(int(ys.max()-ys.min())+7)*sy,pen)
                frame.setZValue(2); self._items.append(frame)

    def _clicked(self, x, y):
        if not self._objects or self._busy or not self._current or self.objects_view._loading:
            return
        cw,ch = self._coordinates(); iw,ih = self.objects_view.original_size
        if not iw or not ih:
            return
        x,y = int(x*cw/iw),int(y*ch/ih)
        hits = []
        for obj in self._objects:
            ox,oy = obj['origin']; mx,my = x-ox,y-oy
            if 0 <= my < obj['mask'].shape[0] and 0 <= mx < obj['mask'].shape[1] and obj['mask'][my,mx]:
                hits.append(int(obj['row']['Object_ID']))
        if len(hits) == 1:
            if self.object_panels.currentIndex():
                self.select_ids(hits)
                self.object_picked.emit(Path(self.record['filename']).stem, hits[0])
                return
            selected = set(self.selected_ids())
            selected.symmetric_difference_update(hits); self.select_ids(selected)

    def _merge(self):
        if self.merge_button.isEnabled():
            self.merge_requested.emit(Path(self.record['filename']).stem,self.selected_ids(),self.dataset['measurement_signature'])

    def _correct(self, *, keep_separate=False):
        if not (self.batch_edit_button if keep_separate else self.correct_button).isEnabled():
            return
        from .mask_correction_dialog import MaskCorrectionDialog
        tile = Path(self.record['filename']).stem
        dialog = MaskCorrectionDialog(self.dataset, tile, self.selected_ids(), self._rows_by_tile[tile], self,
                                      keep_separate=keep_separate, defaults=self.editor_defaults)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                signal = self.batch_edit_requested if keep_separate else self.correct_requested
                signal.emit(tile, dialog.identifiers, dialog.signature, dialog.operations)
        finally:
            dialog.deleteLater()

    def _delete(self):
        if self.delete_button.isEnabled():
            self.delete_requested.emit(Path(self.record['filename']).stem,self.selected_ids(),self.dataset['measurement_signature'])
