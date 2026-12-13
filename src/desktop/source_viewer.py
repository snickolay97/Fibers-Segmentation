"""Browse a TIFF with a navigation map and a configurable detail view."""

from pathlib import Path
import math

from src.default_settings import TIFF_VIEW_DEFAULTS
from src.image_io import read_tiff_overview, read_tiff_region, read_tiff_view
from .help import attach_help, image_help_button, install_image_help
from .i18n import register_translations, tr
from .image_controls import size_action, tool_icon
from .image_levels import display_image, grayscale_image
from .input_safety import install_parameter_wheel_guard
from . import roi_text  # Register the shared region action.
from .qt import QtCore, QtGui, QtWidgets, Signal
from .widgets import ImageViewer, image_pool


_TEXT = {
    'View whole TIFF…': ('Просмотр всего TIFF…', 'תצוגת TIFF שלם…'),
    'Open TIFF file in Windows': ('Открыть файл TIFF в Windows', 'פתיחת קובץ TIFF ב־Windows'),
    'Overview · {width} × {height} source px · channel {channel}, plane {plane}': (
        'Обзор · {width} × {height} исходных px · канал {channel}, плоскость {plane}',
        'סקירה · {width} × {height} פיקסלי מקור · ערוץ {channel}, מישור {plane}'),
    'Click the overview to inspect the source pixels at that location.': (
        'Нажмите на обзор, чтобы увидеть исходные пиксели выбранного участка.',
        'לחצו על הסקירה כדי לראות את פיקסלי המקור באזור שנבחר.'),
    'Navigation overview · reduced': ('Карта навигации · уменьшена', 'מפת ניווט · מוקטנת'),
    'Drag to move through the TIFF. Use the wheel to zoom or click the navigation overview to jump.': (
        'Перетаскивайте изображение для перемещения по TIFF. Используйте колесо для масштаба или щёлкните по карте навигации.',
        'גררו לניווט ב־TIFF. השתמשו בגלגלת לזום או לחצו על מפת הניווט למעבר מהיר.'),
    'Display resolution': ('Разрешение просмотра', 'רזולוציית תצוגה'),
    'Up to {size} px': ('До {size} пкс', 'עד {size} פיקסלים'),
    'Source pixels': ('Исходные пиксели', 'פיקסלים במקור'),
    'Loading visible area…': ('Загружается видимая область…', 'האזור הגלוי נטען…'),
    '{percent} of source scale': ('{percent} от исходного масштаба', '{percent} מקנה המידה המקורי'),
    'At 100%, one TIFF pixel uses one physical display pixel.': (
        'При 100% одному пикселю TIFF соответствует один физический пиксель экрана.',
        'ב־100% כל פיקסל TIFF תואם לפיקסל פיזי אחד במסך.'),
    'Source region · x={x}, y={y} · {width} × {height} source px · rendered {dw} × {dh} px': (
        'Участок TIFF · x={x}, y={y} · {width} × {height} исходных пкс · просмотр {dw} × {dh} пкс',
        'אזור TIFF · x={x}, y={y} · {width} × {height} פיקסלי מקור · תצוגה {dw} × {dh} פיקסלים'),
    'Original pixels · x={x}, y={y} · {width} × {height} px loaded': (
        'Исходные пиксели · x={x}, y={y} · загружено {width} × {height} px',
        'פיקסלי מקור · x={x}, y={y} · נטענו {width} × {height} פיקסלים'),
    'Source region · x={x}, y={y} · {width} × {height} px': (
        'Участок исходника · x={x}, y={y} · {width} × {height} px',
        'אזור מקור · x={x}, y={y} · {width} × {height} פיקסלים'),
    'This TIFF requires decoding a large series to read a region. Open the file in Windows.': (
        'Для чтения участка этого TIFF нужно декодировать большую серию целиком. Откройте файл в Windows.',
        'קריאת אזור ב־TIFF הזה דורשת פענוח של סדרה גדולה שלמה. פתחו את הקובץ ב־Windows.'),
}
register_translations({key: pair[0] for key, pair in _TEXT.items()},
                      hebrew={key: pair[1] for key, pair in _TEXT.items()})


class _Signals(QtCore.QObject):
    ready = Signal(object)
    failed = Signal(str)


class ReadTiffViewTask(QtCore.QRunnable):
    def __init__(self, filename, channel, plane, *, maximum=None):
        super().__init__()
        self.args = filename, channel, plane
        self.maximum = maximum
        self.signals = _Signals()

    def run(self):
        try:
            if self.maximum is None:
                pixels, size, _ = read_tiff_view(*self.args, 2000, preserve_uint16=True)
            else:
                pixels, size = read_tiff_overview(*self.args, self.maximum)
        except BufferError:
            self.signals.failed.emit(tr('This TIFF requires decoding a large series to read a region. Open the file in Windows.'))
        except (OSError, ValueError, RuntimeError, MemoryError) as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.ready.emit((pixels, size))


