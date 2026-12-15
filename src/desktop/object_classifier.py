"""Manual classes for already detected objects, independent of segmentation."""
import weakref

from .qt import QtCore, QtGui, QtWidgets, Signal
from .i18n import tr, get_language, register_translations
from .help import attach_help, help_label
from .object_labels import CANONICAL_MANUAL_CLASSES, object_key


_CLASS_TEXT = {
    'More class controls': ('Дополнительные действия', 'פעולות סיווג נוספות'),
    'Open next after assigning': ('После выбора открыть следующий', 'פתיחת העצם הבא לאחר שיוך'),
    'Class buttons and keys 1–6 save immediately. Turn this off to stay on the same object.': (
        'Кнопки классов и клавиши 1–6 сразу сохраняют класс. Снимите флажок, чтобы остаться на том же объекте.',
        'לחצני המחלקות והמקשים 1–6 שומרים מיד. הסירו את הסימון כדי להישאר באותו עצם.'),
    '1–6 assign a class · ←/→ move between objects': (
        '1–6 назначают класс · ←/→ смена объекта', '1–6 לשיוך מחלקה · ←/→ למעבר בין עצמים'),
    '{number}: {name}. Assign this class and open the next object.': (
        '{number}: {name}. Присвоить класс и открыть следующий объект.',
        '{number}: {name}. שיוך מחלקה זו ופתיחת העצם הבא.'),
    '{number}: {name}. Assign this class and stay on this object.': (
        '{number}: {name}. Присвоить класс и остаться на этом объекте.',
        '{number}: {name}. שיוך מחלקה זו והישארות באותו עצם.'),
    'Queue for class prediction': ('В очередь прогноза класса', 'הוספה לתור חיזוי מחלקה'),
    'Save the selection without running the model or assigning a manual class.': (
        'Сохранить выбор без запуска модели и назначения ручного класса.',
        'שמירת הבחירה ללא הפעלת המודל או שיוך ידני של מחלקה.'),
    'Next unclassified (U)': ('Следующий без класса (U)', 'הבא ללא סיווג (U)'),
    'Select an object to assign a class': ('Выберите объект для назначения класса', 'בחרו עצם לשיוך מחלקה'),
}
register_translations({key: value[0] for key, value in _CLASS_TEXT.items()},
                      hebrew={key: value[1] for key, value in _CLASS_TEXT.items()})


