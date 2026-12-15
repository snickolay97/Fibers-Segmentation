"""Read-only comparisons of YOLO contour conventions before a versioned import."""

from pathlib import Path
from threading import Event

import cv2
import numpy as np

from src.label_profiles import PROFILE_FILENAME, INVALID, label_files, verify_profile
from src.partition_geometry import png_shape
from src.tile_edits import tile_artifact_path
from src.yolo_polygons import iter_polygons, rasterize_polygon, validate_indices

from . import service
from .help import attach_help
from .i18n import register_translations, tr
from .qt import QtCore, QtGui, QtWidgets, Signal
from .widgets import MAX_NATIVE_VIEW_PIXELS, image_pool


TEXT = {
    'Import YOLO…': ('Импорт YOLO…', 'ייבוא YOLO…'),
    'Measure from TXT': ('Измерить по TXT', 'מדידה לפי TXT'),
    'Discard import': ('Отменить импорт', 'ביטול הייבוא'),
    'Discard this draft? Current measurements and all saved files will stay in the project.': (
        'Отменить этот черновик? Текущие измерения и все сохранённые файлы останутся в проекте.',
        'לבטל טיוטה זו? המדידות הנוכחיות וכל הקבצים השמורים יישארו בפרויקט.'),
    'Select a folder of YOLO polygon TXT files': (
        'Выберите папку с контурами YOLO в формате TXT', 'בחירת תיקייה של קובצי TXT עם מצולעי YOLO'),
    'Compare YOLO contours': ('Сравнение контуров YOLO', 'השוואת קווי מתאר של YOLO'),
    'Draft': ('Черновик', 'טיוטה'),
    'Active annotations': ('Активная разметка', 'תיוגים פעילים'),
    'Pixel edges': ('Границы пикселей', 'גבולות פיקסלים'),
    'Pixel indices': ('Индексы пикселей', 'אינדקסים של פיקסלים'),
    'Historical fill': ('Прежняя заливка', 'מילוי היסטורי'),
    'Measure only active tiles with TXT files? Tiles without TXT files will be skipped.': (
        'Измерить только активные тайлы с разметкой TXT? Тайлы без TXT будут пропущены.',
        'למדוד רק אריחים פעילים עם קובצי TXT? אריחים ללא קובצי TXT ידולגו.'),
    'Use TXT contours and detect objects automatically on tiles without TXT files?': (
        'Использовать контуры TXT, а на тайлах без TXT искать объекты автоматически?',
        'להשתמש בקווי מתאר מקובצי TXT ולזהות עצמים אוטומטית באריחים ללא קובצי TXT?'),
    'A new version will use this draft. Earlier mask edits and manual classes stay in the previous version.': (
        'Новая версия будет использовать этот черновик. Прежние правки масок и ручные классы останутся в предыдущей версии.',
        'הגרסה החדשה תשתמש בטיוטה זו. עריכות קודמות של מסכות וסיווגים ידניים יישארו בגרסה הקודמת.'),
    'Earlier mask edits and manual classes stay in the previous version.': (
        'Прежние правки масок и ручные классы останутся в предыдущей версии.',
        'עריכות קודמות של מסכות וסיווגים ידניים יישארו בגרסה הקודמת.'),
    'One rule applies to the whole folder. Check the source before choosing.': (
        'Для всей папки действует одно правило. Перед выбором уточните, как получены координаты.',
        'כלל אחד יחול על כל התיקייה. לפני הבחירה בדקו כיצד התקבלו הקואורדינטות.'),
    'A pixel counts if its centre falls inside the outline.': (
        'Пиксель учитывается, если его центр попадает внутрь контура.',
        'פיקסל נכלל אם מרכזו נמצא בתוך קו המתאר.'),
    'For contours exported from a mask. The outermost pixel indices are included.': (
        'Для контуров из готовой маски. Учитываются оба крайних пикселя.',
        'לקווי מתאר שיוצאו ממסכה. הפיקסלים בקצוות נכללים.'),
    'Blue shows the selected region before local Otsu. Orange marks pixels included only in that view. Measured areas can differ.': (
        'Синим показана область до локального Оцу. Оранжевые пиксели входят только в этот вариант. Измеренная площадь может отличаться.',
        'בכחול מוצג השטח לפני סף אוטסו מקומי. פיקסלים בכתום נכללים רק באפשרות זו. השטח הנמדד עשוי להיות שונה.'),
    'The draft becomes active only after successful measurement.': (
        'Черновик станет активным только после успешного измерения.',
        'הטיוטה תהפוך לפעילה רק לאחר מדידה מוצלחת.'),
    'Importing replaces the previous draft. Saved files stay in the project.': (
        'Импорт заменит предыдущий черновик. Сохранённые файлы останутся в проекте.',
        'הייבוא יחליף את הטיוטה הקודמת. הקבצים השמורים יישארו בפרויקט.'),
    'Check contours…': ('Проверка контуров…', 'בדיקת קווי מתאר…'),
    'Recorded rule: {name}': ('Сохранённое правило: {name}', 'כלל שמור: {name}'),
    'Save draft': ('Сохранить черновик', 'שמירת טיוטה'),
    'Line {n} · class {k}': ('Строка {n} · класс {k}', 'שורה {n} · מחלקה {k}'),
    'Empty file': ('Пустой файл', 'קובץ ריק'),
    'No TXT files match active tiles in this dataset. Check the file names.': (
        'Нет файлов TXT для активных тайлов набора. Проверьте имена файлов.',
        'לא נמצאו קובצי TXT המתאימים לאריחים הפעילים במערך. בדקו את שמות הקבצים.'),
    'Active tiles with TXT: {matched}/{total} · empty: {empty} · excluded: {excluded} · unmatched files: {extra}': (
        'Активные тайлы с TXT: {matched}/{total} · пустых: {empty} · исключённых: {excluded} · лишних файлов: {extra}',
        'אריחים פעילים עם TXT: {matched}/{total} · ריקים: {empty} · מוחרגים: {excluded} · קבצים ללא התאמה: {extra}'),
    'Indices unavailable · {file}, line {n} · {why}': (
        'Индексы недоступны · {file}, строка {n} · {why}',
        'אינדקסים אינם זמינים · {file}, שורה {n} · {why}'),
    'Valid pixels: {n}': ('Допустимых пикселей: {n}', 'פיקסלים תקפים: {n}'),
    'Cannot preview this native tile. Check the image and ownership mask (limit: 32 MP).': (
        'Предпросмотр тайла недоступен. Проверьте исходное изображение и маску принадлежности (до 32 Мп).',
        'תצוגה מקדימה אינה זמינה. בדקו את תמונת המקור ומסכת השיוך (עד 32 מגה־פיקסל).'),
    'The TXT files changed. Open the folder again.': (
        'Файлы TXT изменились. Откройте папку заново.', 'קובצי TXT השתנו. פתחו את התיקייה שוב.'),
}
register_translations({key: ru for key, (ru, he) in TEXT.items()},
                      hebrew={key: he for key, (ru, he) in TEXT.items()})

