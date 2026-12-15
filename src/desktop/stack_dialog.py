"""Read-only TIFF series browser, separate from project preparation and measurements."""
from dataclasses import replace

from src.app_settings import PipelineCancelled
from src.stack_settings import STACK_DEFAULTS as D
from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .input_safety import install_parameter_wheel_guard
from .parameter_inputs import ParameterSpinBox
from .qt import QtCore, QtWidgets as Q, Signal
from .stack_canvas import StackCanvas
from .stack_data import METHODS, PROFILES, Selection, StackError, inspect_stack, read_stack
from .stack_export import export_stack
from .stack_text import ERRORS, METHOD_LABELS


class _Task(QtCore.QThread):
    progress = Signal(int, int)

    def __init__(self, parent, operation):
        super().__init__(parent)
        self.operation = operation
        self.result = self.error = None

    def run(self):
        try:
            self.result = self.operation(self.isInterruptionRequested, self.progress.emit)
        except Exception as error:
            self.error = error


def _button(key, action):
    button = Q.QPushButton(tr(key))
    button.setAutoDefault(False)
    button.clicked.connect(lambda _: action())
    return button


def _label():
    label = Q.QLabel()
    label.setWordWrap(True)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    return label


def _reason(error):
    if isinstance(error, StackError) and str(error) in ERRORS:
        limit = D['max_profile_samples'] if str(error) == 'profile_limit' else D['memory_mib']
        return tr(ERRORS[str(error)], limit=limit)
    return tr('Check the source file, TIFF compression and export folder.') + ' ' + str(error)[:360]


def _metadata(series):
    meta = series.metadata
    parts = []
    for axis in 'XYZ':
        key = 'PhysicalSize' + axis
        if key in meta:
            parts.append(f"{axis} {meta[key]:g} {meta[key+'Unit']}")
    if 'TimeIncrement' in meta:
        parts.append(f"T {meta['TimeIncrement']:g} {meta['TimeIncrementUnit']}")
    if 'spacing' in meta:
        parts.append(f"Z {meta['spacing']} {meta.get('unit', '')}")
    if 'finterval' in meta:
        parts.append(f"T {meta['finterval']} {meta.get('tunit', '')}")
    calibration = meta.get('calibration', {})
    if calibration.get('status') in ('valid', 'anisotropic'):
        parts += [f"X {calibration['x_um']:g} µm", f"Y {calibration['y_um']:g} µm"]
    return '  ·  '.join(parts)


