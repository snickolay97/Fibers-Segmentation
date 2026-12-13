"""Draw ImageJ-style ROIs on a full source grid over a bounded grayscale preview."""
from html import escape
import math
from pathlib import Path
from threading import Event

import numpy as np

from src.default_settings import ROI_DEFAULTS, TIFF_VIEW_DEFAULTS
from src.image_io import inspect_tiff, read_tiff_region
from .file_revision import file_revision
from .i18n import register_translations, tr
from .qt import QtCore, QtGui, QtWidgets, Signal, Slot
from .widgets import image_pool


_TOOLS = {
    'pan': 'Pan image', 'point': 'Point', 'line': 'Line', 'polyline': 'Polyline',
    'rectangle': 'Rectangle', 'oval': 'Oval', 'polygon': 'Polygon',
}
_ACTIONS = {'undo': 'Undo last vertex', 'finish': 'Finish drawing',
            'reset': 'Clear drawing', 'fit': 'Fit image'}
_DRAG = ('line', 'rectangle', 'oval')
_CHAIN = ('polyline', 'polygon')
_CENTRES = ('point', 'line', 'polyline')
_PAN = 'Drag to pan. Use the wheel to zoom.'
_POINT_HINT = 'Click a pixel centre.'
_STROKE = 'Drag between pixels. Esc cancels.'
_PATH = 'Click vertices. Enter or double-click finishes. Backspace undoes. Esc cancels.'
_OVERVIEW = 'Reduced preview · source coordinates'
_NATIVE = 'Source pixels'
_LOADING = 'Reduced preview · loading pixels…'
_LIMIT = 'Reduced preview · zoom in further'
_COMPRESSED = 'Reduced preview · TIFF decode exceeds 64 MiB'
_CHANGED = 'Reduced preview · TIFF changed. Reopen.'
_UNAVAILABLE = 'Reduced preview · native pixels unavailable'
_TEXT = {
    'Pan image': ('Перемещение', 'הזזה'),
    'Point': ('Точка', 'נקודה'),
    'Line': ('Отрезок', 'קטע'),
    'Polyline': ('Ломаная', 'קו שבור'),
    'Rectangle': ('Прямоугольник', 'מלבן'),
    'Oval': ('Овал', 'אליפסה'),
    'Polygon': ('Многоугольник', 'מצולע'),
    'Undo last vertex': ('Убрать последнюю вершину', 'הסרת הקודקוד האחרון'),
    'Finish drawing': ('Завершить построение', 'סיום השרטוט'),
    'Clear drawing': ('Сбросить построение', 'ניקוי השרטוט'),
    'Fit image': ('Вписать изображение', 'התאמת התמונה'),
    'ROI drawing area': ('Холст для построения областей', 'משטח לשרטוט אזורים'),
    _PAN: ('Перетаскивайте снимок. Колесо меняет масштаб.', 'גררו להזזה. גלגלת העכבר משנה את ההגדלה.'),
    _POINT_HINT: ('Щёлкните по центру пикселя.', 'לחצו על מרכז פיקסל.'),
    _STROKE: ('Протяните от первого пикселя к последнему. Esc отменяет построение.',
              'גררו מהפיקסל הראשון לאחרון. Esc לביטול.'),
    _PATH: ('Щелчок добавляет вершину. Enter или двойной щелчок завершает. Backspace убирает вершину, Esc отменяет.',
            'לחצו להוספת קודקוד. Enter או לחיצה כפולה לסיום. Backspace להסרת קודקוד, Esc לביטול.'),
    _OVERVIEW: ('Уменьшенный обзор · координаты исходника', 'תצוגה מוקטנת · קואורדינטות המקור'),
    _NATIVE: ('Исходные пиксели', 'פיקסלים במקור'),
    _LOADING: ('Уменьшенный обзор · загрузка пикселей…', 'תצוגה מוקטנת · טעינת פיקסלים…'),
    _LIMIT: ('Уменьшенный обзор · увеличьте масштаб', 'תצוגה מוקטנת · הגדילו את התמונה'),
    _COMPRESSED: ('Уменьшенный обзор · декодирование TIFF свыше 64 МиБ',
                  'תצוגה מוקטנת · פענוח TIFF דורש מעל 64 MiB'),
    _CHANGED: ('Уменьшенный обзор · TIFF изменён. Откройте заново.',
               'תצוגה מוקטנת · קובץ TIFF השתנה. פתחו מחדש.'),
    _UNAVAILABLE: ('Уменьшенный обзор · исходные пиксели недоступны',
                   'תצוגה מוקטנת · פיקסלי המקור אינם זמינים'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})

