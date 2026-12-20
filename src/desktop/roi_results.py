"""Read-only per-channel ROI results and a source-coordinate profile cursor."""
from collections import defaultdict

import numpy as np

from src.mask_metrics import METRIC_FIELDS
from . import roi_canvas as roi_canvas, roi_text as roi_text  # Register control labels before creating widgets.
from .i18n import register_translations, tr
from .mask_measurement_ui import _title
from .qt import QtCore, QtGui, QtWidgets, Signal
from .table_style import configure_table


_FIELDS = {
    'name': 'ROI name', 'channel': 'Channel', 'kind': 'ROI type', 'plane': 'Plane',
    'length_px': 'Length, px', 'length_um': 'Length, µm', 'creation_channel': 'Drawn on channel',
    'alignment': 'Channel alignment', 'roi_id': 'ROI ID',
}
_ALIGNMENT = {'single_channel': 'Single channel', 'ome_positions': 'OME positions',
              'user_confirmed': 'Confirmed by user'}
_HINT = 'Move over the profile or use the arrow keys to inspect a sample.'
_TEXT = {
    'ROI name': ('Область', 'שם האזור'),
    'ROI ID': ('ID области', 'מזהה אזור'),
    'Channel': ('Канал', 'ערוץ'),
    'Plane': ('Плоскость', 'מישור'),
    'ROI type': ('Тип области', 'סוג האזור'),
    'Drawn on channel': ('Канал создания', 'ערוץ יצירה'),
    'Channel alignment': ('Совмещение каналов', 'יישור ערוצים'),
    'Single channel': ('Один канал', 'ערוץ יחיד'),
    'OME positions': ('Координаты OME', 'מיקומי OME'),
    'Confirmed by user': ('Подтверждено вручную', 'אישור ידני'),
    'Exact mask': ('Точная маска', 'מסכה מדויקת'),
    'Length, px': ('Длина, px', 'אורך, פיקסלים'),
    'Length, µm': ('Длина, мкм', 'אורך, µm'),
    'Distance, px': ('Расстояние, px', 'מרחק, פיקסלים'),
    'Distance, µm': ('Расстояние, мкм', 'מרחק, µm'),
    'Intensity, DN': ('Яркость, DN', 'עוצמה, DN'),
    'Intensity profile': ('Профиль яркости', 'פרופיל עוצמה'),
    'Export CSV…': ('Экспорт CSV…', 'ייצוא CSV…'),
    'ROI measurements': ('Измерения областей', 'מדידות אזורים'),
    'Measure regions to see results here.': ('Выполните измерения областей.', 'יש למדוד אזורים כדי לראות תוצאות.'),
    '{n} rows': ('Строк в таблице — {n}', '{n} שורות'),
    _HINT: ('Наведите курсор на график или выберите отсчёт стрелками.', 'יש להצביע על הגרף או לבחור דגימה במקשי החצים.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})
_ROLE = QtCore.Qt.ItemDataRole
_ALIGN = QtCore.Qt.AlignmentFlag


def _key(row):
    return row['roi_id'], row['channel'], row['plane']


class _Rows(QtCore.QAbstractTableModel):
    """Only format cells in view, including high-precision numeric tooltips."""

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.fields = []

    def replace(self, rows):
        order = ('name', 'channel', 'intensity_mean', 'area_px2', 'length_px', 'area_um2', 'length_um',
                 'kind', 'plane', 'creation_channel', 'alignment', *METRIC_FIELDS, 'roi_id')
        populated = {key for row in rows for key, value in row.items() if value is not None}
        self.beginResetModel()
        self.rows = rows
        self.fields = [key for key in dict.fromkeys(order) if key in populated]
        self.endResetModel()

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.fields)

    def headerData(self, section, orientation, role=_ROLE.DisplayRole):
        if orientation == QtCore.Qt.Orientation.Horizontal and 0 <= section < len(self.fields):
            key = self.fields[section]
            if role == _ROLE.DisplayRole:
                return tr(_FIELDS[key]) if key in _FIELDS else _title(key)
            if role == _ROLE.ToolTipRole:
                return key
        return None

    def data(self, index, role=_ROLE.DisplayRole):
        if not index.isValid() or role not in (_ROLE.DisplayRole, _ROLE.ToolTipRole):
            return None
        key = self.fields[index.column()]
        value = self.rows[index.row()].get(key)
        if value is None:
            return '—'
        if key == 'kind':
            return tr('Exact mask' if value == 'mask' else value.capitalize())
        if key == 'alignment':
            return tr(_ALIGNMENT.get(value, value))
        if key == 'touches_source_edge':
            return tr('Yes' if value else 'No')
        if isinstance(value, float) and role == _ROLE.DisplayRole:
            return f'{value:.8g}'
        return str(value)


class _Profile(QtWidgets.QWidget):
    """Keep all samples for inspection. Cache the ordered extrema of each display column."""

    sample_hovered = Signal(float, float)

    def __init__(self, parent):
        super().__init__(parent)
        self.samples = []
        self.cursor_index = -1
        self.setMinimumHeight(155)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr('Intensity profile'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)

    def set_samples(self, samples):
        self._select(-1)
        self.samples = samples
        self._cache_rect = None
        self._curve = self.distances = self.values = None
        if samples:
            self.physical = samples[-1]['distance_um'] is not None
            field = 'distance_um' if self.physical else 'distance_px'
            self.distances = np.fromiter((s[field] for s in samples), float, count=len(samples))
            self.values = np.fromiter((s['intensity'] for s in samples), float, count=len(samples))
            self.xmax = float(self.distances[-1]) or 1.
            low, high = float(self.values.min()), float(self.values.max())
            pad = (high-low) * .05 if high > low else .5
            self.ymin = max(0., low-pad) if low >= 0 else low-pad
            self.ymax = high+pad
        self.update()

    def plot_rect(self):
        fm = self.fontMetrics()
        left = fm.horizontalAdvance('−65535.5') + fm.height() + 12
        top = 2*fm.height() + 8
        return QtCore.QRectF(left, top, max(1, self.width()-left-38),
                             max(1, self.height()-top-2*fm.height()-10))

    def _line(self, rect):
        if self._cache_rect == rect:
            return self._curve
        x = rect.width() * self.distances / self.xmax
        if len(x) > 2*rect.width():
            # Keep narrow peaks and troughs, even if a single raw pixel contains them.
            cuts = np.flatnonzero(np.diff(x.astype(np.int64))) + 1
            indices = [0, len(x)-1]
            start = 0
            for end in [*cuts, len(x)]:
                group = self.values[start:end]
                indices.extend((start + group.argmin(), start + group.argmax()))
                start = end
            keep = np.unique(indices)
            x, y = x[keep], self.values[keep]
        else:
            y = self.values
        y = rect.bottom() - (y-self.ymin) * rect.height() / (self.ymax-self.ymin)
        self._curve = QtGui.QPolygonF([QtCore.QPointF(a, b) for a, b in zip(x+rect.left(), y)])
        self._cache_rect = rect
        return self._curve

    def _select(self, index):
        if index == self.cursor_index:
            return
        self.cursor_index = index
        if index < 0:
            self.sample_hovered.emit(-1., -1.)
        else:
            sample = self.samples[index]
            self.sample_hovered.emit(sample['x'], sample['y'])
        self.update()

    def mouseMoveEvent(self, event):
        rect = self.plot_rect()
        if not self.samples or not rect.contains(event.position()):
            self._select(-1)
            return
        d = self.xmax * (event.position().x()-rect.left()) / rect.width()
        index = min(len(self.samples)-1, int(self.distances.searchsorted(d)))
        if index and d - self.distances[index-1] < self.distances[index] - d:
            index -= 1
        self._select(index)

    def keyPressEvent(self, event):
        key = QtCore.Qt.Key
        if self.samples and event.key() in (key.Key_Left, key.Key_Right, key.Key_Home, key.Key_End):
            last = len(self.samples) - 1
            pos = {key.Key_Home: 0, key.Key_End: last, key.Key_Left: self.cursor_index-1,
                   key.Key_Right: self.cursor_index+1}[event.key()]
            self._select(max(0, min(last, pos)))
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event):
        self._select(-1)
        super().leaveEvent(event)

    def hideEvent(self, event):
        self._select(-1)
        super().hideEvent(event)

    def paintEvent(self, event):
        if not self.samples:
            return
        p = QtGui.QPainter(self)
        p.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        rect = self.plot_rect()
        fm = self.fontMetrics()
        text = self.palette().color(QtGui.QPalette.ColorRole.WindowText)
        accent = QtGui.QColor('#63ddd2' if text.lightness() > 140 else '#00706c')
        grid = QtGui.QColor(text)
        grid.setAlpha(58)
        p.setPen(text)
        readout = tr(_HINT)
        if self.cursor_index >= 0:
            s = self.samples[self.cursor_index]
            readout = f"X {s['x']:.3f}   Y {s['y']:.3f}\n{s['distance_px']:.7g} px"
            if self.physical:
                readout += f"   /   {s['distance_um']:.7g} µm"
            readout += f"   ·   {s['intensity']:.7g} DN"
        p.drawText(QtCore.QRectF(0, 0, self.width(), 2*fm.height()+2), _ALIGN.AlignCenter, readout)
        steps = 4 if rect.height() >= 4*fm.height() and rect.width() >= 300 else 2
        p.save()
        for i in range(steps + 1):
            x, y = rect.left() + rect.width()*i/steps, rect.bottom() - rect.height()*i/steps
            p.setPen(grid)
            p.drawLine(QtCore.QPointF(x, rect.top()), QtCore.QPointF(x, rect.bottom()))
            p.drawLine(QtCore.QPointF(rect.left(), y), QtCore.QPointF(rect.right(), y))
            p.setPen(text)
            p.drawText(QtCore.QRectF(x-36, rect.bottom()+3, 72, fm.height()), _ALIGN.AlignCenter,
                       f'{self.xmax*i/steps:.6g}')
            value = self.ymin + (self.ymax-self.ymin)*i/steps
            start = fm.height()+4
            p.drawText(QtCore.QRectF(start, y-fm.height()/2, rect.left()-start-5, fm.height()),
                       _ALIGN.AlignRight | _ALIGN.AlignVCenter, f'{value:.6g}')
        p.restore()
        p.drawText(QtCore.QRectF(rect.left(), self.height()-fm.height(), rect.width(), fm.height()),
                   _ALIGN.AlignCenter, tr('Distance, µm' if self.physical else 'Distance, px'))
        p.save()
        p.translate(0., self.height())
        p.rotate(-90)
        p.drawText(QtCore.QRectF(0, 0, self.height(), fm.height()), _ALIGN.AlignCenter, tr('Intensity, DN'))
        p.restore()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtGui.QPen(accent, 1.7))
        p.drawPolyline(self._line(rect))
        if self.cursor_index >= 0:
            x = rect.left() + rect.width()*self.distances[self.cursor_index]/self.xmax
            y = rect.bottom() - rect.height()*(self.values[self.cursor_index]-self.ymin)/(self.ymax-self.ymin)
            p.setPen(QtGui.QPen(text, 1, QtCore.Qt.PenStyle.DashLine))
            p.drawLine(QtCore.QPointF(x, rect.top()), QtCore.QPointF(x, rect.bottom()))
            p.setPen(text)
            p.setBrush(accent)
            p.drawEllipse(QtCore.QPointF(x, y), 4., 4.)
        p.end()


