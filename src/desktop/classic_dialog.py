"""Inspect native-grid particle drafts and export copies without touching the editor."""
import cv2
import numpy as np

from src.app_settings import PipelineSettings
from src.block1_preprocessor import GlobalPreprocessor
from src.classic_layers import MAX_PIXELS, run_classic
from . import classic_io
from .classic_canvas import LayerView
from .classic_controls import ClassicControls
from .classic_text import ERRORS, LAYERS, TITLE
from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .input_safety import install_parameter_wheel_guard
from .parameter_inputs import ParameterSpinBox
from .project_archive_dialog import ArchiveProgress
from .qt import QtCore, QtWidgets as Q, Signal
from .roi_manager import _button, _row

_FAILURES = (ValueError, OSError, KeyError, TypeError, IndexError, BufferError, MemoryError,
             OverflowError, RuntimeError, SyntaxError, cv2.error)


def _task(parent, operation):
    dialog = ArchiveProgress(tr(TITLE), lambda progress, cancelled: operation(cancelled), parent)
    dialog.label.setText(tr('Calculating image layers…'))
    try:
        return dialog.run()
    except _FAILURES as error:
        message = ERRORS.get(str(error), 'Check the image, region and destination.')
        if isinstance(error, BufferError):
            message = 'This image needs a full decode larger than 64 MiB. Use an uncompressed TIFF or a prepared native tile.'
        box = Q.QMessageBox(Q.QMessageBox.Icon.Warning, tr(TITLE), tr(message), parent=parent)
        box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        if str(error) not in ERRORS and not isinstance(error, BufferError):
            box.setInformativeText(str(error)[:500])
        box.exec()
        return None
    finally:
        dialog.deleteLater()


