"""Read-only views of branch lengths, direction distributions and reference differences."""
from .fiber_measurements import comparison
from .i18n import tr
from .parameter_inputs import ParameterDoubleSpinBox
from .qt import QtCore, QtWidgets as Q, Signal


def _label(text):
    label = Q.QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    return label


def _table(columns):
    table = Q.QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setEditTriggers(Q.QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(Q.QAbstractItemView.SelectionBehavior.SelectRows)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(Q.QHeaderView.ResizeMode.Stretch)
    table.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
    return table


def number(value):
    return '—' if value is None else f'{value:.5g}'


def _fill(table, rows):
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            text = value if isinstance(value, str) else number(value)
            item = Q.QTableWidgetItem(text)
            item.setToolTip(text)
            item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            table.setItem(i, j, item)


class GraphView(Q.QWidget):
    def __init__(self, graph):
        super().__init__()
        layout = Q.QVBoxLayout(self)
        self.counts = _label('')
        layout.addWidget(self.counts)
        self.table = _table([tr('Branch'), tr('Node A'), tr('Node B'), 'px', 'µm'])
        self.table.setAccessibleName(tr('Branches and nodes'))
        layout.addWidget(self.table, 1)
        layout.addWidget(_label(tr('Branch lengths describe the skeleton. Their sum is not a fiber measurement.')))
        self.set_graph(graph)

    def set_graph(self, graph):
        self.counts.setText(tr('Ends {e}  ·  Junctions {j}  ·  Cycles {c}  ·  Components {n}',
                               e=graph['endpoints'], j=graph['junctions'], c=graph['cycles'], n=graph['components']))
        _fill(self.table, [(r['id'], r['start'], r['end'], r['length_px'], r['length_um'])
                           for r in graph['branches']])


class OrientationView(Q.QWidget):
    def __init__(self):
        super().__init__()
        layout = Q.QVBoxLayout(self)
        self.table = _table([tr(s) for s in ('Angle', 'Axis, px', 'Axis, µm', 'Crop', 'Plane')])
        self.table.setAccessibleName(tr('Orientation'))
        layout.addWidget(self.table, 1)
        layout.addWidget(_label(tr('Shares in % · Axis by length · Brightness by gradient energy, including background · 0° along X, 90° up')))

    def set_results(self, rows):
        values = []
        for row in rows:
            angle = f"{row['start_deg']:g}–{row['stop_deg']:g}°"
            values.append([angle] + [None if row[k] is None else row[k]*100
                                     for k in ('axis_px', 'axis_um', 'gradient_crop', 'gradient_plane')])
        _fill(self.table, values)


class ComparisonView(Q.QWidget):
    changed = Signal()

    def __init__(self, calibrated):
        super().__init__()
        self.summary = None
        layout = Q.QFormLayout(self)
        self.units = Q.QComboBox()
        self.units.addItem('px', 'px')
        if calibrated:
            self.units.addItem('µm', 'um')
        layout.addRow(tr('Manual reference'), self.units)
        self.length, self.width = ParameterDoubleSpinBox(), ParameterDoubleSpinBox()
        for control, name in ((self.length, 'Reference length'), (self.width, 'Reference median width')):
            control.setRange(0, 1e9)
            control.setButtonSymbols(Q.QAbstractSpinBox.ButtonSymbols.PlusMinus)
            control.setDecimals(6)
            control.setSpecialValueText('—')
            control.setAccessibleName(tr(name))
            layout.addRow(tr(name), control)
            control.valueChanged.connect(self._changed)
        self.units.currentIndexChanged.connect(self._switch)
        self.diff = _label('')
        layout.addRow(_label(tr('Difference = measured value − reference')))
        layout.addRow(self.diff)

    def _switch(self):
        # Never reinterpret an entered number as a measurement in a different unit.
        self.set_reference(dict(unit=self.units.currentData(), length=0, width=0))
        self._changed()

    def _changed(self):
        self.set_summary(self.summary)
        self.changed.emit()

    def reference(self):
        return dict(unit=self.units.currentData(), length=self.length.value(), width=self.width.value())

    def set_reference(self, ref):
        for control, key in [(self.units, 'unit'), (self.length, 'length'), (self.width, 'width')]:
            with QtCore.QSignalBlocker(control):
                if control == self.units:
                    control.setCurrentIndex(control.findData(ref[key]))
                else:
                    control.setValue(ref[key])

    def set_summary(self, summary):
        self.summary = summary
        if not summary:
            self.diff.clear()
            return
        unit = self.units.currentData()
        delta = comparison(summary, **self.reference())
        parts = []
        for key, label in [('length', 'Path length'), ('median', 'Median width')]:
            k = key+'_'+unit
            parts.append(f"{tr(label)}   {number(summary[k])}   {self.units.currentText()}   ·   Δ {number(delta.get('delta_'+k))}")
        if 'suggested_length_'+unit in summary:
            parts.append(f"{tr('Suggested axis')}   {number(summary['suggested_length_'+unit])}   "
                         f"{self.units.currentText()}   ·   Δ {number(summary['delta_suggested_length_'+unit])}")
        self.diff.setText('\n\n'.join(parts))
