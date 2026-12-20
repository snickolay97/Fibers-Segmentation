"""Shared modal region workspace for both registered TIFFs and measured masks."""
from pathlib import Path

from src.default_settings import ROI_DEFAULTS
from src.imagej_roi import read_rois, write_rois
from src.roi_geometry import combine
# Register all controls before constructing widgets.
from . import fiber_text as fiber_text, roi_sets as sets, roi_text as roi_text
from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .input_safety import install_parameter_wheel_guard
from .project_archive_dialog import ArchiveProgress
from .qt import QtCore, QtGui, QtWidgets
from .roi_canvas import RoiCanvas
from .roi_channels import AlignmentRequired, measure_rois, region_histogram

_Q = QtWidgets
_CHECK = QtCore.Qt.CheckState
_BOX = _Q.QMessageBox
_ERRORS = (ValueError, TypeError, KeyError, IndexError, OSError, OverflowError, BufferError,
           RuntimeError, MemoryError, RecursionError, AttributeError)
_KINDS = dict(point='Point', line='Line', polyline='Polyline', rectangle='Rectangle', oval='Oval',
              polygon='Polygon', mask='Exact mask')


def _task(parent, operation):
    dialog = ArchiveProgress(tr('Regions of interest'), lambda progress, cancelled: operation(cancelled), parent)
    dialog.label.setText(tr('Working with regions…'))
    try:
        return dialog.run()
    finally:
        dialog.deleteLater()


