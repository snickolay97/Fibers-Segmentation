"""Browse tile images and select exact measured masks for a versioned union."""
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path

import numpy as np

from . import mask_correction_text, segmentation_text
from .help import attach_help
from .i18n import register_translations, tr
from .image_comparison import add_comparison
from .image_controls import size_action, tool_icon
from .image_ruler import tile_ruler_scale
from .object_merging import exact_objects
from .qt import QtCore, QtGui, QtWidgets, Signal
from .result_tile import resolve_tile_image
from .widgets import ImageViewer, image_pool
from src.partition_geometry import dataset_path
from src.tile_edits import tile_artifact_path


_WORKSPACE_TEXT = {
    'Measured masks': ('Измеренные маски', 'מסכות מדידה'),
    'Edit masks': ('Правка масок', 'עריכת מסכות'),
    'All': ('Все', 'הכול'),
    'Clear': ('Сброс', 'ניקוי'),
    'Merge masks': ('Объединить маски', 'איחוד מסכות'),
    'Edit / connect': ('Править / соединить', 'עריכה / חיבור'),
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
            self.signals.ready.emit(self.token, exact_objects(self.dataset, self.tile, self.rows), '')
        except Exception as error:
            self.signals.ready.emit(self.token, [], str(error))


class _MaskActionButton(QtWidgets.QPushButton):
    """Keep the full, translated action visible inside a narrow inspector."""

    def __init__(self, caption):
        self._caption = caption
        super().__init__(caption)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)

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
    PALETTE = ('#41d6b0', '#ef8a62', '#9cbeff', '#d4a5ff', '#e0d951', '#fc86b5', '#7be0ec')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dataset, self.record, self.rows = None, None, []
        self._rows_by_tile, self._objects, self._tasks = {}, [], {}
        self._token, self._busy, self._native = 0, False, False
        self._items, self._pending_ids = [], []
        self._current, self._can_undo = False, False
        self.editor_defaults = None
        self._preview_dataset_id, self._measurement_pixel_um = None, None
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
        self.ids = QtWidgets.QCheckBox(tr('Show object IDs'))
        self.ids.setChecked(True)
        self.ids.toggled.connect(self._draw)
        controls.addWidget(self.ids)
        layout.addLayout(controls)
        splitter = QtWidgets.QSplitter()
        splitter.setChildrenCollapsible(False)
        self.tabs = QtWidgets.QTabWidget()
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
        for viewer, title in [(self.native_view,'Native'), (self.model_view,'Model'),
                              (self.objects_view,'Objects')]:
            self.tabs.addTab(viewer, tr(title))
        object_index = self.tabs.indexOf(self.objects_view)
        self.tabs.setCurrentIndex(object_index)
        self.comparison = add_comparison(self.tabs, 0, object_index, 'segmentation_review')
        self._objects_page = self.tabs.widget(object_index)
        compare_index = self.tabs.indexOf(self.comparison)
        self.tabs.setTabText(compare_index, tr('Compare'))
        self.tabs.setTabToolTip(compare_index, tr('Compare side by side'))
        for index, hint in enumerate(('Source-scale image, if available', 'Image on the model pixel grid',
                                      'Exact masks from the current measurement')):
            self.tabs.setTabToolTip(index, tr(hint))
        splitter.addWidget(self.tabs)

        inspector = QtWidgets.QWidget()
        panel = QtWidgets.QVBoxLayout(inspector)
        panel.setContentsMargins(8, 2, 4, 2)
        panel.setSpacing(5)
        masks_heading = self._section_title('Measured masks')
        panel.addWidget(masks_heading)
        self.count = QtWidgets.QLabel()
        self.count.setObjectName('muted')
        self.count.setWordWrap(True)
        panel.addWidget(self.count)
        self.list = QtWidgets.QListWidget()
        self.list.setMinimumHeight(110)
        self.list.setAccessibleName(masks_heading.text())
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        panel.addWidget(attach_help(self.list, 'segmentation_review'), 2)
        self.select_all_button = self._mask_action('Select all masks', 'apply', self.select_all_masks,
                                                   'mask_correction', compact='All', wrap=False)
        self.select_all_shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.SelectAll, self)
        self.select_all_shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.select_all_shortcut.activated.connect(self.select_all_masks)
        self.clear_button = self._mask_action('Clear selection', 'close', lambda: self.select_ids([]),
                                             'segmentation_review', compact='Clear', wrap=False)
        selection = QtWidgets.QHBoxLayout()
        selection.addWidget(self.select_all_button, 1)
        selection.addWidget(self.clear_button, 1)
        panel.addLayout(selection)

        panel.addWidget(self._section_title('Edit masks'))
        edit_panel = QtWidgets.QWidget()
        edits = QtWidgets.QVBoxLayout(edit_panel)
        edits.setContentsMargins(0, 0, 4, 0)
        edits.setSpacing(4)
        self.merge_button = self._mask_action('Merge selected parts', 'merge', self._merge, 'merge_objects',
                                              compact='Merge masks', primary=True)
        self.correct_button = self._mask_action('Connect ends / Edit mask', 'edit', self._correct, 'mask_correction',
                                                compact='Edit / connect')
        self.batch_edit_button = self._mask_action('Edit masks separately', 'edit',
                                                   lambda: self._correct(keep_separate=True), 'mask_correction')
        self.draw_button = self._mask_action('Draw missing object', 'contour', self._draw_missing, 'manual_object',
                                             compact='Trace new object')
        self.add_button = self._mask_action('Create object from contour', 'apply', self._add_contour, 'manual_object')
        self.objects_view.polygon.changed.connect(self._update_actions)
        self.delete_button = self._mask_action('Delete selected masks', 'delete', self._delete, 'delete_masks')
        self.undo_button = self._mask_action('Undo last mask change', 'undo',
                                             lambda: self.undo_requested.emit(self.dataset['measurement_signature']),
                                             'merge_objects')
        edit_buttons = (self.merge_button, self.correct_button, self.draw_button, self.add_button,
                        self.batch_edit_button, self.delete_button, self.undo_button)
        for button in edit_buttons:
            edits.addWidget(button)
        edits.addStretch()
        actions = QtWidgets.QScrollArea()
        actions.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        actions.setWidgetResizable(True)
        actions.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        actions.setMinimumWidth(218)
        actions.setMinimumHeight(64)
        actions.setWidget(edit_panel)
        panel.addWidget(actions, 1)
        self.label_button = self._mask_action('Open object labeling', 'open', self.labeling_requested,
                                              'manual_types')
        panel.addWidget(self.label_button)
        splitter.addWidget(inspector)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([750, 250])
        layout.addWidget(splitter, 1)
        self.status = QtWidgets.QLabel()
        self.status.setObjectName('muted')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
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
    def _mask_action(title, icon, callback, help_key, *, compact=None, primary=False, wrap=True):
        button_type = _MaskActionButton if wrap else QtWidgets.QPushButton
        button = button_type(tr(compact or title))
        button.setAccessibleName(tr(title))
        button.setProperty('primary', primary)
        button.setProperty('workflowIcon', icon)
        button.setIcon(tool_icon(button, icon))
        button.clicked.connect(callback)
        return attach_help(button, help_key)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for button in (self.select_all_button, self.clear_button):
            size_action(button, self.width())

    def set_busy(self, busy):
        self._busy = bool(busy)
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
            if tile in (record['id'], Path(record['filename']).stem):
                self.tiles.setCurrentIndex(i); return

    def select_ids(self, identifiers):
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
        same_tile = bool(self.record and old_record and dataset_id == self._preview_dataset_id
                         and self.record['id'] == old_record['id'])
        self._preview_dataset_id = dataset_id
        self._token += 1
        self._pending_ids = self.selected_ids() if same_tile else []
        self._objects = []
        with QtCore.QSignalBlocker(self.list):
            self.list.clear()
        self._selection_changed()
        if not self.dataset or not self.record:
            for viewer in (self.native_view, self.model_view, self.objects_view):
                viewer.clear()
            self.status.setText(tr('Select a tile')); return
        try:
            path, space = resolve_tile_image(self.dataset, self.record); self._native = space == 'native'
            model = tile_artifact_path(self.dataset['path'], self.record, 'filename')
            native_scale = tile_ruler_scale(self.dataset, self.record, space)
            model_scale = tile_ruler_scale(self.dataset, self.record, 'model')
            measurement_scale = (*native_scale[:2], self._measurement_pixel_um) if native_scale else None
            for viewer, filename, caption, scale in (
                (self.native_view, path, tr('Native') if self._native else tr('Model'), native_scale),
                (self.model_view, model, None, model_scale),
                (self.objects_view, path, None, measurement_scale),
            ):
                if str(filename) != viewer.filename or viewer._error:
                    viewer.set_image(filename, caption, ruler_scale=scale, preserve_view=same_tile)
                else:
                    viewer.set_ruler_scale(*(scale or (None,)))
            if not self._current:
                self.status.setText(tr('Recalculate measurements to view exact masks and merge parts.')); return
            tile = Path(self.record['filename']).stem
            if not self._rows_by_tile.get(tile):
                self.status.setText(tr('No measured objects on this tile.')); return
            self.status.setText(tr('Loading object masks…'))
            task = _MasksTask(self._token, self.dataset, tile, self._rows_by_tile[tile])
            task.signals.ready.connect(self._ready); self._tasks[self._token] = task
            image_pool().start(task)
        except (OSError, ValueError) as error:
            for viewer in (self.native_view, self.model_view, self.objects_view):
                viewer.clear()
            self.status.setText(str(error))

    def _ready(self, token, objects, error):
        self._tasks.pop(token, None)
        if token != self._token: return
        self._objects = objects
        self.list.blockSignals(True)
        for obj in objects:
            ident, area = int(obj['row']['Object_ID']), float(obj['row']['Area'])
            item = QtWidgets.QListWidgetItem(f'#{ident} · {area:g} px²')
            item.setData(QtCore.Qt.ItemDataRole.UserRole, ident)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            swatch = QtGui.QPixmap(10,10); swatch.fill(QtGui.QColor(self.PALETTE[ident % len(self.PALETTE)]))
            item.setIcon(QtGui.QIcon(swatch))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.status.setText(error or tr('Select parts on the image or check them in the list.'))
        self.select_ids(self._pending_ids)

    def _selection_changed(self, *_):
        self._update_actions()
        self._draw()

    def _update_actions(self, *_):
        if not hasattr(self,'undo_button'):
            return
        ready = bool(self._current and self._native and self.record and not self._busy
                     and self.objects_view._pixmap_item is not None and not self.objects_view._loading)
        self.draw_button.setEnabled(ready)
        polygon = self.objects_view.polygon
        self.add_button.setEnabled(ready and polygon.closed and len(polygon.points) >= 3)
        count = len(self.selected_ids())
        self.count.setText(tr('Selected parts: {count}', count=count))
        self.merge_button.setEnabled(self._current and self._native and count >= 2 and not self._busy)
        self.correct_button.setEnabled(self._current and self._native and count > 0 and not self._busy)
        self.batch_edit_button.setEnabled(self.correct_button.isEnabled())
        self.select_all_button.setEnabled(self._current and bool(self.list.count()) and not self._busy)
        self.select_all_shortcut.setEnabled(self.select_all_button.isEnabled())
        self.delete_button.setEnabled(self._current and count > 0 and not self._busy)
        self.undo_button.setEnabled(self._current and self._can_undo and not self._busy)

    def _draw_missing(self):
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
        for obj in self._objects:
            ident = int(obj['row']['Object_ID']); mask = obj['mask']
            color = QtGui.QColor('#ffc430' if ident in selected else self.PALETTE[ident % len(self.PALETTE)])
            h,w = mask.shape
            # Raster overlays are bounded by the existing preview resolution.
            import cv2
            dw,dh = max(1,round(w*sx)),max(1,round(h*sy))
            small = cv2.resize(mask.astype(np.uint8),(dw,dh),interpolation=cv2.INTER_NEAREST)
            rgba = np.zeros((dh,dw,4),np.uint8)
            rgba[small > 0] = (color.red(),color.green(),color.blue(),180 if ident in selected else 95)
            if obj.get('manual_added') is not None and obj['manual_added'].any():
                manual = cv2.resize(obj['manual_added'].astype(np.uint8),(dw,dh),interpolation=cv2.INTER_NEAREST)
                rgba[manual > 0] = (245,65,170,210)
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
        if not self._objects: return
        cw,ch = self._coordinates(); iw,ih = self.objects_view.original_size
        x,y = int(x*cw/iw),int(y*ch/ih)
        hits = []
        for obj in self._objects:
            ox,oy = obj['origin']; mx,my = x-ox,y-oy
            if 0 <= my < obj['mask'].shape[0] and 0 <= mx < obj['mask'].shape[1] and obj['mask'][my,mx]:
                hits.append(int(obj['row']['Object_ID']))
        if len(hits) == 1:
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
