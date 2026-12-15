"""A fixed pixel grid while toggling image, draft and comparison views."""
import math

import numpy as np

from .qt import QtCore, QtGui, QtWidgets as Q, Signal


def _gray(image):
    low, high = np.nanmin(image), np.nanmax(image)
    if low == high:
        return np.zeros(image.shape, np.uint8)
    data = (image.astype(np.float32)-float(low)) * (255/float(high-low))
    return np.nan_to_num(data, copy=False).astype(np.uint8)


class LayerView(Q.QGraphicsView):
    selected = Signal(object)
    hovered = Signal(int, int)

    def __init__(self, pixels, valid):
        super().__init__()
        scene = Q.QGraphicsScene(self)
        self.setScene(scene)
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.setDragMode(self.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.setMouseTracking(True)
        self.setMinimumSize(210, 120)
        self.image = scene.addPixmap(QtGui.QPixmap())
        pen = QtGui.QPen(QtGui.QColor('#ffb432'), 1.5)
        pen.setCosmetic(True)
        self.rectangle = scene.addRect(QtCore.QRectF(), pen)
        self.base = _gray(pixels)
        self.valid = valid
        self.start = None
        self.auto_fit = True
        self.draw()

    def draw(self, layer=None, *, mask=None, reference=None, binary=False):
        if layer is None:
            values = self.base
        else:
            values = layer.astype(np.uint8)*255 if binary else _gray(layer)
        rgb = np.repeat(values[:, :, None], 3, axis=2)
        if mask is not None:
            rgb[mask] = rgb[mask] // 3 + np.array([0, 155, 110], np.uint8)
            if reference is not None:
                rgb[reference & ~mask] = [238, 105, 180]
                rgb[mask & reference] = [105, 168, 246]
        rgb[~self.valid] = [42, 39, 67]
        h, w = values.shape
        frame = QtGui.QImage(rgb.data, w, h, 3*w, QtGui.QImage.Format.Format_RGB888)
        self.image.setPixmap(QtGui.QPixmap.fromImage(frame))
        self.scene().setSceneRect(0, 0, w, h)

    def bounds(self, xyxy):
        x, y, right, bottom = xyxy
        self.rectangle.setRect(x, y, right-x, bottom-y)

    def fit(self):
        self.auto_fit = True
        self.fitInView(self.sceneRect(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.auto_fit:
            self.fit()

    def wheelEvent(self, event):
        factor = 1.25 if event.angleDelta().y() > 0 else .8
        if .001 <= self.transform().m11()*factor <= 128:
            self.auto_fit = False
            self.scale(factor, factor)
        event.accept()

    def _point(self, event):
        point = self.mapToScene(event.position().toPoint())
        return math.floor(point.x()), math.floor(point.y())

    def _region(self, event):
        h, w = self.base.shape
        x, y = self._point(event)
        ax, ay = self.start
        x, y = max(0, min(w-1, x)), max(0, min(h-1, y))
        return min(ax, x), min(ay, y), max(ax, x)+1, max(ay, y)+1

    def mousePressEvent(self, event):
        if (event.button() == QtCore.Qt.MouseButton.LeftButton
                and event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier):
            x, y = self._point(event)
            if 0 <= x < self.base.shape[1] and 0 <= y < self.base.shape[0]:
                self.start = x, y
                self.bounds(self._region(event))
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        x, y = self._point(event)
        if 0 <= x < self.base.shape[1] and 0 <= y < self.base.shape[0]:
            self.hovered.emit(x, y)
        if self.start:
            self.bounds(self._region(event))
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.start:
            self.selected.emit(self._region(event))
            self.start = None
        else:
            super().mouseReleaseEvent(event)
