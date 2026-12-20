"""Searchable settings and personal editor defaults in one validated form."""

from dataclasses import fields
from typing import get_args

from src.app_settings import PipelineSettings, inspect_settings
from src.default_settings import APPEARANCE_DEFAULTS, FACTORY_DEFAULTS
from .button_colors import button_colors_enabled
from .editor_preferences import EDITOR_LIMITS, editor_factory, editor_value
from .help import attach_help
from .i18n import register_translations, tr
from .image_controls import DrawingCursor, editor_cursor_preference
from .input_safety import install_parameter_wheel_guard
from .parameter_reference import parameter_entry
from .qt import QtCore, QtGui, QtWidgets
from .table_style import configure_table
from .tile_pair_text import PAIR_SETTINGS


_TEXT = {
    'Appearance': ('Внешний вид', 'מראה'),
    'Interface scale': ('Масштаб интерфейса', 'קנה מידה של הממשק'),
    'Colored buttons': ('Цветные кнопки', 'כפתורים צבעוניים'),
    'Turning this off keeps mask colors, icons and the + and − signs. The active button stays highlighted.': (
        'При отключении сохраняются цвета масок, значки и знаки «+» и «−». Активная кнопка остаётся выделенной.',
        'גם כשהאפשרות כבויה, צבעי המסכות, הסמלים והסימנים + ו־− נשמרים. הכפתור הפעיל נשאר מודגש.'),
    'Automatic · follow window size': ('Автоматически · по размеру окна', 'אוטומטי · לפי גודל החלון'),
    'Settings…': ('Настройки…', 'הגדרות…'),
    'Processing': ('Обработка', 'עיבוד'),
    'Tile editor': ('Редактор тайлов', 'עורך האריחים'),
    'Mask editor': ('Редактор масок', 'עורך המסכות'),
    'Search by parameter name or key': ('Поиск по названию или ключу', 'חיפוש לפי שם פרמטר או מפתח'),
    'Value to apply': ('Новое значение', 'ערך להחלה'),
    'My default for new projects': ('Мой Default для новых проектов', 'ברירת המחדל שלי לפרויקטים חדשים'),
    'Save processing settings as my default': (
        'Сохранить параметры обработки как мой Default', 'שמירת הגדרות העיבוד כברירת המחדל שלי'),
    'Save processing settings as factory settings on this computer': (
        'Сохранить параметры обработки как заводские на этом компьютере',
        'שמירת הגדרות העיבוד כהגדרות יצרן במחשב זה'),
    'Load settings shipped with SoLoData': (
        'Загрузить параметры из поставки SoLoData', 'טעינת ההגדרות שסופקו עם SoLoData'),
    'Load my default': ('Загрузить мой Default', 'טעינת ברירת המחדל שלי'),
    'Reset selected setting': ('Сбросить выбранное поле', 'איפוס ההגדרה שנבחרה'),
    'Restore factory defaults for this tab': ('Вернуть заводские значения вкладки', 'שחזור הגדרות היצרן בלשונית זו'),
    'Calibration mode': ('Режим калибровки', 'מצב כיול'),
    'Manual / pixels': ('Вручную / пиксели', 'ידני / פיקסלים'),
    'Automatic from TIFF': ('Автоматически из TIFF', 'אוטומטי מ־TIFF'),
    'Tile eraser radius': ('Радиус ластика тайла', 'רדיוס מחק האריח'),
    'Tile brush radius': ('Радиус кисти тайла', 'רדיוס מברשת האריח'),
    'Local background radius': ('Радиус локального фона', 'רדיוס הרקע המקומי'),
    'Tile editor gamma': ('Гамма редактора тайлов', 'גאמה של עורך האריחים'),
    'Mask bridge width': ('Толщина моста маски', 'רוחב גשר המסכה'),
    'Mask brush width': ('Толщина кисти маски', 'רוחב מברשת המסכה'),
    'Mask route search margin': ('Запас поиска моста', 'שוליים לחיפוש מסלול'),
    'Odd integer from 1 to 101 source px': ('Нечётное целое от 1 до 101 пикс. исходника', 'מספר שלם אי־זוגי מ־1 עד 101 פיקסלים במקור'),
    'From {low} to {high}': ('От {low} до {high}', 'מ־{low} עד {high}'),
    'Check {name}. {rule}': ('Проверьте «{name}». {rule}', 'בדקו את {name}. {rule}'),
    'Editor values apply when you open an editor. Processing applies to future runs.': (
        'Начальные значения редакторов применяются при их открытии. Параметры обработки действуют в новых запусках.',
        'ערכי העורכים מוחלים בפתיחת העורכים. הגדרות העיבוד חלות בהרצות הבאות.'),
}
register_translations({key: val[0] for key, val in _TEXT.items()}, hebrew={key: val[1] for key, val in _TEXT.items()})

