"""Explicit per-component approval on the native rectangle before measurement."""
import numpy as np

from .help import image_help_button, install_image_help
from .i18n import get_language, tr
from .qt import QtCore, QtGui, QtWidgets as Q
from .roi_manager import _button, _row
from .widgets import ImageViewer


_CHECK = QtCore.Qt.CheckState


class ReviewDialog(Q.QDialog):
    def __init__(self, parent, draft):
        super().__init__(parent)
        self.draft = draft
        self.skipped = False
        info = draft.identity['source']
        self.setWindowTitle(tr('Review file · {name}', name=info['name']))
        screen = self.screen().availableGeometry()
        self.resize(min(1150, int(.93*screen.width())), min(720, int(.88*screen.height())))
        self.setSizeGripEnabled(True)
        layout = Q.QVBoxLayout(self)
        text = ('Approve the objects to measure. Select a row or click a mask to locate it.'
                if draft.slices else 'No objects passed the filters. Continue to save an empty table.')
        message = Q.QLabel(tr(text))
        message.setWordWrap(True)
        _row(layout, message, None, image_help_button(self, 'recipes', get_language()))
        install_image_help(self, 'recipes', get_language())
        split = Q.QSplitter()
        layout.addWidget(split, 1)
        self.viewer = ImageViewer(show_contour_readout=False)
        split.addWidget(self.viewer)
        x, y = info['bbox'][:2]
        self.viewer.set_grayscale_pixels(draft.pixels, f"C{info['channel']} · ({x}, {y}) px")
        # Bound memory to one display layer. Amber selection uses a separate cropped overlay.
        h, w = draft.labels.shape
        rgba = np.zeros((h, w, 4), dtype=np.uint8)
        rgba[draft.labels > 0] = (0, 208, 225, 95)
        image = QtGui.QImage(rgba.data, w, h, 4*w, QtGui.QImage.Format.Format_RGBA8888)
        self.overlay = self.viewer.scene.addPixmap(QtGui.QPixmap.fromImage(image))
        self.viewer.clicked.connect(self._locate)
        column = Q.QWidget()
        side = Q.QVBoxLayout(column)
        split.addWidget(column)
        split.setStretchFactor(0, 1)
        show = Q.QCheckBox(tr('Candidate masks'))
        show.setChecked(True)
        show.toggled.connect(self.overlay.setVisible)
        side.addWidget(show)
        self.items = Q.QListWidget()
        areas = np.bincount(draft.labels.ravel())
        for ident, area in enumerate(areas[1:], 1):
            item = Q.QListWidgetItem(f'#{ident}   ·   {area} px²')
            item.setCheckState(_CHECK.Unchecked)
            self.items.addItem(item)
        self.items.currentRowChanged.connect(self._highlight)
        self.items.itemChanged.connect(self._update)
        side.addWidget(self.items)
        side.addWidget(_button('Approve all', lambda: self._mark(_CHECK.Checked)))
        side.addWidget(_button('Clear approvals', lambda: self._mark(_CHECK.Unchecked)))
        self.submit = _button('Measure approved' if draft.slices else 'Save empty table', self.accept)
        self.submit.setProperty('primary', True)
        _row(layout, _button('Stop batch', self.reject), None, _button('Skip file', self._skip), self.submit)
        self._update()

    def approved(self):
        return [i+1 for i in range(self.items.count()) if self.items.item(i).checkState() == _CHECK.Checked]

    def _mark(self, state):
        with QtCore.QSignalBlocker(self.items):
            for index in range(self.items.count()):
                self.items.item(index).setCheckState(state)
        self._update()

    def _update(self):
        self.submit.setEnabled(not self.items.count() or bool(self.approved()))

    def _skip(self):
        self.skipped = True
        self.reject()

    def _locate(self, x, y):
        labels = self.draft.labels
        if 0 <= x < labels.shape[1] and 0 <= y < labels.shape[0] and labels[int(y), int(x)]:
            self.items.setCurrentRow(int(labels[int(y), int(x)])-1)

    def _highlight(self, index):
        if index < 0:
            return
        ys, xs = self.draft.slices[index]
        h, w = self.draft.labels.shape
        self.viewer.set_object_highlight(dict(mask=self.draft.labels[ys, xs] == index+1,
                                             coordinate_size=(w, h), origin=(xs.start, ys.start),
                                             label=f'#{index+1}'))
        self.viewer.view.centerOn((xs.start + xs.stop) / 2, (ys.start + ys.stop) / 2)