def _error(parent, error):
    message = tr('Choose a new file. Existing files are preserved.') if isinstance(error, FileExistsError) else (
        tr('Check the image, selection and region parameters.'))
    box = _BOX(_BOX.Icon.Warning, tr('Regions of interest'), message, parent=parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setInformativeText(str(error)[:600])
    box.exec()


def _ask(parent, message):
    buttons = _BOX.StandardButton
    box = _BOX(_BOX.Icon.Question, tr('Regions of interest'), message, buttons.Yes | buttons.No, parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setDefaultButton(buttons.No)
    return box.exec() == buttons.Yes


def _button(text, action):
    button = _Q.QPushButton(tr(text))
    button.setAutoDefault(False)
    button.clicked.connect(lambda _checked=False: action())
    return button


def _row(layout, *widgets):
    row = _Q.QHBoxLayout()
    for widget in widgets:
        if widget is None:
            row.addStretch()
        else:
            row.addWidget(widget)
    layout.addLayout(row)
    return row


def open_regions(host, *, path=None, channel=0, plane=0, keys=None, parent=None, frame_sha256=None):
    """Keep the host's project writer lock for the lifetime of this modal session."""
    owner = parent or host
    if host._busy or getattr(host, '_archiving', False):
        _BOX.warning(owner, tr('Regions of interest'), tr('Close the running task or reopen the source in the active project.'))
        return
    project = host.project
    dataset = host.selected_dataset() if keys else None

    def load(cancelled):
        if keys:
            from .mask_measurement_inputs import selected_mask_rois
            file, c, p, shapes = selected_mask_rois(project, dataset, keys)
        else:
            file, c, p, shapes = path, channel, plane, []
        return file, c, sets.open_image(project, file, c, p, cancelled, with_display=True), shapes

    try:
        result = _task(owner, load)
        if result is not None and host.project is project:
            dialog = RegionManager(owner, project, *result, frame_sha256=frame_sha256)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
    except _ERRORS as error:
        _error(owner, error)


class RegionManager(_Q.QDialog):
    def __init__(self, parent, project, path, channel, image, shapes=(), *, frame_sha256=None):
        super().__init__(parent)
        from .roi_results import RoiResults
        self.project, self.path, self.channel = project, Path(path), channel
        self.grid, self.metadata, pixels = image[:3]
        self.shape = self.grid['height'], self.grid['width']
        self.plane, self.frame_sha256 = self.grid['plane'], frame_sha256
        self._initial_channel, self._initial_frame = channel, frame_sha256
        self.rois = [sets.region(self.grid, channel, data, 'ROI') for data in shapes]
        self.report = self.scale = None
        self.dirty = bool(self.rois)
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        self.setSizeGripEnabled(True)
        self.setWindowTitle(tr('Regions of interest') + ' — ' + self.path.name)
        screen = self.screen().availableGeometry()
        self.resize(min(1290, int(.94*screen.width())), min(836, int(.92*screen.height())))
        main = _Q.QVBoxLayout(self)
        label = _Q.QLabel(f"{self.grid['width']} × {self.grid['height']} px   ·   {self.grid['dtype']}   ·   "
                          f"{self.grid['plane_axis'] or 'P'} {self.plane}")
        label.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        label.setSizePolicy(_Q.QSizePolicy.Policy.Ignored, _Q.QSizePolicy.Policy.Preferred)
        label.setToolTip(label.text())
        self.preview = _Q.QComboBox()
        self.preview.setAccessibleName(tr('Preview channel'))
        for index in range(self.grid['channels']):
            self.preview.addItem(f'C {index}', index)
        self.preview.setCurrentIndex(channel)
        self.preview.currentIndexChanged.connect(self._preview)
        self.version_button = _button('Open version…', self._restore)
        self.save_button = _button('Save set', self._save)
        _row(main, label, _Q.QLabel(tr('Preview channel')), self.preview, self.version_button,
             self.save_button, image_help_button(self, 'roi_manager', get_language())).setStretch(0, 1)
        splitter = _Q.QSplitter()
        main.addWidget(splitter, 1)
        self.tabs = _Q.QTabWidget()
        self.canvas = RoiCanvas()
        self.canvas.set_image(pixels, self.shape)
        if len(image) > 3:
            self.canvas.set_source(self.path, self.channel, self.plane, *image[3])
        self.canvas.created.connect(self._create)
        self.tabs.addTab(self.canvas, tr('Source grid'))
        self.results = RoiResults()
        self.results.set_preview(pixels, self.shape, channel)
        self.results.preview_requested.connect(self._result_preview)
        self.results.histogram_requested.connect(self._histogram)
        self.results.export_requested.connect(self._export)
        self.tabs.addTab(self.results, tr('Region measurements'))
        self.tabs.setTabEnabled(1, False)
        splitter.addWidget(self.tabs)
        scroll = _Q.QScrollArea()
        scroll.setFrameShape(_Q.QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        content = _Q.QWidget()
        side = _Q.QVBoxLayout(content)
        side.setContentsMargins(4, 2, 4, 2)
        self.name = _Q.QLineEdit(tr('Region set'))
        self.name.setAccessibleName(tr('Region set'))
        self.name.setMaxLength(128)
        self.name.textChanged.connect(self._changed)
        _row(side, self.name, _button('Import…', self._import), self._action('ImageJ…', self._imagej, 'exchange'))
        self.count = _Q.QLabel()
        self.select_all = _button('Select all regions', self._select_all)
        _row(side, self.count, None, self.select_all)
        self.list = _Q.QListWidget()
        self.list.setAccessibleName(tr('Regions of interest'))
        self.list.setToolTip(tr('Select rows to measure. Checkboxes show or hide outlines.'))
        self.list.setSelectionMode(_Q.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setMinimumHeight(108)
        self.list.setSizePolicy(_Q.QSizePolicy.Policy.Expanding, _Q.QSizePolicy.Policy.Ignored)
        self.list.itemSelectionChanged.connect(self._selection_changed)
        self.list.itemChanged.connect(self._toggle)
        self.list.itemDoubleClicked.connect(lambda *_: self._edit())
        side.addWidget(self.list, 1)
        _row(side, self._action('Edit region…', self._edit, 'edit_button'),
             self._action('Remove from set', self._remove, 'remove_button'))
        _row(side, self._action('Combine', lambda: self._combine('union'), 'union'),
             self._action('Intersect', lambda: self._combine('intersection'), 'intersection'))
        self.scale_label = _Q.QLabel()
        self.scale_label.setWordWrap(True)
        side.addWidget(self.scale_label)
        reset = self._action('TIFF', lambda: self._set_scale(None), 'reset_scale')
        reset.setToolTip(tr('Restore the TIFF pixel sizes'))
        _row(side, self._action('Set scale…', self._calibrate, 'calibrate'), reset)
        side.addWidget(self._action('Scale bar PNG…', self._illustration, 'scale_bar'))
        side.addWidget(_Q.QLabel(tr('Channels to measure')))
        self.channels = _Q.QListWidget()
        self.channels.setAccessibleName(tr('Channels to measure'))
        self.channels.setFlow(_Q.QListView.Flow.LeftToRight)
        self.channels.setWrapping(True)
        self.channels.setResizeMode(_Q.QListView.ResizeMode.Adjust)
        self.channels.setSelectionMode(_Q.QAbstractItemView.SelectionMode.NoSelection)
        self.channels.setFixedHeight(max(36, (self.fontMetrics().height()+10) *
                                         (1 if self.grid['channels'] <= 4 else 2) + 8))
        for i in range(self.grid['channels']):
            item = _Q.QListWidgetItem('C ' + str(i), self.channels)
            item.setCheckState(_CHECK.Checked if i == channel else _CHECK.Unchecked)
        self.channels.itemChanged.connect(self._changed)
        side.addWidget(self.channels)
        self.width_box = _Q.QSpinBox()
        self.width_box.setRange(1, 101)
        self.width_box.setSingleStep(2)
        self.width_box.setValue(ROI_DEFAULTS['width'])
        self.width_box.setAccessibleName(tr('Strip width, px'))
        self.width_box.valueChanged.connect(self._changed)
        self.interpolation = _Q.QComboBox()
        self.interpolation.setAccessibleName(tr('Profile interpolation'))
        self.interpolation.addItem(tr('Bilinear'), 'bilinear')
        self.interpolation.addItem(tr('Nearest pixel'), 'nearest')
        self.interpolation.setCurrentIndex(self.interpolation.findData(ROI_DEFAULTS['interpolation']))
        self.interpolation.currentIndexChanged.connect(self._changed)
        self.width_label = _Q.QLabel(tr('Strip width, px'))
        self.width_label.setBuddy(self.width_box)
        _row(side, self.width_label, self.width_box, self.interpolation)
        self.measure_button = _button('Measure', self._measure)
        self.measure_button.setToolTip(tr('This measurement uses the selected rows, including hidden outlines.'))
        self.fiber_button = _button('Fiber…', self._fiber)
        self.fiber_button.setToolTip(tr('Select one measured mask and optionally one line in its channel.'))
        _row(side, self.measure_button, self.fiber_button)
        scroll.setWidget(content)
        scroll.setMinimumWidth(296)
        splitter.addWidget(scroll)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([850, 390])
        self.status = _Q.QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        _row(main, self.status, _button('Close regions', self.reject)).setStretch(0, 1)
        self._fill(self.rois)
        install_image_help(self, 'roi_manager', get_language())
        install_parameter_wheel_guard(self)

    def _action(self, text, action, name):
        button = _button(text, action)
        setattr(self, name, button)
        return button

    def _select_all(self):
        self.list.selectAll()

    def _selection(self):
        return [self.rois[i] for i in sorted(index.row() for index in self.list.selectedIndexes())]

    def _fill(self, selected):
        ids = {r['id'] for r in selected}
        with QtCore.QSignalBlocker(self.list):
            self.list.clear()
            for roi in self.rois:
                group = roi['group']
                title = (group + '   /   ' if group else '') + roi['name']
                item = _Q.QListWidgetItem(title + '   ·   C ' + str(roi['creation_channel']), self.list)
                item.setToolTip(tr(_KINDS[roi['kind']]) + ' · ' + roi['id'])
                swatch = QtGui.QPixmap(12, 12)
                swatch.fill(QtGui.QColor(roi['color']))
                item.setIcon(QtGui.QIcon(swatch))
                item.setCheckState(_CHECK.Checked if roi['visible'] else _CHECK.Unchecked)
                item.setSelected(roi['id'] in ids)
        if selected:
            self.list.scrollToItem(self.list.selectedItems()[-1])
        self._sync()

    @staticmethod
    def _fiber_selection(selection):
        masks = [r for r in selection if r['kind'] == 'mask']
        lines = [r for r in selection if r['kind'] in ('line', 'polyline')]
        if len(masks) != 1 or len(lines) > 1 or len(selection) != 1 + len(lines):
            return None
        mask = masks[0]
        if not all(k in mask.get('reference', {}) for k in ('dataset_id', 'tile_name', 'object_id', 'mask_sha256')):
            return None
        if lines and lines[0]['creation_channel'] != mask['creation_channel']:
            return None
        return mask, lines[0] if lines else None

    def _fiber(self):
        from .fiber_dialog import open_fiber
        pair = self._fiber_selection(self._selection())
        if pair:
            mask, line = pair
            ref = mask['reference']
            open_fiber(self, self.project, ref['dataset_id'], (ref['tile_name'], ref['object_id']),
                       stored=mask, line=line, scale=self.scale)

    def _sync(self):
        selection = self._selection()
        self.canvas.set_rois(self.rois, {r['id'] for r in selection})
        n = len(selection)
        self.count.setText(tr('Selected {n} of {total}', n=n, total=len(self.rois)))
        self.select_all.setEnabled(bool(self.rois))
        self.edit_button.setEnabled(n == 1)
        self.remove_button.setEnabled(n > 0)
        self.exchange.setEnabled(n > 0)
        self.measure_button.setEnabled(n > 0)
        self.fiber_button.setEnabled(self._fiber_selection(selection) is not None)
        areas = n > 1 and all(r['kind'] not in ('line', 'polyline') for r in selection)
        self.union.setEnabled(areas)
        self.intersection.setEnabled(areas)
        self.calibrate.setEnabled(n == 1 and selection[0]['kind'] == 'line')
        self.reset_scale.setEnabled(self.scale is not None)
        calibrated = sets.scales(self.metadata, self.scale) is not None
        self.scale_bar.setEnabled(calibrated)
        self.scale_bar.setToolTip(tr('Save a preview copy with a horizontal scale bar.' if calibrated else
                                     'Set a scale to export an illustrated preview.'))
        for widget in (self.width_label, self.width_box, self.interpolation):
            widget.setVisible(any(r['kind'] in ('line', 'polyline') for r in self.rois))
        self.scale_label.setText(self._scale_text(self.scale))
        try:
            available = bool(sets.versions(self.project, self.path, self.plane))
        except _ERRORS:
            available = False
        self.version_button.setEnabled(available)
        self.save_button.setEnabled(bool(self.rois))
        self.status.setText(tr('Select rows to measure. Checkboxes show or hide outlines.') if self.rois else
                            tr('Draw a region or import a set.'))

    def _scale_text(self, scale):
        sizes = sets.scales(self.metadata, scale)
        if sizes is None:
            return tr('Pixel units only')
        return (tr('Reference line') if scale else 'TIFF') + f'   ·   X {sizes[0]:.6g}   Y {sizes[1]:.6g} µm/px'

    def _changed(self, *_):
        self.dirty = True
        self._clear_report()
        if hasattr(self, 'status'):
            self.status.clear()

    def _selection_changed(self):
        self._clear_report()
        self._sync()

    def _clear_report(self):
        if self.report is not None:
            self.tabs.setCurrentIndex(0)
            self.tabs.setTabEnabled(1, False)
            self.report = None
            self.results.set_results([], [])

    def _toggle(self, item):
        self.rois[self.list.row(item)]['visible'] = item.checkState() == _CHECK.Checked
        self._changed()
        self._sync()

    def _add(self, items):
        if items:
            self.rois.extend(items)
            self._changed()
            self.tabs.setCurrentIndex(0)
            self._fill(items)

    def _create(self, data):
        try:
            self._add([sets.region(self.grid, self.channel, data,
                                   tr(_KINDS[data['kind']]) + ' ' + str(len(self.rois) + 1))])
        except _ERRORS as error:
            _error(self, error)

    def _remove(self):
        ids = {r['id'] for r in self._selection()}
        self.rois = [r for r in self.rois if r['id'] not in ids]
        if not any(r['kind'] in ('line', 'polyline') for r in self.rois):
            self.width_box.setValue(ROI_DEFAULTS['width'])
        self._changed()
        self._fill([])

    def _edit(self):
        selection = self._selection()
        if len(selection) != 1:
            return
        roi = selection[0]
        edit = _Q.QDialog(self)
        edit.setWindowTitle(tr('Edit region…'))
        form = _Q.QFormLayout(edit)
        name, group = _Q.QLineEdit(roi['name']), _Q.QLineEdit(roi['group'])
        form.addRow(tr('Region name'), name)
        form.addRow(tr('Region group'), group)
        color = QtGui.QColor(roi['color'])

        def change():
            nonlocal color
            value = _Q.QColorDialog.getColor(color, edit)
            if value.isValid():
                color = value
                button.setText(value.name())

        button = _button(roi['color'], change)
        form.addRow(tr('Outline color…'), button)
        buttons = _Q.QDialogButtonBox
        box = buttons(buttons.StandardButton.Ok | buttons.StandardButton.Cancel)
        box.accepted.connect(edit.accept)
        box.rejected.connect(edit.reject)
        form.addRow(box)
        if edit.exec() and name.text().strip():
            roi.update(name=name.text().strip(), group=group.text().strip(), color=color.name())
            self._changed()
            self._fill(selection)
        edit.deleteLater()

    def _combine(self, operation):
        selected = self._selection()
        try:
            channels = {r['creation_channel'] for r in selected}
            if len(channels) != 1:
                raise ValueError(tr('Choose regions from one creation channel.'))
            obj = combine(selected, self.shape, operation)
            obj['reference'] = dict(operation=operation, parents=[r['id'] for r in selected])
            name = tr('Combine' if operation == 'union' else 'Intersect') + ' ' + str(len(self.rois)+1)
            self._add([sets.region(self.grid, channels.pop(), obj, name)])
        except _ERRORS as error:
            _error(self, error)

    def _calibrate(self):
        length, ok = _Q.QInputDialog.getDouble(self, tr('Set scale…'), tr('Known length, µm'),
                                              1.0, .00000001, 1e9, 8)
        if ok:
            try:
                scale = sets.scale_from_line(self._selection()[0], length)
                prompt = self._scale_text(None) + '\n' + tr('Apply {value} µm/px to both axes for this set?',
                                                            value=f"{scale['pixel_um']:.8g}")
                if _ask(self, prompt):
                    self._set_scale(scale)
            except _ERRORS as error:
                _error(self, error)

    def _set_scale(self, scale):
        self.scale = scale
        self._changed()
        self._sync()

    def _settings(self):
        channels = [i for i in range(self.channels.count()) if self.channels.item(i).checkState() == _CHECK.Checked]
        width = self.width_box.value()
        if not channels or width % 2 == 0:
            raise ValueError(tr('Select regions and channels. Use an odd strip width from 1 to 101 px.'))
        return dict(channels=channels, width=width, interpolation=self.interpolation.currentData(), scale=self.scale)

    def _preview(self, channel):
        if channel == self.channel:
            return
        try:
            image = _task(self, lambda stop: sets.open_image(self.project, self.path, channel, self.plane,
                                                             stop, with_display=True))
            if image is not None:
                grid, _, pixels = image[:3]
                if grid != self.grid:
                    raise ValueError(tr('The source TIFF changed or does not match the ROI set. Reopen the original file.'))
                self.channel = channel
                self.frame_sha256 = self._initial_frame if channel == self._initial_channel else None
                self.canvas.set_image(pixels, self.shape)
                self.canvas.set_source(self.path, self.channel, self.plane, *image[3])
                self.results.set_preview(pixels, self.shape, self.channel)
                self.tabs.setCurrentIndex(0)
                self._sync()
        except _ERRORS as error:
            _error(self, error)
        finally:
            with QtCore.QSignalBlocker(self.preview):
                self.preview.setCurrentIndex(self.channel)

    def _result_preview(self, channel):
        self.preview.setCurrentIndex(channel)
        if self.report is not None:
            self.tabs.setCurrentIndex(1)

    def _illustration(self):
        from .roi_illustration import export_scale_bar
        filename, _ = _Q.QFileDialog.getSaveFileName(
            self, tr('Scale bar PNG…'), f'Overview_C{self.channel}_P{self.plane}.png', 'PNG (*.png)')
        if not filename:
            return
        target = Path(filename)
        if not target.suffix:
            target = target.with_suffix('.png')
        try:
            saved = _task(self, lambda stop: export_scale_bar(
                target, self.project, self.path, self.grid, self.channel, self.scale, stop))
            if saved:
                self.status.setText(tr('Saved {name}', name=str(saved)))
        except _ERRORS as error:
            _error(self, error)

    def _save(self):
        try:
            settings = self._settings()
            name = self.name.text().strip() or tr('Region set')
            ref = _task(self, lambda stop: sets.save_set(self.project, self.path, self.grid, self.metadata,
                                                         name, self.rois, settings, stop))
            if ref:
                self.dirty = False
                self._sync()
                self.status.setText(tr('Saved {name}', name=Path(ref['path']).parent.name))
        except _ERRORS as error:
            _error(self, error)

    def _restore(self):
        try:
            refs = sets.versions(self.project, self.path, self.plane)[::-1]
            names = [f"{Path(r['path']).parent.name}   ·   {r['name']}   ({r['count']})" for r in refs]
            name, ok = _Q.QInputDialog.getItem(self, tr('Open version…'), tr('Region set'), names, 0, False)
            if not ok or not self._discard():
                return
            ref = refs[names.index(name)]
            doc = _task(self, lambda stop: sets.load_set(self.project, self.path, self.grid, ref))
            if doc is not None:
                settings = doc['settings']
                self.scale = settings['scale']
                self.rois = doc['rois']
                self.name.setText(doc['name'])
                self.width_box.setValue(settings['width'])
                self.interpolation.setCurrentIndex(self.interpolation.findData(settings['interpolation']))
                for i in range(self.channels.count()):
                    checked = i in settings['channels']
                    self.channels.item(i).setCheckState(_CHECK.Checked if checked else _CHECK.Unchecked)
                self.canvas.reset()
                self.tabs.setCurrentIndex(0)
                self.tabs.setTabEnabled(1, False)
                self._clear_report()
                self._fill(self.rois)
                self.dirty = False
        except _ERRORS as error:
            _error(self, error)

    def _skipped(self, reasons):
        if reasons:
            dialog = _BOX(_BOX.Icon.Warning, tr('Regions of interest'), tr('Skipped regions ({n})', n=len(reasons)),
                          parent=self)
            dialog.setDetailedText('\n'.join(reasons))
            dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            dialog.setInformativeText('\n'.join(reasons[:3])[:450])
            dialog.exec()

    def _import(self):
        filename, _ = _Q.QFileDialog.getOpenFileName(self, tr('Import…'), '', 'ROI (*.roi *.zip *.json)')
        if not filename or not _ask(self, tr(
                'Bind these regions to {file}, preview channel {c}, plane {p}? Check the overlay before measuring.',
                file=self.path.name, c=self.channel, p=self.plane)):
            return

        def read(stop):
            if filename.lower().endswith('.json'):
                raw = [sets.legacy_contour(filename, self.path, self.grid, self.frame_sha256)]
                skipped = []
            else:
                raw, skipped = read_rois(filename)
            items = []
            for data in raw:
                if stop():
                    return None
                try:
                    items.append(sets.region(self.grid, self.channel, data, 'ROI'))
                except (ValueError, TypeError, KeyError) as error:
                    skipped.append(f"{data.get('name', 'ROI')} — {error}")
            return items, skipped

        try:
            result = _task(self, read)
            if result is not None:
                self._add(result[0])
                self._skipped(result[1])
        except _ERRORS as error:
            _error(self, error)

    def _imagej(self):
        items = self._selection()
        ext = '.roi' if len(items) == 1 else '.zip'
        filename, _ = _Q.QFileDialog.getSaveFileName(self, 'ImageJ', 'Regions'+ext, 'ImageJ (*'+ext+')')
        if filename:
            path = Path(filename)
            if not path.suffix:
                path = path.with_suffix(ext)
            try:
                skipped = write_rois(path, items)
                self._skipped(skipped)
                if path.is_file() and len(skipped) < len(items):
                    self.status.setText(tr('Saved {name}', name=path.name))
            except _ERRORS as error:
                _error(self, error)

    def _measure(self):
        try:
            items = self._selection()
            options = self._settings()
            name = self.name.text().strip() or tr('Region set')

            def run(stop, confirmed=False):
                doc = sets.document(self.grid, self.metadata, name, items, options)
                values, samples = measure_rois(
                    self.path, self.plane, items, options['channels'], source_sha256=self.grid['source_sha256'],
                    pixel_size_xy_um=sets.scales(self.metadata, options['scale']), width=options['width'],
                    interpolation=options['interpolation'], alignment_confirmed=confirmed, cancelled=stop)
                return doc, values, samples

            try:
                result = _task(self, run)
            except AlignmentRequired as error:
                if not _ask(self, str(error) + '\n' + tr('I verified spatial alignment. Continue?')):
                    return
                result = _task(self, lambda stop: run(stop, True))
            if result is not None:
                self.report = result
                paths = {r['id']: r['points'] for r in items if r['kind'] in ('line', 'polyline')}
                self.results.set_results(*result[1:], paths=paths)
                self.tabs.setTabEnabled(1, True)
                self.tabs.setCurrentIndex(1)
                self.status.setText(tr('Region measurements') + '   ·   ' + str(len(result[1])))
        except _ERRORS as error:
            _error(self, error)

    def _histogram(self, row):
        from .roi_histogram import HistogramDialog
        if self.report is None:
            return
        try:
            doc = self.report[0]
            counts = _task(self, lambda stop: region_histogram(
                self.path, sets.snapshot_region(doc, row), row,
                source_sha256=doc['grid']['source_sha256'], cancelled=stop))
            if counts is None:
                return
            dialog = HistogramDialog(self, row, counts)
            try:
                if dialog.exec():
                    self._export((doc, [row], []), histogram=counts)
            finally:
                dialog.deleteLater()
        except _ERRORS as error:
            _error(self, error)

    def _export(self, report=None, *, histogram=None):
        report = self.report if report is None else report
        destination = _Q.QFileDialog.getExistingDirectory(self, tr('Region measurements'))
        if destination and report:
            try:
                target = _task(self, lambda stop: sets.export_csv(
                    destination, *report, cancelled=stop, project=self.project, histogram=histogram))
                if target:
                    self.status.setText(tr('Saved {name}', name=str(target)))
            except _ERRORS as error:
                _error(self, error)

    def _discard(self):
        return not self.dirty or _ask(self, tr('Discard unsaved changes to this set?'))

    def reject(self):
        if self._discard():
            super().reject()
