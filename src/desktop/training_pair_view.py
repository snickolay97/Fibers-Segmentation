"""Paired native tile views and display-only visibility of object masks."""
from functools import partial

from src.default_settings import TILE_PAIR_DEFAULTS
from src.object_classes import OBJECT_CLASS_CATALOG
from .editor_preferences import read_profile
from .i18n import tr
from .image_levels import grayscale_image
from .qt import QtCore, QtGui, QtWidgets
from .tile_pair_text import PAIR_SETTINGS
from .training_controls import action_help
from .training_gestures import annotation_overlay
from .training_pair import prepare_tile_transfer, read_tile_peer
from .widgets import image_pool


class MaskMenu(QtWidgets.QToolButton):
    """Keep the popup open for multiple choices without changing object selection."""

    def __init__(self, redraw, parent):
        super().__init__(parent)
        self.redraw = redraw
        self.hidden = set()
        self.session = None
        self.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(self)
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        row = QtWidgets.QHBoxLayout()
        for label, visible in (('Show all masks', True), ('Hide all masks', False)):
            button = QtWidgets.QPushButton(tr(label))
            button.setAutoDefault(False)
            button.clicked.connect(partial(self.set_all, visible))
            row.addWidget(button)
        layout.addLayout(row)
        self.list = QtWidgets.QListWidget()
        self.list.itemChanged.connect(self._toggle)
        layout.addWidget(self.list)
        action = QtWidgets.QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        menu.aboutToShow.connect(self._populate)
        self.setMenu(menu)
        action_help(self, 'training_annotations',
                    'Show or hide individual object masks in this view. Saved annotations stay unchanged.')

    def bind(self, session):
        self.session = session
        self._update_caption()
        if self.menu().isVisible():
            self._populate()

    def _update_caption(self):
        session = self.session
        objects = session.objects if session else {}
        total = len(objects)
        before = session and session.context.get('pixel_source') == 'original'
        key = 'Before · masks {shown}/{total}' if before else 'After · masks {shown}/{total}'
        self.setText(tr(key, shown=total-len(self.hidden.intersection(objects)), total=total))
        self.setEnabled(bool(total))

    def _populate(self):
        with QtCore.QSignalBlocker(self.list):
            self.list.clear()
            if not self.session:
                return
            for ident, obj in self.session.objects.items():
                category = obj['class_id']
                label = tr('Unclassified') if category is None else tr(OBJECT_CLASS_CATALOG[category]['label_en'])
                name = self.session.object_display_name(ident)
                item = QtWidgets.QListWidgetItem(f'{name} · {label}', self.list)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, ident)
                item.setCheckState(QtCore.Qt.CheckState.Unchecked if ident in self.hidden
                                   else QtCore.Qt.CheckState.Checked)

    def set_all(self, visible):
        self.hidden.clear()
        if self.session and not visible:
            self.hidden.update(self.session.objects)
        self.bind(self.session)
        self.redraw()

    def show_object(self, ident):
        self.hidden.discard(ident)
        self.bind(self.session)
        self.redraw()

    def _toggle(self, item):
        ident = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if item.checkState() == QtCore.Qt.CheckState.Checked:
            self.hidden.discard(ident)
        else:
            self.hidden.add(ident)
        self._update_caption()
        self.redraw()


