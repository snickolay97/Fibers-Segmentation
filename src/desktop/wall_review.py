"""Review exclusions against a saved outline of the project-owned TIFF."""

from pathlib import Path

import cv2
import numpy as np

from src.black_tiles import STATE_FILE
from src.image_io import _close_mapping, inspect_tiff, open_tiff_array, read_tiff_region, read_tiff_view, tiff_plane
from src.partition_geometry import find_dataset_manifest
from src.tile_edits import ACTIVE_EDITS_FILE, tile_artifact_path
from src.tile_wall import assess_tile
from . import service
from .file_revision import file_revision
from .help import attach_help
from .i18n import tr
from .image_polygon import contour_geometry
from .qt import QtCore, QtWidgets, Signal
from .widgets import ImageViewer, image_pool
from . import wall_review_text  # Register translations for the dialog and errors.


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
    from .training_annotations import list_sessions
    regions = []
    for document in list_sessions(project):
        context = document.get('context') or {}
        bounds = context.get('bounds', ())
        if (context.get('target') == dict(kind='source', id=identity['source_id'])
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


def scan_outline(path, base, dataset, identity, points, guard, project_root, source_regions=()):
    revision = review_revision(path, base, dataset)
    signature = service.source_signature(path)
    if any(signature[key] != identity[key] for key in ('size', 'mtime_ns')):
        raise ValueError(tr('The source TIFF changed since preparation. Prepare this source again.'))
    manifest = service.dataset_manifest(dataset)
    records = service.tile_records(dataset, manifest=manifest)
    outline = np.array(points, dtype=np.int32)
    height, width = manifest['image_shape']
    if (outline.ndim != 2 or outline.shape[1] != 2 or len(outline) < 3
            or np.any(outline < 0) or np.any(outline >= [width, height]) or cv2.contourArea(outline) == 0):
        raise ValueError(tr('Close a simple outline before reviewing tiles.'))
    info = inspect_tiff(path)
    source = open_tiff_array(info, max_decode_bytes=256 * 1024**2)
    rows = []
    try:
        raw = tiff_plane(source, info, identity['channel'], identity['plane'])
        if raw.shape != (height, width) or raw.dtype not in (np.uint8, np.uint16):
            raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
        labels = Path(dataset['labels_dir']) if dataset.get('labels_dir') else None
        for record in records:
            if record['excluded']:
                continue
            mask_path = tile_artifact_path(base, record, 'valid_mask')
            mask_revision = file_revision(mask_path)
            mask = cv2.imdecode(np.fromfile(mask_path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if mask is None:
                raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
            valid = mask > 0
            if valid.sum() != record.get('valid_pixels', valid.sum()):
                raise ValueError(tr('The TIFF and prepared tile grids do not match.'))
            if not valid.any():
                continue
            box = tuple(record[key] for key in ('x1', 'y1', 'x2', 'y2'))
            stem = Path(record['filename']).stem
            yolo = labels / (stem + '.txt') if labels else None
            training = project_root / 'annotations' / stem / 'Training'
            protected = (record.get('exclusion_reason') == 'restored' or record.get('edit_reference')
                         or (yolo and yolo.is_file() and yolo.stat().st_size > 0)
                         or next(training.glob('Annotation_*/annotation.json'), None) is not None
                         or intersects_annotations(box, source_regions))
            action, inside = assess_tile(raw, box, valid, outline, guard, protected=bool(protected))
            if action != 'inside':
                rows.append((action, record['id'], box, 100 * inside / valid.sum(), mask_path, mask_revision, training))
    finally:
        _close_mapping(source)
    if revision != review_revision(path, base, dataset):
        raise ValueError(tr('The review inputs changed. Review the tiles again.'))
    return revision, sorted(rows, key=lambda row: (row[0] != 'candidate', row[1]))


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
        self.result_ids = []
        self.step = self.revision = self._task = None
        self._review_geometry = None
        self._closed = False
        self.setWindowTitle(tr('Review by working area'))
        self.resize(1160, 740)
        layout = QtWidgets.QVBoxLayout(self)
        self.status = QtWidgets.QLabel(tr('Loading whole TIFF…'))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        split = QtWidgets.QSplitter()
        self.overview = ImageViewer()
        split.addWidget(self.overview)
        side = QtWidgets.QWidget()
        side_layout = QtWidgets.QVBoxLayout(side)
        self.tiles = QtWidgets.QListWidget()
        self.tiles.currentItemChanged.connect(self._inspect)
        self.tiles.itemChanged.connect(self._update_apply)
        side_layout.addWidget(self.tiles, 1)
        self.detail = ImageViewer(empty_text=tr('Select a proposal to inspect the original pixels.'))
        side_layout.addWidget(self.detail, 2)
        split.addWidget(side)
        split.setSizes([690, 470])
        layout.addWidget(split, 1)
        actions = QtWidgets.QHBoxLayout()
        self.draw = QtWidgets.QPushButton(tr('Draw a new outline'))
        self.draw.clicked.connect(self._draw)
        self.scan = QtWidgets.QPushButton(tr('Save outline and review tiles'))
        attach_help(self.scan, 'wall_review')
        self.scan.clicked.connect(self._scan)
        self.apply = QtWidgets.QPushButton(tr('Confirm checked exclusions'))
        self.apply.clicked.connect(self._accept_checked)
        close = QtWidgets.QPushButton(tr('Close'))
        close.clicked.connect(self.reject)
        for button in (self.draw, self.scan, self.apply, close):
            button.setAutoDefault(False)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.overview.polygon.changed.connect(self._outline_changed)
        self._busy(lambda: read_tiff_view(self.path, self.channel, self.plane, 2400, preserve_uint16=True), self._overview)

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
        self.overview.view.setEnabled(True)
        try:
            ready(value)
        except (OSError, ValueError, TypeError) as error:
            self.status.setText(str(error))
        self._outline_changed(clear=False)

    def _overview(self, result):
        pixels, _, self.step = result
        self.height, self.width = service.dataset_manifest(self.dataset)['image_shape']
        self.overview.set_grayscale_pixels(pixels, tr('Whole TIFF · click vertices around the working area.'))
        saved = (self.source.get('wall_outlines') or {}).get(self.outline_key, {})
        if saved.get('source') == self.identity and saved.get('points'):
            polygon = self.overview.polygon
            polygon.set_active(True)
            polygon.points = [QtCore.QPointF(x / self.step, y / self.step) for x, y in saved['points']]
            polygon.closed = True
            polygon._redraw()
        else:
            self._draw()
        self.status.setText(tr('Click vertices around the working area. Double-click or press Enter to close the outline.'))

    def _draw(self):
        self.overview.polygon.clear()
        self.overview.polygon.start('path')

    def _outline_changed(self, *, clear=True):
        ready = self._task is None and self.step is not None
        self.draw.setEnabled(ready)
        self.scan.setEnabled(ready and self.overview.polygon.closed)
        self.tiles.setEnabled(ready)
        if clear and self.revision is not None and self._review_geometry != self._geometry():
            self.revision = None
            self.tiles.clear()
        self._update_apply()

    def _geometry(self):
        polygon = self.overview.polygon
        return tuple((point.x(), point.y()) for point in polygon.points) if polygon.closed else ()

    def _scan(self):
        polygon = self.overview.polygon
        geometry = self._geometry()
        if contour_geometry(geometry, True)[1] is None:
            self.status.setText(tr('Close a simple outline before reviewing tiles.'))
            return
        points = [[min(self.width - 1, max(0, round(p.x() * self.step))),
                   min(self.height - 1, max(0, round(p.y() * self.step)))] for p in polygon.points]
        self.revision = None
        self.tiles.clear()
        self.status.setText(tr('Reviewing the source pixels and tile ownership…'))
        self.overview.view.setEnabled(False)
        self._busy(lambda: scan_outline(self.path, self.base, self.dataset, self.identity, points, 2 * self.step,
                                        self.root, annotated_source_regions(self.project, self.identity)),
                   lambda result: self._show_results(points, geometry, result))

    def _show_results(self, points, geometry, result):
        if geometry != self._geometry():
            raise ValueError(tr('The review inputs changed. Review the tiles again.'))
        saved = dict(source=self.identity, points=points)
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
        self.revision, rows = result
        self._review_geometry = geometry
        titles = {'candidate': 'Proposed exclusion', 'protected': 'Keep · saved edit or annotation',
                  'signal': 'Keep · possible structure', 'boundary': 'Keep · near or across the outline',
                  'glare': 'Keep · bright area'}
        for row in rows:
            action, tile_id, _, inside, *_ = row
            item = QtWidgets.QListWidgetItem(tr('Tile {id} · {reason} · {inside:.1f}% inside',
                                               id=tile_id, reason=tr(titles[action]), inside=inside))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, row)
            self.tiles.addItem(item)
        self.status.setText(tr('{count} proposed exclusions. Inspect each original crop before checking it.',
                               count=sum(row[0] == 'candidate' for row in rows)))

    def _inspect(self, item, _previous):
        if item is None or self._task is not None:
            return
        action, _, box, *_ = item.data(QtCore.Qt.ItemDataRole.UserRole)
        x1, y1, x2, y2 = box
        display_box = [(x / self.width, y / self.height) for x, y in
                       ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
        self.overview.set_polygons([dict(class_id=1, points=display_box)])
        self.detail.clear(tr('Loading original pixels…'))
        self._busy(lambda: read_tiff_region(self.path, self.channel, self.plane, box),
                   lambda pixels: self._show_detail(item, action, pixels))

    def _show_detail(self, item, action, pixels):
        if item is not self.tiles.currentItem():
            return
        self.detail.set_grayscale_pixels(pixels, tr('Original crop · leave unchecked if a measurable object is visible.'))
        if action == 'candidate' and item.checkState() != QtCore.Qt.CheckState.Checked:
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)

    def _checked(self):
        return [self.tiles.item(i).data(QtCore.Qt.ItemDataRole.UserRole) for i in range(self.tiles.count())
                if self.tiles.item(i).checkState() == QtCore.Qt.CheckState.Checked]

    def _update_apply(self, *_):
        self.apply.setEnabled(self._task is None and self.revision is not None and bool(self._checked()))

    def _accept_checked(self):
        checked = self._checked()
        try:
            regions = annotated_source_regions(self.project, self.identity)
            if (not checked or self._review_geometry != self._geometry()
                    or self.revision != review_revision(self.path, self.base, self.dataset)
                    or any(row[0] != 'candidate' or file_revision(row[4]) != row[5]
                           or next(row[6].glob('Annotation_*/annotation.json'), None) is not None
                           or intersects_annotations(row[2], regions) for row in checked)):
                raise ValueError(tr('The review inputs changed. Review the tiles again.'))
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
            self.revision = None
            self._update_apply()
            return
        self.result_ids = [row[1] for row in checked]
        self.accept()

    def done(self, result):
        self._closed = True
        super().done(result)