PROFILES = {'pixel_edges': 'Pixel edges', 'pixel_indices': 'Pixel indices'}


def annotation_status(dataset):
    """Identify the exact set that the next extraction will use."""
    draft = dataset.get('pending_labels')
    if draft is not None and (not isinstance(draft, dict) or not isinstance(draft.get('folder'), str)):
        return tr(INVALID)
    folder = draft.get('folder') if draft else dataset.get('labels_dir')
    if not folder:
        return ''
    profile = (draft or dataset).get('polygon_profile', 'legacy')
    if not isinstance(folder, str) or profile not in ('pixel_edges', 'pixel_indices', 'legacy'):
        return tr(INVALID)
    return ' · '.join((tr('Draft' if draft else 'Active annotations'), Path(folder).name,
                      tr(PROFILES.get(profile, 'Historical fill'))))


def _scan(dataset, source, cancelled):
    """Validate the entire folder, including matched but currently excluded tiles."""
    signature = service.content_signature(source)
    records = service.tile_records(dataset)
    files = label_files(source, records)
    recorded = verify_profile(source, records) if (source / PROFILE_FILENAME).exists() else None
    if recorded and recorded not in PROFILES:
        raise ValueError(tr(INVALID))
    rows, blanks, incompatible = [], [], ''
    active = excluded = matched = 0
    for record in records:
        if cancelled():
            return
        active += not record['excluded']
        name = Path(record['filename']).with_suffix('.txt').name
        txt = files.pop(name, None)
        if txt is None:
            continue
        count = 0
        for line, cls, points in iter_polygons(txt, 'pixel_edges'):
            if cancelled():
                return
            if not incompatible:
                try:
                    validate_indices(points, record['transform']['output_shape'])
                except ValueError as error:
                    incompatible = tr('Indices unavailable · {file}, line {n} · {why}',
                                      file=name, n=line, why=error)
            if not record['excluded']:
                rows.append((name, record, line, cls, points))
            count += 1
        if record['excluded']:
            excluded += 1
        else:
            matched += 1
            if not count:
                blanks.append((name, record, None, None, None))
    if not matched:
        raise ValueError(tr('No TXT files match active tiles in this dataset. Check the file names.'))
    if signature != service.content_signature(source):
        raise ValueError(tr('The TXT files changed. Open the folder again.'))
    summary = tr('Active tiles with TXT: {matched}/{total} · empty: {empty} · excluded: {excluded} · unmatched files: {extra}',
                 matched=matched, total=active, empty=len(blanks), excluded=excluded, extra=len(files))
    allowed = {recorded} if recorded else set(PROFILES)
    if incompatible:
        allowed.discard('pixel_indices')
    if recorded:
        stored = tr('Recorded rule: {name}', name=tr(PROFILES[recorded]))
        incompatible = '\n'.join(filter(None, (stored, incompatible)))
    return signature, rows + blanks, allowed, incompatible, summary