class _Bounds(Q.QWidget):
    """A half-open rectangle editable by position and size."""
    changed = Signal()

    def __init__(self, limits, maximum=None):
        super().__init__()
        self.limits = limits
        self.maximum = maximum
        self.coords = []
        grid = Q.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        columns = 4 if maximum else 2
        for i, name in enumerate(('X', 'Y', 'Width in pixels', 'Height in pixels')):
            widget = ParameterSpinBox()
            widget.setAccessibleName(tr(name))
            widget.setButtonSymbols(Q.QAbstractSpinBox.ButtonSymbols.PlusMinus)
            if i < 2:
                widget.setRange(limits[i], limits[i+2]-1)
            else:
                widget.setMinimum(1)
            grid.addWidget(Q.QLabel(tr(name)), i // columns * 2, i % columns)
            grid.addWidget(widget, i // columns * 2 + 1, i % columns)
            widget.valueChanged.connect(self._sync)
            self.coords.append(widget)
        self.set_box(limits)

    def _sync(self, *_):
        for i in (0, 1):
            room = self.limits[i+2] - self.coords[i].value()
            self.coords[i+2].setMaximum(min(self.maximum or room, room))
        self.changed.emit()

    def set_box(self, bounds):
        for w in self.coords:
            w.blockSignals(True)
        for i in (0, 1):
            self.coords[i].setValue(bounds[i])
            room = self.limits[i+2] - self.coords[i].value()
            self.coords[i+2].setMaximum(min(self.maximum or room, room))
            self.coords[i+2].setValue(bounds[i+2]-self.coords[i].value())
        for w in self.coords:
            w.blockSignals(False)
        self.changed.emit()

    def box(self):
        x, y, w, h = (f.value() for f in self.coords)
        return x, y, x+w, y+h


class SourceRegionDialog(Q.QDialog):
    """Map a downsampled overview onto the exact source coordinate system."""

    def __init__(self, parent, source, channel, plane, pixels):
        super().__init__(parent)
        self.setWindowTitle(tr(TITLE) + ' · ' + source.get('name', ''))
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        screen = self.screen().availableGeometry()
        self.resize(min(1200, int(screen.width()*.94)), min(820, int(screen.height()*.9)))
        w, h = source['width'], source['height']
        size = classic_io.MAX_CROP_SIDE
        body = Q.QVBoxLayout(self)
        _row(body, Q.QLabel(tr('Select a source region up to {size} × {size} px.', size=size)),
             None, Q.QLabel(f'{w} × {h} px   ·   C {channel}   ·   P {plane}'),
             image_help_button(self, 'classic_layers', get_language()))
        hint = _label()
        hint.setText(tr('Drag to select or click to center the frame. Wheel to zoom, Ctrl + drag to pan.'))
        body.addWidget(hint)
        self.view = LayerView(pixels, np.ones_like(pixels, bool), source_size=(w, h), selection_limit=size)
        body.addWidget(self.view, 1)
        self.region = _Bounds((0, 0, w, h), size)
        self.view.selected.connect(self.region.set_box)
        self.region.changed.connect(lambda: self.view.bounds(self.region.box()))
        self.view.bounds(self.region.box())
        body.addWidget(self.region)
        _row(body, _button('Fit field', self.view.fit), None,
             _button('Cancel', self.reject), _button('Open area', self.accept))
        install_parameter_wheel_guard(self)


def _open(parent, operation, **kwargs):
    data = _task(parent, operation)
    if data:
        dialog = ClassicDialog(parent=parent, **data, **kwargs)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()


def open_source_layers(parent, source, channel=0, plane=0, *, settings=None):
    bbox = revision = None
    project = getattr(parent, 'project', None)
    w, h = source.get('width', 0), source.get('height', 0)
    if w*h > MAX_PIXELS:
        preview = _task(parent, lambda flag: classic_io.source_overview(
            source, channel, plane, project=project, cancelled=flag))
        if preview is None:
            return
        pixels, revision = preview
        dialog = SourceRegionDialog(parent, source, channel, plane, pixels)
        try:
            if not dialog.exec():
                return
            bbox = dialog.region.box()
        finally:
            dialog.deleteLater()
    _open(parent, lambda flag: classic_io.load_source(
        source, channel, plane, project=project, cancelled=flag, bbox=bbox, overview_revision=revision),
        settings=settings)


def open_tile_layers(parent, project, dataset, record):
    _open(parent, lambda flag: classic_io.load_tile(project, dataset, record, cancelled=flag))


def _label():
    label = Q.QLabel()
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _preparation(pixels, settings, cancelled):
    """Run only the signal stages on the entire plane, without a routing mask."""
    pipeline = GlobalPreprocessor(PipelineSettings.from_dict(settings))
    values = pixels.copy() if pixels.dtype == np.uint8 else (pixels >> 8).astype(np.uint8)
    for operation in ('bilateral', 'tophat', 'gamma'):
        if cancelled():
            return None
        if getattr(pipeline.settings, 'enable_' + operation):
            values = getattr(pipeline, 'apply_' + operation)(values)
    return values


class ClassicDialog(Q.QDialog):
    def __init__(self, pixels, parent=None, *, valid=None, metadata=None, source_shape=None,
                 origin=(0, 0), project=None, settings=None, limits=None):
        super().__init__(parent)
        self.pixels = pixels
        self.valid = valid if valid is not None else np.ones_like(pixels, bool)
        self.metadata = metadata or {}
        self.project = project
        self.shape = tuple(source_shape or pixels.shape)
        self.origin = tuple(origin)
        self.source = self.metadata.get('storage') == 'source'
        self.settings = settings
        self.prepared = None
        self.binary = self.binary_sha = self.reference = self.reference_info = None
        self.result_layers = self.parameters = None
        self.setWindowTitle(tr(TITLE) + ' · ' + self.metadata.get('name', ''))
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        self.setSizeGripEnabled(True)
        screen = self.screen().availableGeometry()
        self.resize(min(1280, int(screen.width()*.94)), min(860, int(screen.height()*.9)))
        layout = Q.QVBoxLayout(self)
        self.location = _label()
        self.header = _label()
        self.header.setWordWrap(False)
        h, w = pixels.shape
        source_c = self.metadata.get('channel', 0)
        source_p = self.metadata.get('plane', 0)
        axis = self.metadata.get('plane_axis') or 'P'
        self.header.setText(f'{pixels.dtype}   ·   {w} × {h} px   ·   C {source_c}   ·   '
                            f'{axis} {source_p}   ·   X₀ {origin[0]}   Y₀ {origin[1]}')
        _row(layout, self.header, None, self.location, image_help_button(self, 'classic_layers', get_language()))
        splitter = Q.QSplitter()
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)
        scroll = Q.QScrollArea()
        scroll.setWidgetResizable(True)
        panel = Q.QWidget()
        sidebar = Q.QVBoxLayout(panel)
        sidebar.addWidget(Q.QLabel(tr('Region · Shift + drag')))
        self.region = _Bounds(limits or (0, 0, w, h))
        sidebar.addWidget(self.region)
        _row(sidebar, _button('Entire field', lambda: self.region.set_box(self.region.limits)),
             _button('Original histogram…', self._histogram))
        self.input = _button('Load binary TIFF…', self._input)
        sidebar.addWidget(self.input)
        self.operation = Q.QComboBox()
        self.operation.addItem(tr('Only B'), None)
        for key, label in [('intersection', 'A AND B'), ('union', 'A OR B'), ('xor', 'A XOR B'),
                           ('difference', 'A − B')]:
            self.operation.addItem(label, key)
        self.operation.setEnabled(False)
        sidebar.addWidget(self.operation)
        self.controls = ClassicControls()
        sidebar.addWidget(self.controls)
        sidebar.addStretch()
        scroll.setWidget(panel)
        splitter.addWidget(scroll)
        main = Q.QWidget()
        body = Q.QVBoxLayout(main)
        self.layer = Q.QComboBox()
        self.layer.setSizeAdjustPolicy(Q.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.layer.setMinimumContentsLength(8)
        self.pin = _button('Pin as A', self._pin)
        self.unpin = _button('Clear A', self._unpin)
        self.view = LayerView(pixels, self.valid)
        body.addWidget(self.layer)
        _row(body, self.pin, self.unpin, None, _button('Fit field', self.view.fit))
        body.addWidget(self.view, 1)
        self.summary = _label()
        body.addWidget(self.summary)
        splitter.addWidget(main)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([max(330, panel.minimumSizeHint().width()+24), 830])
        self.calculate = _button('Calculate', self._calculate)
        self.calculate.setProperty('primary', True)
        self.record = _button('Record recipe…', self._record)
        self.record.setVisible(self.source)
        self.export = _button('Export layers…', self._export)
        _row(layout, self.calculate, None, self.record, self.export, _button('Close layers', self.reject))
        self.controls.changed.connect(self._invalidate)
        self.region.changed.connect(self._region)
        self.view.selected.connect(self.region.set_box)
        self.view.hovered.connect(self._sample)
        self.operation.currentIndexChanged.connect(self._invalidate)
        self.layer.currentIndexChanged.connect(self._display)
        self._region()
        install_image_help(self, 'classic_layers', get_language())
        install_parameter_wheel_guard(self)

    def _region(self):
        self.view.bounds(self.region.box())
        self.result_layers = self.parameters = None
        self._unpin()

    def _roi(self):
        x, y, right, bottom = self.region.box()
        roi = np.zeros_like(self.valid)
        roi[y:bottom, x:right] = True
        return roi

    def _sample(self, x, y):
        value = f'{self.pixels[y, x]} DN' if self.valid[y, x] else '—'
        if self.result_layers and self.result_layers.labels[y, x]:
            value += f'   ·   #{self.result_layers.labels[y, x]}'
        self.location.setText(f'X {x+self.origin[0]}   Y {y+self.origin[1]}   ·   {value}')

    def _invalidate(self, *_):
        if self.result_layers is None and self.layer.count():
            return
        self.result_layers = self.parameters = None
        self._refresh()

    def _refresh(self):
        current = self.result_layers
        comparison = self.reference is not None
        self.export.setEnabled(current is not None)
        self.pin.setEnabled(current is not None and self.operation.currentData() is None)
        self.unpin.setEnabled(comparison)
        self.operation.setEnabled(comparison)
        self.record.setEnabled(current is not None and self.binary is None and self.operation.currentData() is None)
        self.layer.blockSignals(True)
        self.layer.clear()
        self.layer.addItem(tr(LAYERS['source']), 'source')
        if self.source and self.pixels.shape == self.shape:
            prep = 'factory' if self.settings is None else 'preparation'
            self.layer.addItem(tr(LAYERS[prep]), prep)
        if self.binary is not None:
            self.layer.addItem(tr('Binary input'), 'binary')
        if comparison:
            self.layer.addItem(tr(LAYERS['reference']), 'reference')
        lines = []
        if comparison:
            lines.append('A   ·   ' + self._stats(self.reference_info['summary']))
        if current is not None:
            if self.binary is None:
                for code in ('background', 'filtered', 'threshold'):
                    self.layer.addItem(tr(LAYERS[code]), code)
            for code in ('mask', 'overlay', 'comparison') if comparison else ('mask', 'overlay'):
                self.layer.addItem(tr(LAYERS[code]), code)
            self.layer.setCurrentIndex(self.layer.count()-1)
            s = current.summary
            lines.append('B   ·   ' + self._stats(s))
            if s['constant'] and current.params['method'] != 'manual':
                lines.append(tr('Constant signal. Use a manual range.'))
            cutoff = tr('Cutoff {value}', value=f"{s['cutoff']:.6g}") + '   ·   ' if s['cutoff'] is not None else ''
            lines.append(cutoff + tr('Morphology {before_morph_px} → {after_morph_px} px²', **s))
            lines.append(tr('Image edge {source_edge} · ROI edge {roi_edge} · seam {seam} · excluded by edge {excluded_edge}', **s))
        else:
            lines.append(tr('Prepare a draft with Calculate. Existing objects stay unchanged.'))
        self.summary.setText('\n'.join(lines))
        self.layer.blockSignals(False)
        self._display()

    @staticmethod
    def _stats(data):
        return tr('{kept} of {candidates} particles · {area_px} px² · {percent}% of ROI',
                  percent=f"{100*data['coverage']:.3f}", **data)

    def _display(self, *_):
        key = self.layer.currentData()
        if key in ('preparation', 'factory'):
            if self.prepared is None:
                self.prepared = _task(self, lambda flag: _preparation(self.pixels, self.settings, flag))
            if self.prepared is None:
                self.layer.setCurrentIndex(0)
                return
            self.view.draw(self.prepared)
        elif key == 'source':
            self.view.draw()
        elif key in ('reference', 'binary'):
            self.view.draw(getattr(self, key), binary=True)
        elif key in ('comparison', 'overlay'):
            self.view.draw(mask=self.result_layers.mask, reference=self.reference if key == 'comparison' else None)
        elif key:
            self.view.draw(getattr(self.result_layers, key), binary=key in ('threshold', 'mask'))

    def _calculate(self):
        params = self.controls.parameters()
        roi, operation = self._roi(), self.operation.currentData()
        data = _task(self, lambda flag: run_classic(
            self.pixels, params, valid=self.valid, roi=roi, source_shape=self.shape, origin=self.origin,
            binary=self.binary, reference=self.reference if operation else None, operation=operation, cancelled=flag))
        if data is not None:
            self.result_layers = data
            self.parameters = data.params
            self._refresh()

    def _pin(self):
        self.reference = self.result_layers.mask.copy()
        self.reference_info = dict(summary=self.result_layers.summary, params=self.parameters,
                                   binary_sha256=self.binary_sha)
        self._refresh()

    def _unpin(self):
        self.reference = self.reference_info = None
        self.operation.setCurrentIndex(0)
        self._refresh()

    def _input(self):
        if self.binary is None:
            path, _ = Q.QFileDialog.getOpenFileName(self, tr('Load binary TIFF…'), '', 'TIFF (*.tif *.tiff)')
            if not path:
                return
            buttons = Q.QMessageBox.StandardButton
            prompt = tr('Does the binary TIFF match this exact source grid and position?')
            box = Q.QMessageBox(Q.QMessageBox.Icon.Question, tr(TITLE), prompt, buttons.Yes | buttons.No, self)
            box.setDefaultButton(buttons.No)
            box.button(buttons.Yes).setText(tr('Yes'))
            box.button(buttons.No).setText(tr('No'))
            if box.exec() != buttons.Yes:
                return
            result = _task(self, lambda flag: classic_io.load_binary(path, self.valid))
            if result is None:
                return
            self.binary, self.binary_sha = result
        else:
            self.binary = self.binary_sha = None
        self.result_layers = self.parameters = None
        self.input.setText(tr('Load binary TIFF…' if self.binary is None else 'Remove binary input'))
        self.controls.set_binary(self.binary is not None)
        self._refresh()
        if self.binary is not None:
            self.layer.setCurrentIndex(self.layer.findData('binary'))

    def _histogram(self):
        from .roi_histogram import _Bars
        values = self.pixels[self._roi() & self.valid]
        if not values.size:
            Q.QMessageBox.warning(self, tr(TITLE), tr(ERRORS['classic_region']))
            return
        dialog = Q.QDialog(self)
        dialog.setWindowTitle(tr('Original histogram…'))
        dialog.resize(640, 360)
        layout = Q.QVBoxLayout(dialog)
        label = _label()
        chart = _Bars(np.bincount(values), label)
        layout.addWidget(chart, 1)
        _row(layout, label, None, _button('Close histogram', dialog.reject))
        chart.setFocus()
        dialog.exec()
        dialog.deleteLater()

    def _record(self):
        from .recipe_dialog import save_classic_recipe
        x, y, right, bottom = self.region.box()
        ox, oy = self.origin
        bbox = (x+ox, y+oy, right+ox, bottom+oy)
        if bbox == (0, 0, self.shape[1], self.shape[0]):
            bbox = None
        save_classic_recipe(self, get_language(), self.parameters, self.metadata['channel'],
                            self.metadata['plane'], bbox)

    def _export(self):
        destination = Q.QFileDialog.getExistingDirectory(self, tr('Export layers…'))
        if destination:
            roi = self._roi()
            result = _task(self, lambda flag: classic_io.export_layers(
                destination, self.pixels, self.valid, roi, self.result_layers, self.metadata,
                reference=self.reference, reference_info=self.reference_info,
                binary_sha=self.binary_sha, project=self.project, cancelled=flag))
            if result is not None:
                self.summary.setText(tr('Saved draft · {folder}', folder=result.name))