_SELECTED = '#ffbf47'
_DEFAULT = ROI_DEFAULTS['color']
_DRAFT = '#97f785'
_POINT = QtCore.QPointF
_RECT = QtCore.QRectF


def _display_pixels(raw, low, high):
    """Apply the overview's transfer function, clipping values lost to overview averaging."""
    if low == high:
        return raw if raw.dtype == np.uint8 else (raw >> 8).astype(np.uint8)
    # A lookup table bounds floating point scratch space independently of the viewport.
    values = np.arange(1 << (8 * raw.itemsize), dtype=np.float32)
    lut = np.rint((values - low) * (255 / (high - low))).clip(0, 255).astype(np.uint8)
    return lut[raw]


class _RegionSignals(QtCore.QObject):
    ready = Signal(object, object)


class _RegionTask(QtCore.QRunnable):
    """Never hold a widget or create a QPixmap on the decoding thread."""

    def __init__(self, source, shape, bounds, stopped):
        super().__init__()
        self.source, self.shape, self.bounds = source, shape, bounds
        self.stopped = stopped
        self.signals = _RegionSignals()

    def _read(self):
        path, channel, plane, low, high, revision = self.source
        if file_revision(path) != revision:
            return _CHANGED
        info = inspect_tiff(path)
        if (info['height'], info['width']) != self.shape:
            return _CHANGED
        if self.stopped.is_set():
            return None
        raw = read_tiff_region(path, channel, plane, self.bounds)
        if self.stopped.is_set():
            return None
        if file_revision(path) != revision:
            return _CHANGED
        return _display_pixels(raw, low, high)

    def run(self):
        if self.stopped.is_set():
            return
        try:
            result = self._read()
        except BufferError:
            result = _COMPRESSED
        except Exception:
            # Third-party TIFF codecs can raise their own errors. Nothing may
            # escape QRunnable.run into Qt, and the overview remains usable.
            result = _UNAVAILABLE
        if not self.stopped.is_set():
            self.signals.ready.emit(self.stopped, result)


def _icon(key, color):
    pixmap = QtGui.QPixmap(40, 40)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtGui.QPen(color, 1.6, cap=QtCore.Qt.PenCapStyle.RoundCap,
                             join=QtCore.Qt.PenJoinStyle.RoundJoin))

    def line(*vertices):
        painter.drawPolyline(QtGui.QPolygonF([_POINT(*p) for p in vertices]))

    if key == 'pan':
        for _ in range(4):
            line((7, 5), (10, 2), (13, 5))
            line((10, 2), (10, 10))
            painter.translate(20, 0)
            painter.rotate(90)
    elif key == 'point':
        painter.drawEllipse(_POINT(10, 10), 5., 5.)
        painter.setBrush(color)
        painter.drawEllipse(_POINT(10, 10), 1., 1.)
    elif key in ('line', 'polyline', 'polygon'):
        points = {'line': [(4, 16), (16, 4)], 'polyline': [(3, 14), (8, 5), (13, 13), (17, 6)],
                  'polygon': [(3, 7), (12, 3), (17, 10), (11, 16), (4, 15), (3, 7)]}[key]
        line(*points)
        painter.setBrush(color)
        for vertex in points:
            painter.drawEllipse(_POINT(*vertex), 1., 1.)
    elif key == 'rectangle':
        painter.drawRect(3, 4, 14, 12)
    elif key == 'oval':
        painter.drawEllipse(2, 5, 16, 10)
    elif key == 'undo':
        line((7, 4), (3, 8), (7, 12))
        line((3, 8), (13, 8), (16, 11), (16, 16))
    elif key == 'finish':
        line((3, 10), (8, 15), (17, 5))
    elif key == 'reset':
        line((5, 5), (15, 15))
        line((5, 15), (15, 5))
    elif key == 'fit':
        for _ in range(4):
            line((3, 7), (3, 3), (7, 3))
            painter.translate(20, 0)
            painter.rotate(90)
    painter.end()
    return QtGui.QIcon(pixmap)


