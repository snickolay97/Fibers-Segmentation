"""Compose synthetic images without modifying annotation sessions or measurements."""
import json
from pathlib import Path
from threading import Event

import numpy as np

from src import synthetic_engine
from src.app_settings import PipelineCancelled
from src.default_settings import SYNTHETIC_DEFAULTS as DEFAULTS
from . import mask_library, synthetic_generation as generation, synthetic_text as synthetic_text
from .help import attach_help, image_help_button, install_image_help
from .i18n import get_language, tr
from .input_safety import install_parameter_wheel_guard
from .qt import QtCore, QtGui, QtWidgets as W, Signal
from .storage_names import filesystem_path
from .synthetic_canvas import SyntheticCanvas, color_for_layer, pixmap
from .training_annotations import reviewed_instance


TOPIC = 'synthetic_data'
_USER = QtCore.Qt.ItemDataRole.UserRole


def _button(key, action, role=None):
    btn = W.QPushButton(tr(key))
    btn.setAutoDefault(False)
    if role:
        btn.setProperty('buttonRole', role)
    btn.clicked.connect(action)
    return btn


def _label(key='', style='muted'):
    label = W.QLabel()
    label.setObjectName(style)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if key:
        label.setText(tr(key))
    return label


def _row(*widgets):
    layout = W.QHBoxLayout()
    for obj in widgets:
        if obj is None:
            layout.addStretch()
        else:
            layout.addWidget(W.QLabel(tr(obj)) if isinstance(obj, str) else obj)
    return layout


def _spin(low, high, value, suffix='', step=None):
    spin = W.QDoubleSpinBox() if step else W.QSpinBox()
    if step:
        spin.setSingleStep(step)
    spin.setRange(low, high)
    spin.setValue(value)
    spin.setSuffix(suffix)
    spin.setKeyboardTracking(False)
    return spin


def _list(name):
    widget = W.QListWidget()
    widget.setAccessibleName(tr(name))
    widget.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection)
    widget.setAlternatingRowColors(True)
    widget.setTextElideMode(QtCore.Qt.TextElideMode.ElideRight)
    return widget


class _Signals(QtCore.QObject):
    done = Signal(object, object)
    progress = Signal(int, int)


class _Task(QtCore.QRunnable):
    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.signals = _Signals()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as error:
            self.signals.done.emit(None, error)
        else:
            self.signals.done.emit(result, None)


def _copy(scene):
    # Donor arrays and tile pixels are immutable. History shares them across edits.
    return dict(scene, layers=[dict(item) for item in scene['layers']], sources=list(scene['sources']))