_INTEGER = {field.name for field in fields(PipelineSettings)
            if field.type is int or int in get_args(field.type)}
_OPTIONAL = {key for key, value in FACTORY_DEFAULTS.items() if value is None}
_EDITOR_TITLES = {
    'erase_radius': 'Tile eraser radius', 'paint_radius': 'Tile brush radius',
    'background_radius': 'Local background radius', 'gamma': 'Tile editor gamma',
    'connection_width': 'Mask bridge width', 'brush_width': 'Mask brush width',
    'search_margin': 'Mask route search margin',
}
_CHOICES = {'oversized_policy': ('preserve', 'error'), 'calibration_mode': ('auto', 'manual')}
_LABELS = {'auto': 'Automatic from TIFF', 'manual': 'Manual / pixels', 'preserve': 'Preserve', 'error': 'Error'}


def help_settings(processing, mode, automatic_pixel_size):
    """Show the selected image's effective scale without changing batch settings."""
    snapshot = dict(processing, calibration_mode=mode)
    if mode == 'auto':
        snapshot['pixel_size_um'] = automatic_pixel_size
    return snapshot


class SettingsDialog(QtWidgets.QDialog):
    """Edit a draft and return one complete validated snapshot."""

    def __init__(self, parent, settings, calibration, profile, factory_profile=None, *, automatic_pixel_size=None):
        super().__init__(parent)
        self._automatic_pixel_size = automatic_pixel_size
        self.setWindowTitle(tr('Settings…'))
        self.resize(960, 680)
        self.result_values = None
        self._tabs = {}
        self._rows = {}
        layout = QtWidgets.QVBoxLayout(self)
        search = QtWidgets.QLineEdit()
        search.setPlaceholderText(tr('Search by parameter name or key'))
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        self.tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.tabs, 1)
        processing = {**settings, 'calibration_mode': calibration}
        self._shipped_processing = {**FACTORY_DEFAULTS, 'calibration_mode': 'auto'}
        self._factory_processing = ({**factory_profile['processing'], 'calibration_mode': factory_profile['calibration_mode']}
                                    if factory_profile is not None else self._shipped_processing)
        self._personal_processing = {**profile['processing'], 'calibration_mode': profile['calibration_mode']}
        self._add_tab('processing', 'Processing', processing, self._factory_processing, self._personal_processing)
        for kind, title in (('tile', 'Tile editor'), ('mask', 'Mask editor')):
            self._add_tab(kind, title, profile[kind], editor_factory(kind))
        appearance = self.appearance = QtWidgets.QWidget()
        if parent is not None:
            appearance.setLayoutDirection(parent.layoutDirection())
        appearance_form = QtWidgets.QFormLayout(appearance)
        self.ui_scale = QtWidgets.QComboBox()
        self.ui_scale.addItem(tr('Automatic · follow window size'), 'auto')
        for percent in (100, 125, 150, 175, 200):
            self.ui_scale.addItem(f'{percent}%', str(percent))
        saved_scale = parent.preferences.value('appearance/scale', 'auto') if hasattr(parent, 'preferences') else 'auto'
        self.ui_scale.setCurrentIndex(max(0, self.ui_scale.findData(str(saved_scale))))
        self.drawing_cursor = DrawingCursor(getattr(parent, 'language', None))
        self.drawing_cursor.set_preference(editor_cursor_preference(parent))
        # Keep both arrows aligned and clear of the cursor preview on RTL forms.
        self.ui_scale.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.drawing_cursor.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.button_colors = QtWidgets.QCheckBox(tr('Colored buttons'))
        self.button_colors.setChecked(button_colors_enabled(getattr(parent, 'preferences', None)))
        color_note = QtWidgets.QLabel(tr(
            'Turning this off keeps mask colors, icons and the + and − signs. The active button stays highlighted.'))
        color_note.setObjectName('muted')
        color_note.setWordWrap(True)
        color_note.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeading | QtCore.Qt.AlignmentFlag.AlignTop)
        self.button_colors.setAccessibleDescription(color_note.text())
        self._appearance_field = self.ui_scale
        self._appearance_fields = (self.ui_scale, self.drawing_cursor, self.button_colors)
        for field in self._appearance_fields:
            field.installEventFilter(self)
        appearance_form.addRow(tr('Interface scale'), attach_help(self.ui_scale, 'interface_scale'))
        appearance_form.addRow(tr('Drawing cursor'), attach_help(self.drawing_cursor, 'editor_cursor'))
        appearance_form.addRow(attach_help(self.button_colors, 'button_colors'), color_note)
        self.tabs.addTab(appearance, tr('Appearance'))
        # QTabWidget's minimum height ignores the wrapped line at large UI scales.
        color_note.ensurePolished()
        color_note.setMinimumHeight(2 * color_note.fontMetrics().lineSpacing())
        search.textChanged.connect(self._filter)
        self.personal = QtWidgets.QCheckBox(tr('Save processing settings as my default'))
        self.personal.setToolTip(tr('My default for new projects'))
        layout.addWidget(self.personal)
        factory_options = QtWidgets.QHBoxLayout()
        self.save_factory = QtWidgets.QCheckBox(tr('Save processing settings as factory settings on this computer'))
        self.save_factory.setObjectName('saveFactorySettings')
        factory_options.addWidget(self.save_factory)
        factory_options.addStretch()
        load_shipped = QtWidgets.QPushButton(tr('Load settings shipped with SoLoData'))
        load_shipped.clicked.connect(lambda: self._load_processing(self._shipped_processing))
        factory_options.addWidget(load_shipped)
        layout.addLayout(factory_options)
        info = QtWidgets.QLabel(tr('Editor values apply when you open an editor. Processing applies to future runs.'))
        info.setWordWrap(True)
        layout.addWidget(info)
        actions = QtWidgets.QHBoxLayout()
        reset_one = QtWidgets.QPushButton(tr('Reset selected setting'))
        reset_one.setProperty('buttonRole', 'clear')
        reset_one.clicked.connect(lambda: self._reset(True))
        actions.addWidget(reset_one)
        self.restore_factory_button = QtWidgets.QPushButton(tr('Restore factory defaults for this tab'))
        self.restore_factory_button.setProperty('buttonRole', 'clear')
        self.restore_factory_button.clicked.connect(lambda: self._reset(False))
        actions.addWidget(self.restore_factory_button)
        load_personal = QtWidgets.QPushButton(tr('Load my default'))
        load_personal.setObjectName('loadPersonalDefaults')
        load_personal.clicked.connect(lambda: self._load_processing(self._personal_processing))
        actions.addWidget(load_personal)
        guide = QtWidgets.QPushButton('?')
        guide.setAccessibleName(tr('Settings and recovery'))
        guide.clicked.connect(lambda: self._show_help('settings'))
        actions.addWidget(guide)
        actions.addStretch()
        layout.addLayout(actions)
        self.issue = QtWidgets.QLabel()
        self.issue.setWordWrap(True)
        layout.addWidget(self.issue)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                            QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok.setProperty('primary', True)
        self.ok.setProperty('buttonRole', 'add')
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText(tr('Cancel'))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        help_shortcut = QtGui.QShortcut(QtGui.QKeySequence('F1'), self)
        help_shortcut.activated.connect(self._show_help)
        self._help_center = None
        install_parameter_wheel_guard(self)
        self.tabs.currentChanged.connect(self._validate)
        self._validate()

    def _display(self, value):
        if value is None:
            return tr('Automatic')
        if isinstance(value, bool):
            return tr('On' if value else 'Off')
        return tr(_LABELS[value]) if isinstance(value, str) else str(value)

    def _add_tab(self, kind, title, values, defaults, personal=None):
        table = QtWidgets.QTableWidget(len(defaults), 4 if personal is not None else 3)
        configure_table(table)
        headers = ['Parameter', 'Value to apply', 'Factory default']
        if personal is not None:
            headers.append('My default for new projects')
        table.setHorizontalHeaderLabels([tr(label) for label in headers])
        table.verticalHeader().hide()
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.tabs.addTab(table, tr(title))
        self._tabs[kind] = table
        self._rows[kind] = {}
        for index, (key, factory) in enumerate(defaults.items()):
            article = parameter_entry(key) if kind == 'processing' else None
            if article:
                name, rule = article['title'], article['valid_range']
            elif key == 'calibration_mode':
                name, rule = tr('Calibration mode'), ''
            elif kind == 'mask' and key in PAIR_SETTINGS:
                name, rule = map(tr, PAIR_SETTINGS[key])
            else:
                name = tr(_EDITOR_TITLES[key])
                lo, hi = EDITOR_LIMITS[kind][key]
                rule = tr('Odd integer from 1 to 101 source px' if key in ('connection_width', 'brush_width')
                          else 'From {low} to {high}', low=lo, high=hi)
            item = QtWidgets.QTableWidgetItem(name)
            item.setToolTip(key)
            table.setItem(index, 0, item)
            if isinstance(factory, bool):
                control = QtWidgets.QCheckBox()
                signal = control.toggled
            elif key in _CHOICES:
                control = QtWidgets.QComboBox()
                for choice in _CHOICES[key]:
                    control.addItem(tr(_LABELS[choice]), choice)
                signal = control.currentIndexChanged
            else:
                control = QtWidgets.QLineEdit()
                if key in _OPTIONAL:
                    control.setPlaceholderText(tr('Automatic'))
                signal = control.textChanged
            control.setAccessibleName(name)
            control.setToolTip(rule)
            attach_help(control, key if article else 'training_annotations' if key in PAIR_SETTINGS else 'settings')
            if key in PAIR_SETTINGS:
                control.setToolTip(rule)
                control.setWhatsThis(rule)
            self._put(control, values.get(key, factory))
            signal.connect(self._validate)
            table.setCellWidget(index, 1, control)
            table.setItem(index, 2, QtWidgets.QTableWidgetItem(self._display(factory)))
            if personal is not None:
                table.setItem(index, 3, QtWidgets.QTableWidgetItem(self._display(personal[key])))
            self._rows[kind][key] = (index, name, rule, factory, control)

    def _put(self, control, value):
        if isinstance(control, QtWidgets.QCheckBox):
            control.setChecked(value)
        elif isinstance(control, QtWidgets.QComboBox):
            control.setCurrentIndex(control.findData(value))
        else:
            control.setText('' if value is None else str(value))

    def _value(self, kind, key, factory, control):
        if isinstance(control, QtWidgets.QCheckBox):
            return control.isChecked()
        if isinstance(control, QtWidgets.QComboBox):
            return control.currentData()
        raw = control.text().strip()
        if key in _OPTIONAL and not raw:
            return None
        if key in _INTEGER or (kind != 'processing' and type(factory) is int):
            return int(raw)
        number = float(raw.replace(',', '.'))
        return None if key == 'pixel_size_um' and number == 0 else number

    def _filter(self, query):
        words = query.casefold().split()
        matches = []
        for kind, table in self._tabs.items():
            visible = False
            for key, (row, name, _, _, _) in self._rows[kind].items():
                match = all(word in (key + ' ' + name).casefold() for word in words)
                table.setRowHidden(row, not match)
                visible |= match
            if visible:
                matches.append(table)
        if words and any(all(word in label.casefold() for word in words)
                         for label in (tr('Interface scale'), tr('Drawing cursor'), tr('Appearance'),
                                       self.button_colors.text() + ' appearance/button_colors')):
            matches.append(self.appearance)
        if matches and self.tabs.currentWidget() not in matches:
            self.tabs.setCurrentWidget(matches[0])

    def _load_processing(self, values):
        self.tabs.setCurrentWidget(self._tabs['processing'])
        for key, (_, _, _, _, control) in self._rows['processing'].items():
            with QtCore.QSignalBlocker(control):
                self._put(control, values[key])
        self._validate()

    def _reset(self, one):
        table = self.tabs.currentWidget()
        if table is self.appearance:
            for field in self._appearance_fields:
                if not one or field is self._appearance_field:
                    if field is self.button_colors:
                        field.setChecked(APPEARANCE_DEFAULTS['button_colors'])
                    else:
                        field.setCurrentIndex(0)
            return
        kind = next(name for name, widget in self._tabs.items() if widget is table)
        for index, _, _, factory, control in self._rows[kind].values():
            if not one or index == table.currentRow():
                self._put(control, factory)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.FocusIn and watched in self._appearance_fields:
            self._appearance_field = watched
        return super().eventFilter(watched, event)

    def _validate(self, *_):
        values = {kind: {} for kind in self._rows}
        invalid = []
        mode = self._rows['processing']['calibration_mode'][-1].currentData()
        auto = self._rows['processing']['auto_protection'][-1].isChecked()
        self._rows['processing']['otsu_safety_factor'][-1].setEnabled(not auto)
        calibration = self._rows['processing']['pixel_size_um'][-1]
        calibration.setEnabled(mode == 'manual')
        calibration.setPlaceholderText(tr('Source pixels' if mode == 'manual' else 'Automatic'))
        for kind, entries in self._rows.items():
            for key, (_, name, rule, factory, control) in entries.items():
                try:
                    value = (None if key == 'pixel_size_um' and mode == 'auto'
                             else self._value(kind, key, factory, control))
                    if kind != 'processing':
                        editor_value(kind, key, value)
                    values[kind][key] = value
                except (ValueError, OverflowError):
                    invalid.append((name, rule))
        values['calibration_mode'] = values['processing'].pop('calibration_mode')
        self._help_settings = help_settings(values['processing'], mode, self._automatic_pixel_size)
        for issue in inspect_settings(values['processing']):
            _, name, rule, _, _ = self._rows['processing'][issue['field']]
            invalid.append((name, rule))
            self._help_settings.pop(issue['field'], None)
        self.result_values = values if not invalid else None
        if self._help_center is not None:
            self._help_center.refresh_settings(self._help_settings)
        self.ok.setEnabled(not invalid)
        processing = {**values['processing'], 'calibration_mode': mode}
        self.restore_factory_button.setEnabled(self.tabs.currentWidget() is not self._tabs['processing']
                                               or processing != self._factory_processing)
        self.issue.setText(tr('Check {name}. {rule}', name=invalid[0][0], rule=invalid[0][1]) if invalid else '')

    def _accept(self):
        if self.result_values is not None:
            self.accept()

    def _show_help(self, key=None):
        from .help_center import HelpCenter
        if key is None:
            widget = self.focusWidget()
            key = widget.property('helpKey') if widget is not None else None
        if self._help_center is None:
            self._help_center = HelpCenter(parent=self, current_settings=self._help_settings)
        else:
            self._help_center.refresh_settings(self._help_settings)
        self._help_center.open_parameter(key or 'settings')
