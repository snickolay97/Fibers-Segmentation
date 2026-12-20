"""Choose mask metrics and inspect a read-only, independently versioned report."""

from datetime import datetime
import math

from src.mask_metrics import METRIC_FIELDS, METHODS
from . import mask_measurement_inputs as mask_measurement_inputs  # Register canonical per-row reasons in all UI languages.
from .help import help_label, image_help_button, install_image_help
from .i18n import get_language, register_translations, tr
from .mask_measurements import filter_reasons
from .qt import QtCore, QtWidgets, Signal
from .table_style import configure_table


_HELP = 'mask_measurements'
_METHOD = ('Exact masks on the source grid. Intensities use original pixels, including zeros. '
           'A dash marks an unavailable or undefined value.')
_INVALID = 'Enter a whole area ≥ 0 and circularity from 0 to 1. Check the order of the bounds.'
_STATUS = {'ok': 'Measured', 'geometry_only': 'Geometry only', 'rejected': 'Skipped'}
_GROUPS = (
    ('Size and position', ('area_px2', 'area_um2', 'perimeter_px', 'perimeter_um',
                           'centroid_x', 'centroid_y', 'bbox_x', 'bbox_y', 'bbox_width', 'bbox_height')),
    ('Shape and edges', ('circularity', 'components', 'holes', 'touches_source_edge',
                         'manual_added_px', 'manual_added_fraction')),
    ('Feret diameters', ('feret_max_px', 'feret_min_px', 'feret_angle_deg',
                         'feret_max_um', 'feret_min_um', 'feret_angle_um_deg')),
    ('Source intensity', ('intensity_count', 'intensity_min', 'intensity_max', 'intensity_mean',
                          'intensity_median', 'intensity_std', 'intensity_sum')),
    ('Equivalent ellipse', ('ellipse_major_px', 'ellipse_minor_px', 'ellipse_angle_deg',
                            'roundness', 'ellipse_major_um', 'ellipse_minor_um', 'ellipse_angle_um_deg')),
    ('Intensity distribution', ('intensity_center_x', 'intensity_center_y', 'intensity_mode',
                                'intensity_skewness', 'intensity_excess')),
)
_LABELS = {
    'Tile_Name': 'Tile', 'Object_ID': 'Object', 'status': 'Status', 'reason': 'Reason',
    'area_px2': 'Area, px²', 'area_um2': 'Area, µm²',
    'perimeter_px': 'Perimeter, px', 'perimeter_um': 'Perimeter, µm',
    'centroid_x': 'Centroid X, px', 'centroid_y': 'Centroid Y, px',
    'bbox_x': 'Left X, px', 'bbox_y': 'Top Y, px', 'bbox_width': 'Box width, px', 'bbox_height': 'Box height, px',
    'feret_max_px': 'Max Feret, px', 'feret_min_px': 'Min Feret, px', 'feret_angle_deg': 'Feret angle (px), °',
    'feret_max_um': 'Max Feret, µm', 'feret_min_um': 'Min Feret, µm', 'feret_angle_um_deg': 'Feret angle (µm), °',
    'circularity': 'Circularity', 'components': 'Components', 'holes': 'Holes',
    'touches_source_edge': 'Touches image edge', 'manual_added_px': 'Manually added pixels',
    'intensity_count': 'Pixel count', 'intensity_min': 'Minimum intensity', 'intensity_max': 'Maximum intensity',
    'intensity_mean': 'Mean intensity', 'intensity_median': 'Median intensity',
    'intensity_std': 'Sample SD', 'intensity_sum': 'Sum of intensities',
    'manual_added_fraction': 'Manually added fraction',
    'ellipse_major_px': 'Major axis, px', 'ellipse_minor_px': 'Minor axis, px',
    'ellipse_angle_deg': 'Ellipse angle (px), °', 'roundness': 'Roundness (ellipse)',
    'ellipse_major_um': 'Major axis, µm', 'ellipse_minor_um': 'Minor axis, µm',
    'ellipse_angle_um_deg': 'Ellipse angle (µm), °',
    'intensity_center_x': 'Center of mass X, px', 'intensity_center_y': 'Center of mass Y, px',
    'intensity_mode': 'Intensity mode', 'intensity_skewness': 'Intensity skewness',
    'intensity_excess': 'Intensity excess kurtosis',
}
_TEXT = {
    'Select measurements': ('Выбор измерений', 'בחירת מדידות'),
    'Selected objects: {n}': ('Выбрано объектов: {n}', 'עצמים שנבחרו: {n}'),
    'Size and position': ('Размеры и положение', 'גודל ומיקום'),
    'Shape and edges': ('Форма и границы', 'צורה וגבולות'),
    'Feret diameters': ('Диаметры Фере', 'קוטרי פרה (Feret)'),
    'Source intensity': ('Исходная яркость', 'עוצמת המקור'),
    'Equivalent ellipse': ('Эквивалентный эллипс', 'אליפסה שקולה'),
    'Intensity distribution': ('Распределение яркости', 'התפלגות העוצמה'),
    'Manually added fraction': ('Доля ручных добавлений', 'שיעור הפיקסלים שנוספו ידנית'),
    'Major axis, px': ('Большая ось, px', 'ציר ראשי, פיקסלים'),
    'Minor axis, px': ('Малая ось, px', 'ציר משני, פיקסלים'),
    'Ellipse angle (px), °': ('Угол эллипса (px), °', 'זווית האליפסה (פיקסלים), °'),
    'Roundness (ellipse)': ('Округлость по эллипсу', 'עגלגלות לפי אליפסה'),
    'Major axis, µm': ('Большая ось, мкм', 'ציר ראשי, µm'),
    'Minor axis, µm': ('Малая ось, мкм', 'ציר משני, µm'),
    'Ellipse angle (µm), °': ('Угол эллипса (мкм), °', 'זווית האליפסה (µm), °'),
    'Center of mass X, px': ('Центр масс X, px', 'מרכז מסה X, פיקסלים'),
    'Center of mass Y, px': ('Центр масс Y, px', 'מרכז מסה Y, פיקסלים'),
    'Intensity mode': ('Мода яркости', 'העוצמה השכיחה'),
    'Intensity skewness': ('Асимметрия яркости', 'צידוד העוצמה'),
    'Intensity excess kurtosis': ('Эксцесс яркости', 'עודף גבנוניות העוצמה'),
    'Perimeter, px': ('Периметр, px', 'היקף, פיקסלים'),
    'Perimeter, µm': ('Периметр, мкм', 'היקף, µm'),
    'Centroid X, px': ('Центроид X, px', 'מרכז שטח X, פיקסלים'),
    'Centroid Y, px': ('Центроид Y, px', 'מרכז שטח Y, פיקסלים'),
    'Left X, px': ('Левый край X, px', 'גבול שמאלי X, פיקסלים'),
    'Top Y, px': ('Верхний край Y, px', 'גבול עליון Y, פיקסלים'),
    'Box width, px': ('Ширина рамки, px', 'רוחב המסגרת, פיקסלים'),
    'Box height, px': ('Высота рамки, px', 'גובה המסגרת, פיקסלים'),
    'Max Feret, px': ('Макс. Фере, px', 'פרה מרבי, פיקסלים'),
    'Min Feret, px': ('Мин. Фере, px', 'פרה מזערי, פיקסלים'),
    'Feret angle (px), °': ('Угол Фере (px), °', 'זווית פרה (פיקסלים), °'),
    'Max Feret, µm': ('Макс. Фере, мкм', 'פרה מרבי, µm'),
    'Min Feret, µm': ('Мин. Фере, мкм', 'פרה מזערי, µm'),
    'Feret angle (µm), °': ('Угол Фере (мкм), °', 'זווית פרה (µm), °'),
    'Circularity': ('Коэффициент круглости', 'מעגליות'),
    'Components': ('Связные компоненты', 'רכיבים קשירים'),
    'Holes': ('Отверстия', 'חורים'),
    'Touches image edge': ('Касание края исходника', 'נגיעה בגבול תמונת המקור'),
    'Manually added pixels': ('Добавлено вручную, px', 'פיקסלים שנוספו ידנית'),
    'Pixel count': ('Число пикселей', 'מספר פיקסלים'),
    'Minimum intensity': ('Минимальная яркость', 'עוצמה מזערית'),
    'Maximum intensity': ('Максимальная яркость', 'עוצמה מרבית'),
    'Mean intensity': ('Средняя яркость', 'עוצמה ממוצעת'),
    'Median intensity': ('Медиана яркости', 'חציון העוצמה'),
    'Sample SD': ('Выборочное СКО яркости', 'סטיית תקן מדגמית של העוצמה'),
    'Sum of intensities': ('Сумма яркостей', 'סכום העוצמות'),
    'Select all': ('Выбрать все', 'בחירת הכול'),
    'Deselect all': ('Снять выделение', 'ביטול הבחירה'),
    'Cancel': ('Отмена', 'ביטול'),
    'Measure': ('Измерить', 'מדידה'),
    'Measure all…': ('Измерить все…', 'מדידת הכול…'),
    'Open object': ('Открыть объект', 'פתיחת עצם'),
    'Show Feret…': ('Показать Фере…', 'הצגת קוטרי פרה…'),
    'Select a row measured with Feret diameters to see the calipers on its mask.': (
        'Выберите строку нового расчёта с диаметрами Фере, чтобы увидеть их на маске.',
        'בחרו שורה מחישוב חדש של קוטרי פרה כדי לראות אותם על המסכה.'),
    'Export CSV and Excel…': ('Экспорт CSV и Excel…', 'ייצוא CSV ו־Excel…'),
    'Export visible rows. The manifest lists hidden object IDs, their tiles and filter reasons.': (
        'Выгрузить видимые строки. В манифесте будут ID скрытых объектов, их тайлы и причины исключения.',
        'ייצוא השורות הגלויות. המניפסט כולל את מזהי העצמים המוסתרים, האריחים שלהם וסיבות הסינון.'),
    'Reason': ('Причина', 'סיבה'),
    'Measured': ('Измерено', 'נמדד'),
    'Geometry only': ('Только геометрия', 'גאומטריה בלבד'),
    'Skipped': ('Пропущено', 'דולג'),
    'All statuses': ('Все статусы', 'כל המצבים'),
    'Any edge contact': ('Любое касание края', 'כל המצבים בגבול'),
    'Clear of image edge': ('Вдали от края исходника', 'ללא נגיעה בגבול תמונת המקור'),
    'Tile, object ID or reason': ('Тайл, ID объекта или причина', 'אריח, מזהה עצם או סיבה'),
    'Reset filters': ('Сбросить фильтры', 'איפוס מסננים'),
    'Min': ('Мин.', 'מזערי'),
    'Max': ('Макс.', 'מרבי'),
    _INVALID: (
        'Площадь — целое число от 0, коэффициент круглости — от 0 до 1. Проверьте порядок границ.',
        'השטח חייב להיות מספר שלם שאינו שלילי והמעגליות בין 0 ל־1. יש לבדוק את סדר הגבולות.'),
    'Measure all objects here or select masks in Objects → Features.': (
        'Измерьте все объекты здесь или выберите маски в разделе «Объекты → Признаки».',
        'כאן ניתן למדוד את כל העצמים או לבחור מסכות במסך עצמים ← מאפיינים.'),
    'Outdated measurements. Measure again to open objects or export.': (
        'Измерения устарели. Повторите расчёт для открытия объектов и экспорта.',
        'המדידות אינן עדכניות. יש למדוד שוב כדי לפתוח עצמים או לייצא.'),
    '{visible} of {total} rows · Geometry only: {partial} · Skipped: {skipped}': (
        'Строки: {visible} из {total} · Только геометрия: {partial} · Пропущено: {skipped}',
        '{visible} מתוך {total} שורות · גאומטריה בלבד: {partial} · דולג: {skipped}'),
    'Method {version} · {date}': ('Метод {version} · {date}', 'שיטה {version} · {date}'),
    _METHOD: (
        'Точные маски в исходном масштабе. Яркость берётся из оригинала с учётом нулей. '
        'Прочерк означает, что значение недоступно или не определено.',
        'מסכות מדויקות ברשת המקורית. העוצמה נמדדת בפיקסלי המקור כולל אפסים. '
        'מקף מציין ערך חסר או בלתי מוגדר.'),
}
register_translations({key: pair[0] for key, pair in _TEXT.items()},
                      hebrew={key: pair[1] for key, pair in _TEXT.items()})