class _MaskItem(QtWidgets.QGraphicsItem):
    """Paint the binary support directly, including holes and disconnected pixels."""

    def __init__(self, roi, color, selected):
        super().__init__()
        mask = np.ascontiguousarray(roi['mask'], dtype=np.uint8)
        h, w = mask.shape
        self.image = QtGui.QImage(mask.data, w, h, w, QtGui.QImage.Format.Format_Indexed8).copy()
        color.setAlpha(170 if selected else 115)
        self.image.setColorTable([0, color.rgba()])
        self.setPos(*roi['origin'])

    def boundingRect(self):
        return _RECT(self.image.rect())

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(_POINT(0, 0), self.image)


def _shape(kind, points, color, selected=False, draft=False):
    # Scene coordinates are pixel edges. ImageJ point and line coordinates
    # identify centres. Area paths already specify their exact edge positions.
    offset = .5 if kind in _CENTRES else 0.
    vertices = [_POINT(x + offset, y + offset) for x, y in points]
    path = QtGui.QPainterPath()
    single = len(vertices) == 1
    if single:
        path.addEllipse(_POINT(), 4., 4.)
    elif kind in ('oval', 'rectangle'):
        rect = _RECT(*vertices)
        (path.addEllipse if kind == 'oval' else path.addRect)(rect)
    else:
        path.moveTo(vertices[0])
        for vertex in vertices[1:]:
            path.lineTo(vertex)
        if kind == 'polygon' and not draft:
            path.closeSubpath()
    item = QtWidgets.QGraphicsPathItem(path)
    pen = QtGui.QPen(color, 2.5 if selected else 1.7)
    pen.setCosmetic(True)
    item.setPen(pen)
    if single:
        item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        item.setPos(vertices[0])
    if single or (kind not in _CENTRES and not draft):
        color.setAlpha(150 if single else 55 if selected else 30)
        item.setBrush(color)
    return item


