"""Inspect calipers stored with a measured mask, without recalculating it."""
from math import dist

import numpy as np

from .help import image_help_button, install_image_help
from .i18n import get_language, register_translations, tr
from .mask_measurement_ui import _HELP, _title
from .qt import QtCore, QtGui, QtWidgets


_TIED = 'Several maximum directions tie. One is shown and the angle is undefined.'
_SUPPORTS = 'Dashed lines bound the mask at its minimum width.'
register_translations({
    'Close': 'Закрыть',
    _TIED: 'Максимум достигается в нескольких направлениях. Показано одно из них, угол не определён.',
    _SUPPORTS: 'Штриховые линии ограничивают маску в направлении минимальной ширины.',
}, hebrew={
    'Close': 'סגירה',
    _TIED: 'יש כמה כיוונים של הקוטר המרבי. מוצג אחד מהם והזווית אינה מוגדרת.',
    _SUPPORTS: 'הקווים המקווקווים תוחמים את המסכה בכיוון הרוחב המזערי.',
})


class _Calipers(QtWidgets.QWidget):
    """Map the saved corner coordinates to the same rectangle as the mask pixels."""

    def __init__(self, mask, overlay):
        super().__init__()
        self.overlay = overlay
        data = np.ascontiguousarray(mask, dtype=np.uint8)
        h, w = data.shape
        self.image = QtGui.QImage(data.data, w, h, w, QtGui.QImage.Format.Format_Indexed8).copy()
        self.image.setColorTable([QtGui.QColor(c).rgba() for c in ('#142432', '#58707f')])
        self.setMinimumSize(180, 140)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor('#142432'))
        w, h = self.image.width(), self.image.height()
        scale = min((self.width() - 42) / w, (self.height() - 42) / h)
        x, y = (self.width() - scale*w) / 2, (self.height() - scale*h) / 2
        painter.drawImage(QtCore.QRectF(x, y, scale*w, scale*h), self.image)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        def line(segment, color, *, dashed=False):
            pen = QtGui.QPen(QtGui.QColor(color), 1.6 if dashed else 3.)
            if dashed:
                pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            painter.setPen(pen)
            first, last = (QtCore.QPointF(x + u * scale, y + v * scale) for u, v in segment)
            painter.drawLine(first, last)
            if not dashed:
                for p in (first, last):
                    painter.drawEllipse(p, 3., 3.)

        for support in self.overlay['supports']:
            line(support, '#ffe086', dashed=True)
        line(self.overlay['maximum'], '#42ebff')
        line(self.overlay['minimum'], '#ffcb43')
        painter.end()


class FeretPreview(QtWidgets.QDialog):
    def __init__(self, parent, mask, row):
        super().__init__(parent)
        overlay = row['provenance']['feret_overlay']
        self.setWindowTitle(f"{tr('Feret diameters')} · {row['Tile_Name']} #{row['Object_ID']}")
        self.setProperty('helpKey', _HELP)
        install_image_help(self, _HELP, get_language())
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_Calipers(mask, overlay), 1)
        for segment, field, color in [('maximum', 'feret_max_px', '#42ebff'), ('minimum', 'feret_min_px', '#ffcb43')]:
            label = QtWidgets.QLabel(f"{_title(field)}  {dist(*overlay[segment]):.8g}")
            label.setStyleSheet(f'background-color: #142432; color: {color}; padding: 5px;')
            layout.addWidget(label)
        note = QtWidgets.QLabel(tr(_SUPPORTS) + (' ' + tr(_TIED) if overlay['tied'] else ''))
        note.setWordWrap(True)
        layout.addWidget(note)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(image_help_button(self, _HELP, get_language()))
        actions.addStretch()
        close = QtWidgets.QPushButton(tr('Close'))
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.resize(QtCore.QSize(620, 540).boundedTo(self.screen().availableGeometry().size() * .9))