class SyntheticDialog(W.QDialog):
    def __init__(self, project, parent=None, *, session=None):
        super().__init__(parent)
        self.project, self.session = project, session
        self._undo, self._redo = [], []
        self._preview_job = self._batch_job = self.result_data = None
        self._preview_pending = False
        self._expected_pair = None
        self._cancel = Event()
        self.last_saved = None
        self._roll = 0
        self.setWindowTitle(tr('Synthetic tile builder'))
        if parent is not None:
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint, True)
        size = QtCore.QSize(1220, 800)
        if self.screen():
            size = size.boundedTo(self.screen().availableGeometry().size() - QtCore.QSize(32, 64))
        self.resize(size)
        outer = W.QVBoxLayout(self)
        title = _label('Synthetic data · training only', 'sectionTitle')
        title.setWordWrap(False)
        outer.addLayout(_row(title, None, image_help_button(self, TOPIC, get_language())))
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        content = W.QWidget()
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, 1)
        body = W.QVBoxLayout(content)
        body.setContentsMargins(3, 3, 3, 3)
        self._header(body)
        self.splitter = W.QSplitter()
        body.addWidget(self.splitter, 1)
        self._library()
        self._preview()
        self.tabs = W.QTabWidget()
        self._layers()
        self._batch()
        self.splitter.addWidget(self.tabs)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([242, 580, 320])
        self.count = _spin(1, DEFAULTS['max_count'], DEFAULTS['count'])
        self.count.setAccessibleName(tr('Tiles to save'))
        self.count.valueChanged.connect(self._count_changed)
        self.seed = _spin(0, DEFAULTS['max_seed'], DEFAULTS['seed'])
        self.seed.setAccessibleName(tr('Generation seed'))
        self.seed.valueChanged.connect(self._new_seed)
        self.generate = attach_help(_button('Save synthetic tile', self._save, 'save'), TOPIC)
        self.generate.setProperty('primary', True)
        body.addLayout(_row('Tiles to save', self.count, 'Generation seed', self.seed, None, self.generate))
        self.message = _label('', 'jobStatus')
        self.message.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.progress = W.QProgressBar()
        self.stop = _button('Stop generation', self._cancel_batch)
        self.close_button = _button('Close builder', self.reject)
        footer = _row(self.message, self.progress, self.stop, self.close_button)
        footer.setStretch(0, 1)
        outer.addLayout(footer)
        self.progress.hide()
        self.stop.hide()
        self.help_shortcut = install_image_help(self, TOPIC, get_language())
        install_parameter_wheel_guard(self)
        self.shortcuts = []
        for key, button in [('Ctrl+Z', self.undo), ('Ctrl+Shift+Z', self.redo), ('Ctrl+Y', self.redo)]:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            shortcut.activated.connect(button.click)
            self.shortcuts.append(shortcut)
        self._count_changed()
        self._reload_library()
        try:
            scene = self._tile_scene(None) if self.session is not None else self._blank()
        except Exception as error:
            scene = self._blank()
            self._error(error)
        self._restore(scene, [])

    def _header(self, body):
        self.width_box, self.height_box = [
            _spin(DEFAULTS['min_side'], DEFAULTS['max_side'], DEFAULTS[key]) for key in ('width', 'height')]
        self.width_box.setAccessibleName(tr('Canvas width'))
        self.height_box.setAccessibleName(tr('Canvas height'))
        self.new = _button('New noise tile', self._new)
        self.tile = attach_help(_button('From current tile…', self._choose_tile), TOPIC)
        self.tile.setEnabled(self.session is not None)
        self.recipe = _button('Open recipe…', self._open_recipe)
        self.undo = _button('Undo edit', lambda: self._travel(self._undo, self._redo))
        self.redo = _button('Redo edit', lambda: self._travel(self._redo, self._undo))
        body.addLayout(_row('New size (px)', self.width_box, '×', self.height_box, self.new, self.tile,
                            self.recipe, None, self.undo, self.redo))

    def _library(self):
        box = W.QWidget()
        self.splitter.addWidget(box)
        box.setMinimumWidth(195)
        layout = W.QVBoxLayout(box)
        layout.setContentsMargins(2, 2, 8, 2)
        layout.addWidget(_label('Library of masks', 'sectionTitle'))
        self.search = W.QLineEdit()
        self.search.setPlaceholderText(tr('Find a fiber…'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.variant = W.QComboBox()
        for text, key in [('All pixel variants', None), ('Original pixels', 'original'), ('Active pixels', 'active')]:
            self.variant.addItem(tr(text), key)
        self.variant.currentIndexChanged.connect(self._filter)
        layout.addWidget(self.variant)
        self.library = _list('Library of masks')
        self.library.itemSelectionChanged.connect(self._thumbnail)
        self.library.itemDoubleClicked.connect(self._add_selected)
        layout.addWidget(self.library, 1)
        self.thumb = _label()
        self.thumb.setMinimumHeight(94)
        self.thumb.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.thumb)
        self.provenance = _label()
        self.provenance.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.provenance)
        self.add = attach_help(_button('Add to tile', self._add_selected, 'add'), TOPIC)
        self.archive = _button('Archive…', self._archive)
        layout.addWidget(self.add)
        layout.addWidget(self.archive)

    def _preview(self):
        box = W.QWidget()
        self.splitter.addWidget(box)
        layout = W.QVBoxLayout(box)
        layout.setContentsMargins(4, 2, 4, 2)
        self.view = W.QComboBox()
        for key, text in [('masks', 'Full masks'), ('image', 'Signal'), ('visible', 'Visible masks'),
                          ('overlaps', 'Shared pixels'), ('background', 'Restored background')]:
            self.view.addItem(tr(text), key)
        self.view.currentIndexChanged.connect(self._show_result)
        self.canvas = SyntheticCanvas(self)
        self.canvas.setAccessibleName(tr('Synthetic tile builder'))
        self.canvas.picked.connect(self._pick)
        self.canvas.translated.connect(self._move)
        fit = _button('Fit tile', self.canvas.fit)
        toolbar = _row(self.view, fit)
        toolbar.setStretch(0, 1)
        layout.addLayout(toolbar)
        layout.addWidget(self.canvas, 1)
        self.stats = _label('', 'jobStatus')
        layout.addWidget(self.stats)
        self.angles = _label()
        layout.addWidget(self.angles)
        layout.addWidget(_label('Drag to move · Ctrl to select several · wheel to zoom'))

    def _layers(self):
        panel = W.QWidget()
        self.tabs.addTab(panel, tr('Layers'))
        layout = W.QVBoxLayout(panel)
        layout.setContentsMargins(7, 4, 2, 2)
        self.layers = _list('Layer order')
        self.layers.itemSelectionChanged.connect(self._selection)
        self.layers.setMinimumHeight(88)
        layout.addWidget(self.layers, 1)
        self.summary = _label()
        layout.addWidget(self.summary)
        self.duplicate = _button('Duplicate', self._duplicate)
        self.remove = _button('Remove layer', self._remove, 'remove')
        self.lock = _button('Lock', self._lock)
        self.backward = _button('↑', lambda: self._reorder(-1))
        self.forward = _button('↓', lambda: self._reorder(1))
        self.select_all = _button('Ctrl+A', self.layers.selectAll)
        self.select_all.setAccessibleName(tr('Select all layers'))
        self.select_all.setToolTip(tr('Select all layers'))
        for btn, key in [(self.backward, 'Move backward'), (self.forward, 'Move forward')]:
            btn.setAccessibleName(tr(key))
            btn.setToolTip(tr(key))
        layout.addLayout(_row(self.duplicate, self.remove))
        layout.addLayout(_row(self.lock, self.select_all, self.backward, self.forward))
        form = W.QFormLayout()
        layout.addLayout(form)
        self.x = _spin(0, DEFAULTS['max_side'], 0, step=1.)
        self.y = _spin(0, DEFAULTS['max_side'], 0, step=1.)
        form.addRow(tr('Position (px)'), _row(self.x, self.y))
        self.angle = _spin(-180, 180, 0, '°', 1.)
        self.gain = _spin(DEFAULTS['min_gain'], DEFAULTS['max_gain'], DEFAULTS['gain'], step=.05)
        self.opacity = _spin(1, 100, round(DEFAULTS['alpha']*100), '%')
        self.opacity.setAccessibleName(tr('Layer opacity'))
        self.opacity.valueChanged.connect(lambda percent: self._transform('alpha', percent / 100))
        form.addRow(tr('Rotation'), self.angle)
        form.addRow(tr('Signal gain'), self.gain)
        for widget, field in [(self.x, 'x'), (self.y, 'y'), (self.angle, 'angle'), (self.gain, 'gain')]:
            widget.valueChanged.connect(lambda value, name=field: self._transform(name, value))
        self.randomize = _button('Random angles', self._random)
        self.randomize.setToolTip(tr('An independent random angle for each selected unlocked layer.'))
        layout.addWidget(self.randomize)
        self.cross = _button('Cross pair', self._cross)
        self.cross.setToolTip(tr('Select two layers. Set positions along each axis, from 0% to 100%, and the local crossing angle.'))
        self.frac_a, self.frac_b = [_spin(0, 100, round(DEFAULTS['axis_fraction']*100), '%') for _ in range(2)]
        self.frac_a.setAccessibleName(tr('First selected axis (%)'))
        self.frac_b.setAccessibleName(tr('Second selected axis (%)'))
        self.frac_a.setToolTip(self.frac_a.accessibleName())
        self.frac_b.setToolTip(self.frac_b.accessibleName())
        self.opacity.setToolTip(self.opacity.accessibleName())
        layout.addLayout(_row('Axis positions', self.frac_a, self.frac_b))
        self.cross_angle = _spin(-180, 180, DEFAULTS['crossing_angle'], '°')
        self.cross_angle.setAccessibleName(tr('Crossing angle'))
        layout.addLayout(_row(self.cross_angle, self.cross))
        self.mix = W.QComboBox()
        for key, text in [('add', 'Add with saturation'), ('max', 'Maximum signal'),
                          ('replace', 'Opaque layers'), ('alpha', 'Translucent layers')]:
            self.mix.addItem(tr(text), key)
        self.mix.currentIndexChanged.connect(self._mix)
        layout.addLayout(_row(self.mix, self.opacity))
        self.mix.setAccessibleName(tr('Mixing'))

    def _batch(self):
        panel = W.QWidget()
        self.tabs.addTab(panel, tr('Batch'))
        layout = W.QVBoxLayout(panel)
        layout.addWidget(_label('One tile saves this scene. Batches randomize positions and angles of unlocked layers.'))
        self.low, self.high = [_spin(-180, 180, v, '°') for v in DEFAULTS['angle_range']]
        form = W.QFormLayout()
        form.addRow(tr('Angle range'), _row(self.low, self.high))
        layout.addLayout(form)
        self.batch_options = W.QWidget()
        options = W.QVBoxLayout(self.batch_options)
        options.setContentsMargins(0, 4, 0, 0)
        self.jitter = _spin(0, 50, round(DEFAULTS['gain_jitter']*100), '%')
        options.addLayout(_row('Gain variation', self.jitter))
        self.target = W.QCheckBox(tr('Cross the first pair'))
        self.batch_angle = _spin(0, 90, DEFAULTS['crossing_angle'], '°')
        self.probability = _spin(0, 100, round(DEFAULTS['crossing_probability']*100), '%')
        options.addWidget(self.target)
        options.addLayout(_row('Crossing angle', self.batch_angle))
        options.addLayout(_row('Probability', self.probability))
        self.vary = W.QCheckBox(tr('Vary the number of fibers'))
        self.minimum, self.maximum = [_spin(1, DEFAULTS['max_layers'], v) for v in DEFAULTS['random_count']]
        options.addWidget(self.vary)
        options.addLayout(_row('Min / max', self.minimum, self.maximum))
        options.addWidget(_label('Draw unlocked layers with replacement. Fixed layers are extra.'))
        for control, boxes in [(self.target, (self.batch_angle, self.probability)),
                               (self.vary, (self.minimum, self.maximum))]:
            for spin in boxes:
                spin.setEnabled(control.isChecked())
                control.toggled.connect(spin.setEnabled)
        layout.addWidget(self.batch_options)
        layout.addStretch()

    def _count_changed(self):
        n = self.count.value()
        self.batch_options.setEnabled(n > 1)
        self.generate.setText(tr('Generate batch ({count})', count=n) if n > 1 else tr('Save synthetic tile'))

    def _new_seed(self):
        self._roll = 0

    def _error(self, error):
        self.message.setText(str(error))

    def _blank(self):
        return generation.blank_scene(self.width_box.value(), self.height_box.value(), self.seed.value())

    def _new(self):
        try:
            self._commit(self._blank(), [])
        except Exception as error:
            self._error(error)

    def _tile_scene(self, ids):
        return generation.scene_from_session(self.project, self.session, ids=ids)

    def _choose_tile(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle(tr('Movable objects'))
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(_label('Choose isolated fibers to lift. Clear all checks to keep the tile unchanged underneath new layers.'))
        picker = W.QListWidget()
        layout.addWidget(picker)
        for ident, obj in self.session.objects.items():
            if reviewed_instance(obj) and obj.get('class_id') == 1:
                row = W.QListWidgetItem(self.session.object_display_name(ident))
                row.setData(_USER, ident)
                row.setCheckState(QtCore.Qt.CheckState.Checked)
                picker.addItem(row)
        def clear():
            for i in range(picker.count()):
                picker.item(i).setCheckState(QtCore.Qt.CheckState.Unchecked)
        layout.addLayout(_row(_button('Keep all in place', clear), _button('Create copy', dialog.accept)))
        dialog.resize(480, 400)
        if dialog.exec():
            ids = [picker.item(i).data(_USER) for i in range(picker.count())
                   if picker.item(i).checkState() == QtCore.Qt.CheckState.Checked]
            try:
                self._commit(self._tile_scene(ids), [])
            except Exception as error:
                self._error(error)

    def _open_recipe(self):
        base = (Path(self.project.workspace) / 'synthetic').resolve()
        path, _ = W.QFileDialog.getOpenFileName(self, tr('Open recipe…'), str(base), 'recipe.json (recipe.json)')
        if path:
            try:
                source = Path(path).resolve(strict=True)
                if not source.is_relative_to(base) or source.name != 'recipe.json':
                    raise ValueError(tr('Select recipe.json in the current project.'))
                self._commit(generation.load_scene(source.parent), [])
                self.count.setValue(1)
            except Exception as error:
                self._error(error)

    def _reload_library(self):
        try:
            self.catalog = mask_library.list_items(self.project)
        except Exception as error:
            self.catalog = []
            self._error(error)
        self._filter()

    def _filter(self):
        query, variant = self.search.text().strip().casefold(), self.variant.currentData()
        with QtCore.QSignalBlocker(self.library):
            self.library.clear()
            for record in self.catalog:
                if variant and variant != record['pixel_source']:
                    continue
                text = f"{record['name']} · {record['width']} × {record['height']}"
                variant_name = tr('Original pixels' if record['pixel_source'] == 'original' else 'Active pixels')
                source = str(record.get('source_id') or '—')
                if query and query not in (text + ' ' + variant_name + ' ' + source).casefold():
                    continue
                row = W.QListWidgetItem(text)
                row.setData(_USER, record['id'])
                row.setToolTip(variant_name + '\n' + tr('Source ID {source}', source=source))
                self.library.addItem(row)
            if self.library.count():
                self.library.setCurrentRow(0)
        self._thumbnail()

    def _thumbnail(self):
        selected = self.library.selectedItems()
        self.add.setEnabled(bool(selected))
        self.archive.setEnabled(bool(selected))
        self.thumb.clear()
        self.provenance.clear()
        self.provenance.setToolTip('')
        if not selected:
            self.thumb.setText(tr('No matching masks.' if self.catalog else
                                  'To start, save confirmed fibers from the mask editor.'))
            return
        try:
            item = mask_library.load_item(self.project, selected[0].data(_USER))
            meta = item['metadata']
            source = str(meta.get('source_id') or '—')
            length = meta.get('length_px')
            width = meta.get('mean_width_px')
            details = tr('Source ID {source}', source=source[:12] + ('…' if len(source) > 12 else ''))
            if length is not None and width is not None:
                details += '\n' + tr('Axis {length:.1f} px · mean width {width:.1f} px', length=length, width=width)
            self.provenance.setText(details)
            self.provenance.setToolTip(tr('Source ID {source}', source=source) + '\n' +
                tr('Channel {channel} · plane {plane} · revision {revision}', channel=meta['channel'],
                   plane=meta['plane'], revision=meta['revision_id']))
            rgb = np.repeat((item['image'] >> (8 if item['image'].dtype == np.uint16 else 0))
                            .astype(np.uint8)[:, :, None], 3, axis=2)
            rgb[:, :, 1][item['mask']] = 255
            self.thumb.setPixmap(pixmap(rgb).scaled(176, 92, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                                    QtCore.Qt.TransformationMode.SmoothTransformation))
        except Exception as error:
            self.thumb.setText(str(error))
            self.add.setEnabled(False)

    def _archive(self):
        ids = [row.data(_USER) for row in self.library.selectedItems()]
        if not ids:
            return
        buttons = W.QMessageBox.StandardButton
        prompt = tr('Archive {count} selected masks? Existing tiles and stored pixels are preserved.', count=len(ids))
        if W.QMessageBox.question(self, tr('Library of masks'), prompt, buttons.Yes | buttons.No,
                                  buttons.No) != buttons.Yes:
            return
        try:
            for ident in ids:
                mask_library.archive_item(self.project, ident)
        except Exception as error:
            self._error(error)
        self._reload_library()

    def _add_selected(self):
        scene = _copy(self.scene)
        rows = sorted(self.library.selectedItems(), key=self.library.row)
        first = len(scene['layers'])
        try:
            for row in rows:
                source = mask_library.load_item(self.project, row.data(_USER))
                layer = generation.add_layer(scene, source)
                scene['layers'].append(layer)
            if rows:
                self._commit(scene, list(range(first, len(scene['layers']))))
                self.tabs.setCurrentIndex(0)
        except Exception as error:
            self._error(error)

    def _snapshot(self):
        return self.scene, self._selected()

    def _commit(self, scene, selected):
        self._undo.append(self._snapshot())
        # Bound retained native data even when several large tiles have been opened.
        seen, size = set(), 0
        for depth, (prev, _) in enumerate(reversed(self._undo)):
            for source in [prev, *prev['layers']]:
                for value in source.values():
                    if isinstance(value, np.ndarray) and id(value) not in seen:
                        size += value.nbytes
                        seen.add(id(value))
            if depth >= 40 or size > 256 * 1024**2:
                self._undo = self._undo[-max(1, depth):]
                break
        self._redo.clear()
        self._restore(scene, selected)

    def _travel(self, source, dest):
        if source:
            dest.append(self._snapshot())
            self._restore(*source.pop())

    def _restore(self, scene, selected):
        self._expected_pair = None
        if hasattr(self, 'scene'):
            self.message.clear()
        self.scene = scene
        self.undo.setEnabled(bool(self._undo))
        self.redo.setEnabled(bool(self._redo))
        with QtCore.QSignalBlocker(self.mix):
            self.mix.setCurrentIndex(self.mix.findData(scene.get('mode', DEFAULTS['mode'])))
        with QtCore.QSignalBlocker(self.layers):
            self.layers.clear()
            for i, layer in enumerate(scene['layers']):
                name = layer['name'] or tr('Layer {number}', number=i+1)
                text = f"{i+1} · {name} · {layer['angle']:.1f}°"
                if layer.get('locked'):
                    text += ' · ' + tr('Fixed')
                swatch = QtGui.QPixmap(12, 12)
                swatch.fill(color_for_layer(i))
                row = W.QListWidgetItem(QtGui.QIcon(swatch), text)
                row.setToolTip(text)
                self.layers.addItem(row)
                row.setSelected(i in selected)
            if selected:
                self.layers.scrollToItem(self.layers.item(selected[-1]))
        self._selection()
        self._refresh()

    def _mix(self):
        self._commit(dict(self.scene, mode=self.mix.currentData()), self._selected())

    def _selected(self):
        return sorted(self.layers.row(row) for row in self.layers.selectedItems())

    def _editable(self):
        return [i for i in self._selected() if not self.scene['layers'][i].get('locked')]

    def _pick(self, idx, extra):
        with QtCore.QSignalBlocker(self.layers):
            if idx < 0:
                self.layers.clearSelection()
            else:
                row = self.layers.item(idx)
                if extra:
                    row.setSelected(not row.isSelected())
                elif not row.isSelected():
                    self.layers.clearSelection()
                    row.setSelected(True)
                self.layers.scrollToItem(row)
                self.tabs.setCurrentIndex(0)
        self._selection()

    def _selection(self):
        layers = self.scene['layers']
        selected, movable = self._selected(), self._editable()
        self.canvas.selected = set(selected)
        self.canvas.movable = set(movable)
        self.canvas.viewport().update()
        self.summary.setText(tr('Selected {count} · editable {editable}', count=len(selected), editable=len(movable)))
        self.lock.setEnabled(bool(selected))
        self.lock.setText(tr('Unlock' if selected and not movable else 'Lock'))
        self.duplicate.setEnabled(bool(selected))
        for widget in (self.angle, self.gain, self.remove, self.randomize):
            widget.setEnabled(bool(movable))
        self.x.setEnabled(len(movable) == 1)
        self.y.setEnabled(len(movable) == 1)
        self.opacity.setVisible(self.mix.currentData() == 'alpha')
        self.opacity.setEnabled(bool(movable))
        self.cross.setEnabled(len(selected) == 2 and bool(movable))
        self.frac_a.setEnabled(self.cross.isEnabled())
        self.frac_b.setEnabled(self.cross.isEnabled())
        self.backward.setEnabled(len(selected) == len(movable) == 1 and selected[0] > 0)
        self.forward.setEnabled(len(selected) == len(movable) == 1 and selected[0] < len(layers) - 1)
        if selected:
            obj = layers[(movable or selected)[0]]
            with QtCore.QSignalBlocker(self.opacity):
                self.opacity.setValue(round(100 * obj.get('alpha', DEFAULTS['alpha'])))
            for widget, key in ((self.x, 'x'), (self.y, 'y'), (self.angle, 'angle'), (self.gain, 'gain')):
                with QtCore.QSignalBlocker(widget):
                    widget.setValue(obj[key])

    def _transform(self, field, value):
        scene = _copy(self.scene)
        for idx in self._editable():
            scene['layers'][idx][field] = value
        self._commit(scene, self._selected())

    def _move(self, dx, dy):
        if self._editable():
            scene = _copy(self.scene)
            for idx in self._editable():
                scene['layers'][idx]['x'] += dx
                scene['layers'][idx]['y'] += dy
            self._commit(scene, self._selected())

    def _lock(self):
        scene = _copy(self.scene)
        fixed = bool(self._editable())
        for idx in self._selected():
            scene['layers'][idx]['locked'] = fixed
        self._commit(scene, self._selected())

    def _remove(self):
        scene = _copy(self.scene)
        for idx in reversed(self._editable()):
            scene['layers'].pop(idx)
        self._commit(scene, [])

    def _duplicate(self):
        scene = _copy(self.scene)
        start = len(scene['layers'])
        for idx in self._selected():
            scene['layers'].append(dict(scene['layers'][idx], locked=False))
        size = len(scene['layers'])
        if size > min(DEFAULTS['max_layers'], DEFAULTS['max_layer_pixels']//scene['background'].size):
            self._error(tr('Too many layers for one tile.'))
            return
        self._commit(scene, list(range(start, size)))

    def _reorder(self, step):
        scene = _copy(self.scene)
        idx, = self._editable()
        scene['layers'].insert(idx + step, scene['layers'].pop(idx))
        self._commit(scene, [idx + step])

    def _random(self):
        low, high = self.low.value(), self.high.value()
        if low > high:
            self._error(tr('The minimum must not exceed the maximum.'))
            return
        rng = np.random.default_rng([self.seed.value(), self._roll])
        scene = _copy(self.scene)
        for idx in self._editable():
            scene['layers'][idx]['angle'] = round(float(rng.uniform(low, high)), 2)
        self._roll += 1
        self._commit(scene, self._selected())

    def _cross(self):
        scene = _copy(self.scene)
        anchor, other = self._selected()
        start, end = self.frac_a.value() / 100, self.frac_b.value() / 100
        if scene['layers'][other].get('locked'):
            anchor, other = other, anchor
            start, end = end, start
        try:
            scene['layers'][other] = synthetic_engine.place_crossing(
                scene['layers'][anchor], scene['layers'][other], self.cross_angle.value(),
                first_fraction=start, second_fraction=end)
            self._commit(scene, self._selected())
            self._expected_pair = ({anchor, other}, abs((self.cross_angle.value()+90) % 180 - 90))
        except Exception as error:
            self._error(error)

    def _refresh(self):
        self.generate.setEnabled(False)
        self.result_data = None
        self.canvas.display(self.scene, None, 'image')
        self.angles.hide()
        self.stats.setText(tr('Rendering preview…'))
        if self._preview_job is not None:
            self._preview_pending = True
            return
        self._preview_pending = False
        self._preview_job = _Task(synthetic_engine.render, self.scene['background'], self.scene['layers'],
                                  valid=self.scene['valid'], mode=self.mix.currentData())
        self._preview_job.signals.done.connect(self._preview_done)
        QtCore.QThreadPool.globalInstance().start(self._preview_job)

    def _preview_done(self, data, error):
        self._preview_job = None
        if self._preview_pending:
            self._refresh()
            return
        if error is not None:
            self.stats.setText(str(error))
            return
        self.result_data = data
        self._show_result()
        h, w = data['image'].shape
        self.stats.setText(tr('{kind} · {width} × {height} px · {count} layers · {pixels} shared pixels',
                              kind=tr('Tile copy' if self.scene.get('background_source') else 'Noise background'),
                              width=w, height=h, count=len(data['masks']), pixels=int((data['overlaps'] > 1).sum())))
        measured = [c for c in data['crossings'] if c['angle_deg'] is not None]
        if measured:
            caption = ' · '.join(f"{p['first']+1}–{p['second']+1} / {p['angle_deg']:.1f}°" for p in measured[:4])
            self.angles.setText(tr('Overlap angles') + '   ' + caption + (' …' if len(measured) > 4 else ''))
            self.angles.show()
        if self._expected_pair is not None:
            pair, target = self._expected_pair
            if not generation.verified_crossing(data, pair, target):
                self._error(tr('No overlap at this angle. Change the axis positions or undo.'))
        self.generate.setEnabled(bool(data['masks']))

    def _show_result(self):
        if self.result_data is not None:
            self.canvas.display(self.scene, self.result_data, self.view.currentData())

    def _save(self):
        n = self.count.value()
        options = dict(count=n, seed=self.seed.value(), mode=self.mix.currentData())
        if n > 1:
            limits = self.minimum.value(), self.maximum.value()
            angles = self.low.value(), self.high.value()
            if angles[0] > angles[1] or (self.vary.isChecked() and limits[0] > limits[1]):
                self._error(tr('The minimum must not exceed the maximum.'))
                return
            options.update(angle_range=angles, gain_jitter=self.jitter.value()/100,
                           crossing_angle=self.batch_angle.value() if self.target.isChecked() else None,
                           crossing_probability=self.probability.value()/100,
                           random_count=limits if self.vary.isChecked() else None)
        self._cancel.clear()
        self.scroll.setEnabled(False)
        self.close_button.setEnabled(False)
        self.progress.setRange(0, n)
        self.progress.setValue(0)
        self.progress.show()
        self.stop.show()
        self.stop.setEnabled(True)
        self.message.setText(tr('Generating tiles…'))
        self._batch_job = _Task(generation.generate_batch, self.project, self.scene,
                                cancelled=self._cancel.is_set, **options)
        self._batch_job.kwargs['progress'] = self._batch_job.signals.progress.emit
        self._batch_job.signals.done.connect(self._saved)
        self._batch_job.signals.progress.connect(self._progress)
        QtCore.QThreadPool.globalInstance().start(self._batch_job)

    def _progress(self, done, total):
        self.progress.setValue(done)

    def _saved(self, path, error):
        self._batch_job = None
        self.scroll.setEnabled(True)
        self.close_button.setEnabled(True)
        self.progress.hide()
        self.stop.hide()
        if error is not None:
            self._error(tr('Generation cancelled.') if isinstance(error, PipelineCancelled) else error)
            return
        self.last_saved = path
        message = tr('Saved {count} tiles in {path}', count=self.count.value(), path=str(path))
        try:
            counts = json.loads(filesystem_path(path/'manifest.json').read_bytes())['counts']
            message += '\n' + tr('Tiles with overlap {tiles} · contacts {contacts} · rejected placements {retries} · '
                                 'layers without exclusive signal {silent}',
                                 tiles=counts['tiles_with_overlaps'], contacts=counts['intersections'],
                                 retries=counts['rejected_placements'], silent=counts['no_exclusive_signal'])
        except (OSError, KeyError, TypeError, ValueError):
            message += '\n' + tr('Could not read the generation summary.')
        self.message.setText(message)

    def _cancel_batch(self):
        self._cancel.set()
        self.stop.setEnabled(False)
        self.message.setText(tr('Cancelling generation…'))

    def reject(self):
        if self._batch_job is None:
            super().reject()
        else:
            self._cancel_batch()

    def closeEvent(self, event):
        if self._batch_job is not None:
            self._cancel_batch()
            event.ignore()
        else:
            super().closeEvent(event)