class _RegionTask(QtCore.QRunnable):
    def __init__(self, filename, channel, plane, bounds, size, binary):
        super().__init__()
        self.args = filename, channel, plane, bounds
        self.size = size
        self.binary = binary
        self.signals = _Signals()

    def run(self):
        try:
            pixels = read_tiff_region(*self.args, size=self.size, binary=self.binary)
        except BufferError:
            self.signals.failed.emit(tr('This TIFF requires decoding a large series to read a region. Open the file in Windows.'))
        except (OSError, ValueError, RuntimeError, MemoryError) as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.ready.emit(pixels)


class _TiffImageViewer(ImageViewer):
    viewport_changed = Signal()

    def export_frame(self):
        region = self.region_export()
        return region[0] if region is not None else super().export_frame()

    def comparison_frame(self):
        region = self.region_export()
        return region if region is not None else super().comparison_frame()

    def _update_view_readout(self, view):
        if self._pixmap_item is None:
            self.view_readout.hide()
            return
        source_per_scene_pixel = self.original_size[0] / self._pixmap_item.boundingRect().width()
        zoom = 100 * view.transform().m11() * view.devicePixelRatioF() / source_per_scene_pixel
        locale = QtCore.QLocale(self.language)
        percent = locale.toString(zoom, 'f', 0 if zoom >= 1 else 2) + locale.percent()
        label = self._text('{percent} of source scale', percent=percent)
        if self.view_readout.text() != label:
            self.view_readout.setText(label)
        self.view_readout.setToolTip(self._text('At 100%, one TIFF pixel uses one physical display pixel.'))
        self.view_readout.show()

    def _zoom_view(self, view, factor, anchor=None):
        super()._zoom_view(view, factor, anchor)
        self.viewport_changed.emit()

    def _apply_auto_fit(self):
        super()._apply_auto_fit()
        self.viewport_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.viewport_changed.emit()


