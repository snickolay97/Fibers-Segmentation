"""Inspect one region's native intensity counts without changing the measurement."""
import numpy as np

from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .qt import QtCore, QtGui, QtWidgets
from . import roi_text as roi_text  # Register the controls for standalone use.

_RECT = QtCore.QRectF
_ALIGN = QtCore.Qt.AlignmentFlag


class _Bars(QtWidgets.QWidget):
    """Group adjacent levels for drawing only, retaining exact native counts for CSV."""

    def __init__(self, counts, readout):
        super().__init__()
        occupied = np.flatnonzero(counts)
        self.low, self.high = int(occupied[0]), int(occupied[-1])
        width = (self.high - self.low + 256) // 256
        self.starts = np.arange(self.low, self.high + 1, width)
        self.ends = np.minimum(self.starts + width - 1, self.high)
        self.values = np.add.reduceat(counts, self.starts)
        self.peak = int(self.values.max())
        self.readout = readout
        self.setAccessibleName(tr('Intensity histogram…'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.setMinimumSize(305, 175)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
        self._select(int(self.values.argmax()))

    def _select(self, index):
        self.index = min(max(index, 0), len(self.values) - 1)
        a, b = self.starts[self.index], self.ends[self.index]
        label = str(a) if a == b else f'{a}–{b}'
        self.readout.setText(f'{label} DN   ·   {self.values[self.index]} px')
        self.update()

    def _rect(self):
        fm = self.fontMetrics()
        left = fm.horizontalAdvance(str(self.peak)) + 12
        return _RECT(left, fm.height(), self.width() - left - 12, self.height() - 3*fm.height())

    def mouseMoveEvent(self, event):
        rect = self._rect()
        if rect.contains(event.position()):
            self._select(int((event.position().x() - rect.left()) * len(self.values) / rect.width()))

    def keyPressEvent(self, event):
        key = QtCore.Qt.Key
        indices = {key.Key_Left: self.index - 1, key.Key_Right: self.index + 1,
                   key.Key_Home: 0, key.Key_End: len(self.values) - 1}
        if event.key() in indices:
            self._select(indices[event.key()])
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        rect = self._rect()
        p = QtGui.QPainter(self)
        # The numeric axis always increases to the right, including in Hebrew.
        p.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        color = self.palette().windowText().color()
        p.setPen(color)
        p.drawLine(rect.bottomLeft(), rect.bottomRight())
        p.drawLine(rect.bottomLeft(), rect.topLeft())
        h = self.fontMetrics().height()
        for value, y in ((self.peak, rect.top()), (0, rect.bottom())):
            p.drawText(_RECT(0, y - h / 2, rect.left() - 6, h), _ALIGN.AlignRight, str(value))
        labels = _RECT(rect.left(), rect.bottom() + 4, rect.width(), h)
        if self.low != self.high:
            p.drawText(labels, _ALIGN.AlignLeft, f'{self.low} DN')
            p.drawText(labels, _ALIGN.AlignRight, f'{self.high} DN')
        else:
            p.drawText(labels, _ALIGN.AlignCenter, f'{self.low} DN')
        step = rect.width() / len(self.values)
        bar = QtGui.QColor('#63ddd2' if color.lightness() > 140 else '#00706c')
        current = QtGui.QColor('#ffbf47' if color.lightness() > 140 else '#ba5700')
        for i, n in enumerate(self.values):
            left = rect.left() + i * step
            if n:
                height = max(1., rect.height() * n / self.peak)
                p.fillRect(_RECT(left, rect.bottom() - height, step, height), current if i == self.index else bar)
            if i == self.index:
                p.fillRect(_RECT(left, rect.bottom(), step, 3), current)
        p.end()


class HistogramDialog(QtWidgets.QDialog):
    def __init__(self, parent, row, counts):
        super().__init__(parent)
        self.setWindowTitle(tr('Intensity histogram…') + ' — ' + row['name'])
        self.resize(670, 400)
        layout = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QHBoxLayout()
        layout.addLayout(header)
        summary = QtWidgets.QLabel(f"C {row['channel']}   ·   {row['intensity_count']} px")
        summary.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        header.addWidget(summary)
        header.addStretch()
        readout = QtWidgets.QLabel()
        readout.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        header.addWidget(readout)
        header.addWidget(image_help_button(self, 'roi_manager', get_language()))
        self.chart = _Bars(counts, readout)
        layout.addWidget(self.chart, 1)
        hint = QtWidgets.QLabel(tr('Point to a bar or use the arrow keys. Export this row and exact DN counts.'))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.button(buttons.StandardButton.Close).setText(tr('Close histogram'))
        buttons.addButton(tr('Export CSV…'), buttons.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        install_image_help(self, 'roi_manager', get_language())
        self.chart.setFocus()
