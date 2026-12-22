"""Inspect one original object mask under the desktop project's modal writer lock."""
from collections import Counter
from pathlib import Path

from src.default_settings import FIBER_DEFAULTS as D
from . import fiber_measurements as measurements, fiber_reports as reports
from .fiber_canvas import FiberCanvas
from .fiber_profile import FiberProfile, reason_text
from .fiber_tables import ComparisonView, GraphView, OrientationView, number
from .fiber_text import METHODS, REASONS, length_text
from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .input_safety import install_parameter_wheel_guard
from .parameter_inputs import ParameterSpinBox
from .project_archive_dialog import ArchiveProgress
from .qt import QtCore, QtWidgets as Q
from .roi_manager import _ERRORS, _button, _row

_TITLE = 'Fiber · 2D'
_BOX = Q.QMessageBox
_MESSAGES = dict(crop_limit='Use a smaller object.', section_limit='Increase the step or reduce the radius.',
                 invalid_version='This version failed verification.', invalid_scale='Check the scale.',
                 line_mismatch='Select one measured mask and optionally one line in its channel.')
for _code in ('axis_outside', 'self_intersection', 'invalid_axis'):
    _MESSAGES[_code] = 'Draw a simple open path inside this mask.'


def _ask(parent, message):
    buttons = _BOX.StandardButton
    box = _BOX(_BOX.Icon.Question, tr(_TITLE), message, buttons.Yes | buttons.No, parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setDefaultButton(buttons.No)
    box.button(buttons.Yes).setText(tr('Yes'))
    box.button(buttons.No).setText(tr('No'))
    return box.exec() == buttons.Yes


def _error(parent, error):
    message = _MESSAGES.get(str(error), 'Check the measurement and the original TIFF.')
    box = _BOX(_BOX.Icon.Warning, tr(_TITLE), tr(message), parent=parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    if str(error) not in _MESSAGES:
        box.setInformativeText(str(error)[:600])
    box.exec()


def _task(parent, operation):
    dialog = ArchiveProgress(tr(_TITLE), lambda progress, cancelled: operation(cancelled), parent)
    dialog.label.setText(tr('Checking the fiber measurement…'))
    try:
        return dialog.run()
    except _ERRORS as error:
        _error(parent, error)
        return None
    finally:
        dialog.deleteLater()


def open_fiber(parent, project, dataset_id, key, **options):
    data = _task(parent, lambda flag: measurements.prepare_fiber(project, dataset_id, key,
                                                                 cancelled=flag, **options))
    if data is not None:
        try:
            dialog = FiberDialog(parent, project, data)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except _ERRORS as error:
            _error(parent, error)


def _text():
    label = Q.QLabel()
    label.setWordWrap(True)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    return label


def _spin(key, label):
    control = ParameterSpinBox()
    control.setButtonSymbols(Q.QAbstractSpinBox.ButtonSymbols.PlusMinus)
    control.setRange(1, D['max_'+key])
    control.setValue(D[key])
    control.setAccessibleName(tr(label))
    return control


class FiberDialog(Q.QDialog):
    def __init__(self, parent, project, data):
        super().__init__(parent)
        self.project, self.data = project, data
        self.result = self.version = None
        self.requires_preview = False
        self.method = data.method
        self.dirty = self.pending = False
        ident = data.info['reference']['object_id']
        self.setWindowTitle(f"{tr(_TITLE)}   ·   {data.path.name}   ·   {tr('Object #{id}', id=ident)}")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        self.setSizeGripEnabled(True)
        screen = self.screen().availableGeometry()
        self.resize(min(1350, int(.95*screen.width())), min(850, int(.93*screen.height())))
        layout = Q.QVBoxLayout(self)
        self.context = _text()
        self.language = get_language()
        self.steps = _button('Show steps', self._steps)
        self.restore_button = _button('Open version…', self._restore)
        _row(layout, self.context, self.steps, self.restore_button,
             image_help_button(self, 'fiber_analysis', get_language())).setStretch(0, 1)

        self.reset = _button('Suggested axis', self._reset)
        self.step = _spin('step', 'Step, px')
        self.radius = _spin('radius', 'Radius, px')
        self.whole = Q.QCheckBox(tr('Whole plane'))
        self.whole.setToolTip(tr('Include brightness gradients from the full source plane.'))
        self.calculate = _button('Calculate', self._preview)
        self.calculate.setProperty('primary', True)
        self.length = _text()
        self.length.setObjectName('sectionTitle')
        self.length.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        _row(layout, self.reset, self.length, Q.QLabel(tr('Step, px')), self.step, Q.QLabel(tr('Radius, px')),
             self.radius, self.whole, self.calculate).setStretch(1, 1)

        self.splitter = Q.QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.canvas = FiberCanvas()
        self.canvas.set_data(data.image, data.mask, data.graph, data.manual)
        self.canvas.set_axis(data.candidate)
        self.splitter.addWidget(self.canvas)
        self.tabs = Q.QTabWidget()
        self.profile = FiberProfile()
        self.graph = GraphView(data.graph)
        self.angles = OrientationView()
        self.compare = ComparisonView(bool(data.scales))
        for widget, name in [(self.profile, 'Width profile'), (self.graph, 'Graph'),
                             (self.angles, 'Orientation'), (self.compare, 'Comparison')]:
            self.tabs.addTab(widget, tr(name))
        self.splitter.addWidget(self.tabs)
        self.splitter.setSizes([670, 585])
        layout.addWidget(self.splitter, 1)
        self.warning = _text()
        self.summary = _text()
        self.summary.setToolTip(tr('Fiber AR = length / mean width. Check that the axis spans one complete fiber.'))
        self.rejected = _text()
        for label in (self.warning, self.summary, self.rejected):
            layout.addWidget(label)
        self.status = Q.QLabel()
        self.status.setSizePolicy(Q.QSizePolicy.Policy.Ignored, Q.QSizePolicy.Policy.Preferred)
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.graph_button = _button('Save graph', lambda: self._save(graph_only=True))
        self.save_button = _button('Confirm and save…', self._save)
        self.export_button = _button('Export…', self._export)
        _row(layout, self.status, self.graph_button, self.save_button, self.export_button,
             _button('Close fiber', self.reject)).setStretch(0, 1)
        self.profile.located.connect(self.canvas.locate)
        self.profile.location_unavailable.connect(self.canvas.clear_marker)
        self.canvas.axis_changed.connect(self._edited)
        self.canvas.draft_changed.connect(self._draft)
        self.step.valueChanged.connect(self._invalidate)
        self.radius.valueChanged.connect(self._invalidate)
        self.whole.toggled.connect(self._invalidate)
        self.compare.changed.connect(self._reference_changed)
        self.profile.microns.toggled.connect(self._summary)
        for widget, caption in self._instructions().values():
            widget.setToolTip(caption)
        from .fiber_help import tab_tips
        for i, tip in enumerate(tab_tips(self.language)):
            self.tabs.setTabToolTip(i, tip)
        font = self.length.font()
        font.setBold(True)
        self.length.setFont(font)
        self._display(None)
        if not data.candidate:
            self.tabs.setCurrentWidget(self.graph)
        install_image_help(self, 'fiber_analysis', get_language())
        install_parameter_wheel_guard(self)

    def _instructions(self):
        from .fiber_help import STEPS
        index = ('en', 'ru', 'he').index(self.language)
        return {key: (self.tabs.tabBar() if key == 'tabs' else getattr(self, key), texts[index])
                for key, texts in STEPS}

    def _steps(self):
        from .help_tour import _Tour
        for guide in self.findChildren(_Tour):
            if guide.isVisible():
                guide.raise_()
                return
        local = self._instructions()
        guide = _Tour(self, list(local), self.language, None, local=local)
        guide.show()
        guide.step(0)

    def _header(self):
        info = self.data.info
        scale = tr('Pixel units only')
        if self.data.scales:
            x, y = self.data.scales
            origin = dict(measurement=tr('Measurement scale'), metadata='TIFF', line=tr('Reference line'))
            scale = f"{origin[info['calibration']]}   X {x:.6g}   Y {y:.6g} µm/px"
        self.context.setText(f"{tr(METHODS[self.method])}   ·   {info['dtype']}   ·   C {info['channel']}   "
                             f"{info['plane_axis'] or 'P'} {info['plane']}   ·   {scale}")
        warnings = []
        if self.result and self.result.get('legacy_width'):
            warnings.append(tr('Older report. Calculate again to update widths and AR.'))
        if self.data.reason:
            warnings.append(tr(REASONS.get(self.data.reason, 'No unique axis')))
            if not self.canvas.points():
                warnings.append(tr('Use a manual path or save the graph.'))
        if self.data.clipped.any() or not info['clipped_map_known'] or info['reference'].get('clipping_reasons'):
            warnings.append(tr('Clipping possible'))
        if not info['manual_map_known']:
            warnings.append(tr('Added pixels unknown'))
        self.warning.setText('   ·   '.join(warnings))
        self.warning.setVisible(bool(warnings))

    def _sync(self):
        self.calculate.setEnabled(not self.pending and len(self.canvas.points()) >= 2)
        self.save_button.setEnabled(not self.pending and self.result is not None and not self.requires_preview)
        self.graph_button.setEnabled(not self.pending)
        self.export_button.setEnabled(not self.pending and self.version is not None)
        self.restore_button.setEnabled(not self.pending and bool(reports.versions(self.project, self.data)))
        self.reset.setEnabled(not self.pending and bool(self.data.candidate))
        self.tabs.setTabEnabled(2, self.result is not None)

    def _draft(self, pending):
        self.pending = pending
        self._sync()

    def _set_version(self, version):
        self.version = version
        status = ''
        if version:
            title = tr('Confirmed axis') if version['axis_confirmed'] else tr('Graph only')
            status = f"{Path(version['path']).parent.name}   ·   {title}"
        self.status.setText(status)
        self.status.setToolTip(status)
        self._summary()
        self._sync()

    def _reference_changed(self):
        self.dirty = True
        self._set_version(None)

    def _edited(self):
        self.method = 'manual'
        self._invalidate()

    def _invalidate(self):
        self.dirty = True
        self._display(None)

    def _reset(self):
        if self._discard():
            self.canvas.set_axis(self.data.candidate)
            self.method = self.data.method
            self._invalidate()

    def _summary(self):
        if not self.result:
            self.length.setText(tr('Check the axis, then calculate.') if self.canvas.points() else tr('No unique axis'))
            self.summary.clear()
            return
        summary = self.result['summary']
        confirmed = self.version and self.version['axis_confirmed']
        self.length.setText(length_text('Confirmed axis' if confirmed else 'Axis preview',
                                        summary['length_px'], summary.get('length_um')))
        unit, suffix = ('um', 'µm') if self.profile.microns.isChecked() else ('px', 'px')
        parts = [f"{tr(label)}  {number(summary[key+'_'+unit])}" for label, key in
                 [('Chord', 'chord'), ('Tortuosity', 'tortuosity'),
                  ('Median width', 'median'), ('IQR', 'iqr'), ('Mean width (area / length)', 'mean_width')]]
        ar = summary['fiber_ar_um'] if self.data.scales else summary['fiber_ar_px']
        parts.append(f"{tr('Fiber AR')}  {number(ar)}")
        parts.append(f"{tr('Valid sections')}  {summary['accepted']} / {summary['total']}")
        self.summary.setText('   ·   '.join([suffix] + parts))

    def _display(self, result, version=None):
        self.result = result
        self.canvas.set_sections(result['sections'] if result else [])
        self.angles.set_results(result['orientation'] if result else [])
        self.compare.set_summary(result['summary'] if result else None)
        counts = Counter()
        if result:
            self.profile.set_results(result['sections'], result['strip'])
            counts.update(row['reason'] for row in result['sections'] if row['reason'])
        else:
            self.profile.clear()
        self.rejected.setVisible(bool(counts))
        reasons = [f'{reason_text(code)} × {n}' for code, n in counts.items()]
        if result and not result['summary']['accepted']:
            reasons.insert(0, tr('No valid width sections. Length follows the axis.'))
        self.rejected.setText('   ·   '.join(reasons))
        self._header()
        self._set_version(version)

    def _preview(self):
        if self.pending:
            return
        points, method = self.canvas.points(), self.method
        step, radius, whole = self.step.value(), self.radius.value(), self.whole.isChecked()

        def calculate(flag):
            hist = measurements.whole_plane(self.data, flag) if whole else None
            result = measurements.evaluate(self.data, points, method, step, radius, whole=hist, cancelled=flag)
            result['whole_plane'] = whole
            return result

        result = _task(self, calculate)
        if result is not None:
            self.requires_preview = False
            self._display(result)
            self.tabs.setCurrentWidget(self.profile)

    def _save(self, graph_only=False):
        if self.pending or (self.requires_preview and not graph_only):
            return
        if not graph_only and (not self.result or not _ask(self, tr(
                'Confirm this path as one fiber and save the projected measurements?'))):
            return
        result = None if graph_only else self.result
        reference = self.compare.reference()
        ref = _task(self, lambda flag: reports.save(self.project, self.data, result,
                                                    reference=reference, cancelled=flag))
        if ref:
            if not graph_only:
                self.dirty = False
            self._set_version(ref)

    def _restore(self):
        versions = reports.versions(self.project, self.data)[::-1]
        names = [f"{Path(v['path']).parent.name}   ·   {tr('Confirmed axis') if v['axis_confirmed'] else tr('Graph only')}"
                 for v in versions]
        choice, ok = Q.QInputDialog.getItem(self, tr(_TITLE), tr('Open version…'), names, 0, False)
        if not ok or not self._discard():
            return
        ref = versions[names.index(choice)]
        doc = _task(self, lambda flag: reports.load(self.project, self.data, ref, flag))
        if doc is None:
            return
        result = doc.get('report')
        self.requires_preview = False
        self.graph.set_graph(doc['graph'])
        self.canvas.set_data(self.data.image, self.data.mask, doc['graph'], self.data.manual)
        if result:
            if 'mean_width_px' not in result['summary']:
                from src.fiber_sections import area_metrics
                result['summary'].update(area_metrics(self.data.mask, result['summary'], self.data.scales))
                result['legacy_width'] = True
                self.requires_preview = True
            for box, key in [(self.step, 'step'), (self.radius, 'radius')]:
                with QtCore.QSignalBlocker(box):
                    box.setValue(result[key])
            with QtCore.QSignalBlocker(self.whole):
                self.whole.setChecked(result.get('whole_plane', False))
            self.method = result['method']
            if (self.method != 'manual' and (self.method != self.data.method
                    or result['points'] != self.data.candidate
                    or doc['input']['line_id'] != self.data.info['line_id'])):
                # A previous ROI line can be viewed from Objects without attributing it to a new ROI.
                self.method = 'manual'
                self.requires_preview = True
            self.canvas.set_axis(result['points'])
            self.compare.set_reference(doc['manual_reference'])
        else:
            self.canvas.set_axis([])
            self.method = 'manual'
            self.compare.set_reference(dict(unit='px', length=0, width=0))
        self.dirty = False
        self._display(result, ref)
        self.tabs.setCurrentWidget(self.profile if result else self.graph)

    def _export(self):
        if not self.version or self.pending:
            return
        folder = Q.QFileDialog.getExistingDirectory(self, tr('Export…'))
        if folder:
            path = _task(self, lambda flag: reports.export(self.project, self.data, self.version, folder, flag))
            if path:
                self.status.setText(path.name)
                self.status.setToolTip(str(path))

    def _discard(self):
        return not (self.dirty or self.pending) or _ask(self, tr('Discard unsaved changes?'))

    def reject(self):
        if self._discard():
            super().reject()
