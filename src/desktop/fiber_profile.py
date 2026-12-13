"""Inspect cross-sections and map straightened-strip samples to the original crop."""
import numpy as np

from .help import attach_help
from .i18n import get_language, register_translations, tr
from .qt import QtCore, QtGui, QtWidgets, Signal


_REASONS = {
    '': 'Section accepted',
    'outside_mask': 'Axis outside mask',
    'multiple_intervals': 'Multiple mask intervals',
    'strip_edge': 'Section reaches the strip edge',
    'image_edge': 'Section reaches the image edge',
    'manual_added': 'Manually added mask pixels',
    'clipped': 'Clipped section',
}
_TEXT = {
    'Section accepted': ('Сечение принято', 'החתך התקבל'),
    'Axis outside mask': ('Ось вне маски', 'הציר מחוץ למסכה'),
    'Multiple mask intervals': ('Несколько интервалов маски', 'כמה מקטעי מסכה'),
    'Section reaches the strip edge': ('Сечение доходит до края полосы', 'החתך מגיע לשפת הרצועה'),
    'Section reaches the image edge': ('Сечение доходит до края снимка', 'החתך מגיע לשפת התמונה'),
    'Manually added mask pixels': ('Ручная достройка маски', 'פיקסלים שנוספו למסכה ידנית'),
    'Clipped section': ('Обрезанное сечение', 'חתך קטום'),
    'Rejected': ('Отклонено', 'נדחה'),
    'Outside image crop': ('За пределами фрагмента', 'מחוץ למקטע התמונה'),
    'Width profile': ('Профиль ширины', 'פרופיל רוחב'),
    'Normal width': ('По нормали', 'לפי הנורמל'),
    'Width, {unit}': ('Ширина, {unit}', 'רוחב, {unit}'),
    'Distance along axis, {unit}': ('Расстояние вдоль оси, {unit}', 'מרחק לאורך הציר, {unit}'),
    'Straightened strip': ('Развёртка', 'רצועה פרושה'),
    'No valid sections': ('Нет допустимых сечений', 'אין חתכים תקינים'),
    'Measure the axis to inspect sections.': ('Измерьте ось для просмотра сечений.', 'מדדו את הציר להצגת החתכים.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})
_ALIGN = QtCore.Qt.AlignmentFlag
_RECT = QtCore.QRectF
_POINT = QtCore.QPointF
_NORMAL = QtGui.QColor('#008e87')
_EDT = QtGui.QColor('#cd7523')
_REJECTED = QtGui.QColor('#e05267')


def reason_text(code):
    """Return a localized section status, preserving unknown rejection codes."""
    return tr(_REASONS[code]) if code in _REASONS else f"{tr('Rejected')} ({code})"


def _number(text):
    """Keep ratios, units and ranges in reading order inside Hebrew captions."""
    return f'\u2066{text}\u2069' if get_language() == 'he' else text


def _strip_image(values):
    """Reserve colour index zero for unavailable pixels. Never normalize the scientific array."""
    valid = np.isfinite(values)
    pixels = np.zeros(values.shape, np.uint8)
    if valid.any():
        data = values[valid]
        lo, hi = data.min(), data.max()
        pixels[valid] = 128 if hi == lo else 1 + np.rint((data-lo) * (254./(hi-lo)))
    h, w = pixels.shape
    image = QtGui.QImage(pixels.data, w, h, w, QtGui.QImage.Format.Format_Indexed8).copy()
    image.setColorTable([QtGui.QColor('#63466b').rgb()] + [QtGui.qRgb(i, i, i) for i in range(255)])
    return image


def _curve_toggle(label, color, style):
    button = QtWidgets.QCheckBox(label)
    icon = QtGui.QPixmap(22, 10)
    icon.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(icon)
    painter.setPen(QtGui.QPen(color, 2, style))
    painter.drawLine(0, 5, 22, 5)
    painter.end()
    button.setIcon(QtGui.QIcon(icon))
    button.setIconSize(icon.size())
    button.setChecked(True)
    return attach_help(button, 'fiber_analysis')


class FiberProfile(QtWidgets.QWidget):
    """Display two independent width estimates. Navigation emits crop-local coordinates."""

    located = Signal(int, float, float)
    location_unavailable = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(460, 360)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr('Width profile'))
        self.setProperty('helpKey', 'fiber_analysis')
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        controls = QtWidgets.QHBoxLayout()
        layout.addLayout(controls)
        self.normal = _curve_toggle(tr('Normal width'), _NORMAL, QtCore.Qt.PenStyle.SolidLine)
        self.edt = _curve_toggle(_number('2 × EDT'), _EDT, QtCore.Qt.PenStyle.DashLine)
        self.microns = attach_help(QtWidgets.QCheckBox('µm'), 'fiber_analysis')
        controls.addWidget(self.normal)
        controls.addWidget(self.edt)
        controls.addStretch(1)
        controls.addWidget(self.microns)
        self.area = QtWidgets.QSpacerItem(1, 1, QtWidgets.QSizePolicy.Policy.Expanding,
                                          QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addItem(self.area)
        self.status = QtWidgets.QLabel()
        self.status.setAlignment(_ALIGN.AlignCenter)
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for control in (self.microns, self.normal, self.edt):
            control.toggled.connect(self._refresh)
        self.clear()

    def clear(self):
        self.sections = []
        self.curves = []
        self.strip = self._image = self._cache = self._layer = self.distances = None
        self.index = self.row = -1
        self.microns.setChecked(False)
        self.microns.setEnabled(False)
        self._refresh()

    def set_results(self, sections, strip):
        if not sections:
            self.clear()
            return
        strip = np.asarray(strip)
        if strip.ndim != 2 or strip.shape[1] != len(sections) or strip.shape[0] % 2 != 1:
            raise ValueError('Expected an odd number of rows and one column per section')
        self.sections, self.strip = sections, strip
        self._image = _strip_image(strip)
        self.index = self._first = 0
        self.row = self.radius = strip.shape[0] // 2
        self._pitch = sections[-1]['distance_px'] / (len(sections)-1) if len(sections) > 1 else 1.
        calibrated = all(s['distance_um'] is not None for s in sections)
        self.microns.setEnabled(calibrated)
        if not calibrated:
            self.microns.setChecked(False)
        self._refresh()

    def _refresh(self):
        self._cache = None
        self.normal.setEnabled(bool(self.sections) and self.edt.isChecked())
        self.edt.setEnabled(bool(self.sections) and self.normal.isChecked())
        if self.sections:
            suffix = '_um' if self.microns.isChecked() else '_px'
            self.unit = 'µm' if self.microns.isChecked() else 'px'
            self.distances = np.array([s['distance'+suffix] for s in self.sections], float)
            self.xmax = self.distances[-1] or 1.
            self.curves = []
            self.ymax = 0.
            for field, button, color, style in (
                    ('width', self.normal, _NORMAL, QtCore.Qt.PenStyle.SolidLine),
                    ('edt', self.edt, _EDT, QtCore.Qt.PenStyle.DashLine)):
                if button.isChecked():
                    # The backend already returns twice the distance to the background.
                    values = np.array([None if s['reason'] else s[field+suffix] for s in self.sections], float)
                    self.ymax = max(self.ymax, np.max(values[np.isfinite(values)], initial=0.))
                    self.curves.append((values, QtGui.QPen(color, 2, style)))
            self.has_widths = self.ymax > 0
            self.ymax = self.ymax * 1.10 or 1.
        self._readout()

    def _readout(self):
        if not self.sections:
            self.status.clear()
        else:
            section = self.sections[self.index]
            value = self.strip[self.row, self.index]
            dn = _number(f'{value:.7g} DN') if np.isfinite(value) else tr('Outside image crop')
            position = _number(f'{self.index+1} / {len(self.sections)}')
            self.status.setText(f"{position}   ·   {reason_text(section['reason'])}   ·   {dn}")
        self.update()

    def plot_rect(self):
        area = _RECT(self.area.geometry())
        fm = self.fontMetrics()
        left = fm.height() + fm.horizontalAdvance('65535.5') + 14
        return _RECT(area.left()+left, area.top()+fm.height()/2, area.width()-left-38,
                     max(24., .57*(area.height()-5*fm.height())))

    def _strip_view(self):
        """Keep square source pixels. Show a moving window for very long, thin strips."""
        area = _RECT(self.area.geometry())
        area.setTop(min(area.bottom()-1., self.plot_rect().bottom()+4.6*self.fontMetrics().height()))
        h, n = self.strip.shape
        count = min(n, max(1, int(area.width()*h / (self._pitch*min(45., area.height())))))
        if not self._first <= self.index < self._first+count:
            self._first = self.index-count//2
        self._first = max(0, min(n-count, self._first))
        scale = min(area.width()/(count*self._pitch), area.height()/h)
        rect = _RECT(0., 0., count*self._pitch*scale, h*scale)
        rect.moveCenter(area.center())
        return rect, _RECT(self._first, 0, count, h)

    def _choose(self, index, row):
        self.index = min(len(self.sections)-1, max(0, index))
        self.row = min(self.strip.shape[0]-1, max(0, row))
        self._readout()
        if np.isfinite(self.strip[self.row, self.index]):
            s = self.sections[self.index]
            offset = self.row - self.radius
            self.located.emit(self.index, s['x'] + offset*s['nx'], s['y'] + offset*s['ny'])
        else:
            self.location_unavailable.emit()

    def mousePressEvent(self, event):
        if self.sections and event.button() == QtCore.Qt.MouseButton.LeftButton:
            pos = event.position()
            plot = self.plot_rect()
            if plot.contains(pos):
                distance = (pos.x()-plot.left()) / plot.width() * self.xmax
                self._choose(int(np.argmin(abs(self.distances-distance))), self.radius)
                return
            rect, source = self._strip_view()
            if rect.contains(pos):
                col = int((pos.x()-rect.left()) / rect.width() * source.width())
                row = int((pos.y()-rect.top()) / rect.height() * source.height())
                self._choose(self._first+min(col, int(source.width())-1), row)
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        k = QtCore.Qt.Key
        i, r = self.index, self.row
        target = {k.Key_Left: (i-1, r), k.Key_Right: (i+1, r), k.Key_Up: (i, r-1),
                  k.Key_Down: (i, r+1), k.Key_Home: (0, r), k.Key_End: (len(self.sections)-1, r)}
        if self.sections and event.key() in target:
            self._choose(*target[event.key()])
            return
        super().keyPressEvent(event)

    def _draw_curves(self, painter, rect):
        # Cache the static layer; moving the selection must not redraw thousands of segments.
        ratio = self.devicePixelRatioF()
        size = rect.size().toSize() + QtCore.QSize(4, 4)
        key = (size, ratio)
        if self._cache != key:
            self._layer = QtGui.QPixmap(size * ratio)
            self._layer.setDevicePixelRatio(ratio)
            self._layer.fill(QtCore.Qt.GlobalColor.transparent)
            p = QtGui.QPainter(self._layer)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            x = 2. + rect.width()*self.distances/self.xmax
            p.setPen(QtGui.QPen(_REJECTED, 2))
            for a, section in zip(x, self.sections):
                if section['reason']:
                    p.drawLine(_POINT(a, 2.), _POINT(a, 7.))
            for values, pen in self.curves:
                path = QtGui.QPainterPath()
                connected = False
                for a, b in zip(x, 2. + rect.height()*(1. - values/self.ymax)):
                    if not np.isfinite(b):
                        connected = False
                        continue
                    if not connected:
                        path.moveTo(a-.5, b)
                    path.lineTo(a, b)
                    connected = True
                p.setPen(pen)
                p.drawPath(path)
            p.end()
            self._cache = key
        painter.drawPixmap(rect.topLeft()-_POINT(2., 2.), self._layer)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        text = self.palette().color(QtGui.QPalette.ColorRole.WindowText)
        p.setPen(text)
        if not self.sections:
            p.drawText(self.area.geometry(), _ALIGN.AlignCenter, tr('Measure the axis to inspect sections.'))
            p.end()
            return
        rect = self.plot_rect()
        h = self.fontMetrics().height()
        grid = QtGui.QColor(text)
        grid.setAlpha(55)
        steps = 4 if rect.height() >= 4*h and rect.width() >= 300 else 2
        for i in range(steps+1):
            x, y = rect.left() + rect.width()*i/steps, rect.bottom() - rect.height()*i/steps
            p.setPen(grid)
            p.drawLine(_POINT(x, rect.top()), _POINT(x, rect.bottom()))
            p.drawLine(_POINT(rect.left(), y), _POINT(rect.right(), y))
            p.setPen(text)
            p.drawText(_RECT(x-36, rect.bottom()+2, 72, h), _ALIGN.AlignCenter, f'{self.xmax*i/steps:.5g}')
            p.drawText(_RECT(h+4, y-h/2, rect.left()-h-9, h), _ALIGN.AlignRight | _ALIGN.AlignVCenter,
                       f'{self.ymax*i/steps:.5g}')
        p.drawText(_RECT(rect.left(), rect.bottom()+h+3, rect.width(), h), _ALIGN.AlignCenter,
                   tr('Distance along axis, {unit}', unit=self.unit))
        p.save()
        p.translate(3., rect.center().y())
        p.rotate(-90)
        p.drawText(_RECT(-75, 0, 150, h), _ALIGN.AlignCenter, tr('Width, {unit}', unit=self.unit))
        p.restore()
        self._draw_curves(p, rect)
        if not self.has_widths:
            p.drawText(rect, _ALIGN.AlignCenter, tr('No valid sections'))
        x = rect.left()+rect.width()*self.distances[self.index]/self.xmax
        p.setPen(QtGui.QPen(text, 1, QtCore.Qt.PenStyle.DashLine))
        p.drawLine(_POINT(x, rect.top()), _POINT(x, rect.bottom()))
        s = self.sections[self.index]
        unit = self.unit
        values = [_number(f'{self.distances[self.index]:.6g} {unit}')]
        if not s['reason']:
            for label, field in ((tr('Normal width'), 'width'), (self.edt.text(), 'edt')):
                value = s[field+('_um' if self.microns.isChecked() else '_px')]
                if value is not None:
                    values.append(label + ' ' + _number(f'{value:.5g} {unit}'))
        caption = '   ·   '.join(values)
        p.save()
        width = p.fontMetrics().horizontalAdvance(caption)
        if width > self.width()-8:
            font = p.font()
            font.setPixelSize(max(8, int(p.fontInfo().pixelSize()*(self.width()-8)/width)))
            p.setFont(font)
        p.drawText(_RECT(0, rect.bottom()+2.35*h, self.width(), h), _ALIGN.AlignCenter, caption)
        p.restore()
        view, source = self._strip_view()
        heading = tr('Straightened strip') + '   ' + _number(f'{self._first+1}–{int(source.right())}')
        p.drawText(_RECT(0, rect.bottom()+3.5*h, self.width(), h), _ALIGN.AlignCenter, heading)
        p.drawImage(view, self._image, source)
        x = view.left()+(self.index-self._first+.5)*view.width()/source.width()
        y = view.top()+(self.row+.5)*view.height()/source.height()
        for color, width in (('#171111', 3.5), ('#ffda38', 1.8)):
            p.setPen(QtGui.QPen(QtGui.QColor(color), width))
            p.drawLine(_POINT(x, view.top()), _POINT(x, view.bottom()))
            p.drawEllipse(_POINT(x, y), 4., 4.)
        p.end()