class StackDialog(Q.QDialog):
    """Only the explicit export command can create files."""

    def __init__(self, parent, path=None, project=None, channel=0, plane=0):
        super().__init__(parent)
        self.project = project
        self.sources = []
        self.active = self.result = self.task = None
        self._closing = self._changing = False
        self.setWindowTitle(tr('SoLoImage · TIFF stacks'))
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        self.setSizeGripEnabled(True)
        screen = self.screen().availableGeometry()
        self.resize(min(1150, int(.94*screen.width())), min(770, int(.9*screen.height())))
        self.timer = QtCore.QTimer(self, singleShot=True, interval=160)
        self.timer.timeout.connect(self.show_plane)
        layout = Q.QVBoxLayout(self)
        header = Q.QHBoxLayout()
        self.open_button = _button('Open TIFF…', self._choose)
        header.addWidget(self.open_button)
        self.filename = _label()
        header.addWidget(self.filename, 1)
        header.addWidget(image_help_button(self, 'stack_viewer', get_language()))
        layout.addLayout(header)

        split = Q.QSplitter()
        split.setChildrenCollapsible(False)
        layout.addWidget(split, 1)
        self.scroll = Q.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumWidth(200)
        split.addWidget(self.scroll)
        panel = Q.QWidget()
        self.scroll.setWidget(panel)
        fields = Q.QVBoxLayout(panel)
        self.series = Q.QComboBox()
        self.series.setSizeAdjustPolicy(Q.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.series.setAccessibleName(tr('Series (from 0)'))
        fields.addWidget(Q.QLabel(self.series.accessibleName()))
        fields.addWidget(self.series)
        self.metadata = _label()
        fields.addWidget(self.metadata)
        self.controls = Q.QWidget()
        fields.addWidget(self.controls)
        form = Q.QFormLayout(self.controls)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(Q.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(Q.QFormLayout.RowWrapPolicy.WrapLongRows)

        def spin(label):
            widget = ParameterSpinBox()
            widget.setButtonSymbols(Q.QAbstractSpinBox.ButtonSymbols.PlusMinus)
            widget.setKeyboardTracking(False)
            widget.setAccessibleName(tr(label, axis='Z'))
            form.addRow(widget.accessibleName(), widget)
            return widget

        self.c, self.z, self.t = [spin(name) for name in 'CZT']
        self.method = Q.QComboBox()
        self.method.setAccessibleName(tr('Stack view'))
        for method in METHODS:
            self.method.addItem(tr(METHOD_LABELS[method]), method)
        form.addRow(self.method.accessibleName(), self.method)
        self.first, self.last = spin('First {axis}'), spin('Last {axis}')
        self.range_labels = [form.labelForField(widget) for widget in (self.first, self.last)]
        self._range_axis = None
        self.x, self.y = spin('X'), spin('Y')
        self.width_px, self.height_px = spin('ROI width, px'), spin('ROI height, px')
        guide = _label()
        guide.setText(tr('Click the XY image to set the top-left pixel.'))
        form.addRow(guide)
        self.calculate = _button('Show result', self.calculate_result)
        self.calculate.setProperty('primary', True)
        self.xy = _button('Show XY', self.show_plane)
        form.addRow(self.calculate)
        form.addRow(self.xy)
        fields.addStretch()

        display = Q.QWidget()
        right = Q.QVBoxLayout(display)
        right.setContentsMargins(4, 0, 4, 0)
        self.caption, self.cursor = _label(), _label()
        right.addWidget(self.caption)
        self.canvas = StackCanvas(self)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.cursor)
        self.canvas.picked.connect(self._pick)
        self.canvas.sample.connect(self.cursor.setText)
        split.addWidget(display)
        split.setStretchFactor(1, 1)
        split.setSizes([335, 755])

        self.status = _label()
        self.status.setText(tr('Select a TIFF file for read-only analysis.'))
        layout.addWidget(self.status)
        buttons = Q.QHBoxLayout()
        layout.addLayout(buttons)
        self.progress = Q.QProgressBar()
        self.cancel = _button('Cancel operation', self._cancel)
        self.export = _button('Export result…', self._save)
        buttons.addWidget(self.progress, 1)
        buttons.addWidget(self.cancel)
        buttons.addStretch()
        buttons.addWidget(self.export)
        buttons.addWidget(_button('Close stack', self.reject))
        self.series.currentIndexChanged.connect(self._select)
        for widget in (self.c, self.z, self.t):
            widget.valueChanged.connect(self._navigate)
        for widget in (self.first, self.last, self.x, self.y, self.width_px, self.height_px):
            widget.valueChanged.connect(self._changed)
        self.method.currentIndexChanged.connect(self._mode)
        install_image_help(self, 'stack_viewer', get_language())
        install_parameter_wheel_guard(self)
        self._ready()
        if path:
            self.load(path, channel=channel, plane=plane)

    def _ready(self):
        busy = self.task is not None
        self.open_button.setEnabled(not busy)
        self.scroll.setEnabled(bool(self.sources) and not busy)
        self.controls.setEnabled(self.active is not None)
        self.cancel.setVisible(busy)
        self.progress.setVisible(busy)
        self.export.setEnabled(not busy and self.result is not None
                               and self.result.selection.method == self.method.currentData())

    def _run(self, label, operation, on_done):
        self.timer.stop()
        self.status.setText(tr(label))
        self.progress.setRange(0, 0)
        self.task = _Task(self, operation)
        self._on_done = on_done
        self.task.progress.connect(self._progress)
        self.task.finished.connect(self._finish)
        self._ready()
        self.task.start()

    def _progress(self, value, count):
        self.progress.setRange(0, count)
        self.progress.setValue(value)

    def _finish(self):
        task, done = self.task, self._on_done
        self.task = self._on_done = None
        task.wait()
        task.deleteLater()
        if self._closing:
            super().reject()
            return
        if isinstance(task.error, PipelineCancelled):
            self.status.setText(tr('Operation cancelled.'))
        elif task.error is not None:
            self.status.setText(_reason(task.error))
        else:
            self.status.clear()
            done(task.result)
        self._ready()

    def _cancel(self):
        if self.task is not None:
            self.task.requestInterruption()

    def reject(self):
        self.timer.stop()
        if self.task is not None:
            self._closing = True
            self._cancel()
        else:
            super().reject()

    def closeEvent(self, event):
        if self.task is not None:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)

    def _choose(self):
        path, _ = Q.QFileDialog.getOpenFileName(self, tr('Open TIFF…'), '', 'TIFF (*.tif *.tiff)')
        if path:
            self.load(path)

    def load(self, path, channel=0, plane=0):
        if self.task is not None:
            return
        self._clear()
        self.sources, self.active = [], None
        self.filename.clear()
        self.metadata.clear()
        self.series.clear()

        def opened(sources):
            self.sources = sources
            self.filename.setText(sources[0].path.name)
            self.filename.setToolTip(str(sources[0].path))
            with QtCore.QSignalBlocker(self.series):
                for info in sources:
                    shape = ' × '.join(map(str, info.shape))
                    self.series.addItem(f"{info.index}  ·  {info.axes}  ·  {shape}  ·  {info.dtype}")
                self.series.setCurrentIndex(next((s.index for s in sources if not s.error), 0))
            self._select(self.series.currentIndex(), channel, plane)

        self._run('Reading TIFF…', lambda flag, report: inspect_stack(path, cancelled=flag), opened)

    def _clear(self):
        self.result = None
        self.canvas.clear()
        self.caption.clear()
        self.export.setEnabled(False)

    def _select(self, index, channel=0, plane=0):
        if index < 0:
            return
        self.timer.stop()
        self._clear()
        info = self.sources[index]
        self.active = None if info.error else info
        self.series.setToolTip(self.series.currentText())
        self.metadata.setText(_metadata(info))
        if info.error:
            self.status.setText(_reason(StackError(info.error)))
            self._ready()
            return
        self._changing = True
        try:
            self._range_axis = None
            for axis, widget in zip('CZTXY', (self.c, self.z, self.t, self.x, self.y)):
                widget.setRange(0, info.size(axis) - 1)
                widget.setEnabled(info.size(axis) > 1)
                value = channel if axis == 'C' else plane if axis in 'ZT' else 0
                widget.setValue(value if 0 <= value < info.size(axis) else 0)
            self.width_px.setRange(1, info.size('X'))
            self.height_px.setRange(1, info.size('Y'))
            self.width_px.setValue(D['roi_size'])
            self.height_px.setValue(D['roi_size'])
            self.method.setCurrentIndex(self.method.findData(D['method']))
        finally:
            self._changing = False
        self._mode()
        self.show_plane()

    def _mode(self):
        if self._changing or self.active is None:
            return
        method = self.method.currentData()
        profile = method in PROFILES
        axis = 'T' if method == 'profile_t' else 'Z'
        end = self.active.size(axis) - 1
        self._changing = True
        try:
            for widget, label, name, value in zip((self.first, self.last), self.range_labels,
                                                  ('First {axis}', 'Last {axis}'), (0, end)):
                widget.setAccessibleName(tr(name, axis=axis))
                label.setText(widget.accessibleName())
                widget.setRange(0, end)
                if axis != self._range_axis:
                    widget.setValue(value)
                widget.setEnabled(method != 'plane' and end > 0)
            self._range_axis = axis
            for widget in (self.width_px, self.height_px):
                widget.setEnabled(profile)
        finally:
            self._changing = False
        self._changed()

    def _navigate(self):
        if self._changing or self.active is None or self.task is not None:
            return
        self._clear()
        self.timer.start()

    def _pick(self, x, y):
        if self.task is None and self.result is not None and self.result.axes == 'YX':
            self.x.setValue(x)
            self.y.setValue(y)

    def _changed(self):
        if self._changing or self.active is None or self.task is not None:
            return
        self.width_px.setMaximum(self.active.size('X') - self.x.value())
        self.height_px.setMaximum(self.active.size('Y') - self.y.value())
        if self.result is not None and self.result.selection.method != 'plane':
            self._navigate()
        elif self.result is not None:
            self._render_marker()
        self._ready()

    def _render_marker(self):
        selection = self._selection()
        self.canvas.mark(selection)
        self.status.setText(tr('Displaying the XY plane. Choose Show result for the selected operation.')
                            if selection.method != 'plane' else '')

    def _selection(self):
        return Selection(self.method.currentData(), self.c.value(), self.z.value(), self.t.value(),
                         self.first.value(), self.last.value(), self.x.value(), self.y.value(),
                         self.width_px.value(), self.height_px.value())

    def show_plane(self):
        self._calculate(replace(self._selection(), method='plane'))

    def calculate_result(self):
        self._calculate(self._selection())

    def _calculate(self, selection):
        if self.active is None or self.task is not None:
            return
        self._clear()
        series = self.active
        self._run('Reading TIFF…', lambda flag, report: read_stack(
            series, selection, cancelled=flag, progress=report), self._display)

    def _display(self, result):
        self.result = result
        self.canvas.display(result)
        details = [tr(METHOD_LABELS[result.selection.method]), result.values.dtype.name]
        if result.axes == 'YX' and result.selection.method == 'plane':
            self._render_marker()
        if result.values.ndim == 2:
            low, high = self.canvas.bounds
            details.append(f"{tr('Display range')}  {low:.10g} – {high:.10g} DN")
        else:
            details.append(tr('Mean intensity, DN'))
        self.caption.setText('  ·  '.join(details))

    def _save(self):
        if self.task is not None or self.result is None or not self.export.isEnabled():
            return
        folder = Q.QFileDialog.getExistingDirectory(self, tr('Export result…'))
        if not folder:
            return
        result = self.result
        self._run('Exporting stack result…', lambda flag, report: export_stack(
            result, folder, project=self.project, cancelled=flag),
            lambda target: self.status.setText(tr('Exported to {folder}', folder=str(target))))