def _label():
    result = QtWidgets.QLabel()
    result.setWordWrap(True)
    result.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    return result


def _title(key):
    title = tr(_LABELS[key])
    return title + ', DN' if METHODS.get(key, {}).get('unit') == 'DN' else title


class _FieldDialog(QtWidgets.QDialog):
    def __init__(self, parent, count, initial):
        super().__init__(parent)
        self.setWindowTitle(tr('Select measurements'))
        self.setProperty('helpKey', _HELP)
        install_image_help(self, _HELP, get_language())
        layout = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(QtWidgets.QLabel(tr('Selected objects: {n}', n=count)), 1)
        for title, selected in [('Select all', True), ('Deselect all', False)]:
            button = QtWidgets.QPushButton(tr(title))
            button.clicked.connect(lambda _, value=selected: self._select(value))
            bar.addWidget(button)
        bar.addWidget(image_help_button(self, _HELP, get_language()))
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        body = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        self.boxes = {}
        selected = set(METRIC_FIELDS if initial is None else initial)
        for i, (title, keys) in enumerate(_GROUPS):
            group = QtWidgets.QGroupBox(tr(title))
            column = QtWidgets.QVBoxLayout(group)
            grid.addWidget(group, i // 2, i % 2)
            for key in keys:
                box = self.boxes[key] = QtWidgets.QCheckBox(_title(key))
                box.setChecked(key in selected)
                box.setToolTip(key)
                box.toggled.connect(self._update)
                column.addWidget(box)
            column.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        method = _label()
        method.setText(tr(_METHOD))
        layout.addWidget(method)
        buttons = QtWidgets.QDialogButtonBox()
        self.measure = buttons.addButton(tr('Measure'), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.measure.setDefault(True)
        buttons.addButton(tr('Cancel'), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()
        size = body.sizeHint() + QtCore.QSize(60, 170)
        self.resize(size.expandedTo(QtCore.QSize(585, 480)).boundedTo(self.screen().availableGeometry().size() * .9))

    def _select(self, value):
        for box in self.boxes.values():
            box.setChecked(value)

    def fields(self):
        return tuple(field for field in METRIC_FIELDS if self.boxes[field].isChecked())

    def _update(self):
        self.measure.setEnabled(bool(self.fields()))


def choose_fields(parent, *, count: int, initial=None) -> tuple[str, ...] | None:
    dialog = _FieldDialog(parent, count, initial)
    try:
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            return dialog.fields() or None
    finally:
        dialog.deleteLater()
    return None


class _MeasurementTable(QtCore.QAbstractTableModel):
    """Keep row references and format only visible cells, including full-precision tooltips."""

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.keys = ()

    def replace(self, rows, fields):
        self.beginResetModel()
        self.rows = rows
        self.keys = ('Tile_Name', 'Object_ID', 'status', 'reason', *fields)
        self.endResetModel()

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.keys)

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if orientation == QtCore.Qt.Orientation.Horizontal and 0 <= section < len(self.keys):
            key = self.keys[section]
            if role == QtCore.Qt.ItemDataRole.DisplayRole:
                return _title(key)
            if role == QtCore.Qt.ItemDataRole.ToolTipRole:
                return key
        return None

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            return None
        key = self.keys[index.column()]
        value = self.rows[index.row()].get(key)
        if value is None:
            return '—'
        if key == 'status':
            return tr(_STATUS.get(str(value), str(value)))
        if key == 'reason':
            return tr(str(value))
        if key == 'touches_source_edge':
            return tr('Yes' if value else 'No')
        if isinstance(value, float) and role == QtCore.Qt.ItemDataRole.DisplayRole:
            return f'{value:.8g}'
        return str(value)


class MeasurementPanel(QtWidgets.QWidget):
    """Filter one saved report without changing its numerical values or object identities."""

    run_all = Signal()
    export_requested = Signal()
    object_requested = Signal(str, int)
    feret_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty('helpKey', _HELP)
        self._report = None
        self._busy = self._stale = self._restoring = False
        self._fields = ()
        layout = QtWidgets.QVBoxLayout(self)
        actions = QtWidgets.QHBoxLayout()
        layout.addLayout(actions)
        self.run_button = QtWidgets.QPushButton(tr('Measure all…'))
        self.run_button.clicked.connect(lambda: self.run_all.emit())
        self.open_button = QtWidgets.QPushButton(tr('Open object'))
        self.open_button.clicked.connect(self._open)
        self.feret_button = QtWidgets.QPushButton(tr('Show Feret…'))
        self.feret_button.setToolTip(tr('Select a row measured with Feret diameters to see the calipers on its mask.'))
        self.feret_button.clicked.connect(self._show_feret)
        self.export_button = QtWidgets.QPushButton(tr('Export CSV and Excel…'))
        self.export_button.setToolTip(tr(
            'Export visible rows. The manifest lists hidden object IDs, their tiles and filter reasons.'))
        self.export_button.clicked.connect(lambda: self.export_requested.emit())
        actions.addWidget(self.run_button)
        actions.addWidget(help_label(_HELP))
        actions.addStretch()
        actions.addWidget(self.export_button)
        self.method = _label()
        layout.addWidget(self.method)
        self.filters = QtWidgets.QWidget()
        layout.addWidget(self.filters)
        grid = QtWidgets.QGridLayout(self.filters)
        grid.setContentsMargins(0, 0, 0, 0)
        self.search = QtWidgets.QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(tr('Tile, object ID or reason'))
        self.search.setAccessibleName(self.search.placeholderText())
        grid.addWidget(self.search, 0, 0, 1, 3)
        self.status = QtWidgets.QComboBox()
        self.status.setAccessibleName(tr('Status'))
        self.status.addItem(tr('All statuses'), None)
        for key, label in _STATUS.items():
            self.status.addItem(tr(label), key)
        grid.addWidget(self.status, 0, 3, 1, 3)
        self.reset = QtWidgets.QPushButton(tr('Reset filters'))
        self.reset.clicked.connect(lambda: self.set_filter_state({}))
        grid.addWidget(self.reset, 0, 6)
        self.edge = QtWidgets.QComboBox()
        self.edge.setAccessibleName(tr('Touches image edge'))
        self.edge.addItem(tr('Any edge contact'), None)
        self.edge.addItem(tr('Touches image edge'), True)
        self.edge.addItem(tr('Clear of image edge'), False)
        grid.addWidget(self.edge, 1, 6)
        self.limits = {}
        for column, key, field in [(0, 'area', 'area_px2'), (3, 'circularity', 'circularity')]:
            label = _label()
            label.setText(_title(field))
            grid.addWidget(label, 1, column)
            for i, name in enumerate(('Min', 'Max'), 1):
                edit = self.limits[key + '_' + name.lower()] = QtWidgets.QLineEdit()
                edit.setAccessibleName(_title(field) + ' · ' + tr(name))
                edit.setPlaceholderText(tr(name))
                edit.setMaxLength(20)
                edit.setMinimumWidth(48)
                edit.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
                edit.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
                grid.addWidget(edit, 1, column + i)
                grid.setColumnStretch(column + i, 1)
                edit.textChanged.connect(self._filter)
        self.summary = _label()
        selection = QtWidgets.QHBoxLayout()
        selection.addWidget(self.summary, 1)
        selection.addWidget(self.open_button)
        selection.addWidget(self.feret_button)
        layout.addLayout(selection)
        self.table = configure_table(QtWidgets.QTableView())
        self._model = _MeasurementTable(self.table)
        self.table.setModel(self._model)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.selectionModel().selectionChanged.connect(self._update_actions)
        self.table.doubleClicked.connect(self._open)
        layout.addWidget(self.table, 1)
        layout.addStretch()
        self.search.textChanged.connect(self._filter)
        self.status.currentIndexChanged.connect(self._filter)
        self.edge.currentIndexChanged.connect(self._filter)
        self.set_report(None)

    def set_report(self, report, *, stale=False):
        self._stale = stale
        self._report = report
        self._fields = tuple((report or {}).get('fields', ()))
        for widget in (self.open_button, self.feret_button, self.export_button, self.filters, self.table):
            widget.setVisible(report is not None)
        self.layout().setStretch(self.layout().count() - 1, int(report is None))
        self.method.setText(tr(_METHOD))
        if stale:
            self.method.setText(tr('Outdated measurements. Measure again to open objects or export.'))
        elif report is not None:
            date = report.get('created_at', '')
            try:
                date = datetime.fromisoformat(date).astimezone().strftime('%Y-%m-%d %H:%M')
            except (ValueError, TypeError, OverflowError):
                date = ''
            self.method.setText(tr('Method {version} · {date}', version=report.get('method_version', ''),
                                   date=date) + ' · ' + tr(_METHOD))
        self.set_filter_state({})
        # Size from the headers only. resizeColumnsToContents would scan scientific rows.
        metrics = self.table.horizontalHeader().fontMetrics()
        for i, key in enumerate(self._model.keys):
            width = max(115, metrics.horizontalAdvance(_title(key)) + 46)
            if key == 'Tile_Name':
                width = max(width, 170)
            elif key == 'status':
                width = max(width, max(metrics.horizontalAdvance(tr(s)) for s in _STATUS.values()) + 36)
            elif key == 'reason':
                width = max(width, 235)
            self.table.setColumnWidth(i, width)

    def set_busy(self, busy):
        self._busy = busy
        self.run_button.setEnabled(not busy)
        self._update_actions()

    def _update_actions(self):
        ready = not self._busy and not self._stale
        selected = self.table.selectionModel().selectedRows()
        row = self._model.rows[selected[0].row()] if selected else {}
        can_open = ready and bool(row) and row['status'] != 'rejected'
        self.open_button.setEnabled(can_open)
        self.feret_button.setEnabled(can_open and bool(row.get('provenance', {}).get('feret_overlay')))
        self.export_button.setEnabled(ready and bool(self._model.rows))

    def _show_feret(self):
        selected = self.table.selectionModel().selectedRows()
        if self.feret_button.isEnabled() and selected:
            self.feret_requested.emit(self._model.rows[selected[0].row()])

    def _open(self):
        if not self.open_button.isEnabled():
            return
        selected = self.table.selectionModel().selectedRows()
        if selected:
            row = self._model.rows[selected[0].row()]
            self.object_requested.emit(row['Tile_Name'], int(row['Object_ID']))

    def visible_rows(self):
        return list(self._model.rows)

    def filter_state(self):
        state = dict(search=self.search.text(), status=self.status.currentData(),
                     touches_source_edge=self.edge.currentData())
        for key, edit in self.limits.items():
            value = edit.text().strip().replace(',', '.')
            # Preserve invalid drafts through language changes. They cannot be exported.
            try:
                number = (int if key.startswith('area') else float)(value) if value else None
                state[key] = value if number is not None and not math.isfinite(number) else number
            except ValueError:
                state[key] = value
        return state

    def set_filter_state(self, state):
        self._restoring = True
        try:
            self.search.setText(state.get('search', ''))
            for key, combo in [('status', self.status), ('touches_source_edge', self.edge)]:
                combo.setCurrentIndex(max(0, combo.findData(state.get(key))))
            for key, edit in self.limits.items():
                value = state.get(key)
                edit.setText('' if value is None else str(value))
        finally:
            self._restoring = False
        self._filter()

    def _filter(self):
        if self._restoring:
            return
        if self._report is None:
            self._model.replace([], ())
            self.summary.setText(tr('Measure all objects here or select masks in Objects → Features.'))
            self._update_actions()
            return
        try:
            rows = [row for row, reasons in filter_reasons(self._report['rows'], self.filter_state()) if not reasons]
        except ValueError:
            self._model.replace([], self._fields)
            self.summary.setText(tr(_INVALID))
            self._update_actions()
            return
        self._model.replace(rows, self._fields)
        self.table.setColumnHidden(self._model.keys.index('reason'), not any(r.get('reason') for r in rows))
        self.summary.setText(tr('{visible} of {total} rows · Geometry only: {partial} · Skipped: {skipped}',
                                visible=len(rows), total=len(self._report['rows']),
                                partial=sum(r['status'] == 'geometry_only' for r in rows),
                                skipped=sum(r['status'] == 'rejected' for r in rows)))
        self._update_actions()
