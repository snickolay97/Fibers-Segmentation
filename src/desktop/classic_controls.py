"""Common segmentation parameters for direct previews and recorded recipes."""
from src.classic_layers import CHOICES, DEFAULTS, LIMITS, validate_params
from .i18n import register_translations, tr
from .parameter_inputs import ParameterSpinBox
from .qt import QtWidgets as Q, Signal

_FIELDS = {
    'background': ('Background estimate', 'Оценка фона', 'אומדן רקע'),
    'radius': ('Background radius, px', 'Радиус фона, px', 'רדיוס רקע, פיקסלים'),
    'filter': ('Signal filter', 'Фильтр сигнала', 'מסנן עוצמה'),
    'filter_radius': ('Radius or σ, px', 'Радиус или σ, px', 'רדיוס או σ, פיקסלים'),
    'outlier_delta': ('Outlier difference', 'Отклонение от медианы', 'סטייה מהחציון'),
    'method': ('Threshold method', 'Метод порога', 'שיטת סף'),
    'low': ('Lower bound', 'Нижняя граница', 'גבול תחתון'),
    'high': ('Upper bound', 'Верхняя граница', 'גבול עליון'),
    'polarity': ('Foreground', 'Выделять', 'בחירת עצמים'),
    'morphology': ('Binary operation', 'Морфология маски', 'מורפולוגיה בינארית'),
    'morph_radius': ('Disk radius, px', 'Радиус диска, px', 'רדיוס דיסק, פיקסלים'),
    'min_area': ('Minimum size, px²', 'Мин. площадь, px²', 'שטח מזערי, פיקסלים²'),
    'max_area': ('Maximum size, px²', 'Макс. площадь, px²', 'שטח מרבי, פיקסלים²'),
    'min_circularity': ('Min. circularity, %', 'Мин. круглость, %', 'מעגליות מזערית, %'),
    'exclude_source': ('Exclude at image edge', 'Исключить на краю снимка', 'הוצאת עצמים בשולי התמונה'),
    'exclude_roi': ('Exclude at ROI edge', 'Исключить на краю ROI', 'הוצאת עצמים בגבול האזור'),
}
_OPTIONS = {
    'none': ('No operation', 'Без обработки', 'ללא עיבוד'),
    'rolling_ball': ('Rolling ball', 'Катящийся шар', 'כדור מתגלגל'),
    'paraboloid': ('Sliding paraboloid', 'Скользящий параболоид', 'פרבולואיד מחליק'),
    'opening': ('White top-hat (opening)', 'White top-hat (размыкание)', 'Top-hat לבן (פתיחה)'),
    'median': ('Median filter', 'Медианный', 'מסנן חציון'),
    'gaussian': ('Gaussian blur', 'Гауссово размытие', 'טשטוש גאוסי'),
    'outliers': ('Replace outliers', 'Замена выбросов', 'החלפת חריגים'),
    'manual': ('Manual range', 'Свой диапазон', 'טווח ידני'),
    'otsu': ('Otsu', 'Оцу', 'אוטסו'), 'li': ('Li', 'Ли', 'לי'),
    'triangle': ('Triangle', 'Треугольник', 'משולש'), 'yen': ('Yen', 'Йен', 'ין'),
    'bright': ('Bright / in range', 'Светлое / в диапазоне', 'בהיר או בתוך הטווח'),
    'dark': ('Dark / outside range', 'Тёмное / вне диапазона', 'כהה או מחוץ לטווח'),
    'erode': ('Erosion', 'Эрозия', 'שחיקה'), 'dilate': ('Dilation', 'Дилатация', 'הרחבה'),
    'open': ('Opening', 'Размыкание', 'פתיחה'), 'close': ('Closing', 'Замыкание', 'סגירה מורפולוגית'),
    'fill': ('Fill holes', 'Заполнить отверстия', 'מילוי חורים'),
}
_ALL = [*_FIELDS.values(), *_OPTIONS.values(), ('No upper limit', 'Без ограничения', 'ללא גבול עליון')]
register_translations({en: ru for en, ru, he in _ALL}, hebrew={en: he for en, ru, he in _ALL})


class ClassicControls(Q.QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = Q.QFormLayout(self)
        layout.setRowWrapPolicy(Q.QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.setFieldGrowthPolicy(Q.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.fields = {}
        self._binary = False
        for key in DEFAULTS:
            label = tr(_FIELDS[key][0])
            if key in CHOICES:
                widget = Q.QComboBox()
                for code in CHOICES[key]:
                    widget.addItem(tr(_OPTIONS[code][0]), code)
                widget.currentIndexChanged.connect(self._sync)
            elif key in LIMITS:
                widget = ParameterSpinBox()
                widget.setRange(*LIMITS[key])
                if key == 'max_area':
                    widget.setSpecialValueText(tr('No upper limit'))
                widget.setButtonSymbols(Q.QAbstractSpinBox.ButtonSymbols.PlusMinus)
                widget.valueChanged.connect(self.changed.emit)
            else:
                widget = Q.QCheckBox(label)
                widget.toggled.connect(self.changed.emit)
            self.fields[key] = widget
            widget.setAccessibleName(label)
            if isinstance(widget, Q.QCheckBox):
                layout.addRow(widget)
            else:
                layout.addRow(label, widget)
        self.set_parameters(DEFAULTS)

    def set_binary(self, active):
        self._binary = active
        self._sync()

    def _sync(self, *_):
        f = self.fields
        for key in ('background', 'filter', 'method', 'polarity'):
            f[key].setEnabled(not self._binary)
        f['radius'].setEnabled(not self._binary and f['background'].currentData() != 'none')
        f['filter_radius'].setEnabled(not self._binary and f['filter'].currentData() != 'none')
        f['outlier_delta'].setEnabled(not self._binary and f['filter'].currentData() == 'outliers')
        for key in ('low', 'high'):
            f[key].setEnabled(not self._binary and f['method'].currentData() == 'manual')
        f['morph_radius'].setEnabled(f['morphology'].currentData() not in ('none', 'fill'))
        self.changed.emit()

    def parameters(self):
        params = {key: (widget.currentData() if key in CHOICES else widget.value()
                        if key in LIMITS else widget.isChecked()) for key, widget in self.fields.items()}
        # Keep unfinished manual edits in the controls, outside the active calculation.
        if (self._binary or params['method'] != 'manual') and params['low'] > params['high']:
            params.update(low=DEFAULTS['low'], high=DEFAULTS['high'])
        return params

    def set_parameters(self, params):
        for key, value in validate_params(params).items():
            widget = self.fields[key]
            blocked = widget.blockSignals(True)
            try:
                if key in CHOICES:
                    widget.setCurrentIndex(widget.findData(value))
                elif key in LIMITS:
                    widget.setValue(value)
                else:
                    widget.setChecked(value)
            finally:
                widget.blockSignals(blocked)
        self._sync()