class TilePairView(QtWidgets.QWidget):
    """Own the read-only peer. Only the editor's primary session receives gestures."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.peer = self.overlay = None
        self._generation = 0
        self._syncing = False
        self._tasks = {}
        prefs = getattr(editor.parent(), 'preferences', None)
        defaults = read_profile(prefs)['mask'] if prefs is not None else TILE_PAIR_DEFAULTS

        def option(key):
            title, hint = PAIR_SETTINGS[key]
            check = QtWidgets.QCheckBox(tr(title))
            action_help(check, 'training_annotations', hint)
            check.setChecked(defaults[key])
            return check

        self.compare = option('compare_tile_pixels')
        self.auto_save = option('confirm_on_both_tiles')
        self.save_button = editor._button('Save selected mask on both tiles', self.save_selected)
        self.swap = QtWidgets.QToolButton()
        self.swap.setText(tr('Edit the other tile'))
        action_help(self.swap, 'training_annotations', 'Save the current draft and switch the image used for SAM and drawing.')
        self.swap.clicked.connect(self._swap)
        self.edit_masks = MaskMenu(editor._draw, self)
        self.peer_masks = MaskMenu(self._draw_peer, self)
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.compare)
        row.addWidget(self.swap)
        row.addStretch()
        row.addWidget(self.edit_masks)
        row.addWidget(self.peer_masks)
        self.compare.toggled.connect(self._compare_changed)
        editor.show_reference.toggled.connect(self._clean_changed)
        for source, target in ((editor.viewer, editor.reference_viewer), (editor.reference_viewer, editor.viewer)):
            source.view_transform_changed.connect(partial(self._sync_view, source, target))
            for bar in (source.view.horizontalScrollBar(), source.view.verticalScrollBar()):
                bar.valueChanged.connect(partial(self._pan, source, target))
        self.set_tile(False)

    def set_tile(self, enabled):
        for widget in (self, self.auto_save, self.save_button):
            widget.setVisible(enabled)

    def _swap(self):
        pixels = self.editor.tile_pixels
        pixels.setCurrentIndex(pixels.findData('active' if pixels.currentData() == 'original' else 'original'))

    def _compare_changed(self, checked):
        if checked:
            with QtCore.QSignalBlocker(self.editor.show_reference):
                self.editor.show_reference.setChecked(False)
        self.editor._update_reference_view()

    def _clean_changed(self, checked):
        if checked:
            with QtCore.QSignalBlocker(self.compare):
                self.compare.setChecked(False)
        self.editor._update_reference_view()

    def refresh(self):
        e = self.editor
        is_tile = e.session is not None and e._tile_frame is not None
        self.edit_masks.bind(e.session if is_tile else None)
        self.save_button.setEnabled(bool(is_tile and e.session.selected_id))

    def _pan(self, source, target, _value):
        if not source._auto_fit:
            self._sync_view(source, target)

    def _sync_view(self, source, target):
        if self._syncing or self.peer is None or target._pixmap_item is None or source._pixmap_item is None:
            return
        self._syncing = True
        try:
            if source._auto_fit:
                if not target._auto_fit:
                    target.fit()
            else:
                target._keep_manual_transform()
                here, there = source.view, target.view
                there.setTransform(here.transform())
                target._update_pan_bounds(there)
                there.centerOn(here.mapToScene(here.viewport().rect().center()))
                target._update_view_readout(there)
        finally:
            self._syncing = False

    def update_reference(self):
        from .training_editor import _RegionTask
        e = self.editor
        view = e.reference_viewer
        self._generation += 1
        self.peer = self.overlay = None
        self.peer_masks.bind(None)
        self.peer_masks.hide()
        self.swap.hide()
        native = e._grid is None
        self.compare.setEnabled(native)
        e.show_reference.setEnabled(native)
        if not native:
            for viewer in (e.viewer, view):
                viewer.set_comparison_pan(False)
            view.hide()
            view.clear()
            return
        compare = e._tile_frame is not None and self.compare.isChecked()
        for viewer in (e.viewer, view):
            viewer.set_comparison_pan(compare)
        if e._tile_frame is not None:
            caption = tr('Editing · {variant}', variant=e.tile_pixels.currentText()) if compare else tr('Annotated tile')
            e.viewer.set_caption(caption)
        view.setVisible(compare or (e._tile_frame is not None and e.show_reference.isChecked()))
        if compare:
            view.clear(tr('Reading native region…'))
            project, session = e.project, e.session
            task = _RegionTask(self._generation, lambda: read_tile_peer(project, session))
            self._tasks[self._generation] = task
            task.signals.done.connect(self._loaded)
            image_pool().start(task)
        elif e.show_reference.isChecked() and e._tile_frame is not None:
            view.set_image_frame(e._tile_frame, tr('Tile without overlays'), ruler_scale=(1, 1, None))
        else:
            view.clear()

    def _loaded(self, token, peer, error):
        self._tasks.pop(token, None)
        if token != self._generation:
            return
        if error:
            self.editor.reference_viewer.clear(error)
            return
        self._display(peer)

    def _display(self, peer):
        e = self.editor
        view = e.reference_viewer
        if self.peer is None or self.peer.image_fingerprint != peer.image_fingerprint:
            variant = tr('Original (no filters)' if peer.context.get('pixel_source') == 'original'
                         else 'Processed / active tile')
            frame = grayscale_image(e._annotation_display(peer.image, peer.valid))
            self.overlay = None
            view.set_image_frame(frame, tr('View only · {variant}', variant=variant), ruler_scale=(1, 1, None))
        self.peer = peer
        self._sync_view(e.viewer, view)
        self.peer_masks.bind(peer)
        self.peer_masks.show()
        self.swap.show()
        self._draw_peer()

    def _draw_peer(self):
        if self.peer is None:
            return
        scene = self.editor.reference_viewer.scene
        if self.overlay is not None:
            scene.removeItem(self.overlay)
        rgba = annotation_overlay(self.peer, None, hidden=self.peer_masks.hidden)
        h, w = rgba.shape[:2]
        frame = QtGui.QImage(rgba.data, w, h, w*4, QtGui.QImage.Format.Format_RGBA8888)
        self.overlay = scene.addPixmap(QtGui.QPixmap.fromImage(frame))
        self.overlay.setZValue(1)

    def save_selected(self):
        e = self.editor
        if e.session is None or e._tile_frame is None:
            return
        if e._job is not None:
            e._error(tr('Finish or cancel the SAM request first.'))
            return
        if e.viewer.polygon.active or e.viewer.polygon.closed or e._split_preview is not None:
            e._error(tr('Finish or cancel the current mask edit first.'))
            return
        try:
            peer, changed = prepare_tile_transfer(e.project, e.session)
        except Exception as error:
            e._error(tr('Could not save on both tiles. {reason}', reason=str(error)))
            return
        if e.save_annotations() is None:
            return
        try:
            if changed:
                e.session.save_peer(e.project, peer)
        except Exception as error:
            if e.session.history_pending:
                e._dirty = True
            e._error(tr('Editing draft saved. Check the other tile and retry. {reason}', reason=str(error)))
            return
        if self.compare.isChecked() and e._grid is None:
            self._generation += 1
            self._display(peer)
        e.status.setText(tr('Selected mask saved on both tiles.'))
