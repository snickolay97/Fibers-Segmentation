"""Read-only synthetic preview with native-coordinate layer selection and translation."""
import cv2
import numpy as np

from .qt import QtCore, QtGui, QtWidgets, Signal


def color_for_layer(index):
    return QtGui.QColor.fromHsv((204 + index * 137) % 360, 176, 249)


def pixmap(image):
    if image.dtype == np.uint16:
        image = (image >> 8).astype(np.uint8)
    array = np.ascontiguousarray(image)
    fmt = QtGui.QImage.Format
    kind = fmt.Format_RGB888 if array.ndim == 3 else fmt.Format_Grayscale8
    h, w = array.shape[:2]
    return QtGui.QPixmap.fromImage(QtGui.QImage(array.data, w, h, array.strides[0], kind).copy())


def _preview(scene, result, mode):
    if mode == 'background':
        return scene['background']
    if mode == 'image':
        return result['image']
    h, w = scene['background'].shape
    rgb = np.zeros((h, w, 3), np.uint8)
    if mode != 'overlaps':
        for i, mask in enumerate(result[mode]):
            rgb[mask] = color_for_layer(i).getRgb()[:3]
    else:
        rgb[result['foreground']] = (45, 55, 75)
    if mode != 'visible':
        rgb[result['overlaps'] > 1] = (255, 255, 255)
    rgb[~scene['valid']] = (74, 53, 64)
    return rgb


class SyntheticCanvas(QtWidgets.QGraphicsView):
    picked = Signal(int, bool)
    translated = Signal(int, int)

    def __init__(self, parent):
        super().__init__(parent)
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setObjectName('imageCanvas')
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fitted = True
        self.selected = set()
        self.movable = set()
        self.masks = []
        self.boxes = []
        self._start = self._pan = None
        self._offset = QtCore.QPoint()
        self.setMinimumSize(188, 180)

    def display(self, scene, result, mode):
        self._start = None
        self.masks = result['masks'] if result and mode != 'background' else []
        self.boxes = [QtCore.QRectF(*cv2.boundingRect(m.view(np.uint8))) for m in self.masks]
        self.scene().clear()
        if not result:
            return
        image = pixmap(_preview(scene, result, mode))
        self.scene().addPixmap(image)
        area = QtCore.QRectF(image.rect())
        refit = self.fitted or area != self.sceneRect()
        self.setSceneRect(area)
        if refit:
            self.fit()

    def fit(self):
        self.fitted = True
        if not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fitted:
            self.fit()

    def wheelEvent(self, event):
        if self.sceneRect().isEmpty():
            return
        step = np.clip(event.angleDelta().y() / 120, -4., 4.)
        target = min(64., self.transform().m11() * 1.25 ** step)
        low = min((self.viewport().width() - 4) / self.sceneRect().width(),
                  (self.viewport().height() - 4) / self.sceneRect().height())
        if target <= low:
            self.fit()
        else:
            self.fitted = False
            self.setTransform(QtGui.QTransform.fromScale(target, target))
        event.accept()

    def _position(self, event):
        return self.viewportTransform().inverted()[0].map(event.position())

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.MiddleButton:
            self._pan = event.position()
            return
        if event.button() != QtCore.Qt.MouseButton.LeftButton or not self.masks:
            return super().mousePressEvent(event)
        self.setFocus()
        p = self._position(event)
        x, y = int(np.floor(p.x())), int(np.floor(p.y()))
        extra = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier)
        h, w = self.masks[0].shape
        hit = -1
        if 0 <= x < w and 0 <= y < h:
            hit = next((i for i in reversed(range(len(self.masks))) if self.masks[i][y, x]), -1)
            if hit == -1:
                # Thin fibers can be narrower than a screen pixel at fit-to-window scale.
                r = max(1, round(2 / self.transform().m11()))
                hit = next((i for i in reversed(range(len(self.masks)))
                            if self.masks[i][max(y-r, 0):y+r+1, max(x-r, 0):x+r+1].any()), -1)
        self.picked.emit(hit, extra)
        if hit in self.movable and not extra:
            self._start = p
            self._offset = QtCore.QPoint()

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            delta = (event.position() - self._pan).toPoint()
            self._pan = event.position()
            for bar, step in ((self.horizontalScrollBar(), delta.x()), (self.verticalScrollBar(), delta.y())):
                bar.setValue(bar.value() - step)
        elif self._start is not None:
            self._offset = (self._position(event) - self._start).toPoint()
            self.viewport().update()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.MiddleButton:
            self._pan = None
        elif event.button() == QtCore.Qt.MouseButton.LeftButton and self._start is not None:
            delta = (self._position(event) - self._start).toPoint()
            self._start = None
            self.viewport().update()
            if not delta.isNull():
                self.translated.emit(delta.x(), delta.y())
        else:
            super().mouseReleaseEvent(event)

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        painter.save()
        painter.resetTransform()
        for i in self.selected:
            if i >= len(self.boxes):
                continue
            bounds = self.boxes[i]
            if self._start is not None and i in self.movable:
                bounds = bounds.translated(self._offset)
            box = self.viewportTransform().mapRect(bounds).adjusted(-3, -3, 3, 3)
            color = color_for_layer(i)
            painter.setPen(QtGui.QPen(color, 1.5, QtCore.Qt.PenStyle.DashLine))
            painter.drawRect(box)
            label = str(i + 1)
            metrics = painter.fontMetrics()
            badge = QtCore.QRectF(box.left(), max(0., box.top()-metrics.height()-2),
                                  metrics.horizontalAdvance(label)+12, metrics.height()+2)
            painter.fillRect(badge, color)
            painter.setPen(QtGui.QColor('#101820'))
            painter.drawText(badge, QtCore.Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()