class _View(QtWidgets.QGraphicsView):
    """A scene unit always equals one original pixel, regardless of preview size."""

    viewport_changed = Signal()

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setAccessibleName(tr('ROI drawing area'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QtGui.QColor('#17232c'))
        self.setMouseTracking(True)
        self.setTransformationAnchor(self.ViewportAnchor.NoAnchor)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fitted = True

    def fit(self):
        self.fitted = True
        if not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
            self.viewport_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fitted:
            self.fit()
        else:
            self.viewport_changed.emit()

    def _source(self, pos):
        return self.viewportTransform().inverted()[0].map(pos)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if not delta or self.sceneRect().isEmpty():
            return
        source = self._source(event.position())
        fit = min((self.viewport().width() - 4) / self.sceneRect().width(),
                  (self.viewport().height() - 4) / self.sceneRect().height())
        scale = self.transform().m11() * 1.25 ** max(-5., min(5., delta / 120))
        if scale <= fit:
            self.fit()
        else:
            scale = min(scale, max(fit, 128.))
            self.fitted = False
            self.setTransform(QtGui.QTransform.fromScale(scale, scale))
            centre = _RECT(self.viewport().rect()).center()
            self.centerOn(source + (centre - event.position()) / scale)
            self.viewport_changed.emit()
        self.canvas._hover(self._source(event.position()))
        event.accept()

    def mousePressEvent(self, event):
        if self.canvas.mode == 'pan' or event.button() != QtCore.Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self.setFocus()
        self.canvas._press(self._source(event.position()))
        event.accept()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.canvas._hover(self._source(event.position()))

    def mouseReleaseEvent(self, event):
        if self.canvas.mode not in _DRAG or event.button() != QtCore.Qt.MouseButton.LeftButton:
            return super().mouseReleaseEvent(event)
        self.canvas._release(self._source(event.position()))
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.canvas.mode in _CHAIN and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.canvas._press(self._source(event.position()))
            self.canvas.finish()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        key = QtCore.Qt.Key
        if self.canvas._points:
            if event.key() in (key.Key_Return, key.Key_Enter):
                self.canvas.finish()
                return
            if event.key() == key.Key_Backspace:
                self.canvas.undo()
                return
            if event.key() == key.Key_Escape:
                self.canvas.reset()
                return
        super().keyPressEvent(event)

    def leaveEvent(self, event):
        self.canvas.coordinates.clear()
        super().leaveEvent(event)


class RoiCanvas(QtWidgets.QWidget):
    """Emit geometry only. Naming, persistence and validation belong to the ROI manager."""

    created = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty('helpKey', 'roi_manager')
        self.mode = 'pan'
        self._points, self._overlays = [], []
        self._draft = None
        self._shape = (0, 0)
        self._reduced = False
        self._source = self._pending = self._patch = self._patch_bounds = None
        self._timer = QtCore.QTimer(self, singleShot=True, interval=50)
        self._timer.timeout.connect(self._load_region)
        self.view = _View(self)
        self.view.viewport_changed.connect(self._queue_region)
        for bar in (self.view.horizontalScrollBar(), self.view.verticalScrollBar()):
            bar.valueChanged.connect(self._queue_region)
        self.hint = QtWidgets.QLabel()
        self.hint.setWordWrap(True)
        self.coordinates = QtWidgets.QLabel()
        self.coordinates.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.overview = QtWidgets.QLabel()
        self.overview.setWordWrap(True)
        self.buttons = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(3)
        layout.addLayout(bar)
        group = QtWidgets.QButtonGroup(self)
        for key, title in {**_TOOLS, **_ACTIONS}.items():
            button = self.buttons[key] = QtWidgets.QToolButton()
            button.setAccessibleName(tr(title))
            button.setToolTip(tr(title))
            button.setIconSize(QtCore.QSize(20, 20))
            button.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
            if key in _TOOLS:
                button.setCheckable(True)
                button.setProperty('annotationTool', True)
                group.addButton(button)
                button.clicked.connect(lambda _, mode=key: self.set_mode(mode))
            else:
                if key == 'undo':
                    bar.addStretch()
                action = self.view.fit if key == 'fit' else getattr(self, key)
                button.clicked.connect(action)
            bar.addWidget(button)
        self._icons()
        layout.addWidget(self.view, 1)
        layout.addWidget(self.hint)
        footer = QtWidgets.QHBoxLayout()
        footer.addWidget(self.overview, 1)
        footer.addWidget(self.coordinates)
        layout.addLayout(footer)
        self.set_mode('pan')

    def _icons(self):
        for key, button in self.buttons.items():
            button.setIcon(_icon(key, self.palette().buttonText().color()))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange and hasattr(self, 'buttons'):
            self._icons()
        if event.type() == QtCore.QEvent.Type.FontChange and hasattr(self, '_shape'):
            self._reserve_coordinates()

    def _reserve_coordinates(self):
        # Avoid resizing a fitted scene under the pointer when a digit is added.
        height, width = self._shape
        text = f'X {width}   Y {height}'
        self.coordinates.setMinimumWidth(self.coordinates.fontMetrics().horizontalAdvance(text) + 4)

    def set_mode(self, mode):
        if mode not in _TOOLS:
            raise ValueError(mode)
        self.mode = mode
        self.buttons[mode].setChecked(True)
        modes = QtWidgets.QGraphicsView.DragMode
        self.view.setDragMode(modes.ScrollHandDrag if mode == 'pan' else modes.NoDrag)
        cursors = QtCore.Qt.CursorShape
        self.view.viewport().setCursor(cursors.OpenHandCursor if mode == 'pan' else cursors.CrossCursor)
        hint = _PAN if mode == 'pan' else _POINT_HINT if mode == 'point' else _PATH if mode in _CHAIN else _STROKE
        self.hint.setText(tr(_TOOLS[mode]) + ' · ' + tr(hint))
        self.reset()

    def set_image(self, pixels, shape):
        """Replace the preview and invalidate all detail from previous planes or channels."""
        height, width = map(int, shape)
        if pixels.ndim != 2 or pixels.dtype != np.uint8 or min(height, width, *pixels.shape) <= 0:
            raise ValueError('Expected a non-empty uint8 preview and positive source dimensions')
        raw = np.ascontiguousarray(pixels)
        h, w = raw.shape
        image = QtGui.QImage(raw.data, w, h, w, QtGui.QImage.Format.Format_Grayscale8)
        self._cancel_region()
        self._source = self._patch = self._patch_bounds = None
        self._reduced = (h, w) != (height, width)
        self.reset()
        self._shape = height, width
        self._reserve_coordinates()
        self._overlays.clear()
        scene = self.view.scene()
        scene.clear()
        scene.setSceneRect(0., 0., width, height)
        base = scene.addPixmap(QtGui.QPixmap.fromImage(image.copy()))
        base.setTransform(QtGui.QTransform.fromScale(width / w, height / h))
        base.setShapeMode(QtWidgets.QGraphicsPixmapItem.ShapeMode.BoundingRectShape)
        self.coordinates.clear()
        self._describe(_OVERVIEW if self._reduced else _NATIVE)
        self.view.fit()

    def _describe(self, text):
        h, w = self._shape
        self.overview.setText(f'{tr(text)} · {w} × {h} px')

    def set_source(self, path, channel, plane, low, high, revision=None):
        """Enable optional detail at 1:1 display scale without modifying source coordinates."""
        self._cancel_region()
        self._source = None
        self._discard_patch()
        if not self._reduced:
            return
        try:
            path = Path(path).resolve()
            revision = file_revision(path) if revision is None else tuple(revision)
            if None in revision or not 0 <= low <= high <= 65535:
                raise ValueError
        except (TypeError, ValueError, RuntimeError, OSError):
            self._describe(_UNAVAILABLE)
            return
        self._source = (path, channel, plane, int(low), int(high), revision)
        self._describe(_OVERVIEW)
        self._queue_region()

    def showEvent(self, event):
        super().showEvent(event)
        self._queue_region()

    def hideEvent(self, event):
        self._cancel_region()
        self._discard_patch()
        super().hideEvent(event)

    def _cancel_region(self):
        self._timer.stop()
        if self._pending is not None:
            self._pending[0].set()
            self._pending = None

    def _discard_patch(self):
        if self._patch is not None:
            self.view.scene().removeItem(self._patch)
            self._patch = self._patch_bounds = None

    def _visible(self):
        rect = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        h, w = self._shape
        return (max(0, math.floor(rect.left())), max(0, math.floor(rect.top())),
                min(w, math.ceil(rect.right())), min(h, math.ceil(rect.bottom())))

    @staticmethod
    def _covers(bounds, visible):
        x, y, right, bottom = visible
        return bool(bounds and bounds[0] <= x and bounds[1] <= y and bounds[2] >= right and bounds[3] >= bottom)

    def _queue_region(self, *_):
        if not self._source or not self.isVisible():
            return
        if self.view.transform().m11() * self.view.devicePixelRatioF() < 1 - 1e-6:
            self._cancel_region()
            self._discard_patch()
            self._describe(_OVERVIEW)
            return
        visible = self._visible()
        if self._pending and self._covers(self._pending[1], visible):
            return
        self._cancel_region()
        if not self._covers(self._patch_bounds, visible):
            self._discard_patch()
            self._describe(_LOADING)
        self._timer.start()

    def _load_region(self):
        if not self._source or not self.isVisible():
            return
        visible = self._visible()
        if self._covers(self._patch_bounds, visible):
            try:
                if file_revision(self._source[0]) == self._source[-1]:
                    return
            except OSError:
                pass
            self._discard_patch()
            self._describe(_CHANGED)
            self._source = None
            return
        x, y, right, bottom = visible
        budget = TIFF_VIEW_DEFAULTS['region_pixels']
        if x >= right or y >= bottom or (right - x) * (bottom - y) > budget:
            self._describe(_LIMIT)
            return
        # A small border permits short drags without a fresh TIFF read.
        h, w = self._shape
        bounds = max(0, x - 48), max(0, y - 48), min(w, right + 48), min(h, bottom + 48)
        if (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) > budget:
            bounds = visible
        token = Event()
        self._pending = token, bounds
        task = _RegionTask(self._source, self._shape, bounds, token)
        task.signals.ready.connect(self._region_ready, QtCore.Qt.ConnectionType.QueuedConnection)
        image_pool().start(task)

    @Slot(object, object)
    def _region_ready(self, token, result):
        if not self._pending or self._pending[0] is not token or not self.isVisible():
            return
        _, bounds = self._pending
        self._pending = None
        if not self._covers(bounds, self._visible()):
            self._queue_region()
            return
        try:
            if file_revision(self._source[0]) != self._source[-1]:
                result = _CHANGED
        except OSError:
            result = _UNAVAILABLE
        if isinstance(result, str):
            self._source = None
            self._describe(result)
            return
        h, w = result.shape
        image = QtGui.QImage(result.data, w, h, w, QtGui.QImage.Format.Format_Grayscale8)
        pixmap = QtGui.QPixmap.fromImage(image.copy())
        if pixmap.isNull():
            self._describe(_UNAVAILABLE)
            return
        self._patch_bounds = bounds
        self._patch = self.view.scene().addPixmap(pixmap)
        self._patch.setShapeMode(QtWidgets.QGraphicsPixmapItem.ShapeMode.BoundingRectShape)
        self._patch.setPos(*bounds[:2])
        self._patch.setZValue(.5)
        self._describe(_NATIVE)

    def set_rois(self, rois, selected_ids):
        scene = self.view.scene()
        for item in self._overlays:
            scene.removeItem(item)
        self._overlays.clear()
        selected_ids = set(selected_ids)
        for roi in rois:
            if not roi.get('visible', True):
                continue
            selected = roi['id'] in selected_ids
            color = QtGui.QColor(_SELECTED if selected else roi.get('color') or _DEFAULT)
            if not color.isValid():
                color = QtGui.QColor(_DEFAULT)
            if roi['kind'] == 'mask':
                item = _MaskItem(roi, color, selected)
            else:
                item = _shape(roi['kind'], roi['points'], color, selected)
            item.setZValue(2 if selected else 1)
            name = roi.get('name', '')
            item.setToolTip(f'<span>{escape(name)}</span>' if '<' in name else name)
            self._overlays.append(item)
            scene.addItem(item)

    def _snap(self, pos, clamp=False):
        h, w = self._shape
        x, y = pos.x(), pos.y()
        if not w or not h:
            return None
        if self.mode == 'polygon':
            # Allow a corner on the exclusive right or bottom edge.
            x, y = math.floor(x + .5), math.floor(y + .5)
        else:
            x, y = math.floor(x), math.floor(y)
            w, h = w - 1, h - 1
        if not clamp and not (0 <= x <= w and 0 <= y <= h):
            return None
        return [max(0, min(w, x)), max(0, min(h, y))]

    def _press(self, pos):
        point = self._snap(pos)
        if point is None:
            return
        if self.mode == 'point':
            self.created.emit(dict(kind='point', points=[point]))
        elif self.mode in _CHAIN:
            if self._points and self._points[-1] == point:
                return
            self._points.append(point)
            self._redraw(self._points)
        elif self.mode in _DRAG:
            self._points = [point]
            self._redraw(self._endpoints(point))

    def _endpoints(self, last):
        first = self._points[0]
        if self.mode == 'line':
            return [first, last]
        # Include the cells at both ends even when dragging up or to the left.
        return [[min(a, b) for a, b in zip(first, last)],
                [max(a, b) + 1 for a, b in zip(first, last)]]

    def _hover(self, pos):
        point = self._snap(pos)
        self.coordinates.setText(f'X {point[0]}   Y {point[1]}' if point else '')
        if self._points:
            last = self._snap(pos, clamp=True)
            self._redraw(self._endpoints(last) if self.mode in _DRAG else self._points + [last])

    def _release(self, pos):
        if not self._points:
            return
        points = self._endpoints(self._snap(pos, clamp=True))
        self.reset()
        if points[0] != points[1]:
            self.created.emit(dict(kind=self.mode, points=points))

    def _redraw(self, points):
        scene = self.view.scene()
        if self._draft is not None:
            scene.removeItem(self._draft)
            self._draft = None
        if points:
            self._draft = _shape(self.mode, points, QtGui.QColor(_DRAFT), draft=True)
            self._draft.setZValue(3)
            scene.addItem(self._draft)
        self.buttons['reset'].setEnabled(bool(self._points))
        self.buttons['undo'].setEnabled(self.mode in _CHAIN and bool(self._points))
        self.buttons['finish'].setEnabled(self.mode in _CHAIN and len(self._points) >= (3 if self.mode == 'polygon' else 2))

    def undo(self):
        if self.mode in _CHAIN and self._points:
            self._points.pop()
            self._redraw(self._points)

    def reset(self):
        self._points = []
        self._redraw([])

    def finish(self):
        if not self.buttons['finish'].isEnabled():
            return
        points = self._points
        if self.mode == 'polygon' and points[0] == points[-1]:
            points = points[:-1]
            if len(points) < 3:
                return
        self.reset()
        self.created.emit(dict(kind=self.mode, points=points))
