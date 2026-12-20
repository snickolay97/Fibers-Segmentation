"""Review exclusions against a saved outline of the project-owned TIFF."""

from contextlib import ExitStack
import json
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from src.black_tiles import STATE_FILE
from src.default_settings import TILE_VIEW_DEFAULTS
from src.image_io import _close_mapping, inspect_tiff, open_tiff_array, read_tiff_region, read_tiff_view, tiff_plane
from src.partition_geometry import find_dataset_manifest
from src.tile_edits import ACTIVE_EDITS_FILE, tile_artifact_path
from src.tile_wall import KEEP_AREA, NOISE_AREA, assess_tile, rasterized_outline, touches_outline
from . import service
from .dataset_identity import file_sha256
from .file_revision import file_revision
from .help import attach_help, help_label
from .i18n import tr
from .image_levels import grayscale_image
from .image_polygon import contour_geometry
from .qt import QtCore, QtGui, QtWidgets, Signal
from .storage_names import filesystem_path
from .widgets import ImageViewer, image_pool
from . import wall_review_text as wall_review_text  # Register translations for the dialog and errors.


def review_context(project, dataset):
    base = Path(dataset['path']).resolve()
    root = Path(project.path).resolve().parent
    source = next((item for item in project.sources if item['id'] == dataset.get('source_id')), None)
    if not source or not base.is_relative_to(root):
        raise ValueError(tr('Wall review requires a dataset prepared from a TIFF in this project.'))
    path = Path(source['path']).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(tr('Wall review requires a dataset prepared from a TIFF in this project.'))
    signature = service.source_signature(path)
    expected = dataset.get('source_signature') or {}
    identity = {key: signature[key] for key in ('size', 'mtime_ns')}
    if expected.get('sha256'):
        identity['sha256'] = file_sha256(path, cached=True)
    if any(expected.get(key) != value for key, value in identity.items()):
        raise ValueError(tr('The source TIFF changed since preparation. Prepare this source again.'))
    settings = dataset.get('settings') or project.settings
    return path, base, dict(source_id=source['id'], **identity, channel=settings.get('channel', 0),
                            plane=settings.get('plane', 0))


def review_revision(path, base, dataset):
    paths = (path, find_dataset_manifest(base), base / ACTIVE_EDITS_FILE, base / STATE_FILE)
    return tuple(file_revision(item) if item.exists() else None for item in paths) + (
        service.content_signature(dataset.get('labels_dir')),)


def annotated_source_regions(project, identity):
    """Protect source annotations across the project's annotation workflows."""
    regions = []
    root = filesystem_path(Path(project.workspace) / 'annotations')
    for path in root.glob('*/*/Annotation_*/annotation.json'):
        try:
            document = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(document, dict):
            continue
        context = document.get('context')
        if not isinstance(context, dict):
            continue
        target = context.get('target')
        if not isinstance(target, dict):
            continue
        bounds = context.get('bounds', ())
        if (target.get('kind') == 'source' and target.get('id') == identity['source_id']
                and context.get('channel', 0) == identity['channel'] and context.get('plane', 0) == identity['plane']
                and document.get('objects') and isinstance(bounds, (list, tuple)) and len(bounds) == 4
                and all(type(value) is int for value in bounds)):
            regions.append(bounds)
    return regions


def intersects_annotations(box, regions):
    x1, y1, x2, y2 = box
    for ax1, ay1, ax2, ay2 in regions:
        left, top, right, bottom = max(x1, ax1), max(y1, ay1), min(x2, ax2), min(y2, ay2)
        if left < right and top < bottom:
            return True
    return False


def _read_ownership(path):
    mask = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if mask is None:
        raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
    return mask > 0


