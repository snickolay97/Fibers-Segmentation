"""Keep mask review, manual targets and measured features on one tile canvas."""
from pathlib import Path

from .help import attach_help, help_label
from . import fiber_text as fiber_text, roi_text as roi_text  # Register the shared measurement actions.
from .i18n import register_translations, tr
from .mask_workspace import MaskWorkspace
from .qt import QtCore, QtWidgets


_TEXT = {
    'Publish all reviewed objects in this region ({n}) and open Features for the selected mask? Choose No to view existing measurements only.': (
        'Передать в измерения все проверенные объекты этой области ({n}) и открыть признаки выбранной маски? Выберите «Нет», чтобы посмотреть только существующие измерения.',
        'לפרסם למדידות את כל העצמים שנבדקו באזור זה ({n}) ולפתוח את המאפיינים של המסכה שנבחרה? בחרו ״לא״ כדי להציג מדידות קיימות בלבד.'),
    'Check at least one image on the Data page.': (
        'Отметьте хотя бы один снимок в разделе «Данные».', 'סמנו לפחות תמונה אחת בדף הנתונים.'),
    'Data': ('Данные', 'נתונים'),
    'Objects': ('Объекты', 'עצמים'),
    'Models': ('Модели', 'מודלים'),
    'Masks': ('Маски', 'מסכות'),
    'Classes': ('Классы', 'מחלקות'),
    'Features': ('Признаки', 'מאפיינים'),
    'Gallery': ('Галерея', 'גלריה'),
    'Object class': ('Класс объекта', 'מחלקת העצם'),
    'Object workspace': ('Работа с объектами', 'סביבת עבודה לעצמים'),
    'Tiles reviewed': ('Тайлы проверены', 'האריחים נבדקו'),
    'Model grid': ('Сетка модели', 'רשת המודל'),
    'Source scale': ('Исходный масштаб', 'קנה מידה מקורי'),
    'Valid pixels': ('Допустимые пиксели', 'פיקסלים תקפים'),
    'Mask editor…': ('Редактор масок…', 'עורך המסכות…'),
    'Manual drawing and SAM on the selected image': (
        'Ручная разметка и SAM на выбранном снимке', 'ציור ידני ו־SAM בתמונה שנבחרה'),
    'Manual drawing and SAM on the active tile': (
        'Ручная разметка и SAM на активном тайле', 'ציור ידני ו־SAM באריח הפעיל'),
    'Search settings': ('Настройки поиска', 'הגדרות חיפוש'),
    'Find and measure objects': ('Найти и измерить объекты', 'חיפוש ומדידת עצמים'),
    'Find and measure again': ('Найти и измерить заново', 'חיפוש ומדידה מחדש'),
    'Recalculate all {count} active tiles? A new measurement version will be created. '
    'Earlier mask edits and manual classes will stay in the previous version.': (
        'Пересчитать все активные тайлы ({count})? Будет создана новая версия измерений. '
        'Правки масок и ручные классы останутся в предыдущей версии.',
        'לחשב מחדש את כל האריחים הפעילים ({count})? תיווצר גרסת מדידות חדשה. '
        'עריכות המסכות והמחלקות הידניות יישארו בגרסה הקודמת.'),
    'All active tiles · local threshold within saved polygons or automatically detected regions.': (
        'Все активные тайлы · локальный порог внутри сохранённых полигонов или автоматически найденных областей.',
        'כל האריחים הפעילים · סף מקומי בתוך מצולעים שמורים או אזורים שזוהו אוטומטית.'),
    'Active tiles: {n}': ('Активных тайлов: {n}', 'אריחים פעילים: {n}'),
    'Objects: {n}': ('Объектов: {n}', 'עצמים: {n}'),
    'Class predictions…': ('Прогноз классов…', 'חיזוי מחלקות…'),
    'Pixel class map…': ('Карта классов пикселей…', 'מפת מחלקות פיקסלים…'),
    'Experimental pixel layer. It does not create measured objects.': (
        'Экспериментальный слой пикселей. Измеренные объекты не создаются.',
        'שכבת פיקסלים ניסיונית. לא נוצרים עצמים מדודים.'),
    'Object classifiers': ('Классификаторы объектов', 'מסווגי עצמים'),
    'Open object': ('Открыть объект', 'פתיחת עצם'),
    'Object on this tile': ('Объект на тайле', 'עצם באריח'),
    'Select a mask on the tile': ('Выберите маску на тайле', 'בחרו מסכה באריח'),
    'No measured masks on this tile': ('Нет измеренных масок на тайле', 'אין מסכות מדודות באריח'),
    'All on tile': ('Все на тайле', 'הכול באריח'),
    'Selection: {n}': ('Выбрано: {n}', 'נבחרו: {n}'),
    'Object #{id}': ('Объект № {id}', 'עצם מס׳ {id}'),
    'Object #{id} · class saved': ('Объект № {id} · класс сохранён', 'עצם מס׳ {id} · המחלקה נשמרה'),
    'Select the object again in the current measurement.': (
        'Повторно выберите объект в текущей версии измерений.', 'בחרו שוב את העצם בגרסת המדידות הנוכחית.'),
    'Manual class': ('Ручной класс', 'מחלקה ידנית'),
    'Source area, px²': ('Площадь, исх. px²', 'שטח מקור, px²'),
    'Area, µm²': ('Площадь, мкм²', 'שטח, µm²'),
    'Ellipse axis ratio': ('Отношение осей эллипса', 'יחס צירי האליפסה'),
    'Solidity': ('Доля площади оболочки', 'יחס שטח למעטפת קמורה'),
    'Euler number': ('Число Эйлера', 'מספר אוילר'),
    'Endpoints': ('Концевые точки', 'נקודות קצה'),
    'Branch pixels': ('Пиксели ветвления', 'פיקסלים של הסתעפות'),
    'Select an object to view its measured features.': (
        'Выберите объект для просмотра измеренных признаков.', 'בחרו עצם להצגת המאפיינים שנמדדו.'),
    'Class decisions on predictions are separate from manual labels.': (
        'Проверка прогнозов хранится отдельно от ручных классов.', 'בדיקת חיזויים נשמרת בנפרד מסימון ידני.'),
}
register_translations({key: pair[0] for key, pair in _TEXT.items()},
                      hebrew={key: pair[1] for key, pair in _TEXT.items()})

