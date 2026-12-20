"""Edit recorded operations and run a resumable batch under the desktop writer lock."""
from pathlib import Path

from . import recipe_batch as batch
from .classic_controls import ClassicControls
from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .input_safety import install_parameter_wheel_guard
from .parameter_inputs import ParameterSpinBox
from .project_archive_dialog import ArchiveProgress
from .qt import QtCore, QtWidgets as Q
from .recipe_defaults import RECIPE_DEFAULTS as D
from .recipe_format import OPTIONAL, Recipe, read_recipe, write_json_export
from .recipe_review import ReviewDialog
from .recipe_text import _TITLE, reason
from .roi_manager import _button, _row

_CHECK = QtCore.Qt.CheckState
_ERRORS = (ValueError, OSError, TypeError, IndexError, KeyError, BufferError, RuntimeError,
           OverflowError, MemoryError, SyntaxError, RecursionError)
_FILTER = 'JSON (*.json)'


def _warning(parent, error):
    box = Q.QMessageBox(Q.QMessageBox.Icon.Warning, tr(_TITLE), reason(error), parent=parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.exec()


def _save(parent, title, document, project=None):
    name, _ = Q.QFileDialog.getSaveFileName(parent, title, '', _FILTER)
    if name:
        path = Path(name)
        return write_json_export(path if path.suffix else path.with_suffix('.json'), document, project=project)


def save_classic_recipe(parent, language, params, channel, plane=D['plane'], bbox=None):
    """Record native-grid actions only. Paths and UI clicks are never executable recipe input."""
    try:
        recipe = Recipe(params, channel, plane, bbox)
        return _save(parent, tr('Save recipe…', language), recipe.document(), getattr(parent, 'project', None))
    except _ERRORS as error:
        _warning(parent, error)


def _spin(value=0):
    spin = ParameterSpinBox()
    spin.setRange(0, D['max_index'])
    spin.setButtonSymbols(Q.QAbstractSpinBox.ButtonSymbols.PlusMinus)
    spin.setValue(value)
    return spin


def _batch_step(operation, *args):
    """Keep the selected source or reviewed draft with its own worker."""
    def run(progress, cancelled):
        return operation(*args, cancelled=cancelled)
    return run


def _task(parent, caption, operation):
    progress = ArchiveProgress(tr(_TITLE), operation, parent)
    progress.label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    progress.label.setText(caption)
    try:
        return progress.run()
    finally:
        progress.deleteLater()


class RecipeDialog(Q.QDialog):
    def __init__(self, parent, project, channel=D['channel'], plane=D['plane']):
        super().__init__(parent)
        self.project = project
        self.plan = None
        self.setWindowTitle(tr(_TITLE))
        screen = self.screen().availableGeometry()
        self.resize(min(1100, int(.95*screen.width())), min(810, int(.9*screen.height())))
        self.setSizeGripEnabled(True)
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        layout = Q.QVBoxLayout(self)
        _row(layout, _button('Open recipe…', self._load), _button('Save recipe…', self._save),
             None, image_help_button(self, 'recipes', get_language()))
        split = Q.QSplitter()
        layout.addWidget(split, 1)
        split.setChildrenCollapsible(False)
        scroll = Q.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._controls(channel, plane))
        scroll.setMinimumWidth(min(355, scroll.widget().minimumSizeHint().width()+22))
        split.addWidget(scroll)
        panel = Q.QWidget()
        body = Q.QVBoxLayout(panel)
        body.addWidget(self._journal())
        self.status = Q.QLabel()
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        body.addWidget(self.status)
        active = project.active_sources
        self.table = Q.QTableWidget(len(active), 4)
        self.table.setEditTriggers(Q.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels([tr(k) for k in (
            'Project source', 'Result or reason', 'Native plane', 'Scale X × Y')])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(Q.QAbstractItemView.SelectionBehavior.SelectRows)
        for i, source in enumerate(active):
            item = Q.QTableWidgetItem(Path(source['path']).name)
            item.setToolTip(item.text())
            item.setCheckState(_CHECK.Checked)
            self.table.setItem(i, 0, item)
        body.addWidget(self.table, 1)
        split.addWidget(panel)
        split.setSizes([360, 680])
        self.inspect = _button('Check files', self._check)
        self.inspect.setEnabled(bool(active))
        self.report = _button('File report…', self._report)
        self.run = _button('Run checked…', self._run)
        self.run.setProperty('primary', True)
        _row(layout, self.inspect, self.report, None, self.run)
        self.table.itemChanged.connect(self._enable_run)
        self.classic.changed.connect(self._changed)
        for control in (self.channel, self.plane, *self.bounds):
            control.valueChanged.connect(self._changed)
        self.region.toggled.connect(self._changed)
        for control in self.switches.values():
            control.toggled.connect(self._changed)
        self.review.toggled.connect(self._changed)
        self._changed()
        install_image_help(self, 'recipes', get_language())
        install_parameter_wheel_guard(self)

    def _controls(self, channel, plane):
        panel = Q.QWidget()
        layout = Q.QVBoxLayout(panel)
        self.channel = _spin(channel)
        self.plane = _spin(plane)
        form = Q.QFormLayout()
        form.setRowWrapPolicy(Q.QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(tr('Channel index'), self.channel)
        form.addRow(tr('Plane index'), self.plane)
        layout.addLayout(form)
        self.region = Q.QCheckBox(tr('Rectangle, px (X1, Y1 excluded)'))
        layout.addWidget(self.region)
        self.bounds = [_spin() for _ in range(4)]
        for i in (0, 2):
            x, y = self.bounds[i:i+2]
            x.setAccessibleName(f'X{i//2}')
            y.setAccessibleName(f'Y{i//2}')
            _row(layout, Q.QLabel(x.accessibleName()), x, Q.QLabel(y.accessibleName()), y)
        self.classic = ClassicControls()
        layout.addWidget(self.classic)
        layout.addStretch()
        return panel

    def _journal(self):
        group = Q.QGroupBox(tr('Recipe actions'))
        form = Q.QGridLayout(group)
        form.setColumnStretch(1, 1)
        self.switches = {}
        self.values = {}
        self.review = Q.QCheckBox(tr('Stop to approve objects'))
        self.review.setChecked(D['review'])
        actions = (
            ('source', 'Select original plane'), ('background', 'Subtract background'),
            ('filter', 'Filter signal'), ('method', 'Apply threshold'),
            ('morphology', 'Edit binary mask'), ('components', 'Find components'),
            ('review', ''), ('measure', 'Measure original signal and geometry'),
            ('export', 'Export CSV, TIFF and manifest'),
        )
        for row, (key, label) in enumerate(actions):
            form.addWidget(Q.QLabel(str(row+1)), row, 0)
            if key in OPTIONAL:
                field = self.switches[key] = Q.QCheckBox(tr(label))
            elif key == 'review':
                field = self.review
            else:
                field = Q.QLabel(tr(label))
                field.setWordWrap(True)
            form.addWidget(field, row, 1)
            if key in (*OPTIONAL, 'method'):
                choice = self.classic.fields[key]
                value = self.values[key] = Q.QLabel(choice.currentText())
                value.setWordWrap(True)
                form.addWidget(value, row, 2)
        return group

    def _changed(self):
        for control in self.bounds:
            control.setEnabled(self.region.isChecked())
        for key, label in self.values.items():
            choice = self.classic.fields[key]
            label.setText(choice.currentText())
            if key in self.switches:
                toggle = self.switches[key]
                enabled = choice.currentData() != 'none'
                if enabled != toggle.isEnabled():
                    with QtCore.QSignalBlocker(toggle):
                        toggle.setChecked(enabled)
                    toggle.setEnabled(enabled)
                label.setEnabled(toggle.isChecked())
        if self.plan is not None:
            self.plan = None
            with QtCore.QSignalBlocker(self.table):
                for i in range(self.table.rowCount()):
                    item = self.table.item(i, 0)
                    item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsEnabled)
                    for j in range(1, self.table.columnCount()):
                        self.table.takeItem(i, j)
        self.status.setText(tr('Check files before running. This reads the original files without writing results.'
                               if self.project.active_sources else 'Add images to the project first.'))
        self.report.setEnabled(False)
        self.run.setEnabled(False)

    def _recipe(self):
        params = self.classic.parameters()
        for key, toggle in self.switches.items():
            if not toggle.isChecked():
                params[key] = 'none'
        return Recipe(params, self.channel.value(), self.plane.value(),
                      tuple(c.value() for c in self.bounds) if self.region.isChecked() else None,
                      self.review.isChecked())

    def _load(self):
        path, _ = Q.QFileDialog.getOpenFileName(self, tr('Open recipe…'), '', _FILTER)
        if not path:
            return
        try:
            recipe = read_recipe(path)
        except _ERRORS as error:
            _warning(self, error)
            return
        self.channel.setValue(recipe.channel)
        self.plane.setValue(recipe.plane)
        self.region.setChecked(recipe.bounds is not None)
        for field, value in zip(self.bounds, recipe.bounds or (0, 0, 0, 0)):
            field.setValue(value)
        self.classic.set_parameters(recipe.params)
        for key, field in self.switches.items():
            field.setChecked(recipe.params[key] != 'none')
        self.review.setChecked(recipe.review)
        self._changed()

    def _save(self):
        try:
            _save(self, tr('Save recipe…'), self._recipe().document(), self.project)
        except _ERRORS as error:
            _warning(self, error)

    def _selected(self):
        return [i for i, source in enumerate(self.plan.sources) if source.info
                and self.table.item(i, 0).checkState() == _CHECK.Checked] if self.plan else []

    def _enable_run(self):
        self.run.setEnabled(bool(self._selected()))

    def _set_status(self, index, code, text, result=None):
        self.results[index] = dict(status=code, message=text, result=result)
        with QtCore.QSignalBlocker(self.table):
            item = Q.QTableWidgetItem(text)
            item.setToolTip(text)
            self.table.setItem(index, 1, item)
            self.table.resizeRowToContents(index)

    def _check(self):
        self._changed()
        try:
            recipe = self._recipe()
            self.plan = _task(self, tr('Checking original files…'),
                              lambda **kw: batch.preflight(self.project, recipe, **kw))
        except _ERRORS as error:
            _warning(self, error)
            return
        if self.plan is None:
            return
        self.results = [None] * len(self.plan.sources)
        self.destination = None
        ready = 0
        with QtCore.QSignalBlocker(self.table):
            for i, source in enumerate(self.plan.sources):
                info = source.info
                if info:
                    ready += 1
                    xy = batch.scales(info['calibration'], None)
                    scale = 'px' if xy is None else f'{xy[0]:g} × {xy[1]:g} µm/px'
                    size = f"{info['width']} × {info['height']} · {info['dtype']}"
                    self.table.setItem(i, 2, Q.QTableWidgetItem(size))
                    self.table.setItem(i, 3, Q.QTableWidgetItem(scale))
                    self._set_status(i, 'ready', tr('Ready to run'))
                else:
                    item = self.table.item(i, 0)
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEnabled)
                    self._set_status(i, 'unavailable', reason(source.error))
        self.table.resizeColumnsToContents()
        for i in range(3):
            self.table.setColumnWidth(i, min(self.table.columnWidth(i), 220))
        self.status.setText(tr('{ready} / {total} files ready. Choose the same export folder to resume.',
                               ready=ready, total=len(self.results)))
        self.report.setEnabled(True)
        self._enable_run()

    def _review(self, draft):
        dialog = ReviewDialog(self, draft)
        try:
            if dialog.exec():
                return dialog.approved()
            return False if dialog.skipped else None
        finally:
            dialog.deleteLater()

    def _run(self):
        selected = self._selected()
        if not selected:
            return
        folder = Q.QFileDialog.getExistingDirectory(self, tr('New or previous export folder'))
        if not folder:
            return
        if self.destination and self.destination != folder:
            for index, source in enumerate(self.plan.sources):
                if source.info:
                    self._set_status(index, 'ready', tr('Ready to run'))
        self.destination = folder
        self.status.setText(tr('Export folder · {path}', path=folder))
        for n, i in enumerate(selected, 1):
            source = self.plan.sources[i]
            caption = f'{n} / {len(selected)} · {source.name}'
            self.table.selectRow(i)
            try:
                draft = _task(self, caption, _batch_step(
                    batch.prepare, self.project, self.plan, source, folder))
                if isinstance(draft, Path):
                    self._set_status(i, 'reused', tr('Reused · {name}', name=draft.name), draft.name)
                    continue
                if draft is None:
                    self._set_status(i, 'stopped', tr('Batch stopped'))
                    break
                approved = None
                if self.plan.recipe.review:
                    approved = self._review(draft)
                    if approved is False:
                        self._set_status(i, 'skipped', tr('Review skipped'))
                        continue
                    if approved is None:
                        self._set_status(i, 'stopped', tr('Batch stopped'))
                        break
                target = _task(self, caption, _batch_step(
                    batch.publish, self.project, draft, approved))
                if target is None:
                    self._set_status(i, 'stopped', tr('Batch stopped'))
                    break
                self._set_status(i, 'saved', tr('Saved · {name}', name=target.name), target.name)
            except _ERRORS as error:
                self._set_status(i, 'failed', reason(error))

    def _report(self):
        data = dict(format='SoLoData-RecipeReport-v1', recipe=self.plan.recipe.document(),
                    runtime=self.plan.runtime, files=[
                        dict(source_id=item.id, name=item.name, input=item.info, **result)
                        for item, result in zip(self.plan.sources, self.results)])
        try:
            _save(self, tr('File report…'), data, self.project)
        except _ERRORS as error:
            _warning(self, error)