class ObjectClassifier(QtWidgets.QWidget):
    apply_class = Signal(object, bool)
    navigate = Signal(str)
    export_requested = Signal()
    snapshot_export_requested = Signal()
    review_selection_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.language = get_language()
        self._row = None
        self._saved_class = None
        self._review_keys, self._review_available = set(), True
        self._current = True
        self._compact = False
        self._assigned, self._total = 0, 0
        self._shortcut_scope = self
        self._shortcuts = []
        self._disposed = False
        self._shortcut_refresh_pending = False
        self.title = QtWidgets.QLabel()
        self.title.setObjectName('sectionTitle')
        self.object_label = QtWidgets.QLabel()
        self.object_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.object_label.setWordWrap(True)
        self.object_label.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName('muted')
        self.class_label = QtWidgets.QLabel()
        self.class_buttons = {}
        self.class_grid = QtWidgets.QGridLayout()
        self.class_grid.setSpacing(6)
        self._class_columns = None
        for definition in CANONICAL_MANUAL_CLASSES:
            button = QtWidgets.QPushButton()
            button.setObjectName('classButton_' + definition['key'])
            button.setMinimumHeight(48)
            button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
            button.setStyleSheet('QPushButton { padding: 4px; } '
                                 'QPushButton[assigned="true"] { border: 2px solid #20a585; font-weight: bold; }')
            button.clicked.connect(lambda _checked=False, key=definition['key']: self._quick_assign(key))
            self.class_buttons[definition['key']] = button
        self.shortcut_hint = QtWidgets.QLabel()
        self.shortcut_hint.setObjectName('muted')
        self.shortcut_hint.setWordWrap(True)
        self.auto_advance = QtWidgets.QCheckBox()
        self.auto_advance.setChecked(True)
        self.auto_advance.toggled.connect(self._update_quick_hints)
        attach_help(self.auto_advance, 'manual_navigation')
        self.advanced_toggle = QtWidgets.QToolButton()
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_toggle.setArrowType(QtCore.Qt.ArrowType.RightArrow)
        self.advanced_controls = QtWidgets.QWidget()
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        self.class_combo = QtWidgets.QComboBox()
        self.class_combo.setObjectName('manualClassCombo')
        self.class_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.class_combo.setMinimumContentsLength(6)
        self.class_label.setBuddy(self.class_combo)
        attach_help(self.class_combo, 'manual_class')
        self.save_button = QtWidgets.QPushButton()
        self.save_button.setObjectName('saveManualClass')
        self.save_button.setProperty('buttonRole', 'save')
        self.save_next_button = QtWidgets.QPushButton()
        self.save_next_button.setObjectName('saveManualClassNext')
        self.save_next_button.setProperty('buttonRole', 'save')
        self.save_next_button.setProperty('primary', True)
        self.save_button.clicked.connect(lambda: self._apply(False))
        self.save_next_button.clicked.connect(lambda: self._apply(True))
        attach_help(self.save_button, 'manual_class')
        attach_help(self.save_next_button, 'manual_navigation')
        self.previous_button = QtWidgets.QPushButton()
        self.next_button = QtWidgets.QPushButton()
        for button, icon in ((self.previous_button, QtWidgets.QStyle.StandardPixmap.SP_ArrowLeft),
                             (self.next_button, QtWidgets.QStyle.StandardPixmap.SP_ArrowRight)):
            # The desktop scales global padding; a fixed 40 px width clips
            # the entire contents at large UI scales. Let the style size icons.
            button.setIcon(self.style().standardIcon(icon))
        self.unlabeled_button = QtWidgets.QPushButton()
        for button, direction in ((self.previous_button, 'previous'),
                                  (self.next_button, 'next'),
                                  (self.unlabeled_button, 'unlabeled')):
            button.clicked.connect(lambda _checked=False, value=direction: self._navigate(value))
            button.setStyleSheet('QPushButton { padding: 5px; }')
            attach_help(button, 'manual_navigation')
        self.progress_label = QtWidgets.QLabel()
        self.progress_label.setWordWrap(True)
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setStyleSheet('QProgressBar { min-height: 8px; max-height: 8px; }')
        self.progress_bar.setTextVisible(False)
        self.export_button = QtWidgets.QPushButton()
        self.export_button.setObjectName('exportTrainingCsv')
        self.export_button.setProperty('buttonRole', 'save')
        self.export_button.clicked.connect(lambda _checked=False: self.export_requested.emit())
        attach_help(self.export_button, 'manual_export')
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.title)
        layout.addWidget(self.object_label)
        layout.addLayout(self.class_grid)
        layout.addWidget(self.auto_advance)
        layout.addWidget(self.shortcut_hint)
        advanced_layout = QtWidgets.QVBoxLayout(self.advanced_controls)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        form = QtWidgets.QHBoxLayout()
        form.addWidget(self.class_label)
        form.addWidget(self.class_combo, 1)
        form.addWidget(help_label('manual_class'))
        advanced_layout.addLayout(form)
        advanced_layout.addWidget(self.save_button)
        advanced_layout.addWidget(self.save_next_button)
        self.snapshot_export_button = QtWidgets.QPushButton(self._text('Export label snapshot (JSON)…'))
        self.snapshot_export_button.setProperty('buttonRole', 'save')
        self.snapshot_export_button.clicked.connect(lambda _checked=False: self.snapshot_export_requested.emit())
        attach_help(self.snapshot_export_button, 'manual_export')
        advanced_layout.addWidget(self.snapshot_export_button)
        self.advanced_controls.hide()
        navigation = QtWidgets.QHBoxLayout()
        navigation.addWidget(self.previous_button)
        navigation.addWidget(self.next_button)
        navigation.addWidget(self.unlabeled_button, 1)
        layout.addLayout(navigation)
        self.review_checkbox = QtWidgets.QCheckBox()
        self.review_checkbox.clicked.connect(self.review_selection_changed.emit)
        attach_help(self.review_checkbox, 'object_prediction_review')
        review_line = QtWidgets.QHBoxLayout()
        review_line.addWidget(self.review_checkbox)
        review_line.addWidget(help_label('object_prediction_review'))
        review_line.addStretch()
        layout.addLayout(review_line)
        layout.addWidget(self.progress_label)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.advanced_toggle)
        layout.addWidget(self.advanced_controls)
        layout.addWidget(self.status_label)
        layout.addWidget(self.export_button)
        layout.addStretch(1)
        for definition in CANONICAL_MANUAL_CLASSES:
            self._add_shortcut(str(definition['id']+1), 'class',
                               lambda key=definition['key']: self._quick_assign(key))
        for key, direction in (('Left', 'previous'), ('Right', 'next'), ('U', 'unlabeled')):
            self._add_shortcut(key, 'navigate', lambda value=direction: self._navigate(value))
        application = QtWidgets.QApplication.instance()
        reference = weakref.ref(self)
        def focus_handler(old, new):
            widget = reference()
            if widget is None:
                return
            try:
                widget.objectName()  # Check that its C++ widget still exists.
                widget._focus_changed(old, new)
            except RuntimeError:
                try:
                    application.focusChanged.disconnect(focus_handler)
                except (RuntimeError, TypeError):
                    pass
        def deferred_update():
            widget = reference()
            if widget is not None:
                try:
                    widget.objectName()
                    widget._shortcut_refresh_pending = False
                    widget._update_shortcuts()
                except RuntimeError:
                    pass
        def disconnect_focus(_object=None):
            try:
                application.focusChanged.disconnect(focus_handler)
            except (RuntimeError, TypeError):
                pass
        self._focus_handler, self._deferred_update = focus_handler, deferred_update
        application.focusChanged.connect(focus_handler)
        self.destroyed.connect(disconnect_focus)
        self.retranslate(self.language)
        self.set_object(None)

    def _text(self, text, **values):
        return tr(text, language=self.language, **values)

    def retranslate(self, language=None):
        self.language = language or get_language()
        chosen = self.class_combo.currentData()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItem(self._text('Unclassified'), None)
        for definition in CANONICAL_MANUAL_CLASSES:
            self.class_combo.addItem(self._text(definition['label_en']), definition['key'])
            self.class_combo.setItemData(self.class_combo.count()-1, definition['id'],
                                         QtCore.Qt.ItemDataRole.UserRole+1)
        index = self.class_combo.findData(chosen)
        self.class_combo.setCurrentIndex(max(0, index))
        self.class_combo.blockSignals(False)
        self.title.setText(self._text('Manual object classes'))
        self.shortcut_hint.setText(self._text('1–6 assign a class · ←/→ move between objects'))
        self.auto_advance.setText(self._text('Open next after assigning'))
        self.auto_advance.setToolTip(self._text('Class buttons and keys 1–6 save immediately. Turn this off to stay on the same object.'))
        self.advanced_toggle.setText(self._text('More class controls'))
        self._arrange_classes()
        self._update_quick_hints()
        self.class_label.setText(self._text('Class'))
        self.save_button.setText(self._text('Save class'))
        self.save_next_button.setText(self._text('Save and next'))
        self.previous_button.setText('')
        self.next_button.setText('')
        self.review_checkbox.setText(self._text('Queue for class prediction'))
        self.review_checkbox.setToolTip(self._text('Save the selection without running the model or assigning a manual class.'))
        self.unlabeled_button.setText(self._text('Next unclassified (U)'))
        for button,text in ((self.previous_button,'Previous'),(self.next_button,'Next'),
                            (self.unlabeled_button,'Next unclassified (U)')):
            button.setToolTip(self._text(text))
            button.setAccessibleName(self._text(text))
        self.export_button.setText(self._text('Export training CSV / Excel'))
        self.snapshot_export_button.setText(self._text('Export label snapshot (JSON)…'))
        self.set_progress(self._assigned, self._total)
        self._update_state()

    def _update_quick_hints(self):
        template = ('{number}: {name}. Assign this class and open the next object.' if self.auto_advance.isChecked()
                    else '{number}: {name}. Assign this class and stay on this object.')
        for definition in CANONICAL_MANUAL_CLASSES:
            button = self.class_buttons[definition['key']]
            name = self._text(definition['label_en'])
            button.setToolTip(self._text(template, number=definition['id'] + 1, name=name))
            button.setAccessibleName(name)

    def set_compact_mode(self, enabled):
        """Use a two-column inspector alongside the shared tile canvas."""
        if self._compact == bool(enabled):
            return
        self._compact = bool(enabled)
        self.shortcut_hint.setVisible(not self._compact)
        self.class_grid.setSpacing(4 if self._compact else 6)
        self._arrange_classes()

    def set_object(self, row, currentlabel=None):
        self._row = dict(row) if row is not None else None
        label = currentlabel or self._row or {}
        key = label.get('Manual_Class') or label.get('class_key')
        self._saved_class = key
        index = self.class_combo.findData(key)
        self.class_combo.setCurrentIndex(max(0, index))
        self._update_state()

    def set_progress(self, assigned, total):
        self._total = max(0, int(total))
        self._assigned = max(0, min(int(assigned), self._total))
        self.progress_label.setText(self._text('{assigned} / {total} objects classified',
                                               assigned=self._assigned, total=self._total))
        self.progress_bar.setRange(0, max(1, self._total))
        self.progress_bar.setValue(self._assigned)
        self._update_state()

    def set_review_selection(self, keys, *, available=True):
        self._review_keys, self._review_available = set(keys), bool(available)
        self._update_state()

    def set_enabled_current(self, current):
        self._current = bool(current)
        self._update_state()

    def _update_state(self):
        # Stale measurements may still be browsable. The current flag gates
        # every labeling control and shortcut before it can emit a mutation.
        enabled = self._current and self._row is not None
        review_key = object_key(self._row['Tile_Name'], self._row['Object_ID']) if self._row else None
        self.review_checkbox.setChecked(review_key in self._review_keys)
        self.review_checkbox.setEnabled(enabled and not self._saved_class and self._review_available)
        for widget in (self.class_combo, self.save_button, self.save_next_button):
            widget.setEnabled(enabled)
        for key, button in self.class_buttons.items():
            button.setEnabled(enabled)
            assigned = key == self._saved_class
            if button.property('assigned') != assigned:
                button.setProperty('assigned', assigned)
                button.style().unpolish(button)
                button.style().polish(button)
                button.update()
        for button in (self.previous_button, self.next_button, self.unlabeled_button):
            button.setEnabled(self._current and self._total > 0)
        self.export_button.setEnabled(self._current and self._assigned > 0)
        self.snapshot_export_button.setEnabled(self._current)
        self._update_identity()
        if not self._current:
            self.status_label.setText(self._text('Recalculate current results before assigning classes'))
            self.status_label.show()
        else:
            self.status_label.setText(self._text('Manual classes are saved separately from segmentation labels'))
            self.status_label.hide()
        self._update_shortcuts()

    def _update_identity(self):
        if self._row is None:
            self.object_label.setText(self._text('Select an object to assign a class'))
            self.object_label.setToolTip('')
            self.object_label.setAccessibleName('')
            return
        tile = str(self._row['Tile_Name'])
        ident = self._row['Object_ID']
        index = self.class_combo.findData(self._saved_class)
        name = self.class_combo.itemText(max(0, index))
        # Keep the object number visible even for long, unbroken tile names.
        metrics = self.object_label.fontMetrics()
        short_tile = metrics.elidedText(tile, QtCore.Qt.TextElideMode.ElideMiddle, self.width() // 2)
        self.object_label.setText(self._text('{tile} · Object {object}', tile=short_tile, object=ident) + ' · ' + name)
        full = self._text('{tile} · Object {object}', tile=tile, object=ident) + ' · ' + name
        self.object_label.setToolTip(full)
        self.object_label.setAccessibleName(full)

    def _arrange_classes(self):
        # Reflow buttons in narrow docks while retaining catalog and key order.
        columns = 3 if not self._compact and self.width() >= 480 else 2
        if columns != self._class_columns:
            while self.class_grid.count():
                self.class_grid.takeAt(0)
            for definition in CANONICAL_MANUAL_CLASSES:
                self.class_grid.addWidget(self.class_buttons[definition['key']],
                                           definition['id']//columns, definition['id']%columns)
            for column in range(3):
                self.class_grid.setColumnStretch(column, 1 if column < columns else 0)
            self._class_columns = columns
        cell_width = (self.width() - self.class_grid.spacing() * (columns - 1)) // columns
        font = self.font()
        font.setBold(True)
        options = QtGui.QTextOption()
        options.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        for definition in CANONICAL_MANUAL_CLASSES:
            name = self._text(definition['label_en'])
            label = str(definition['id'] + 1) + '  ' + name
            # Measure the bold assigned state too, so selection won't clip the caption.
            layout = QtGui.QTextLayout(label, font)
            layout.setTextOption(options)
            layout.beginLayout()
            lines = []
            while (line := layout.createLine()).isValid():
                line.setLineWidth(max(1, cell_width - 16))
                start = line.textStart()
                lines.append(label[start:start + line.textLength()].strip())
            layout.endLayout()
            button = self.class_buttons[definition['key']]
            button.setText('\n'.join(lines))
            # A scrollable inspector must reserve the full wrapped label height.
            button.setMinimumHeight(max(48, button.sizeHint().height()))
        self._update_identity()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'class_grid'):
            self._arrange_classes()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_shortcuts()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._update_shortcuts()

    def _toggle_advanced(self, expanded):
        self.advanced_controls.setVisible(expanded)
        self.advanced_toggle.setArrowType(QtCore.Qt.ArrowType.DownArrow if expanded else QtCore.Qt.ArrowType.RightArrow)

    def _add_shortcut(self, key, kind, callback):
        shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self._shortcut_scope)
        shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        # A held number must not apply the same class to the next object.
        shortcut.setAutoRepeat(kind != 'class')
        shortcut.activated.connect(callback)
        self._shortcuts.append((shortcut, kind))

    def set_shortcut_scope(self, widget):
        """Keep shortcuts inside the review workspace, including floating docks."""
        self._shortcut_scope = widget or self
        for shortcut, _kind in self._shortcuts:
            shortcut.setParent(self._shortcut_scope)
        self._update_shortcuts()

    def _focus_changed(self, _old, _new):
        self._update_shortcuts(reparent=False)
        if not self._disposed and not self._shortcut_refresh_pending:
            self._shortcut_refresh_pending = True
            QtCore.QTimer.singleShot(0, self._deferred_update)

    def _update_shortcuts(self, reparent=True):
        if self._disposed:
            return
        focus = QtWidgets.QApplication.focusWidget()
        # Floating docks are separate Qt windows even while they retain their
        # workspace parent. Scope shortcuts to that window only while it has
        # focus, then move them back to the review workspace.
        scope = self._shortcut_scope
        current = focus
        within = False
        try:
            while current is not None:
                if current is scope:
                    within = True
                    break
                current = current.parent()
            shortcut_parent = focus.window() if within and focus.window() is not scope.window() else scope
        except RuntimeError:
            self.dispose()
            return
        editing = isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QAbstractSpinBox,
                                    QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit, QtWidgets.QComboBox))
        for shortcut, kind in self._shortcuts:
            try:
                if reparent and shortcut.parent() is not shortcut_parent:
                    shortcut.setParent(shortcut_parent)
                available = self._row is not None if kind == 'class' else self._total > 0
                shortcut.setEnabled(self.isVisible() and self._current and available and not editing)
            except RuntimeError:
                # A workspace being destroyed can own shortcuts independently
                # of a floating classifier. Ignore its deleted Qt children.
                continue

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        application = QtWidgets.QApplication.instance()
        if application is not None:
            try:
                application.focusChanged.disconnect(self._focus_handler)
            except (RuntimeError, TypeError):
                pass
        for shortcut, _kind in self._shortcuts:
            try:
                shortcut.setEnabled(False)
                shortcut.activated.disconnect()
                shortcut.deleteLater()
            except (RuntimeError, TypeError):
                pass
        self._shortcuts.clear()

    def closeEvent(self, event):
        self.dispose()
        super().closeEvent(event)

    def _quick_assign(self, key):
        if self._current and self._row is not None:
            self.class_combo.setCurrentIndex(self.class_combo.findData(key))
            self.apply_class.emit(key, self.auto_advance.isChecked())

    def _apply(self, next_object):
        if self._current and self._row is not None:
            self.apply_class.emit(self.class_combo.currentData(), bool(next_object))

    def _navigate(self, direction):
        if self._current and self._total > 0:
            self.navigate.emit(direction)
