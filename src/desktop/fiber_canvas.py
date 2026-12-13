"""Inspect a native crop and edit its fibre axis in pixel-centre coordinates."""

from collections import deque
import math

import numpy as np

from src.default_settings import FIBER_DEFAULTS
from .i18n import register_translations, tr
from .image_controls import describe, tool_icon
from .image_levels import display_image, grayscale_image
from .qt import QtCore, QtGui, QtWidgets, Signal
from .roi_canvas import _icon as _drawing_icon


_TOOLS = {'move': 'Move vertex', 'add': 'Insert vertex', 'delete': 'Delete vertex',
          'new': 'New axis', 'pan': 'Pan image'}
_ACTIONS = {'finish': 'Accept axis', 'cancel': 'Discard draft',
            'undo': 'Undo edit', 'fit': 'Fit image'}
_HINTS = {
    'move': 'Drag a vertex. Use the wheel to zoom.',
    'add': 'Click to insert a vertex in the nearest segment.',
    'delete': 'Click a vertex to remove it.',
    'new': 'Click vertices. Enter or double-click to finish. Esc to cancel.',
    'pan': 'Drag to pan. Use the wheel to zoom.',
}
_LAYERS = {
    'mask': ('Outline', '#18ecff'), 'manual': ('Additions', '#ff60c0'),
    'skeleton': ('Skeleton', '#c39aff'), 'nodes': ('Nodes', '#ffffff'),
    'axis': ('Axis', '#ffcb43'), 'accepted': ('Accepted sections', '#47ed85'),
    'rejected': ('Excluded', '#ff5148'),
}
_LIMIT = 'Axis vertex limit reached ({limit}). Remove a vertex to continue.'
_HIDDEN = 'Show the axis to edit it.'
_TEXT = {
    'Fiber axis editor': ('Редактор оси волокна', 'עורך ציר הסיב'),
    'Move vertex': ('Переместить вершину', 'הזזת קודקוד'),
    'Insert vertex': ('Добавить вершину', 'הוספת קודקוד'),
    'Delete vertex': ('Удалить вершину', 'מחיקת קודקוד'),
    'New axis': ('Новая ось', 'ציר חדש'),
    'Accept axis': ('Принять ось', 'אישור הציר'),
    'Discard draft': ('Отбросить черновик', 'ביטול הטיוטה'),
    'Undo edit': ('Отменить правку', 'ביטול עריכה'),
    'Outline': ('Контур', 'מתאר'),
    'Additions': ('Достройки', 'תוספות'),
    'Skeleton': ('Скелет', 'שלד'),
    'Nodes': ('Узлы', 'צמתים'),
    'Axis': ('Ось', 'ציר'),
    'Accepted sections': ('Принятые', 'התקבלו'),
    _HINTS['move']: ('Перетащите вершину. Колесо меняет масштаб.',
                     'גררו קודקוד. גלגלת העכבר משנה את ההגדלה.'),
    _HINTS['add']: ('Щелчок вставляет вершину в ближайшее звено.',
                    'לחצו להוספת קודקוד למקטע הקרוב ביותר.'),
    _HINTS['delete']: ('Щёлкните по вершине для удаления.', 'לחצו על קודקוד למחיקה.'),
    _HINTS['new']: ('Щёлкайте по вершинам. Enter или двойной щелчок завершает, Esc отменяет.',
                    'לחצו להוספת קודקודים. Enter או לחיצה כפולה לסיום, Esc לביטול.'),
    _LIMIT: ('Достигнут предел вершин оси ({limit}). Удалите вершину для продолжения.',
             'הגעתם למספר הקודקודים המרבי בציר ({limit}). מחקו קודקוד כדי להמשיך.'),
    _HIDDEN: ('Включите слой оси для редактирования.', 'הציגו את הציר כדי לערוך אותו.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})

_POINT = QtCore.QPointF
_LEFT = QtCore.Qt.MouseButton.LeftButton
_MAX_VERTICES = FIBER_DEFAULTS['max_vertices']
_INK = '#122430'


def _pen(color, width):
    pen = QtGui.QPen(QtGui.QColor(color), width)
    pen.setCosmetic(True)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    return pen


def _overlay(mask, key):
    """Own an indexed copy even for non-contiguous, odd-width input arrays."""
    data = np.ascontiguousarray(mask, dtype=np.uint8)
    h, w = data.shape
    image = QtGui.QImage(data.data, w, h, w, QtGui.QImage.Format.Format_Indexed8).copy()
    color = QtGui.QColor(_LAYERS[key][1])
    color.setAlpha(185)
    image.setColorTable([0, color.rgba()])
    return image


def _outline(mask):
    """Trace runs of exposed pixel edges, including the edges of holes."""
    padded = np.pad(mask, 1)
    path = QtGui.QPainterPath()
    for vertical, data in enumerate((padded, padded.T)):
        changes = np.diff(np.diff(data, axis=0), axis=1)
        # Bound path storage for fragmented masks. Fall back to painting the
        # inner boundary pixels when there are too many disconnected edges.
        if np.count_nonzero(changes) > 200_000:
            inside = (padded[:-2, 1:-1] & padded[2:, 1:-1] &
                      padded[1:-1, :-2] & padded[1:-1, 2:])
            return _overlay(mask & ~inside, 'mask')
        rows, cols = np.nonzero(changes)
        for row, start, end in zip(rows[::2] - .5, cols[::2] - .5, cols[1::2] - .5):
            if vertical:
                path.moveTo(row, start)
                path.lineTo(row, end)
            else:
                path.moveTo(start, row)
                path.lineTo(end, row)
    return path


def _polyline(points):
    return QtGui.QPolygonF([_POINT(x, y) for x, y in points])


def _insert_index(axis, point):
    """Locate the closest segment by projecting onto each finite segment."""
    if len(axis) < 2:
        return len(axis)
    xy = np.asarray(axis, dtype=float)
    start = xy[:-1]
    delta = xy[1:] - start
    length2 = (delta * delta).sum(axis=1)
    dot = ((point - start) * delta).sum(axis=1)
    t = np.divide(dot, length2, out=np.zeros_like(dot), where=length2 > 0)
    offsets = start + delta * t.clip(0, 1)[:, None] - point
    return int((offsets * offsets).sum(axis=1).argmin()) + 1


class _View(QtWidgets.QGraphicsView):
    """Each scene unit is one native pixel. The centre of pixel [0, 0] is (0, 0)."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setAccessibleName(tr('Fiber axis editor'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QtGui.QColor('#17232c'))
        self.setTransformationAnchor(self.ViewportAnchor.NoAnchor)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fitted = True
        self._pan = None

    def fit(self):
        self.fitted = True
        if not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fitted:
            self.fit()

    def _source(self, event):
        return self.viewportTransform().inverted()[0].map(event.position())

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if not delta or self.sceneRect().isEmpty():
            return
        point = self._source(event)
        fit = min((self.viewport().width() - 4) / self.sceneRect().width(),
                  (self.viewport().height() - 4) / self.sceneRect().height())
        scale = self.transform().m11() * 1.25 ** max(-5., min(5., delta / 120))
        if scale <= fit:
            self.fit()
        else:
            scale = min(scale, max(fit, 128.))
            self.fitted = False
            self.setTransform(QtGui.QTransform.fromScale(scale, scale))
            centre = QtCore.QRectF(self.viewport().rect()).center()
            self.centerOn(point + (centre - event.position()) / scale)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.MiddleButton:
            self._pan = event.position()
            event.accept()
            return
        if self.canvas.mode == 'pan' or event.button() != _LEFT:
            return super().mousePressEvent(event)
        self.setFocus()
        self.canvas._press(self._source(event))
        event.accept()

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            delta = (self._pan - event.position()).toPoint()
            self._pan = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + delta.y())
            event.accept()
        elif self.canvas._grab is not None:
            self.canvas._move(self._source(event))
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.MiddleButton:
            self._pan = None
            event.accept()
            return
        if self.canvas._grab is None or event.button() != _LEFT:
            return super().mouseReleaseEvent(event)
        self.canvas._move(self._source(event))
        self.canvas.finish()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.canvas.mode == 'new' and event.button() == _LEFT:
            self.canvas._press(self._source(event))
            self.canvas.finish()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        key = QtCore.Qt.Key
        if event.matches(QtGui.QKeySequence.StandardKey.Undo) or event.key() == key.Key_Backspace:
            self.canvas.undo()
        elif self.canvas.has_draft() or self.canvas.mode == 'new':
            if event.key() in (key.Key_Enter, key.Key_Return):
                self.canvas.finish()
            elif event.key() == key.Key_Escape:
                self.canvas.cancel()
            else:
                super().keyPressEvent(event)
        else:
            super().keyPressEvent(event)

    def drawForeground(self, painter, rect):
        self.canvas._paint(painter)


class FiberCanvas(QtWidgets.QWidget):
    """Edit only the working axis. Never draw into the native samples or masks."""

    axis_changed = Signal()
    draft_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty('helpKey', 'fiber_analysis')
        self.setMinimumSize(470, 390)
        self._axis = self._draft = ()
        self._history = deque(maxlen=64)
        self._grab = self._marker = self._outline = self._manual = None
        self._sections = []
        self._shape = (0, 0)
        self._drawing = QtGui.QPolygonF()
        self._pending = False
        self.view = _View(self)
        self.buttons, self.layers = {}, {}
        self.hint = QtWidgets.QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName('muted')
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        tools = QtWidgets.QHBoxLayout()
        tools.setSpacing(3)
        group = QtWidgets.QButtonGroup(self)
        for key, text in {**_TOOLS, **_ACTIONS}.items():
            button = self.buttons[key] = QtWidgets.QToolButton()
            describe(button, tr(text))
            button.setIconSize(QtCore.QSize(19, 19))
            button.setMinimumSize(34, 30)
            button.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
            if key in _TOOLS:
                button.setCheckable(True)
                button.setProperty('annotationTool', True)
                group.addButton(button)
                button.clicked.connect(lambda _, mode=key: self.set_mode(mode))
            else:
                if key == 'finish':
                    tools.addStretch()
                button.clicked.connect(self.view.fit if key == 'fit' else getattr(self, key))
            tools.addWidget(button)
        self._icons()
        layout.addLayout(tools)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.hint)
        self._rows = []
        for names in (('mask', 'manual', 'skeleton', 'nodes'), ('axis', 'accepted', 'rejected')):
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(4)
            self._rows.append((row, names))
            for i, key in enumerate(names):
                if i % 2 == 0:
                    pair = QtWidgets.QHBoxLayout()
                    pair.setSpacing(4)
                    row.addLayout(pair)
                text, color = _LAYERS[key]
                check = self.layers[key] = QtWidgets.QCheckBox(tr(text))
                check.setChecked(True)
                swatch = QtGui.QPixmap(12, 12)
                swatch.fill(QtGui.QColor(_INK))
                painter = QtGui.QPainter(swatch)
                painter.fillRect(1, 1, 10, 10, QtGui.QColor(color))
                painter.end()
                check.setIcon(QtGui.QIcon(swatch))
                check.setIconSize(swatch.size())
                check.toggled.connect(self._refresh)
                pair.addWidget(check)
            row.addStretch()
            layout.addLayout(row)
        self.set_mode('move')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self):
        for row, names in self._rows:
            width = sum(self.layers[key].sizeHint().width() + 4 for key in names)
            direction = QtWidgets.QBoxLayout.Direction
            row.setDirection(direction.TopToBottom if width > self.width() else direction.LeftToRight)

    def _icons(self):
        glyphs = {'move': 'pointer', 'add': 'positive', 'delete': 'negative', 'cancel': 'close'}
        for key, button in self.buttons.items():
            icon = (tool_icon(self, glyphs[key]) if key in glyphs else
                    _drawing_icon('polyline' if key == 'new' else key, self.palette().buttonText().color()))
            button.setIcon(icon)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange and hasattr(self, 'buttons'):
            self._icons()
        if event.type() == QtCore.QEvent.Type.FontChange and hasattr(self, '_rows'):
            self._reflow()

    def set_data(self, image, mask, graph, manual_added=None):
        """Replace the crop and graph, dropping previous edits and measurements."""
        if (image.ndim != 2 or not image.size or image.dtype not in (np.uint8, np.uint16)
                or mask.shape != image.shape or mask.dtype != np.bool_
                or (manual_added is not None and (manual_added.shape != image.shape
                                                   or manual_added.dtype != np.bool_))):
            raise ValueError('Expected a native uint8/uint16 plane and matching boolean masks')
        if image.size > FIBER_DEFAULTS['max_crop_pixels']:
            raise ValueError('Crop exceeds the fibre analysis pixel limit')
        axis = self._validated_axis(graph.get('axis', ()), image.shape)
        low, high = int(image.min()), int(image.max())
        preview = display_image(grayscale_image(image), (low, high) if low < high else None)
        skeleton = QtGui.QPainterPath()
        for branch in graph['branches']:
            skeleton.addPolygon(_polyline(branch['points']))
        nodes = _polyline((node['x'], node['y']) for node in graph['nodes'])
        self._skeleton, self._nodes = skeleton, nodes
        self._node_pixels = _polyline(p for node in graph['nodes'] for p in node.get('pixels', ()))
        self._outline = _outline(mask)
        self._manual = (_overlay(manual_added, 'manual')
                        if manual_added is not None and manual_added.any() else None)
        self._shape = image.shape
        h, w = self._shape
        scene = self.view.scene()
        scene.clear()
        scene.setSceneRect(-.5, -.5, w, h)
        base = scene.addPixmap(QtGui.QPixmap.fromImage(preview))
        base.setOffset(-.5, -.5)
        base.setShapeMode(QtWidgets.QGraphicsPixmapItem.ShapeMode.BoundingRectShape)
        self.layers['manual'].setEnabled(self._manual is not None)
        self._load_axis(axis)
        self.view.fit()

    @staticmethod
    def _validated_axis(points, shape):
        if len(points) > _MAX_VERTICES:
            raise ValueError('Too many vertices in fibre axis')
        h, w = shape
        axis = tuple((float(x), float(y)) for x, y in points)
        if not all(0 <= x <= w - 1 and 0 <= y <= h - 1 for x, y in axis):
            raise ValueError('Axis vertex outside native crop')
        return axis

    def set_axis(self, points):
        """Load a proposal or saved line without signalling a manual edit."""
        self._load_axis(self._validated_axis(points, self._shape))

    def _load_axis(self, axis):
        self._axis = axis
        self._history.clear()
        self._draft, self._grab = (), None
        self.set_sections([])
        self.set_mode('move')

    def points(self):
        return [list(point) for point in self._axis]

    def has_draft(self):
        return bool(self._draft)

    def set_sections(self, sections):
        """Cache two vector paths rather than one graphics item per measurement."""
        if len(sections) > FIBER_DEFAULTS['max_sections']:
            raise ValueError('Too many fibre sections')
        paths = {key: QtGui.QPainterPath() for key in ('accepted', 'rejected')}
        missing = []
        for row in sections:
            if row['start'] is not None and row['end'] is not None:
                path = paths['rejected' if row['reason'] else 'accepted']
                path.moveTo(*row['start'])
                path.lineTo(*row['end'])
            elif row['reason']:
                missing.append((row['x'], row['y']))
        self._sections, self._paths = list(sections), paths
        self._missing = _polyline(missing)
        self._cross_scale = None
        self._marker = None
        self.view.viewport().update()

    def locate(self, index, x, y):
        """Reveal a strip location and, if present, its zero-based cross-section."""
        if (x is None or y is None or not math.isfinite(x) or not math.isfinite(y)
                or not self.view.sceneRect().contains(x, y)):
            self.clear_marker()
            return
        self._marker = index, _POINT(x, y)
        self.view.centerOn(x, y)
        self.view.viewport().update()

    def clear_marker(self):
        self._marker = None
        self.view.viewport().update()

    def set_mode(self, mode):
        if mode not in _TOOLS:
            raise ValueError(mode)
        if self.has_draft():
            return
        self.mode = mode
        self._grab = None
        self.buttons[mode].setChecked(True)
        drag = QtWidgets.QGraphicsView.DragMode
        self.view.setDragMode(drag.ScrollHandDrag if mode == 'pan' else drag.NoDrag)
        cursor = QtCore.Qt.CursorShape
        self.view.viewport().setCursor(cursor.OpenHandCursor if mode == 'pan' else cursor.CrossCursor)
        self._refresh()

    def _refresh(self):
        pending = self.has_draft()
        self._drawing = _polyline(self._draft or self._axis)
        for key in _TOOLS:
            self.buttons[key].setEnabled(not pending or key == self.mode)
        self.buttons['finish'].setEnabled(len(self._draft) >= 2)
        self.buttons['cancel'].setEnabled(pending)
        self.buttons['undo'].setEnabled(pending or bool(self._history))
        self.layers['axis'].setEnabled(not pending)
        hint = _HIDDEN if self.mode != 'pan' and not self.layers['axis'].isChecked() else _HINTS[self.mode]
        self.hint.setText(tr(_TOOLS[self.mode]) + ' · ' + tr(hint))
        self.view.viewport().update()
        if self._pending != pending:
            self._pending = pending
            self.draft_changed.emit(pending)

    def _snap(self, pos):
        h, w = self._shape
        return (min(w - 1, max(0, math.floor(pos.x() + .5))),
                min(h - 1, max(0, math.floor(pos.y() + .5))))

    def _press(self, pos):
        if not self.layers['axis'].isChecked() or not self.view.sceneRect().contains(pos):
            return
        point = self._snap(pos)
        if self.mode in ('new', 'add'):
            line = self._draft if self.mode == 'new' else self._axis
            if len(line) >= _MAX_VERTICES:
                self.hint.setText(tr(_LIMIT, limit=_MAX_VERTICES))
                return
            index = len(line) if self.mode == 'new' else _insert_index(line, point)
            if point in line[max(index - 1, 0):index + 1]:
                return
            updated = line[:index] + (point,) + line[index:]
            if self.mode == 'new':
                self._draft = updated
                self._refresh()
            else:
                self._commit(updated)
        elif self._axis:
            offsets = np.asarray(self._axis) - (pos.x(), pos.y())
            distances = (offsets * offsets).sum(axis=1)
            index = int(distances.argmin())
            if distances[index] > (9 / self.view.transform().m11()) ** 2:
                return
            if self.mode == 'delete':
                self._commit(self._axis[:index] + self._axis[index + 1:])
            elif self.mode == 'move':
                self._grab = index, point

    def _move(self, pos):
        index, anchor = self._grab
        point = self._snap(pos)
        line = self._axis
        if point == anchor or point in line[max(0, index - 1):index + 2]:
            updated = ()
        else:
            updated = line[:index] + (point,) + line[index + 1:]
        if self._draft != updated:
            self._draft = updated
            self._refresh()

    def _commit(self, axis, *, undo=False):
        changed = axis != self._axis
        if changed:
            if not undo:
                self._history.append(self._axis)
            self._axis = axis
            self.set_sections([])
        self._draft, self._grab = (), None
        if self.mode == 'new':
            self.set_mode('move')
        else:
            self._refresh()
        if changed:
            self.axis_changed.emit()

    def finish(self):
        if self._grab is not None or len(self._draft) >= 2:
            self._commit(self._draft or self._axis)

    def cancel(self):
        self._draft, self._grab = (), None
        self.set_mode('move')

    def undo(self):
        if self._grab is not None:
            self.cancel()
        elif self._draft:
            self._draft = self._draft[:-1]
            self._refresh()
        elif self._history:
            self._commit(self._history.pop(), undo=True)

    def _paint(self, painter):
        if self._outline is None:
            return
        visible = {key for key, check in self.layers.items() if check.isChecked()}
        color = {key: value[1] for key, value in _LAYERS.items()}
        scale = self.view.transform().m11()
        painter.save()
        if 'manual' in visible and self._manual is not None:
            painter.drawImage(_POINT(-.5, -.5), self._manual)
        if 'mask' in visible:
            if isinstance(self._outline, QtGui.QImage):
                painter.drawImage(_POINT(-.5, -.5), self._outline)
            else:
                painter.setPen(_pen(color['mask'], 1.4))
                painter.drawPath(self._outline)
        if 'skeleton' in visible:
            painter.setPen(_pen(color['skeleton'], 2.2))
            painter.drawPath(self._skeleton)
            painter.drawPoints(self._node_pixels)
        if not self.has_draft():
            for key in ('accepted', 'rejected'):
                if key in visible:
                    painter.setPen(_pen(color[key], 1.25))
                    painter.drawPath(self._paths[key])
        if 'nodes' in visible:
            for ink, width in ((_INK, 13), (color['nodes'], 11)):
                painter.setPen(_pen(ink, width))
                painter.drawPoints(self._nodes)
        if 'axis' in visible and self._drawing:
            for ink, width in ((_INK, 3.5), (color['axis'], 1.8)):
                painter.setPen(_pen(ink, width))
                painter.drawPolyline(self._drawing)
            # Keep sampled one-pixel paths legible until zoom resolves individual vertices.
            handles = self._drawing
            if len(handles) > 100 and scale < 7:
                handles = QtGui.QPolygonF([handles[0], handles[-1]])
            for ink, width in ((_INK, 8), (color['axis'], 5.5)):
                painter.setPen(_pen(ink, width))
                painter.drawPoints(handles)
        if not self.has_draft() and 'rejected' in visible and self._missing:
            if self._cross_scale != scale:
                self._cross_scale = scale
                self._crosses = QtGui.QPainterPath()
                d = 4 / scale
                for point in self._missing:
                    x, y = point.x(), point.y()
                    self._crosses.moveTo(x - d, y - d)
                    self._crosses.lineTo(x + d, y + d)
                    self._crosses.moveTo(x - d, y + d)
                    self._crosses.lineTo(x + d, y - d)
            painter.setPen(_pen(color['rejected'], 2))
            painter.drawPath(self._crosses)
        if not self.has_draft() and self._marker is not None:
            index, point = self._marker
            if index is not None and 0 <= index < len(self._sections):
                row = self._sections[index]
                key = 'rejected' if row['reason'] else 'accepted'
                if key in visible and row['start'] is not None and row['end'] is not None:
                    for ink, width in ((_INK, 5), (color[key], 3)):
                        painter.setPen(_pen(ink, width))
                        painter.drawLine(_POINT(*row['start']), _POINT(*row['end']))
            for ink, width in ((_INK, 5), ('#ffffff', 2.5)):
                painter.setPen(_pen(ink, width))
                painter.drawEllipse(point, 10 / scale, 10 / scale)
        painter.restore()