MASKS, CLASSES, FEATURES, GALLERY = range(4)
OBJECTS, RESULTS, MODELS = 3, 4, 5


def row_key(row):
    if not row or not row.get('Tile_Name'):
        return None
    try:
        return str(row['Tile_Name']), int(row['Object_ID'])
    except (KeyError, TypeError, ValueError):
        return None


class FeaturePanel(QtWidgets.QWidget):
    """Read the existing row without recomputing predictors or inferring units."""

    FIELDS = (('Area', 'Source area, px²'), ('Area_um2', 'Area, µm²'),
              ('Aspect_Ratio', 'Ellipse axis ratio'), ('Solidity', 'Solidity'),
              ('Euler_Number', 'Euler number'), ('Endpoints', 'Endpoints'),
              ('Branch_Points', 'Branch pixels'))

    def __init__(self):
        super().__init__()
        self.setProperty('helpKey', 'object_features')
        layout = QtWidgets.QVBoxLayout(self)
        self.title = QtWidgets.QLabel()
        self.title.setObjectName('sectionTitle')
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.form = QtWidgets.QFormLayout()
        self.form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        self.values = {}
        for key, label in self.FIELDS:
            value = QtWidgets.QLabel()
            value.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
            value.setToolTip(key)
            self.form.addRow(tr(label), value)
            self.values[key] = value
        layout.addLayout(self.form)
        self.length = QtWidgets.QLabel()
        self.length.setWordWrap(True)
        self.length.setObjectName('sectionTitle')
        self.length.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(attach_help(self.length, 'fiber_analysis'))
        self.width_label = QtWidgets.QLabel()
        self.width_label.setWordWrap(True)
        self.width_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(attach_help(self.width_label, 'fiber_analysis'))
        self.width_label.setToolTip(tr('Fiber AR = length / mean width. Check that the axis spans one complete fiber.'))
        self.delay = QtCore.QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.start_dimensions)
        self._generation = 0
        self._task = self._request = None
        self.measure_button = QtWidgets.QPushButton(tr('Measure selected…'))
        layout.addWidget(attach_help(self.measure_button, 'mask_measurements'))
        self.regions_button = QtWidgets.QPushButton(tr('Regions…'))
        layout.addWidget(attach_help(self.regions_button, 'roi_manager'))
        self.fiber_button = QtWidgets.QPushButton(tr('Fiber…'))
        layout.addWidget(attach_help(self.fiber_button, 'fiber_analysis'))
        layout.addStretch()
        self.set_row(None)

    def request_dimensions(self, project, dataset_id, key):
        self._generation += 1
        self.width_label.clear()
        self.width_label.hide()
        self._request = (project, dataset_id, key)
        self.length.setText(tr('Fiber length (2D)') + ' …')
        self.length.show()
        self.delay.start(300)

    def start_dimensions(self):
        from copy import deepcopy
        from .fiber_reports import object_dimensions
        from .training_editor import _RegionTask
        if self._task is not None or not self._request:
            return
        project, dataset_id, key = self._request
        snapshot = deepcopy(project)
        self._task = _RegionTask(self._generation, lambda: object_dimensions(snapshot, dataset_id, key))
        self._task.signals.done.connect(self._dimensions_ready)
        QtCore.QThreadPool.globalInstance().start(self._task)

    def _dimensions_ready(self, token, result, error):
        self._task = None
        if token != self._generation:
            if self._request and not self.delay.isActive():
                self.start_dimensions()
            return
        if not result:
            self.length.setText(tr('Length unavailable · Open Fiber… for details' if error
                                   else 'Check the axis in Fiber…'))
            return
        state, summary, preview = result
        self.length.setText(fiber_text.length_text(state, summary['length_px'], summary['length_um']))
        self.width_label.setText(fiber_text.width_text(summary, preview and state == 'Confirmed axis'))
        self.width_label.show()

    def set_row(self, row):
        self.delay.stop()
        self._generation += 1
        self._request = None
        self.length.clear()
        self.length.hide()
        self.width_label.clear()
        self.width_label.hide()
        self.measure_button.setEnabled(bool(row))
        self.regions_button.setEnabled(bool(row))
        self.fiber_button.setEnabled(bool(row))
        self.title.setText(tr('Object #{id}', id=row['Object_ID']) if row else
                           tr('Select an object to view its measured features.'))
        for key, label in self.values.items():
            text = str(row.get(key, '') if row else '')
            try:
                value = f'{float(text):.6g}' if '.' in text else text
            except ValueError:
                value = text
            label.setText(value)
            label.setToolTip(f'{key} = {text}')
            self.form.setRowVisible(label, bool(text))