class _Locator(QtWidgets.QWidget):
    """Map the selected profile sample to the matching channel's overview."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAccessibleName(tr('Preview channel'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.image = None
        self.cursor_xy = None
        self.path = QtGui.QPolygonF()
        self.switch = QtWidgets.QPushButton()
        self.switch.setAutoDefault(False)
        self.switch.setToolTip(tr('Preview channel'))
        QtWidgets.QVBoxLayout(self).addWidget(self.switch, alignment=_ALIGN.AlignCenter)

    def set_preview(self, pixels, shape, channel):
        raw = np.ascontiguousarray(pixels)
        h, w = raw.shape
        self.image = QtGui.QImage(raw.data, w, h, w, QtGui.QImage.Format.Format_Grayscale8).copy()
        self.shape = shape
        self.channel = channel

    def set_path(self, points, channel):
        self.cursor_xy = None
        self.path = QtGui.QPolygonF()
        self.setVisible(self.image is not None and bool(points))
        if self.image is None or not points:
            return
        self.profile_channel = channel
        self.switch.setVisible(channel != self.channel)
        self.switch.setText(tr('Show C {channel}', channel=channel))
        if channel == self.channel:
            # Unlike area vertices, line coordinates denote pixel centres.
            self.path = QtGui.QPolygonF([QtCore.QPointF(x + .5, y + .5) for x, y in points])
        self.update()

    def locate(self, x, y):
        self.cursor_xy = (x, y) if x >= 0 and y >= 0 else None
        self.update()

    def paintEvent(self, event):
        if self.path.isEmpty():
            return
        height, width = self.shape
        bounds = self.path.boundingRect()
        pad = max(5., max(bounds.width(), bounds.height()) / 6)
        crop = bounds.adjusted(-pad, -pad, pad, pad).intersected(QtCore.QRectF(0., 0., width, height))
        scale = min(self.width() / crop.width(), self.height() / crop.height())
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.translate(self.width()/2, self.height()/2)
        p.scale(scale, scale)
        p.translate(-crop.center())
        p.setClipRect(crop)
        p.drawImage(QtCore.QRectF(0., 0., width, height), self.image)
        for color, weight in (('#132432', 3.5), ('#ffbf47', 1.8)):
            p.setPen(QtGui.QPen(QtGui.QColor(color), weight / scale))
            p.drawPolyline(self.path)
        if self.cursor_xy is not None:
            p.setClipping(False)
            x, y = self.cursor_xy
            centre = QtCore.QPointF(x + .5, y + .5)
            for color, weight in (('#000000', 4), ('#68fff1', 2)):
                p.setPen(QtGui.QPen(QtGui.QColor(color), weight / scale))
                p.drawEllipse(centre, 6/scale, 6/scale)
        p.end()


class RoiResults(QtWidgets.QWidget):
    """Select a measured line/channel pair to inspect its original samples."""

    export_requested = Signal()
    histogram_requested = Signal(object)
    preview_requested = Signal(int)
    sample_hovered = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        actions = QtWidgets.QHBoxLayout()
        layout.addLayout(actions)
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        actions.addWidget(self.summary, 1)
        self.toggle = QtWidgets.QCheckBox(tr('Intensity profile'))
        self.toggle.setChecked(True)
        actions.addWidget(self.toggle)
        self.histogram_button = QtWidgets.QPushButton(tr('Intensity histogram…'))
        self.histogram_button.setAutoDefault(False)
        self.histogram_button.clicked.connect(self._histogram)
        actions.addWidget(self.histogram_button)
        self.export_button = QtWidgets.QPushButton(tr('Export CSV…'))
        self.export_button.clicked.connect(lambda: self.export_requested.emit())
        actions.addWidget(self.export_button)
        self.table = configure_table(QtWidgets.QTableView())
        self.table.setAccessibleName(tr('ROI measurements'))
        self.model = _Rows(self.table)
        self.table.setModel(self.model)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.table, 3)
        self.plot = _Profile(self)
        self.plot.sample_hovered.connect(self.sample_hovered)
        self.locator = _Locator(self)
        self.sample_hovered.connect(self.locator.locate)
        self.locator.switch.clicked.connect(lambda: self.preview_requested.emit(self.locator.profile_channel))
        graph = QtWidgets.QHBoxLayout()
        graph.addWidget(self.plot, 3)
        graph.addWidget(self.locator, 1)
        layout.addLayout(graph, 2)
        self.toggle.toggled.connect(self._display)
        self.table.selectionModel().currentRowChanged.connect(self._display)
        self.set_results([], [])

    def set_preview(self, pixels, shape, channel):
        self.locator.set_preview(pixels, shape, channel)
        self._display()

    def set_results(self, rows, profiles, *, paths=None):
        self._paths = paths or {}
        self._profiles = defaultdict(list)
        for sample in profiles:
            self._profiles[_key(sample)].append(sample)
        self.model.replace(rows)
        self.summary.setText(tr('{n} rows', n=len(rows)) if rows else tr('Measure regions to see results here.'))
        self.export_button.setEnabled(bool(rows))
        header = self.table.horizontalHeader()
        for i, key in enumerate(self.model.fields):
            self.table.setColumnWidth(i, max(126 if key == 'name' else 82, header.sectionSizeHint(i) + 16))
        if rows:
            # Select by model index even when column zero is laid out on the right.
            flags = QtCore.QItemSelectionModel.SelectionFlag
            self.table.selectionModel().setCurrentIndex(self.model.index(0, 0), flags.ClearAndSelect | flags.Rows)
            self.table.scrollTo(self.model.index(0, 0))
        else:
            self._display()

    def _display(self, *_):
        index = self.table.currentIndex()
        row = self.model.rows[index.row()] if index.isValid() else None
        samples = self._profiles.get(_key(row), []) if row else []
        self.histogram_button.setVisible(row is not None and row['kind'] not in ('line', 'polyline'))
        self.toggle.setVisible(bool(samples))
        self.toggle.setEnabled(bool(samples))
        self.plot.set_samples(samples if self.toggle.isChecked() else [])
        self.plot.setVisible(bool(self.plot.samples))
        self.locator.set_path(self._paths.get(row['roi_id']) if self.plot.samples else None,
                              row['channel'] if row else None)

    def _histogram(self):
        index = self.table.currentIndex()
        if index.isValid():
            self.histogram_requested.emit(self.model.rows[index.row()])