class SourceViewer(QtWidgets.QDialog):
    def __init__(self, parent, filename, channel, plane, *, pixel_um=None, title=None, binary=False):
        super().__init__(parent)
        self.filename, self.channel, self.plane = Path(filename), channel, plane
        self.pixel_um = pixel_um
        self.binary = binary
        self._task = None
        self._closing = False
        self._patch = self._patch_image = self._patch_bounds = None
        self._wanted = self._reading = self._patch_request = None
        self._export_bounds = None
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMinMaxButtonsHint)
        self.setWindowTitle((title or tr('View whole TIFF…')) + ' — ' + self.filename.name)
        self.resize(1200, 820)
        layout = QtWidgets.QVBoxLayout(self)
        quality_row = QtWidgets.QHBoxLayout()
        quality_label = QtWidgets.QLabel(tr('Display resolution'))
        self.quality_combo = QtWidgets.QComboBox()
        self.quality_combo.addItem(tr('Source pixels'), None)
        for size in TIFF_VIEW_DEFAULTS['preview_sides']:
            self.quality_combo.addItem(tr('Up to {size} px', size=size), size)
        quality_label.setBuddy(self.quality_combo)
        self.quality_combo.setAccessibleName(quality_label.text())
        install_parameter_wheel_guard(self)
        quality_row.addWidget(quality_label)
        quality_row.addWidget(attach_help(self.quality_combo, 'source_viewer'))
        quality_row.addStretch()
        layout.addLayout(quality_row)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        split = QtWidgets.QSplitter()
        self.overview = ImageViewer()
        self.overview._actions.hide()
        self.detail = _TiffImageViewer(maximum=None)
        self.detail._host_window = self
        self.detail.resolution_action = self._actual_size
        self.detail.region_export = self._export_region
        self._viewport_timer = QtCore.QTimer(self, singleShot=True, interval=35)
        self._viewport_timer.timeout.connect(self._load_visible_region)
        self.quality_combo.currentIndexChanged.connect(self._queue_region)
        self.detail.viewport_changed.connect(self._queue_region)
        for scrollbar in (self.detail.view.horizontalScrollBar(), self.detail.view.verticalScrollBar()):
            scrollbar.valueChanged.connect(self._queue_region)
        self.detail.display_levels_changed.connect(self._update_patch)
        if binary:
            for viewer in (self.overview, self.detail):
                viewer.view.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, False)
        split.addWidget(self.overview)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 920])
        layout.addWidget(split, 1)
        self.overview.clicked.connect(self._select_region)
        actions = QtWidgets.QHBoxLayout()
        external = QtWidgets.QPushButton(tr('Open TIFF file in Windows'))
        external.clicked.connect(self._open_file)
        actions.addWidget(external)
        self.regions_button = QtWidgets.QPushButton(tr('Regions…'))
        self.regions_button.setAutoDefault(False)
        self.regions_button.setEnabled(False)
        self.regions_button.setVisible(not binary and any(
            Path(s['path']).resolve() == self.filename.resolve()
            for s in getattr(getattr(parent, 'project', None), 'sources', ()) if s.get('path')))
        self.regions_button.clicked.connect(self._regions)
        actions.addWidget(attach_help(self.regions_button, 'roi_manager'))
        actions.addWidget(image_help_button(self, 'source_viewer', self.overview.language))
        actions.addStretch()
        close = QtWidgets.QPushButton(tr('Close'))
        close.clicked.connect(self.reject)
        self._action_buttons = (external, close)
        for button, icon in zip(self._action_buttons, ('open', 'close')):
            button.setIcon(tool_icon(button, icon))
            button.setAutoDefault(False)
        actions.addWidget(close)
        layout.addLayout(actions)
        attach_help(self, 'source_viewer')
        install_image_help(self, 'source_viewer', self.overview.language)
        self.finished.connect(self._clear)
        self._read_overview()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for button in getattr(self, '_action_buttons', ()):
            size_action(button, self.width())

    def _read_overview(self):
        self.status.setText(tr('Loading preview…'))
        self._task = ReadTiffViewTask(self.filename, self.channel, self.plane)
        self._task.signals.ready.connect(self._show_view)
        self._task.signals.failed.connect(self._show_error)
        image_pool().start(self._task)

    def _show_view(self, result):
        self._task = None
        if self._closing:
            return
        pixels, self._source_size = result
        width, height = self._source_size
        self.overview.set_grayscale_pixels(pixels, tr('Navigation overview · reduced'))
        self.detail.set_image_frame(grayscale_image(pixels),
            tr('Drag to move through the TIFF. Use the wheel to zoom or click the navigation overview to jump.'),
            ruler_scale=(1, 1, self.pixel_um), original_size=(width, height))
        self._actual_size(center=True)
        self.regions_button.setEnabled(True)

    def _regions(self):
        from .roi_manager import open_regions
        frame = self.detail.polygon._image_identity().get('frame_sha256')
        open_regions(self.parentWidget(), path=self.filename, channel=self.channel, plane=self.plane,
                     parent=self, frame_sha256=frame)

    def _source_factors(self):
        width, height = self._source_size
        rect = self.detail._pixmap_item.boundingRect()
        return width / rect.width(), height / rect.height()

    def _actual_size(self, center=False):
        view = self.detail.view
        item = self.detail._pixmap_item
        if item is None:
            return
        anchor = item.boundingRect().center() if center else view.mapToScene(view.viewport().rect().center())
        sx, sy = self._source_factors()
        dpr = view.devicePixelRatioF()
        self.detail._keep_manual_transform()
        self.detail._zoom_ceiling = 40 * max(sx, sy)
        view.setTransform(QtGui.QTransform.fromScale(sx / dpr, sy / dpr))
        view.centerOn(anchor)
        self.detail._update_view_readout(view)
        self._queue_region()

    def _queue_region(self, *_):
        if not self._closing and self.detail._pixmap_item is not None:
            self._viewport_timer.start()

    def _load_visible_region(self):
        if self._closing or self.detail._pixmap_item is None:
            return
        view = self.detail.view
        sx, sy = self._source_factors()
        width, height = self._source_size
        scene = view.mapToScene(view.viewport().rect()).boundingRect()
        x0, y0 = max(0, math.floor(scene.left() * sx)), max(0, math.floor(scene.top() * sy))
        x1, y1 = min(width, math.ceil(scene.right() * sx)), min(height, math.ceil(scene.bottom() * sy))
        if x1 <= x0 or y1 <= y0:
            return
        self.overview.set_polygons([dict(points=[(x0/width, y0/height), (x1/width, y0/height),
                                                 (x1/width, y1/height), (x0/width, y1/height)])])
        # Budget the rendered buffer, not the size of the source rectangle.
        # At 1:1, the selected display limit must still allow native pixels.
        scale = view.devicePixelRatioF() * min(view.transform().m11() / sx, view.transform().m22() / sy)
        margin = math.ceil(48 / max(scale, .05))
        bounds = max(0, x0-margin), max(0, y0-margin), min(width, x1+margin), min(height, y1+margin)
        rw, rh = bounds[2] - bounds[0], bounds[3] - bounds[1]
        visible = x0, y0, x1, y1
        maximum = self.quality_combo.currentData()
        if scale >= 1 - 1e-6:
            size = rw, rh
        else:
            fraction = math.sqrt(TIFF_VIEW_DEFAULTS['region_pixels'] / (rw * rh))
            if maximum is not None:
                fraction = min(fraction, maximum / max(rw, rh))
            size = (rw, rh) if fraction >= 1 else (max(1, int(rw * fraction)), max(1, int(rh * fraction)))
        self._wanted = bounds, size, maximum
        if self._patch_covers(visible):
            self.detail._pixmap_item.hide()
            mode = QtCore.Qt.TransformationMode
            resampling = (mode.SmoothTransformation if scale < 1 - 1e-6 and not self.binary
                          else mode.FastTransformation)
            self._patch.setTransformationMode(resampling)
            self._patch.show()
            self._export_bounds = visible
            self._enable_image_actions(True)
            self._describe_patch()
            return
        self._export_bounds = None
        self.detail._pixmap_item.show()
        self._enable_image_actions(False)
        self.status.setText(tr('Loading visible area…'))
        if self._task is None:
            self._reading = self._wanted
            self._task = _RegionTask(self.filename, self.channel, self.plane, bounds, size, self.binary)
            self._task.signals.ready.connect(self._show_patch)
            self._task.signals.failed.connect(self._region_error)
            image_pool().start(self._task)

    def _patch_covers(self, visible):
        if self._patch_request is None:
            return False
        if self._patch_request == self._wanted:
            return True
        (a, b, c, d), (pw, ph), quality = self._patch_request
        x0, y0, x1, y1 = visible
        if quality != self._wanted[2] or not (a <= x0 and b <= y0 and c >= x1 and d >= y1):
            return False
        (left, top, right, bottom), (dw, dh), _ = self._wanted
        return pw * (right - left) >= dw * (c - a) and ph * (bottom - top) >= dh * (d - b)

    def _show_patch(self, pixels):
        request, self._reading = self._reading, None
        self._task = None
        if self._closing:
            return
        if request != self._wanted:
            self._load_visible_region()
            return
        bounds, (dw, dh), _ = self._patch_request = request
        self._patch_bounds = bounds
        self._patch_image = grayscale_image(pixels)
        if self._patch is None:
            self._patch = self.detail.scene.addPixmap(QtGui.QPixmap())
            self._patch.setZValue(.25)
        sx, sy = self._source_factors()
        self._patch.setTransform(QtGui.QTransform.fromScale((bounds[2] - bounds[0]) / (dw * sx),
                                                           (bounds[3] - bounds[1]) / (dh * sy)))
        self._patch.setPos(bounds[0] / sx, bounds[1] / sy)
        self._update_patch()
        self._load_visible_region()

    def _update_patch(self, *_):
        if self._patch is not None:
            self._patch.setPixmap(QtGui.QPixmap.fromImage(display_image(self._patch_image, self.detail._levels)))

    def _describe_patch(self):
        x, y, right, bottom = self._patch_bounds
        dw, dh = self._patch_request[1]
        title = ('Original pixels · x={x}, y={y} · {width} × {height} px loaded' if (dw, dh) == (right-x, bottom-y)
                 else 'Source region · x={x}, y={y} · {width} × {height} source px · rendered {dw} × {dh} px')
        self.status.setText(tr(title, x=x, y=y, width=right-x, height=bottom-y, dw=dw, dh=dh))

    def _export_region(self):
        if self._export_bounds is None:
            return None
        x0, y0, x1, y1 = self._export_bounds
        sx, sy = self._source_factors()
        width, height = x1-x0, y1-y0
        scene_rect = QtCore.QRectF(x0/sx, y0/sy, width/sx, height/sy)
        a, b, c, d = self._patch_bounds
        dw, dh = self._patch_request[1]
        size = QtCore.QSize(max(1, round(width * dw / (c-a))), max(1, round(height * dh / (d-b))))
        return self.detail.render_image_layers(size, bounds=scene_rect), (width, height)

    def _enable_image_actions(self, enabled):
        self.detail.image_save_button.setEnabled(enabled)
        self.detail.compare_file_button.setEnabled(enabled)

    def _region_error(self, error):
        request, self._reading = self._reading, None
        self._show_error(error)
        if not self._closing:
            if request != self._wanted:
                self._load_visible_region()
                return
            if self._patch:
                self._patch.hide()
            self._enable_image_actions(True)

    def _show_error(self, message):
        self._task = None
        if not self._closing:
            self.status.setText(message)

    def _clear(self, _result):
        self._closing = True
        self._viewport_timer.stop()
        self._patch = self._patch_image = None
        self.overview.clear()
        self.detail.clear()

    def _select_region(self, x, y):
        if self.detail._pixmap_item is not None:
            self.detail._keep_manual_transform()
            self.detail.view.centerOn(x, y)
            self._queue_region()

    def _open_file(self):
        if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.filename.resolve()))):
            self.status.setText(tr('Could not open the original file in the system image viewer.'))
