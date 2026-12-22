"""Read-only browser for examples recorded in a local training snapshot."""
import numpy as np

from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .image_levels import display_image, grayscale_image
from .qt import QtCore, QtGui, QtWidgets
from .segmentation_runs import model_root
from .segmentation_snapshot import load_sample, load_snapshot_manifest
from . import segmentation_ui_text as segmentation_ui_text  # Registers the localized controls.
from .storage_names import filesystem_path
from .table_style import configure_table
from .widgets import ImageViewer


_TOPIC = 'view_training_snapshot'
_SPLITS = {'train': 'Training examples', 'validation': 'Validation', 'test': 'Final test',
           'retired_test': 'Retired final test', 'unassigned': 'Unassigned'}


def _mask_frame(base, mask):
    """Compose a display overlay on the native pixel grid."""
    height, width = mask.shape
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[mask] = (255, 80, 149, 145)
    overlay = QtGui.QImage(rgba.data, width, height, rgba.strides[0], QtGui.QImage.Format.Format_RGBA8888)
    frame = base.convertToFormat(QtGui.QImage.Format.Format_RGB32)
    painter = QtGui.QPainter(frame)
    painter.drawImage(0, 0, overlay)
    painter.end()
    return frame


class TrainingSnapshotViewer(QtWidgets.QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.directory = filesystem_path(model_root(editor.project.workspace) / 'Snapshots')
        self._samples = []
        self.setWindowTitle(tr('Training snapshot viewer'))
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint, True)
        screen = self.screen()
        size = QtCore.QSize(1100, 760)
        self.resize(size.boundedTo(screen.availableGeometry().size() - QtCore.QSize(36, 64)) if screen else size)

        layout = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QHBoxLayout()
        label = QtWidgets.QLabel(tr('Training snapshot'))
        self.snapshots = QtWidgets.QComboBox()
        self.snapshots.setPlaceholderText(tr('No saved training snapshot'))
        label.setBuddy(self.snapshots)
        header.addWidget(label)
        header.addWidget(self.snapshots, 1)
        header.addWidget(image_help_button(self, _TOPIC, get_language()))
        layout.addLayout(header)
        install_image_help(self, _TOPIC, get_language())

        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        self.examples = QtWidgets.QTableWidget(0, 3)
        configure_table(self.examples)
        self.examples.setHorizontalHeaderLabels([tr(label) for label in ('Snapshot source', 'Snapshot split', 'Sample ID')])
        self.examples.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.examples.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.examples.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.examples.verticalHeader().hide()
        header = self.examples.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        split.addWidget(self.examples)

        images = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        images.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        images.setChildrenCollapsible(False)
        self.baseline_view = self._pane(images, 'Original SAM mask')
        self.target_view = self._pane(images, 'Reviewed mask')
        images.setStretchFactor(0, 1)
        images.setStretchFactor(1, 1)
        images.setSizes([1, 1])
        split.addWidget(images)
        split.setStretchFactor(1, 1)
        split.setSizes([170, 500])
        layout.addWidget(split, 1)

        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.snapshots.currentIndexChanged.connect(self._show_snapshot)
        self.examples.currentCellChanged.connect(self._show_sample)

    def _pane(self, splitter, title):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QtWidgets.QLabel(tr(title)))
        viewer = ImageViewer(show_contour_readout=False)
        viewer.set_view_help(_TOPIC)
        layout.addWidget(viewer, 1)
        splitter.addWidget(panel)
        return viewer

    def refresh(self):
        current = self.snapshots.currentData()
        prefix = 'Snapshot_'
        folders = sorted((path for path in self.directory.glob(prefix + '*')
                          if path.is_dir() and not path.is_symlink() and path.name.removeprefix(prefix).isdecimal()),
                         key=lambda path: int(path.name.removeprefix(prefix)), reverse=True)
        with QtCore.QSignalBlocker(self.snapshots):
            self.snapshots.clear()
            for path in folders:
                self.snapshots.addItem(path.name, str(path))
            previous = self.snapshots.findData(current) if current else -1
            self.snapshots.setCurrentIndex(previous if previous >= 0 else (0 if folders else -1))
        self._show_snapshot()

    def _show_snapshot(self, *_):
        path = self.snapshots.currentData()
        self._samples = []
        self._clear_images()
        self.status.setToolTip('')
        with QtCore.QSignalBlocker(self.examples):
            self.examples.setRowCount(0)
            if not path:
                self.status.setText(tr('Create a snapshot in Dataset → Train segmentation model… to view examples.'))
                return
            try:
                manifest = load_snapshot_manifest(path)
                contexts = {row['id']: row['context'] for row in manifest['regions']}
                synthetic = manifest.get('synthetic', {})
                for tile in synthetic.get('tiles',[]):
                    contexts[tile['id']] = dict(source_name=tr('Synthetic tile')+' · '+synthetic['generation'],
                                                 tile_name=tile['name'])
                samples = manifest['samples']
                rows = []
                for sample in samples:
                    context = contexts[sample['region_id']]
                    source = context.get('source_name') or sample['source_id']
                    if context.get('tile_name'):
                        source += ' · ' + context['tile_name']
                    split = sample['split']
                    rows.append((source, tr(_SPLITS.get(split, split)), sample['id']))
            except (OSError, ValueError, KeyError, TypeError) as error:
                self.status.setText(tr('Could not read the training snapshot.'))
                self.status.setToolTip(str(error))
                return
            self._samples = samples
            self.examples.setRowCount(len(rows))
            for index, row in enumerate(rows):
                for column, value in enumerate(row):
                    item = QtWidgets.QTableWidgetItem(value)
                    item.setToolTip(value)
                    self.examples.setItem(index, column, item)
        if rows:
            self.examples.setCurrentCell(0, 0)
        else:
            self.status.setText(tr('This snapshot contains no examples.'))

    def _clear_images(self, message='Select an example to view its masks.'):
        self.baseline_view.clear(tr(message))
        self.target_view.clear(tr(message))

    def _show_sample(self, row, *_):
        self._clear_images()
        self.status.setToolTip('')
        if not 0 <= row < len(self._samples):
            self.status.clear()
            return
        sample = self._samples[row]
        if sample['split'] in ('test', 'retired_test'):
            message = 'Final-test masks are hidden in this viewer.'
            self._clear_images(message)
            self.status.setText(tr(message))
            return
        try:
            data = load_sample(self.snapshots.currentData(), sample)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.setText(tr('Could not read this saved example.'))
            self.status.setToolTip(str(error))
            return
        pixels, valid = data['image'], data['valid']
        black = int(pixels.min(where=valid, initial=np.iinfo(pixels.dtype).max))
        white = int(pixels.max(where=valid, initial=0))
        # Both panes use the same display range, including low-signal uint16 images.
        base = display_image(grayscale_image(pixels), (black, white) if black < white else None)
        self.target_view.set_image_frame(_mask_frame(base, data['target']), '')
        if 'baseline' in data:
            self.baseline_view.set_image_frame(_mask_frame(base, data['baseline']), '')
        else:
            self.baseline_view.clear(tr('No original SAM mask was saved for this example.'))
        delta = sample.get('review_delta')
        self.status.setText(tr('Known pixels {known} · Target pixels {target}' if sample.get('synthetic')
                               else 'Reviewed pixels: {known} · Target pixels: {target}',
                               known=sample['known_pixels'], target=sample['target_pixels'])
                            + (' · ' + tr('Added: {added} · Removed: {removed}',
                                          added=delta['added_pixels'], removed=delta['removed_pixels']) if delta else ''))