def _preview_ownership(valid, box, step):
    """Project owned pixels onto the same source-aligned grid as the TIFF overview."""
    x1, y1, x2, y2 = box
    if step == 1:
        return x1, y1, valid
    aligned = np.pad(valid, ((y1 % step, -y2 % step), (x1 % step, -x2 % step)))
    height, width = aligned.shape
    projected = aligned.reshape(height // step, step, width // step, step).any(axis=(1, 3))
    return x1 // step, y1 // step, projected


def _boundary_image(base, dataset, step):
    """Project native ownership edges before downsampling, including excluded tiles."""
    manifest = service.dataset_manifest(dataset)
    height, width = manifest['image_shape']
    edges = np.zeros(((height + step - 1) // step, (width + step - 1) // step), np.uint8)
    kernel = np.ones((3, 3), np.uint8)
    for record in service.tile_records(dataset, manifest=manifest):
        box = tuple(record[key] for key in ('x1', 'y1', 'x2', 'y2'))
        x1, y1, x2, y2 = box
        owned = _read_ownership(tile_artifact_path(base, record, 'valid_mask')).astype(np.uint8)
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height and owned.shape == (y2-y1, x2-x1)):
            raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
        inside = cv2.erode(owned, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
        left, top, edge = _preview_ownership(owned != inside, box, step)
        h, w = edge.shape
        edges[top:top+h, left:left+w] |= edge
    rgba = np.zeros((*edges.shape, 4), np.uint8)
    rgba[cv2.dilate(edges, kernel) != 0] = (0, 24, 36, 155)
    rgba[edges != 0] = (71, 216, 255, 255)
    h, w = edges.shape
    return QtGui.QImage(rgba.data, w, h, w * 4, QtGui.QImage.Format.Format_RGBA8888).copy()


def _add_tile_number(viewer, preview, tile_id):
    """Center a screen-sized number inside the tile's projected ownership."""
    left, top, mask = preview
    padded = cv2.copyMakeBorder(mask.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT)
    distance = cv2.distanceTransform(padded, cv2.DIST_L2, 3)
    x, y = cv2.minMaxLoc(distance[1:-1, 1:-1])[3]

    badge = QtWidgets.QGraphicsRectItem()
    viewer.scene.addItem(badge)
    badge.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
    badge.setPos(left + x + 0.5, top + y + 0.5)
    badge.setZValue(13)  # Above the editable contour and its vertex handles.
    badge.setPen(QtGui.QPen(QtCore.Qt.PenStyle.NoPen))
    badge.setBrush(QtGui.QColor(30, 23, 17, 224))
    badge.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
    number = QtWidgets.QGraphicsSimpleTextItem(str(tile_id), badge)
    font = number.font()
    font.setBold(True)
    number.setFont(font)
    number.setBrush(QtGui.QColor('white'))
    number.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
    number.setPos(-number.boundingRect().center())
    badge.setRect(number.mapRectToParent(number.boundingRect()).adjusted(-3, -1, 3, 1))
    return badge


def _add_exclusion_overlay(viewer, preview, *, opacity=68):
    x, y, mask = preview
    height, width = mask.shape
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[mask] = (255, 153, 57, opacity)
    interior = cv2.erode(mask.astype(np.uint8), np.ones((3, 3), dtype=np.uint8),
                         borderType=cv2.BORDER_CONSTANT, borderValue=0)
    rgba[mask & (interior == 0), 3] = 200
    image = QtGui.QImage(rgba.tobytes(), width, height, width * 4, QtGui.QImage.Format.Format_RGBA8888).copy()
    item = viewer.scene.addPixmap(QtGui.QPixmap.fromImage(image))
    item.setPos(x, y)
    item.setZValue(0.5)
    item.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
    return item


class ReviewRow(NamedTuple):
    action: str
    tile_id: int
    box: tuple[int, int, int, int]
    inside: float
    mask_path: Path
    mask_revision: tuple
    training_path: Path
    eligible: bool
    ready_to_check: bool
    interior: bool
    restored: bool
    preview: tuple[int, int, np.ndarray] | None


def scan_outline(path, base, dataset, identity, points, guard, project_root, source_regions=(), *,
                 mode=KEEP_AREA, preview_step=None):
    revision = review_revision(path, base, dataset)
    signature = service.source_signature(path)
    if (any(signature[key] != identity[key] for key in ('size', 'mtime_ns'))
            or ('sha256' in identity and file_sha256(path, cached=True) != identity['sha256'])):
        raise ValueError(tr('The source TIFF changed since preparation. Prepare this source again.'))
    manifest = service.dataset_manifest(dataset)
    records = service.tile_records(dataset, manifest=manifest)
    outline = np.array(points, dtype=np.int32)
    height, width = manifest['image_shape']
    if (outline.ndim != 2 or outline.shape[1] != 2 or len(outline) < 3
            or np.any(outline < 0) or np.any(outline >= [width, height]) or cv2.contourArea(outline) == 0):
        raise ValueError(tr('Close a simple outline before reviewing tiles.'))
    info = inspect_tiff(path)
    rows = []
    with ExitStack() as resources:
        source = open_tiff_array(info, max_decode_bytes=256 * 1024**2)
        resources.callback(_close_mapping, source)
        raw = tiff_plane(source, info, identity['channel'], identity['plane'])
        if raw.shape != (height, width) or raw.dtype not in (np.uint8, np.uint16):
            raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
        raster = resources.enter_context(rasterized_outline(outline))
        labels = Path(dataset['labels_dir']) if dataset.get('labels_dir') else None
        for record in records:
            if record['excluded']:
                continue
            mask_path = tile_artifact_path(base, record, 'valid_mask')
            mask_revision = file_revision(mask_path)
            valid = _read_ownership(mask_path)
            owned = int(np.count_nonzero(valid))
            if owned != record.get('valid_pixels', owned):
                raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
            if not owned:
                continue
            box = tuple(record[key] for key in ('x1', 'y1', 'x2', 'y2'))
            stem = Path(record['filename']).stem
            yolo = labels / (stem + '.txt') if labels else None
            training = project_root / 'annotations' / stem / 'Training'
            protected = (record.get('exclusion_reason') == 'restored' or record.get('edit_reference')
                         or (yolo and yolo.is_file() and yolo.stat().st_size > 0)
                         or next(training.glob('Annotation_*/annotation.json'), None) is not None
                         or intersects_annotations(box, source_regions))
            action, inside = assess_tile(raw, box, valid, outline, guard, protected=bool(protected), mode=mode,
                                         raster=raster)
            interior = mode == KEEP_AREA and inside == owned and not touches_outline(valid, box, raster)
            if mode == KEEP_AREA:
                eligible = True
            else:
                eligible = inside == owned and action in ('candidate', 'signal', 'boundary', 'glare')
            if eligible or action not in ('inside', 'outside'):
                preview = _preview_ownership(valid, box, preview_step) if eligible and preview_step else None
                rows.append(ReviewRow(action, record['id'], box, 100 * inside / owned,
                                      mask_path, mask_revision, training, eligible, eligible and mode == KEEP_AREA,
                                      interior, record.get('exclusion_reason') == 'restored', preview))
    if revision != review_revision(path, base, dataset):
        raise ValueError(tr('The review inputs changed. Review the tiles again.'))
    return revision, sorted(rows, key=lambda row: (row.interior, not row.eligible,
                                                   row.action != 'candidate', row.tile_id))


class _Signals(QtCore.QObject):
    ready = Signal(object)
    failed = Signal(str)


class _ReadTask(QtCore.QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.signals = _Signals()

    def run(self):
        try:
            result = self.operation()
        except Exception as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.ready.emit(result)


class WallReviewDialog(QtWidgets.QDialog):
    def __init__(self, parent, project, dataset):
        super().__init__(parent)
        self.project, self.dataset = project, dataset
        self.path, self.base, self.identity = review_context(project, dataset)
        self.root = Path(project.path).parent
        self.channel, self.plane = self.identity['channel'], self.identity['plane']
        self.source = next(item for item in project.sources if item['id'] == self.identity['source_id'])
        self.outline_key = f'{self.channel}:{self.plane}'
        self.mode = KEEP_AREA
        self._drafts = {}
        self._inspected = set()
        self._tile_overlays = {}
        self._tile_numbers = {}
        self._detail_overlay = None
        self.result_ids = []
        self.step = self.revision = self._task = None
        self._detail_task = None
        self._review_key = None
        self._closed = False
        self.setWindowTitle(tr('Review by working area'))
        flags = QtCore.Qt.WindowType
        self.setWindowFlags(flags.Window | flags.WindowTitleHint | flags.WindowSystemMenuHint
                            | flags.WindowMinMaxButtonsHint | flags.WindowCloseButtonHint)
        self.setSizeGripEnabled(True)
        layout = QtWidgets.QVBoxLayout(self)
        modes = QtWidgets.QHBoxLayout()
        modes.addWidget(QtWidgets.QLabel(tr('Area to outline')))
        self.keep_area = QtWidgets.QRadioButton(tr('Working area'))
        self.noise_area = QtWidgets.QRadioButton(tr('Noisy area'))
        self.keep_area.setChecked(True)
        for button, mode in ((self.keep_area, KEEP_AREA), (self.noise_area, NOISE_AREA)):
            button.toggled.connect(lambda checked, mode=mode: self._set_mode(mode) if checked else None)
            modes.addWidget(button)
        self.include_border = QtWidgets.QCheckBox(tr('Exclude boundary tiles'))
        self.include_border.setChecked(TILE_VIEW_DEFAULTS['exclude_boundary_tiles'])
        self.include_border.toggled.connect(self._toggle_border)
        modes.addWidget(attach_help(self.include_border, 'wall_review'))
        modes.addStretch()
        self._boundary_layer = self._boundary_task = None
        self.boundaries = self._button('Tile boundaries', self._toggle_boundaries)
        self.boundaries.setCheckable(True)
        self.boundaries.setEnabled(False)
        modes.addWidget(self.boundaries)
        modes.addWidget(help_label('wall_review'))
        layout.addLayout(modes)
        self.mode_hint = QtWidgets.QLabel()
        self.mode_hint.setWordWrap(True)
        layout.addWidget(self.mode_hint)
        split = QtWidgets.QSplitter()
        split.setChildrenCollapsible(False)
        editor = QtWidgets.QWidget()
        editor_layout = QtWidgets.QVBoxLayout(editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        self.overview = ImageViewer(show_contour_readout=False)
        self.overview.set_view_help('wall_review')
        self.overview.clicked.connect(self._map_clicked)
        editor_layout.addWidget(self.overview, 1)
        outline_actions = QtWidgets.QHBoxLayout()
        self.draw = self._button('New outline', self._draw)
        self.draw.setProperty('buttonRole', 'draw')
        self.finish_outline = self._button('Close outline', self._finish)
        self.edit_outline = self._button('Edit outline', self._edit_outline)
        self.edit_outline.hide()
        self.finish_outline.setProperty('buttonRole', 'add')
        self.save = self._button('Save outline', self._save)
        self.save.setProperty('buttonRole', 'save')
        self.save.setProperty('primary', True)
        for button in (self.draw, self.finish_outline, self.edit_outline, self.save):
            outline_actions.addWidget(button)
        outline_actions.addStretch()
        editor_layout.addLayout(outline_actions)
        split.addWidget(editor)
        side = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        side.setChildrenCollapsible(False)
        self.tiles = QtWidgets.QListWidget()
        self.tiles.setWordWrap(True)
        self.tiles.setTextElideMode(QtCore.Qt.TextElideMode.ElideNone)
        self.tiles.setResizeMode(QtWidgets.QListView.ResizeMode.Adjust)
        self.tiles.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tiles.currentItemChanged.connect(self._inspect)
        self.tiles.itemChanged.connect(self._tile_check_changed)
        side.addWidget(self.tiles)
        self.detail = ImageViewer(empty_text=tr('Select a proposal to inspect the original pixels.'))
        side.addWidget(self.detail)
        side.setStretchFactor(1, 1)
        split.addWidget(side)
        split.setSizes([690, 470])
        layout.addWidget(split, 1)
        self.status = QtWidgets.QLabel(tr('Loading whole TIFF…'))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QtWidgets.QHBoxLayout()
        self.scan = self._button('Review tiles', self._scan)
        self.apply = self._button('Exclude checked tiles', self._accept_checked)
        self.apply.setProperty('buttonRole', 'clear')
        actions.addWidget(self.scan)
        actions.addStretch()
        actions.addWidget(self.apply)
        actions.addWidget(self._button('Close', self.reject))
        layout.addLayout(actions)
        self._navigation_shortcuts = []
        for widget in (self.scan, self.tiles, self.overview, self.detail):
            for key, direction in (('Left', -1), ('Up', -1), ('Right', 1), ('Down', 1)):
                shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), widget)
                shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
                shortcut.activated.connect(lambda direction=direction: self._navigate(direction))
                shortcut.setEnabled(False)
                self._navigation_shortcuts.append(shortcut)
        size = QtCore.QSize(1160, 740)
        screen = parent.screen() if parent is not None else self.screen()
        if screen is not None:
            available = screen.availableGeometry().size() - QtCore.QSize(32, 64)
            size = size.boundedTo(available)
        self.resize(size)
        self.overview.polygon.changed.connect(self._outline_changed)
        self._describe_mode()
        self._busy(lambda: read_tiff_view(self.path, self.channel, self.plane, 2400, preserve_uint16=True), self._overview)

    def _button(self, title, callback):
        button = QtWidgets.QPushButton(tr(title))
        button.setAutoDefault(False)
        button.clicked.connect(callback)
        return attach_help(button, 'wall_review')

    def _busy(self, operation, ready):
        self._task = _ReadTask(operation)
        self._task.signals.ready.connect(lambda value: self._finished(ready, value), QtCore.Qt.ConnectionType.QueuedConnection)
        self._task.signals.failed.connect(lambda error: self._finished(self.status.setText, error), QtCore.Qt.ConnectionType.QueuedConnection)
        self._outline_changed(clear=False)
        image_pool().start(self._task)

    def _finished(self, ready, value):
        if self._closed:
            return
        self._task = None
        self.overview.setEnabled(True)
        try:
            ready(value)
        except (OSError, ValueError, RuntimeError, TypeError) as error:
            self.status.setText(str(error))
        self._outline_changed(clear=False)

    def _overview(self, result):
        pixels, (width, height), step = result
        if list(service.dataset_manifest(self.dataset)['image_shape']) != [height, width]:
            raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
        self.source_width, self.source_height, self.step = width, height, step
        self.overview.set_image_frame(grayscale_image(pixels), tr('Whole TIFF overview'), original_size=(width, height))
        self.boundaries.setEnabled(True)
        self._load_outline()

    def _toggle_boundaries(self):
        if self._boundary_layer is not None:
            self._boundary_layer.setVisible(self.boundaries.isChecked())
            return
        if self._boundary_task is not None or not self.boundaries.isChecked():
            return
        base, dataset, step = self.base, self.dataset, self.step
        task = self._boundary_task = _ReadTask(lambda: _boundary_image(base, dataset, step))
        queued = QtCore.Qt.ConnectionType.QueuedConnection
        task.signals.ready.connect(self._boundaries_ready, queued)
        task.signals.failed.connect(self._boundaries_failed, queued)
        image_pool().start(task)

    def _boundaries_ready(self, image):
        self._boundary_task = None
        if self._closed:
            return
        layer = self._boundary_layer = self.overview.scene.addPixmap(QtGui.QPixmap.fromImage(image))
        layer.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        layer.setTransformationMode(QtCore.Qt.TransformationMode.SmoothTransformation)
        layer.setZValue(2)
        layer.setVisible(self.boundaries.isChecked())

    def _boundaries_failed(self, error):
        self._boundary_task = None
        if not self._closed:
            self.boundaries.setChecked(False)
            self.status.setText(error)

    def _saved_outlines(self):
        saved = (self.source.get('wall_outlines') or {}).get(self.outline_key, {})
        if saved.get('source') != self.identity:
            return {}
        regions = saved.get('regions')
        if isinstance(regions, dict):
            return regions
        # Earlier projects stored a single working-area outline.
        return {KEEP_AREA: saved['points']} if saved.get('points') else {}

    def _set_mode(self, mode):
        if mode == self.mode or self.step is None:
            return
        polygon = self.overview.polygon
        self._drafts[self.mode] = (tuple(polygon.points), polygon.closed)
        self.mode = mode
        self._clear_review()
        self._describe_mode()
        self._load_outline()

    def _describe_mode(self):
        self.include_border.setVisible(self.mode == KEEP_AREA)
        self.mode_hint.setText(tr('Outside tiles are checked. Boundary tiles touch or cross the outline. Both groups include restored tiles.'
                                  if self.mode == KEEP_AREA else
                                  'Review tiles wholly inside the noisy area. Keep tiles outside the outline.'))

    def _toggle_border(self, checked):
        if self.mode != KEEP_AREA:
            return
        self.overview._deliver_click()
        state = QtCore.Qt.CheckState
        with QtCore.QSignalBlocker(self.tiles):
            for index in range(self.tiles.count()):
                item = self.tiles.item(index)
                row = item.data(QtCore.Qt.ItemDataRole.UserRole)
                if row.ready_to_check and not row.interior and row.inside > 0:
                    item.setCheckState(state.Checked if checked else state.Unchecked)
                    self._sync_overlay(item)
        self._update_apply()

    def _load_outline(self):
        polygon = self.overview.polygon
        polygon.set_active(False)
        polygon.color = QtGui.QColor('#48dfb1' if self.mode == KEEP_AREA else '#fb8b85')
        polygon.start('path')
        if self.mode in self._drafts:
            points, closed = self._drafts[self.mode]
        else:
            stored = self._saved_outlines().get(self.mode, ())
            points = [QtCore.QPointF(x / self.step, y / self.step) for x, y in stored]
            closed = bool(points)
        if points:
            polygon._restore((points, closed))
        self.status.setText(tr('Outline ready. Save edits or review the tiles.' if closed else
                               'Click the image to add vertices. Save outline closes it and stores it in the project.'))

    def _draw(self):
        self._clear_review()
        self.overview.polygon.clear()
        self.overview.polygon.start('path')
        self.overview.view.setFocus()
        self.status.setText(tr('Click the image to add vertices. Save outline closes it and stores it in the project.'))

    def _outline_changed(self, *, clear=True):
        ready = self._task is None and self.step is not None
        polygon = self.overview.polygon
        enough = ready and len(polygon.points) >= 3
        self.keep_area.setEnabled(ready)
        self.noise_area.setEnabled(ready)
        self.draw.setEnabled(ready)
        self.finish_outline.setEnabled(enough and not polygon.closed)
        self.save.setEnabled(enough)
        self.scan.setEnabled(enough)
        self.tiles.setEnabled(ready)
        if clear and self.revision is not None and self._review_key != self._selection_key():
            self._clear_review()
        self._update_apply()

    def _clear_review(self):
        self.overview._cancel_click()
        self.overview.polygon.pass_through = False
        self.edit_outline.hide()
        self.finish_outline.show()
        self.revision = self._review_key = None
        self._inspected.clear()
        for shortcut in self._navigation_shortcuts:
            shortcut.setEnabled(False)
        self.tiles.clear()
        for layer in (self._tile_overlays, self._tile_numbers):
            for item in layer.values():
                self.overview.scene.removeItem(item)
            layer.clear()
        self.overview.set_polygons([])
        self._detail_overlay = None
        self.detail.clear(tr('Select a proposal to inspect the original pixels.'))
        self._update_apply()

    def _geometry(self):
        polygon = self.overview.polygon
        return tuple((point.x(), point.y()) for point in polygon.points) if polygon.closed else ()

    def _selection_key(self):
        return self.mode, self._geometry()

    def _finish(self):
        try:
            self._complete_outline()
        except ValueError as error:
            self.status.setText(str(error))
        else:
            self.status.setText(tr('Outline ready. Save edits or review the tiles.'))

    def _complete_outline(self):
        """Validate the actual source-pixel polygon and close it by mouse action."""
        polygon = self.overview.polygon
        points = []
        for vertex in polygon.points:
            point = (min(self.source_width - 1, max(0, round(vertex.x() * self.step))),
                     min(self.source_height - 1, max(0, round(vertex.y() * self.step))))
            if not points or points[-1] != point:
                points.append(point)
        if len(points) > 1 and points[-1] == points[0]:
            points.pop()
        if contour_geometry(points, True)[1] is None:
            raise ValueError(tr('Draw at least three vertices without crossing the outline.'))
        scene_points = [QtCore.QPointF(x / self.step, y / self.step) for x, y in points]
        if not polygon.closed:
            polygon.close_contour()
        if polygon.points != scene_points:
            polygon._restore((scene_points, True))
        return [list(point) for point in points]

    def _save(self):
        try:
            points = self._complete_outline()
            self._persist_outline(points)
        except (OSError, ValueError, RuntimeError, TypeError) as error:
            self.status.setText(tr('Could not save the outline: {reason}', reason=error))
        else:
            self.status.setText(tr('Outline saved in the project. Select Review tiles to see proposals.'))

    def _persist_outline(self, points):
        signature = service.source_signature(self.path)
        if (any(signature[key] != self.identity[key] for key in ('size', 'mtime_ns'))
                or ('sha256' in self.identity and file_sha256(self.path, cached=True) != self.identity['sha256'])):
            raise ValueError(tr('The source TIFF changed since preparation. Prepare this source again.'))
        saved = dict(source=self.identity, regions={**self._saved_outlines(), self.mode: points})
        previous = self.source.get('wall_outlines')
        if saved != (previous or {}).get(self.outline_key):
            self.source['wall_outlines'] = {**(previous or {}), self.outline_key: saved}
            try:
                self.project.save()
            except Exception:
                if previous is None:
                    self.source.pop('wall_outlines')
                else:
                    self.source['wall_outlines'] = previous
                raise

    def _scan(self):
        try:
            points = self._complete_outline()
        except ValueError as error:
            self.status.setText(str(error))
            return
        selection = self._selection_key()
        self._clear_review()
        self.status.setText(tr('Reviewing the source pixels and tile ownership…'))
        self.overview.setEnabled(False)
        self._busy(lambda: scan_outline(self.path, self.base, self.dataset, self.identity, points, 2 * self.step,
                                        self.root, annotated_source_regions(self.project, self.identity),
                                        mode=selection[0], preview_step=self.step),
                   lambda result: self._show_results(selection, result))

    def _show_results(self, selection, result):
        if selection != self._selection_key():
            raise ValueError(tr('The review inputs changed. Review the tiles again.'))
        revision, rows = result
        review_titles = {'candidate': 'Proposed exclusion', 'signal': 'Inspect · possible structure',
                         'boundary': 'Inspect · close to the outline', 'glare': 'Inspect · bright area'}
        outside_titles = {'candidate': 'Outside the outline', 'signal': 'Outside · possible structure',
                          'boundary': 'Outside · close to the outline', 'glare': 'Outside · bright area',
                          'protected': 'Outside · saved annotation, edit or decision'}
        working_area = selection[0] == KEEP_AREA
        for row in rows:
            if row.interior:
                title = ('Inside · saved annotation, edit or decision' if row.action == 'protected'
                         else 'Inside the working area')
            elif row.ready_to_check and row.restored:
                title = 'Restored · outside' if row.inside == 0 else 'Restored · boundary'
            elif row.ready_to_check and row.inside == 0:
                title = outside_titles[row.action]
            elif row.ready_to_check:
                title = ('Boundary · saved annotation, edit or decision' if row.action == 'protected'
                         else 'Boundary tile')
            elif row.eligible:
                title = review_titles[row.action]
            elif row.action == 'protected':
                title = 'Keep · saved edit or annotation'
            elif 0 < row.inside < 100:
                title = 'Keep · crosses the outline'
            else:
                title = 'Keep · bright area'
            item = QtWidgets.QListWidgetItem(tr('Tile {id} · {reason}', id=row.tile_id, reason=tr(title)))
            item.setToolTip(tr('{inside:.1f}% of owned pixels inside the outline', inside=row.inside))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, row)
            checked = row.ready_to_check and not row.interior and (row.inside == 0 or self.include_border.isChecked())
            if row.ready_to_check:
                item.setCheckState(QtCore.Qt.CheckState.Checked if checked else QtCore.Qt.CheckState.Unchecked)
            else:
                item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            self.tiles.addItem(item)
            if not row.interior:
                self._sync_overlay(item)
        self.revision = revision
        self._review_key = selection
        self.overview.polygon.pass_through = bool(rows)
        self.edit_outline.setVisible(bool(rows))
        self.finish_outline.setVisible(not rows)
        for shortcut in self._navigation_shortcuts:
            shortcut.setEnabled(bool(rows))
        if rows:
            self.scan.setEnabled(True)
            self.scan.setFocus()
        candidates = sum(row.eligible and row.action == 'candidate' for row in rows)
        manual = sum(row.eligible and row.action != 'candidate' for row in rows)
        if working_area and candidates + manual:
            self.status.setText(tr('Click a tile on the map to toggle exclusion. Only checked tiles are highlighted in orange.'))
        elif candidates or manual:
            self.status.setText(tr('Proposals: {candidates}. Manual review: {manual}. Open the original crop before checking a tile.',
                                   candidates=candidates, manual=manual))
        else:
            self.status.setText(tr('No eligible exclusions for this outline.'))

    def _edit_outline(self):
        self._clear_review()
        self.status.setText(tr('Outline ready. Save edits or review the tiles.'))
        self.overview.view.setFocus()

    def _map_clicked(self, x, y):
        if self._closed or self._task is not None or self.revision is None:
            return
        # The TIFF preview samples every step pixels, including a partial last cell.
        def native(value, size):
            span = ((size + self.step - 1) // self.step) * self.step
            return min(size - 1, int(value * span / size))

        x, y = native(x, self.source_width), native(y, self.source_height)
        for index in range(self.tiles.count()):
            item = self.tiles.item(index)
            row = item.data(QtCore.Qt.ItemDataRole.UserRole)
            x1, y1, x2, y2 = row.box
            if not row.eligible or not (x1 <= x < x2 and y1 <= y < y2):
                continue
            try:
                if file_revision(row.mask_path) != row.mask_revision:
                    raise ValueError
                mask = row.preview[2] if self.step == 1 else _read_ownership(row.mask_path)
                if not mask[y - y1, x - x1]:
                    continue
            except (OSError, ValueError, IndexError, cv2.error):
                self._clear_review()
                self.status.setText(tr('The review inputs changed. Review the tiles again.'))
                return
            self.tiles.setCurrentItem(item)
            self.tiles.scrollToItem(item)
            if row.ready_to_check or row.tile_id in self._inspected:
                state = QtCore.Qt.CheckState
                item.setCheckState(state.Unchecked if item.checkState() == state.Checked else state.Checked)
            return

    def _navigate(self, direction):
        row = self.tiles.currentRow()
        target = 0 if row < 0 else row + direction
        if 0 <= target < self.tiles.count():
            self.tiles.setCurrentRow(target)
            self.tiles.scrollToItem(self.tiles.currentItem())

    def _inspect(self, item, _previous):
        if item is None or self._task is not None:
            return
        row = item.data(QtCore.Qt.ItemDataRole.UserRole)
        x1, y1, x2, y2 = row.box
        display_box = [(x / self.source_width, y / self.source_height) for x, y in
                       ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
        self.overview.set_polygons([dict(class_id=1, points=display_box)])
        self._detail_overlay = None
        self.detail.clear(tr('Loading original pixels…'))
        if self._detail_task is None:
            task = _ReadTask(lambda: self._read_detail(row))
            self._detail_task = task
            queued = QtCore.Qt.ConnectionType.QueuedConnection
            task.signals.ready.connect(lambda result: self._detail_finished(item, row, result), queued)
            task.signals.failed.connect(lambda error: self._detail_finished(item, row, None, error), queued)
            image_pool().start(task)

    def _detail_finished(self, item, row, result, error=None):
        self._detail_task = None
        if self._closed:
            return
        current = self.tiles.currentItem()
        if current is not item:
            self._inspect(current, item)
            return
        if error is not None:
            self.detail.clear(error)
            return
        try:
            self._show_detail(item, row, result)
        except (OSError, ValueError, RuntimeError, TypeError) as failure:
            self.detail.clear(str(failure))

    def _read_detail(self, row):
        pixels = read_tiff_region(self.path, self.channel, self.plane, row.box)
        if not row.eligible:
            return pixels, None
        height, width = pixels.shape
        step = (max(height, width) + 1799) // 1800
        owned = _read_ownership(row.mask_path)
        if owned.shape != pixels.shape:
            raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
        return pixels, _preview_ownership(owned, (0, 0, width, height), step)

    def _show_detail(self, item, row, result):
        pixels, preview = result
        if row.ready_to_check:
            caption = 'Original crop · only checked tiles will be excluded'
        elif row.eligible:
            caption = 'Original crop · check only when there are no measurable objects'
        else:
            caption = 'Original crop · keep measurable fibers'
        self.detail.set_grayscale_pixels(pixels, tr(caption))
        if preview is not None:
            self._detail_overlay = _add_exclusion_overlay(self.detail, preview, opacity=24)
            height, width = pixels.shape
            mask_height, mask_width = preview[2].shape
            self._detail_overlay.setTransform(QtGui.QTransform.fromScale(width / mask_width, height / mask_height))
            self._detail_overlay.setVisible(item.checkState() == QtCore.Qt.CheckState.Checked)
        if row.eligible and not row.ready_to_check and row.tile_id not in self._inspected:
            self._inspected.add(row.tile_id)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)

    def _tile_check_changed(self, item):
        self._sync_overlay(item)
        self._update_apply()

    def _sync_overlay(self, item):
        row = item.data(QtCore.Qt.ItemDataRole.UserRole)
        checked = item.checkState() == QtCore.Qt.CheckState.Checked
        if row.preview is not None and row.tile_id not in self._tile_overlays:
            self._tile_overlays[row.tile_id] = _add_exclusion_overlay(self.overview, row.preview)
            self._tile_numbers[row.tile_id] = _add_tile_number(self.overview, row.preview, row.tile_id)
        overlay = self._tile_overlays.get(row.tile_id)
        if overlay is not None:
            overlay.setVisible(checked)
            self._tile_numbers[row.tile_id].setVisible(checked)
        if item is self.tiles.currentItem() and self._detail_overlay is not None:
            self._detail_overlay.setVisible(checked)

    def _checked(self):
        rows = []
        for i in range(self.tiles.count()):
            item = self.tiles.item(i)
            if item.checkState() == QtCore.Qt.CheckState.Checked:
                row = item.data(QtCore.Qt.ItemDataRole.UserRole)
                if row.eligible and (row.ready_to_check or row.tile_id in self._inspected):
                    rows.append(row)
        return rows

    def _update_apply(self, *_):
        count = len(self._checked())
        self.apply.setEnabled(self._task is None and self.revision is not None and count > 0)
        self.apply.setText(tr('Exclude checked tiles ({count})', count=count) if count else tr('Exclude checked tiles'))

    def _accept_checked(self):
        if self.overview._pending_click is not None:
            # Show the last map choice before allowing a batch to be confirmed.
            self.overview._deliver_click()
            return
        checked = self._checked()
        try:
            regions = annotated_source_regions(self.project, self.identity)
            if (not checked or self._review_key != self._selection_key()
                    or self.revision != review_revision(self.path, self.base, self.dataset)
                    or any(file_revision(row.mask_path) != row.mask_revision
                           or (row.action != 'protected' and (
                               next(row.training_path.glob('Annotation_*/annotation.json'), None) is not None
                               or intersects_annotations(row.box, regions))) for row in checked)):
                raise ValueError(tr('The review inputs changed. Review the tiles again.'))
        except (OSError, ValueError) as error:
            self._clear_review()
            self.status.setText(str(error))
            return
        self.result_ids = [row.tile_id for row in checked]
        self.accept()

    def done(self, result):
        self._closed = True
        super().done(result)