class ObjectWorkspace(QtWidgets.QWidget):
    """A single tile selection is bound to a dataset and measurement revision."""

    def __init__(self, window, canvas, gallery):
        super().__init__()
        self.host, self.review = window, window.segmentation_review
        self.canvas, self.gallery = canvas, gallery
        self.mode = MASKS
        self.target = None
        self.queue = []
        self.available = {}
        self.pending = None
        self.modes = QtWidgets.QTabBar()
        self.modes.setDocumentMode(True)
        self.modes.setUsesScrollButtons(False)
        self.modes.setExpanding(False)
        self.modes.setObjectName('objectModes')
        self.modes.setAccessibleName(tr('Object workspace'))
        for title in ('Masks', 'Classes', 'Features', 'Gallery'):
            self.modes.addTab(tr(title))
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(canvas)
        self.stack.addWidget(gallery)
        self.masks = MaskWorkspace(self)
        self.stack.addWidget(self.masks)
        self.stack.setCurrentWidget(self.masks)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.tools = tools = QtWidgets.QHBoxLayout()
        tools.addWidget(self.modes)
        tools.addWidget(help_label('object_workspace'))
        tools.addStretch()
        self.search_dock = window._workspaces['segmentation'].panels['settings']
        self._restore_search = False
        self.settings = window.search_settings_button
        tools.addWidget(self.masks.controls)
        self.predictions = window._button(tr('Class predictions…'), window.open_prediction_review)
        tools.addWidget(attach_help(self.predictions, 'object_prediction_review'))
        self.predictions.setToolTip(tr('Class decisions on predictions are separate from manual labels.'))
        self.predictions.hide()
        self.features_help = help_label('object_features')
        self.features_help.hide()
        tools.addWidget(self.features_help)
        layout.addLayout(tools)
        layout.addWidget(self.stack, 1)
        self.class_area = QtWidgets.QWidget()
        self.class_layout = QtWidgets.QVBoxLayout(self.class_area)
        self.class_layout.setContentsMargins(4, 0, 0, 0)
        self.features = FeaturePanel()
        self.features.regions_button.clicked.connect(self._regions)
        self.features.fiber_button.clicked.connect(self._fiber)
        self.features.fiber_button.clicked.connect(self._show_target)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.features)
        self.review.install_object_panels(self.class_area, scroll)
        self.strip = QtWidgets.QWidget()
        line = QtWidgets.QHBoxLayout(self.strip)
        line.setContentsMargins(0, 0, 0, 0)
        self.count = QtWidgets.QLabel()
        line.addWidget(self.count)
        self.choose = QtWidgets.QComboBox()
        self.choose.setAccessibleName(tr('Object on this tile'))
        self.choose.setMinimumContentsLength(16)
        self.choose.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.choose.setPlaceholderText(tr('Select a mask on the tile'))
        line.addWidget(self.choose, 1)
        self.all_tiles = QtWidgets.QPushButton(tr('All on tile'))
        self.all_tiles.clicked.connect(self._release_queue)
        line.addWidget(self.all_tiles)
        self.revision = QtWidgets.QLabel()
        self.revision.setObjectName('muted')
        self.revision.setMaximumWidth(180)
        line.addWidget(self.revision)
        window.measurement_bar.addWidget(self.strip)
        self.modes.currentChanged.connect(self._switch)
        self.choose.activated.connect(self._choose_index)
        self.review.labeling_requested.connect(self._label_selection)
        self.review.object_picked.connect(self.pick)
        self.review.tile_changing.connect(self._invalidate)
        self.review.masks_ready.connect(self._loaded)
        self.review.objects_view.loaded.connect(self._image_loaded)

    def _identity(self):
        data = self.host.selected_dataset()
        copy = self.review.dataset
        if (not data or not copy or not self.review.record or not self.review._current
                or not self.host.results_table.source_path or data.get('results_current') is False):
            return None
        identity = data['id'], data.get('measurement_signature')
        if identity != (copy['id'], copy.get('measurement_signature')) or not identity[1]:
            return None
        return (*identity, Path(self.review.record['filename']).stem)

    def _invalidate(self):
        self.available.clear()
        self.queue.clear()
        self.target = self.pending = None
        self.features.set_row(None)
        self.choose.clear()
        self.count.clear()
        self.revision.clear()
        self.all_tiles.hide()
        if self.mode == CLASSES:
            self.host.classifier.set_object(None)

    def _image_loaded(self, *_):
        if self.mode in (CLASSES, FEATURES) and self.available:
            self._show_target()

    def _loaded(self):
        if self is not self.host.objects_page:
            return
        context = self._identity()
        if not context:
            return
        self.available = {int(item['row']['Object_ID']): item['row'] for item in self.review._objects
                          if item['row']['Tile_Name'] == context[2]}
        self.revision.setText(Path(self.host.selected_dataset()['results_dir']).name)
        self.revision.setToolTip(self.host.scope_label.text())
        self.queue = [ident for ident in self.queue if ident in self.available]
        self._populate()
        if self.mode in (CLASSES, FEATURES):
            desired, self.pending = self.pending, None
            ids = self.review.selected_ids()
            ident = desired[-1] if desired and desired[:-1] == context else ids[0] if ids else None
            if ident in self.available:
                self.pick(context[2], ident)
            else:
                self._show_target()

    def _populate(self):
        self.choose.clear()
        for ident in self.queue or self.available:
            self.choose.addItem(tr('Object #{id}', id=ident), ident)
        self.choose.setCurrentIndex(-1)
        self.choose.setPlaceholderText(tr('Select a mask on the tile' if self.available else
                                          'No measured masks on this tile'))
        self.all_tiles.setVisible(bool(self.queue))
        self.count.setText(tr('Selection: {n}', n=len(self.queue)) if self.queue else
                           tr('Objects: {n}', n=len(self.available)))

    def _release_queue(self):
        self.queue.clear()
        self._populate()
        self._show_target()

    def _choose_index(self, index):
        context = self._identity()
        if context and index >= 0:
            self.pick(context[2], self.choose.itemData(index))

    def _label_selection(self):
        self.modes.setCurrentIndex(CLASSES if self.review.selected_ids() else GALLERY)

    def _fiber(self):
        from .fiber_dialog import open_fiber
        key = row_key(self.current_row())
        host = self.host
        dataset = host.selected_dataset()
        if (key and dataset and host.results_table.source_path and len(self.queue) <= 1
                and not host._busy and not getattr(host, '_archiving', False)):
            open_fiber(host, host.project, dataset['id'], key)

    def _regions(self):
        from .roi_manager import open_regions
        key = row_key(self.current_row())
        if key and self.host.results_table.source_path:
            tile, ident = key
            open_regions(self.host, keys=[(tile, i) for i in self.queue or [ident]])

    def current_row(self):
        """Refuse stale, hidden or ambiguous targets before a write."""
        if not self.target or self._identity() != self.target[:-1]:
            return None
        ident = self.target[-1]
        view = self.review.objects_view
        if (ident not in self.available or self.review.selected_ids() != [ident] or
                view._loading or view._error or view._pixmap_item is None):
            return None
        return self.available[ident]

    def pick(self, tile, ident):
        context = self._identity()
        if context and context[2] == tile and ident in self.available:
            if self.queue and ident not in self.queue:
                self.queue.clear()
                self._populate()
            self.target = (*context, ident)
            self.review.select_ids([ident])
        else:
            self.target = None
        self._show_target()

    def _show_target(self):
        row = self.current_row()
        self.features.set_row(row)
        if row and self.mode == FEATURES:
            self.features.request_dimensions(self.host.project, self.host.selected_dataset()['id'], row_key(row))
        self.features.fiber_button.setEnabled(bool(row) and len(self.queue) <= 1)
        self.choose.setCurrentIndex(self.choose.findData(int(row['Object_ID'])) if row else -1)
        if self.mode == CLASSES:
            self.host.classifier.set_object(row)
        if row:
            # Hidden list filters must never redirect the active canvas target.
            with QtCore.QSignalBlocker(self.host.results_table), QtCore.QSignalBlocker(self.host.object_gallery):
                self.host.results_table.select_object(*row_key(row))
                self.host.object_gallery.select_object(*row_key(row))

    def navigate(self, direction):
        ids = list(self.queue or self.available)
        context = self._identity()
        if not context or not ids:
            return
        current = self.target[-1] if self.target else None
        index = ids.index(current) if current in ids else -1
        if direction == 'unlabeled':
            remaining = ids[index+1:] + ids[:index+1]
            ident = next((i for i in remaining if not self.available[i].get('Manual_Class')), None)
            if ident is None:
                self.host.statusBar().showMessage(tr('No unclassified objects match the current filters'), 8000)
                return
        else:
            ident = ids[max(0, min(len(ids)-1, index + (-1 if direction == 'previous' else 1)))]
        self.pick(context[2], ident)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.masks.fit_controls(event.size().width())

    def show_surface(self):
        self.masks.controls.setVisible(self.mode == MASKS)
        if self.mode == GALLERY:
            self.stack.setCurrentWidget(self.gallery)
        elif self.mode == MASKS and self.masks.mode != 'auto':
            self.stack.setCurrentWidget(self.masks)
            self.masks.schedule()
        else:
            self.stack.setCurrentWidget(self.canvas)
        if self.host.sidebar.currentRow() == OBJECTS:
            self.host._change_page(OBJECTS)

    def _switch(self, mode):
        host, review, previous = self.host, self.review, self.mode
        editor = self.masks.editor
        if previous == MASKS and mode == FEATURES and editor and editor.session and not host._busy:
            from .training_publication import measurement_ready
            session = editor.session
            obj = session.objects.get(session.selected_id)
            if obj and measurement_ready(obj):
                buttons = QtWidgets.QMessageBox.StandardButton
                choice = QtWidgets.QMessageBox.question(
                    self, tr('Features'),
                    tr('Publish all reviewed objects in this region ({n}) and open Features for the selected mask? Choose No to view existing measurements only.',
                       n=editor._publication_state()[0]),
                    buttons.Yes | buttons.No | buttons.Cancel, buttons.Cancel)
                if choice != buttons.No:
                    with QtCore.QSignalBlocker(self.modes):
                        self.modes.setCurrentIndex(previous)
                    if choice == buttons.Yes:
                        editor.publish_annotations(open_features=True)
                    return
        if previous == MASKS and mode != MASKS and not self.masks.leave():
            with QtCore.QSignalBlocker(self.modes):
                self.modes.setCurrentIndex(previous)
            return
        ids = review.selected_ids()
        key = row_key(host.results_table.selected_row()) if previous == GALLERY else None
        if previous == MASKS and mode in (CLASSES, FEATURES):
            self.queue = list(ids) if len(ids) > 1 else []
            self._populate()
        self.mode = mode
        host.measurement_bar.setCurrentIndex(int(mode in (CLASSES, FEATURES)))
        self.count.setToolTip(host.scope_label.text())
        self.predictions.setVisible(mode in (CLASSES, GALLERY))
        self.features_help.setVisible(mode == FEATURES)
        if mode == CLASSES or previous == CLASSES:
            compact = mode == CLASSES
            layout = self.class_layout if compact else host.gallery_class_layout
            layout.insertWidget(0, host.classifier_scroll, 1)
            host.classifier_scroll.show()
            host.classifier.set_compact_mode(compact)
            host.classifier.set_shortcut_scope(self.canvas if compact else self.gallery)
        if mode == GALLERY:
            if ids and review.record:
                host._restore_labeling_review(dict(
                    tile_name=Path(review.record['filename']).stem, object_id=ids[0],
                    table=dict(search=host.results_table.search.text(),
                               class_filter=host.results_table.class_filter.currentData()),
                    gallery=host.object_gallery.capture_review_state(),
                    review_tab=host.review_tabs.currentIndex()))
            else:
                host._review_mode_changed(host.review_tabs.currentIndex())
        else:
            review.set_object_mode(mode)
            if mode in (CLASSES, FEATURES) and review.tabs.currentWidget() not in (
                    review._objects_page, review.comparison):
                review.tabs.setCurrentWidget(review._objects_page)
            if key:
                self.show_key(*key)
            elif mode in (CLASSES, FEATURES):
                context = self._identity()
                if context and ids:
                    self.pick(context[2], ids[0])
                elif previous == MASKS and context and self.available:
                    self.pick(context[2], next(iter(self.available)))
                else:
                    self._show_target()
            elif previous in (CLASSES, FEATURES) and self.queue:
                review.select_ids(self.queue)
        self.show_surface()

    def update_search_visibility(self):
        """Suspend the search controls while the shared canvas shows an inspector."""
        if self.mode in (CLASSES, FEATURES) and not self.search_dock.isHidden():
            self._restore_search = True
            self.search_dock.hide()
        elif self.mode == MASKS and self._restore_search:
            self._restore_search = False
            self.search_dock.show()

    def show_key(self, tile, ident):
        """Defer cross-tile selection until the matching mask read completes."""
        self.review.select_tile(tile)
        context = self._identity()
        if not context or context[2] != tile:
            self.target = None
            self._show_target()
            return
        self.queue.clear()
        self._populate()
        if ident in self.available:
            self.pick(tile, ident)
        else:
            self.pending = (*context, ident)
            self.target = None
            self.review.select_ids([ident])
            self._show_target()

    def open_result(self, *_):
        host = self.host
        row = host.analytics.table.selected_row()
        key = row_key(row)
        if key and host.results_table.source_path and not host._busy:
            host.sidebar.setCurrentRow(OBJECTS)
            self.modes.setCurrentIndex(FEATURES)
            self.show_key(*key)