def _render(dataset, row, cancelled):
    """Compare one polygon in two aligned, bounded views. Count before display resizing."""
    name, record, line, cls, points = row
    transform = record['transform']
    shape = tuple(transform['native_crop_shape'])
    model = transform['output_shape']
    native, valid_path = (tile_artifact_path(dataset['path'], record, key)
                          for key in ('native_filename', 'valid_mask'))
    error = tr('Cannot preview this native tile. Check the image and ownership mask (limit: 32 MP).')
    if shape[0] * shape[1] > MAX_NATIVE_VIEW_PIXELS or png_shape(native) != shape or png_shape(valid_path) != shape:
        raise ValueError(error)
    gray = cv2.imdecode(np.frombuffer(native.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
    valid = cv2.imdecode(np.frombuffer(valid_path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
    if (gray is None or valid is None or gray.shape != shape or valid.shape != shape
            or np.count_nonzero(valid) != record['valid_pixels'] or np.any((valid != 0) & (valid != 255))):
        raise ValueError(error)
    masks = {}
    for key in PROFILES:
        if cancelled():
            return
        if points is None:
            masks[key] = (0, 0, np.zeros((0, 0), bool))
            continue
        if key == 'pixel_indices':
            try:
                validate_indices(points, model)
            except ValueError:
                continue
        x, y, mask = rasterize_polygon(points, key, shape, model, cancelled=cancelled)
        h, w = mask.shape
        masks[key] = (x, y, mask & (valid[y:y+h, x:x+w] > 0))
    h, w = shape
    support = [(x, y, x+m.shape[1], y+m.shape[0]) for x, y, m in masks.values() if m.size]
    if support:
        left, top, right, bottom = zip(*support)
        margin = max(4, max(max(right)-min(left), max(bottom)-min(top)) // 6)
        x0, y0 = max(0, min(left)-margin), max(0, min(top)-margin)
        x1, y1 = min(w, max(right)+margin), min(h, max(bottom)+margin)
    else:
        x0, y0, x1, y1 = 0, 0, w, h
    # Sample the same source centres in both panes, without allocating full RGB tiles.
    step = max(1, (max(x1-x0, y1-y0)+1023)//1024)
    sample = np.s_[y0:y1:step, x0:x1:step]
    background = gray[sample].copy()
    background[valid[sample] == 0] //= 4
    shades = {}
    for key, (x, y, mask) in masks.items():
        shade = np.zeros(background.shape, dtype=bool)
        if mask.size:
            dx, dy = (x0-x) % step, (y0-y) % step
            column, start = (x+dx-x0)//step, (y+dy-y0)//step
            patch = mask[dy::step, dx::step]
            shade[start:start+patch.shape[0], column:column+patch.shape[1]] = patch
        shades[key] = shade
    frames = {}
    shared = np.logical_and.reduce(list(shades.values()))
    for key, shade in shades.items():
        rgb = cv2.cvtColor(background, cv2.COLOR_GRAY2RGB)
        rgb[shared] = rgb[shared]//2 + np.array([8, 78, 127], np.uint8)
        unique = shade & ~shared
        rgb[unique] = rgb[unique]//4 + np.array([192, 88, 0], np.uint8)
        frame = QtGui.QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0],
                             QtGui.QImage.Format.Format_RGB888).copy()
        frames[key] = int(masks[key][2].sum()), frame
    return frames


class _Task(QtCore.QRunnable):
    class Signals(QtCore.QObject):
        done = Signal(int, object, str)

    def __init__(self, token, operation, *args):
        super().__init__()
        self.token, self.operation, self.args = token, operation, args
        self.signals = self.Signals()
        self.stop = Event()

    def run(self):
        if self.stop.is_set():
            return
        try:
            result = self.operation(*self.args, self.stop.is_set)
        except Exception as error:
            self.signals.done.emit(self.token, None, str(error))
        else:
            self.signals.done.emit(self.token, result, '')


class _Pane(QtWidgets.QLabel):
    """Preserve the aspect ratio and keep pixel edges sharp when enlarging a crop."""

    def __init__(self):
        super().__init__()
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(150, 112)
        ignored = QtWidgets.QSizePolicy.Policy.Ignored
        self.setSizePolicy(ignored, ignored)
        self.image = None

    def set_frame(self, image):
        self.image = image
        if image is not None:
            self.setPixmap(QtGui.QPixmap.fromImage(image).scaled(self.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio))
        else:
            self.clear()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.set_frame(self.image)

def _caption(text=''):
    label = QtWidgets.QLabel(text)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class ContourImportDialog(QtWidgets.QDialog):
    """Wait for a reviewed preview and an explicit convention before enabling import."""

    def __init__(self, dataset, source, parent=None):
        super().__init__(parent)
        self.dataset, self.source = dataset, Path(source)
        self.setWindowTitle(tr('Compare YOLO contours'))
        self.setSizeGripEnabled(True)
        self.resize(780, 570)
        self.ready = False
        self._task, self._token = None, 0
        self.signature, self._items, self._reason = None, [], ''
        self.counts, self.images, self.choices, self.totals = {}, {}, {}, {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_caption(tr('One rule applies to the whole folder. Check the source before choosing.')))
        self.summary = _caption()
        self.summary.setToolTip(str(self.source))
        layout.addWidget(self.summary)
        self.rows = QtWidgets.QComboBox()
        self.rows.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.rows.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.rows.setAccessibleName(tr('Compare YOLO contours'))
        self.rows.currentIndexChanged.connect(self._select)
        layout.addWidget(self.rows)
        grid = QtWidgets.QGridLayout()
        layout.addLayout(grid, 1)
        for column, (key, title) in enumerate(PROFILES.items()):
            choice = QtWidgets.QRadioButton(tr(title))
            choice.setEnabled(False)
            choice.toggled.connect(self._update_apply)
            self.choices[key] = choice
            self.images[key], self.totals[key] = _Pane(), _caption()
            hint = ('A pixel counts if its centre falls inside the outline.' if key == 'pixel_edges' else
                    'For contours exported from a mask. The outermost pixel indices are included.')
            grid.addWidget(attach_help(choice, 'measure_objects'), 0, column)
            grid.addWidget(_caption(tr(hint)), 1, column)
            grid.addWidget(self.images[key], 2, column)
            grid.addWidget(self.totals[key], 3, column)
            grid.setColumnStretch(column, 1)
        grid.setRowStretch(2, 1)
        layout.addWidget(_caption(tr('Blue shows the selected region before local Otsu. Orange marks pixels included only in that view. Measured areas can differ.')))
        self.notice = _caption()
        self.notice.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.notice)
        layout.addWidget(_caption(tr('The draft becomes active only after successful measurement.')))
        if dataset.get('pending_labels'):
            layout.addWidget(_caption(tr('Importing replaces the previous draft. Saved files stay in the project.')))
        buttons = QtWidgets.QDialogButtonBox()
        self.apply_button = buttons.addButton(tr('Save draft'), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setAutoDefault(False)
        buttons.addButton(tr('Cancel'), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._start(_scan, self.source)

    def _interrupt(self):
        self._token += 1
        if self._task:
            self._task.stop.set()
            self._task = None

    def _start(self, operation, arg):
        self._interrupt()
        self.ready = False
        self.apply_button.setEnabled(False)
        self.notice.setText(tr('Check contours…'))
        self.counts.clear()
        for key in PROFILES:
            self.choices[key].setEnabled(False)
            self.images[key].set_frame(None)
            self.totals[key].clear()
        self._task = _Task(self._token, operation, self.dataset, arg)
        self._task.signals.done.connect(self._finish)
        image_pool().start(self._task)

    def _finish(self, token, result, error):
        if token != self._token:
            return
        self._task = None
        if error or result is None:
            self.notice.setText(error)
        elif self.signature is None:
            self.signature, self._items, self._allowed, self._reason, summary = result
            self.summary.setText(summary)
            with QtCore.QSignalBlocker(self.rows):
                for name, _, line, cls, _ in self._items:
                    detail = tr('Line {n} · class {k}', n=line, k=cls) if line else tr('Empty file')
                    self.rows.addItem(name + '  ·  ' + detail)
            self._select(0)
            return
        else:
            self.notice.setText(self._reason)
            for key, (count, frame) in result.items():
                self.images[key].set_frame(frame)
                self.totals[key].setText(tr('Valid pixels: {n}', n=count))
                self.counts[key] = count
                self.choices[key].setEnabled(key in self._allowed)
        self.ready = True
        self._update_apply()

    def _select(self, index):
        if 0 <= index < len(self._items):
            self._start(_render, self._items[index])

    @property
    def profile(self):
        return next((key for key, button in self.choices.items()
                     if button.isChecked() and button.isEnabled()), None)

    def _update_apply(self):
        self.apply_button.setEnabled(self.ready and self.profile is not None)

    def accept(self):
        if self.apply_button.isEnabled():
            super().accept()

    def done(self, result):
        self._interrupt()
        super().done(result)
