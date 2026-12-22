"""Localized SAM mode descriptions and full-tile grid controls."""
from .i18n import register_translations, tr
from .qt import QtCore, QtWidgets


_HINTS = {
    'interactive': 'Mark one object with + inside and − on the background, or draw a box around it.',
    'amg': 'AMG places points on a regular grid to find multiple objects. Increase the point density on the Model tab.',
    'ais': 'AIS uses the μSAM decoder to separate objects automatically. No points or boxes are needed.',
}
_GRID = 'Annotation grid'
_AMG = 'AMG · Point grid'
_AIS = 'AIS · Instance decoder'
_EMPTY_AMG = 'AMG found no masks. Try a denser point grid on the Model tab or switch to interactive prompts.'
_EMPTY_AIS = 'AIS found no masks. Try interactive prompts to mark a specific object.'
_NATIVE = 'Native · {w} × {h}'
_MODEL = 'Model grid · {w} × {h}'
_CAPTION = 'Model grid · masks saved in native pixels'
_DETAIL = 'Choose the grid for drawing and SAM in this editor. Black padding is excluded. Use Native to check fine details.'
register_translations({
    'Point removed.': 'Точка удалена.',
    _HINTS['interactive']: 'Отметьте один объект. Поставьте «+» внутри, «−» на фоне или обведите объект рамкой.',
    _HINTS['amg']: 'AMG расставляет точки по сетке и ищет сразу несколько объектов. Плотность точек задаётся на вкладке «Модель».',
    _HINTS['ais']: 'AIS автоматически разделяет объекты с помощью декодера μSAM. Точки и рамки не нужны.',
    _GRID: 'Сетка',
    _AMG: 'AMG · Сетка точек',
    _AIS: 'AIS · Декодер объектов',
    _EMPTY_AMG: 'AMG не нашёл масок. Увеличьте плотность точек на вкладке «Модель» или выберите «Интерактивные подсказки».',
    _EMPTY_AIS: 'AIS не нашёл масок. Выберите «Интерактивные подсказки», чтобы отметить конкретный объект.',
    _NATIVE: 'Исходная · {w} × {h}',
    _MODEL: 'Сетка модели · {w} × {h}',
    _CAPTION: 'Сетка модели · маски сохраняются в исходных пикселях',
    _DETAIL: 'Выберите сетку для рисования и SAM в этом редакторе. Чёрные поля исключены. Проверяйте тонкие детали на исходной сетке.',
}, hebrew={
    'Point removed.': 'הנקודה הוסרה.',
    _HINTS['interactive']: 'סמנו עצם אחד בעזרת + בתוכו ו־− ברקע, או ציירו מלבן סביבו.',
    _HINTS['amg']: 'AMG מציב נקודות ברשת ומאתר כמה עצמים. אפשר לשנות את צפיפות הנקודות בלשונית המודל.',
    _HINTS['ais']: 'AIS מפריד עצמים אוטומטית בעזרת המפענח של μSAM. אין צורך בנקודות או במלבנים.',
    _GRID: 'רשת',
    _AMG: 'AMG · רשת נקודות',
    _AIS: 'AIS · מפענח עצמים',
    _EMPTY_AMG: 'לא נמצאו מסכות ב־AMG. הגדילו את צפיפות הנקודות בלשונית המודל או עברו להנחיות אינטראקטיביות.',
    _EMPTY_AIS: 'לא נמצאו מסכות ב־AIS. עברו להנחיות אינטראקטיביות כדי לסמן עצם מסוים.',
    _NATIVE: 'מקורית · {w} × {h}',
    _MODEL: 'רשת המודל · {w} × {h}',
    _CAPTION: 'רשת המודל · המסכות נשמרות בפיקסלים המקוריים',
    _DETAIL: 'בחרו רשת לציור ול־SAM בעורך הנוכחי. השוליים השחורים אינם נכללים. בדקו פרטים עדינים ברשת המקורית.',
})


def mode_label(mode):
    return tr({'amg': _AMG, 'ais': _AIS, 'interactive': 'Interactive prompts'}[mode])


def describe_mode(combo, hint):
    for i in range(combo.count()):
        combo.setItemData(i, tr(_HINTS[combo.itemData(i)]), QtCore.Qt.ItemDataRole.ToolTipRole)
    description = combo.currentData(QtCore.Qt.ItemDataRole.ToolTipRole)
    hint.setText(description)
    combo.setToolTip(description)
    combo.setAccessibleDescription(description)


def empty_result(mode):
    if mode == 'amg':
        return tr(_EMPTY_AMG)
    if mode == 'ais':
        return tr(_EMPTY_AIS)
    return tr('The model returned an empty mask. Try a tighter box or another point inside the object.')


class GridSelector(QtWidgets.QComboBox):
    def __init__(self, *, prefer_model):
        super().__init__()
        self.setAccessibleName(tr(_GRID))
        self.setProperty('helpKey', 'training_annotations')
        self.setSizeAdjustPolicy(self.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(6)
        self.prefer_model = prefer_model
        self.bind(None)

    def bind(self, session):
        from .sam_grid import model_side
        with QtCore.QSignalBlocker(self):
            self.clear()
            self.setEnabled(False)
            if session is None:
                return
            h, w = session.image.shape
            self.addItem(tr(_NATIVE, w=w, h=h), 'native')
            try:
                side = model_side(session, for_display=True)
            except ValueError as error:
                self.setToolTip(str(error))
                return
            self.addItem(tr(_MODEL, w=side, h=side), 'model')
            self.setToolTip(tr(_DETAIL))
            self.setEnabled(True)

    def reflect(self, grid):
        with QtCore.QSignalBlocker(self):
            self.setCurrentIndex(self.findData('model' if grid is not None else 'native'))

    def model_caption(self):
        return tr(_CAPTION)
