"""Native-grid annotation editor for standalone and embedded mask workflows."""
from copy import deepcopy
import json
import math
import uuid
from pathlib import Path

import cv2
import numpy as np

from src.default_settings import ANNOTATION_DEFAULTS as DEFAULTS, MICROSCOPY_DEFAULTS, SYNTHETIC_DEFAULTS
from src.image_io import inspect_tiff, read_tiff_region, _processing_uint8
from src.object_classes import OBJECT_CLASS_CATALOG
from src.partition_geometry import png_shape
from src.tile_edits import tile_artifact_path
# Register editor and segmentation controls.
from . import training_text as training_text
from . import segmentation_ui_text as segmentation_ui_text
from .annotation_effort_capture import AnnotationEffort
from .training_annotations import MICROSCOPY_WORKFLOW
from .training_publication import measurement_ready
from .training_controls import action_button, action_help, tab_page
from .mask_guide import MaskGuide, disclosure
from .sam_options import GridSelector, describe_mode, empty_result, mode_label
from .editor_preferences import editor_factory, read_profile
from .image_controls import tool_icon
from .training_navigation import RegionNavigation, restored_region
from .training_pair_view import TilePairView
from .file_revision import file_revision
from .help import attach_help, image_help_button, install_image_help
from .i18n import tr, get_language, register_translations
from .image_levels import grayscale_image
from .project import atomic_json
from .project_display import dataset_display_name, source_display_name
from .qt import QtCore, QtGui, QtWidgets, Signal
from .parameter_inputs import ParameterSpinBox
from .service import tile_records, dataset_manifest
from .storage_names import filesystem_path
from .tile_pixels import read_original_tile_region, tile_origin, tile_source_settings
from .widgets import ImageViewer, image_pool


_SPLIT_TOOLS = ('split_line', 'trace_fiber', 'split_markers')
_MARKER_HINT = 'Select a mask and click inside each touching particle. Esc cancels.'
_SPLIT_COLORS = ((30, 195, 240), (252, 114, 55))
_VERSION_CHANGED = 'The tile changed in another window. Finish the current action to reopen the active version.'
_VERSION_SAVE_FAILED = 'The tile changed. Saving the previous draft failed. {reason} Retry after resolving the issue.'
register_translations({
    _VERSION_CHANGED: 'Тайл изменён в другом окне. Завершите текущее действие, чтобы открыть активную версию.',
    _VERSION_SAVE_FAILED: 'Тайл изменён. Не удалось сохранить прежний черновик. {reason} Устраните причину и повторите чтение.',
}, hebrew={
    _VERSION_CHANGED: 'האריח השתנה בחלון אחר. סיימו את הפעולה הנוכחית כדי לפתוח את הגרסה הפעילה.',
    _VERSION_SAVE_FAILED: 'האריח השתנה. שמירת הטיוטה הקודמת נכשלה. {reason} תקנו את הבעיה ונסו לקרוא שוב.',
})


def annotation_targets(project, *, microscopy=False):
    """List explicit TIFF selections and included, active native tiles."""
    result = [(source_display_name(source, number), dict(kind='source', id=source['id']))
              for number, source in enumerate(project.active_sources, 1)]
    if microscopy:
        return result
    for number, dataset in enumerate(project.datasets, 1):
        name = dataset_display_name(dataset, number)
        try:
            for record in tile_records(dataset):
                if not record.get('excluded') and record.get('native_filename'):
                    result.append((name + ' / ' + record['filename'],
                                   dict(kind='tile', id=dataset['id'], tile_name=record['filename'])))
        except (OSError, ValueError):
            continue
    return result


def target_size(project, target):
    if target['kind'] == 'source':
        source = next(s for s in project.sources if s['id'] == target['id'])
        info = inspect_tiff(source['path'])
        return info['width'], info['height'], info['channels'], info['plane_count']
    dataset = project.get_dataset(target['id'])
    record = next(r for r in tile_records(dataset) if r['filename'] == target['tile_name'])
    h, w = png_shape(tile_artifact_path(dataset['path'], record, 'native_filename'))
    return w, h, 1, 1


def read_annotation_region(project, target, channel, plane, bounds, *, microscopy=False):
    """Copy only a bounded native region; scientific files remain read-only.

    PNG tiles have no random access. Their existing 32 MP decode limit is
    enforced before opening. Unmappable TIFFs above 64 MiB fail explicitly.
    """
    x0, y0, x1, y1 = map(int, bounds)
    if (x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0 or
            max(x1-x0, y1-y0) > DEFAULTS['max_region_side']):
        raise ValueError(tr('Choose a native region with each side at most 4096 pixels.'))
    context = dict(channel=int(channel), plane=int(plane), local_bounds=[x0, y0, x1, y1], experiment_metadata_version=2,
                   bounds=[x0, y0, x1, y1], source_offset=[x0, y0], target=deepcopy(target))
    if microscopy:
        if target['kind'] != 'source':
            raise ValueError(tr('Open an annotation saved from a source image.'))
        context['workflow'] = MICROSCOPY_WORKFLOW
    if target['kind'] == 'source':
        source = next(s for s in project.sources if s['id'] == target['id'])
        path = Path(source['path'])
        before = file_revision(path)
        try:
            image = read_tiff_region(path, int(channel), int(plane), bounds)
        except BufferError as error:
            raise ValueError(tr('This image needs a full decode larger than 64 MiB. Use an uncompressed TIFF or a prepared native tile.')) from error
        context.update(source_id=source['id'], experiment_id=source.get('experiment_id'),
                       source_name=source.get('name') or path.name, image_path=str(path))
        valid = np.ones(image.shape, bool)
    else:
        dataset = project.get_dataset(target['id'])
        record = next(r for r in tile_records(dataset) if r['filename'] == target['tile_name'])
        if record.get('excluded'):
            raise ValueError(tr('Restore the excluded tile before annotating it.'))
        path = tile_artifact_path(dataset['path'], record, 'native_filename')
        mask_path = tile_artifact_path(dataset['path'], record, 'valid_mask')
        # Keep portable paths in the annotation fingerprint. Native edits can nest past MAX_PATH.
        native_file, mask_file = filesystem_path(path), filesystem_path(mask_path)
        before = file_revision(native_file)
        mask_before = file_revision(mask_file)
        h, w = png_shape(path)
        if h*w > 32_000_000:
            raise ValueError(tr('This native PNG exceeds 32 MP. Annotate a TIFF region instead.'))
        if x1 > w or y1 > h:
            raise ValueError(tr('The region is outside the image.'))
        validity = cv2.imdecode(np.frombuffer(mask_file.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
        if validity is None or validity.shape != (h, w):
            raise ValueError(tr('Native pixels and validity mask must have matching dimensions.'))
        valid = validity[y0:y1, x0:x1] > 0
        pixel_source = target.get('pixel_source', 'active')
        if pixel_source == 'original':
            image, path, before, storage = read_original_tile_region(project, dataset, record,
                                                                      [x0, y0, x1, y1], valid)
            from .service import fingerprint
            context.update(pixel_source='original', original_storage=storage,
                           geometry_signature=fingerprint(dataset_manifest(dataset)))
        elif pixel_source == 'active':
            image = cv2.imdecode(np.frombuffer(native_file.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
            if image is None or image.ndim != 2 or image.shape != (h, w):
                raise ValueError(tr('Native pixels and validity mask must have matching dimensions.'))
            image = image[y0:y1, x0:x1].copy()
        else:
            raise ValueError(tr('Choose processed or original tile pixels.'))
        origin = tile_origin(record)
        transform = record.get('transform', {})
        settings = tile_source_settings(dataset)
        source = next((s for s in project.sources if s['id'] == dataset.get('source_id')), {})
        context.update(dataset_id=dataset['id'], tile_name=Path(record['filename']).stem,
                       source_id=dataset.get('source_id'),
                       experiment_id=dataset.get('experiment_id') or source.get('experiment_id'),
                       source_name=dataset.get('name') or Path(dataset['path']).name, image_path=str(path),
                       active_edit=record.get('edit_reference'), transform=deepcopy(transform),
                       validity_path=str(mask_path), validity_revision=list(mask_before),
                       channel=settings.get('channel', 0),
                       plane=settings.get('plane', 0),
                       source_offset=[int(origin[0])+x0, int(origin[1])+y0])
        # An imported dataset identity is not evidence of an independent TIFF
        # or experiment. Keep recorded metadata, but require group confirmation
        # before a future consumer splits such exports into training and test.
        run_info=dataset_manifest(dataset).get('run_info',{})
        recorded_source=run_info.get('source') or run_info.get('source_image') or {}
        context['source_identity']=dict(
            status='project_source' if context['source_id'] else 'recorded_metadata' if recorded_source else 'unknown',
            requires_group_confirmation=not bool(context['source_id'] or context['experiment_id']),
            recorded_source=deepcopy(recorded_source))
        context['contains_synthetic_signal'] = False
        if record.get('edit_reference') and pixel_source == 'active':
            # Standalone exports must retain the distinction between drawn
            # intensities and observed source signal after active tile edits.
            edit_metadata=json.loads((native_file.parent/'edit.json').read_text(encoding='utf-8'))
            context['contains_synthetic_signal'] = bool(edit_metadata.get('contains_synthetic_signal',False))
        context['bounds'] = [*context['source_offset'], int(origin[0])+x1, int(origin[1])+y1]
        if file_revision(mask_file) != mask_before:
            raise ValueError(tr('The image changed. Reopen the region.'))
    if image.dtype not in (np.uint8, np.uint16) or file_revision(filesystem_path(path)) != before:
        raise ValueError(tr('The image changed. Reopen the region.'))
    context['image_revision'] = list(before)
    return image, valid, context


class _RegionTask(QtCore.QRunnable):
    class Signals(QtCore.QObject):
        done = Signal(int, object, str)
        progress = Signal(int, int)

    def __init__(self, token, function):
        super().__init__()
        self.token, self.function, self.signals = token, function, self.Signals()

    def run(self):
        try:
            self.signals.done.emit(self.token, self.function(), '')
        except Exception as error:
            self.signals.done.emit(self.token, None, str(error))


class _AnnotationToolStrip(QtWidgets.QWidget):
    """Wrap complete tool groups while preserving their labels and tab order."""

    def __init__(self, manual, prompts, more, parent):
        super().__init__(parent)
        self._inline = parent.embedded
        self.setObjectName('annotationToolbar')
        self.setAccessibleName(tr('Annotation tools'))
        self._groups = manual, prompts, more
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(5)
        self._grid.setColumnStretch(3, 1)
        self._wrapped = None
        self._place_groups(wrap=False)

    def minimumSizeHint(self):
        if self._inline:
            # The editor switches labels off as it narrows. Do not let the
            # expanded captions keep the main window from shrinking again.
            return QtCore.QSize(0, super().minimumSizeHint().height())
        manual, prompts, more = (group.minimumSizeHint().width() for group in self._groups)
        return QtCore.QSize(max(manual, prompts + more + self._grid.horizontalSpacing()),
                            super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._inline:
            return
        full_width = sum(group.sizeHint().width() for group in self._groups) + self._grid.horizontalSpacing() * 2
        self._place_groups(wrap=event.size().width() < full_width)

    def show_prompts(self, enabled):
        self._groups[1].setVisible(enabled)

    def _place_groups(self, wrap):
        if self._wrapped == wrap:
            return
        self._wrapped = wrap
        for group in self._groups:
            self._grid.removeWidget(group)
        positions = ((0, 0, 1, 3), (1, 0, 1, 1), (1, 1, 1, 1)) if wrap else (
            (0, 0, 1, 1), (0, 1, 1, 1), (0, 2, 1, 1))
        for group, position in zip(self._groups, positions):
            self._grid.addWidget(group, *position, QtCore.Qt.AlignmentFlag.AlignLeading)


class TrainingEditor(QtWidgets.QDialog):
    """Keep annotation drafts, SAM prompts and model proposals visibly separate."""
    published = Signal()
    tileChanged = Signal(str)
    regionOpened = Signal()

    def __init__(self, project, dataset=None, record=None, parent=None, *, microscopy=False,
                 source_id=None, initial_tab=None, embedded=False, records=None):
        super().__init__(parent)
        self.embedded = embedded
        self.annotation_mode = 'manual' if embedded else None
        self._last_tile = ''
        self._region_reads = set()
        self._paused_proposal = None
        if embedded:
            if microscopy or source_id is not None:
                raise ValueError('Embedded annotation requires a tile dataset')
            self.setWindowFlags(QtCore.Qt.WindowType.Widget)
            self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.project = project
        self.microscopy = microscopy
        self.microscopy_contrast = None
        self._help_topic = 'microscopy_2d' if microscopy else 'mask_start'
        self.request = None
        self._publication_task = None
        self.feature_annotation = None
        self.session = None
        self._tile_frame = None
        self._grid = None
        self.effort = None
        self._contour_effort = None
        self._token = 0
        self._region_token = None
        self._recovery_error = ''
        self._region_timer = QtCore.QTimer(self)
        self._region_timer.setSingleShot(True)
        self._region_timer.timeout.connect(self._read_selected_region)
        self.navigation = RegionNavigation(self)
        self._preview_timer = QtCore.QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._auto_preview)
        self._preview_queued = False
        self._managed_checkpoint = None
        self._export_task = None
        self._tasks = {}
        self._job = None
        self._job_generation = None
        self._sam_worker_session = None
        self._items = []
        self._prompt_items = []
        self._proposal = None
        self._split_preview = None
        self._split_overlay = None
        self._split_marks = []
        self._attempt = None
        self._proposals = []
        self._proposal_provenance = {}
        self._proposal_undo, self._proposal_redo = [], []
        self._download_cancelled = False
        self.points, self.box = [], None
        self._dirty = False
        if not embedded:
            self.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowTitle(tr('2D Microscopy' if microscopy else 'Mask editor'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if get_language() == 'he'
                                else QtCore.Qt.LayoutDirection.LeftToRight)
        # Load the inherited palette before painting any button glyphs.
        self.ensurePolished()
        # The main window scales its inherited stylesheet independently of Qt
        # DPI. Match that scale so its enlarged padding cannot hide spin values
        # or action labels inside this separately sized dialog.
        self._interface_scale = max(1.0, float(getattr(parent, '_ui_scale', 1.0)))
        size = QtCore.QSize(round(1320 * self._interface_scale), round(900 * self._interface_scale))
        screen = parent.screen() if parent is not None else self.screen()
        if screen is not None:
            available = screen.availableGeometry().size() - QtCore.QSize(32, 64)
            size = size.boundedTo(available.expandedTo(QtCore.QSize(1, 1)))
        self.resize(size)
        outer = QtWidgets.QVBoxLayout(self)
        if embedded:
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setSpacing(4)
        row = QtWidgets.QHBoxLayout()
        navigation_row = row
        self.sam_heading = disclosure('SAM', 'local_sam')
        self.sam_heading.setHidden(microscopy or embedded)
        rtl = self.layoutDirection() == QtCore.Qt.LayoutDirection.RightToLeft
        if rtl:
            row.addWidget(self.sam_heading)
        self.targets = QtWidgets.QComboBox()
        if embedded:
            if records is None:
                records = tile_records(dataset) if dataset else ()
            targets = [(item['filename'], dict(kind='tile', id=dataset['id'], tile_name=item['filename']))
                       for item in records if dataset and not item.get('excluded') and item.get('native_filename')]
            self.targets.setAccessibleName(tr('Tile'))
            self.targets.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.targets.setMinimumContentsLength(8)
        else:
            targets = annotation_targets(project, microscopy=microscopy)
        for label, target in targets:
            self.targets.addItem(label, target)
            if target['kind'] == 'source' and target['id'] == source_id:
                self.targets.setCurrentIndex(self.targets.count() - 1)
        row.addWidget(self.targets, 1)
        self.previous_tile_button = self._tile_button('Previous tile', -1)
        self.next_tile_button = self._tile_button('Next tile', 1)
        row.addWidget(self.previous_tile_button)
        row.addWidget(self.next_tile_button)
        self.region_toggle = QtWidgets.QToolButton()
        self.region_toggle.setText(tr('Region'))
        self.region_toggle.setProperty('buttonIcon', 'levels')
        self.region_toggle.setIcon(tool_icon(self, 'levels'))
        self.region_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.region_toggle.setCheckable(True)
        action_help(self.region_toggle, 'training_annotations', 'Show pixel source, channel, plane and region coordinates.')
        row.addWidget(self.region_toggle)
        self.show_reference = QtWidgets.QCheckBox(tr('Show tile without overlays'))
        attach_help(self.show_reference, 'training_annotations')
        if not embedded:
            row.addWidget(self.show_reference)
        self.back_button = self._button('Previous region', self.navigation.back)
        self.back_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Minimum, QtWidgets.QSizePolicy.Policy.Preferred)
        self.back_button.setEnabled(False)
        self.help_button = image_help_button(self, self._help_topic, get_language())
        self.help_button.setText(tr('Help'))
        self.help_button.setProperty('buttonIcon', 'help')
        self.help_button.setIcon(tool_icon(self, 'help'))
        self.help_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if embedded:
            for button in (self.previous_tile_button, self.next_tile_button, self.help_button):
                button.setAccessibleName(button.text())
                button.setToolTip(button.text())
                button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
        row.addWidget(self.help_button)
        if not rtl:
            row.addWidget(self.sam_heading)
        outer.addLayout(row)
        region_options = QtWidgets.QWidget()
        options = QtWidgets.QVBoxLayout(region_options)
        options.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(region_options)
        region_options.hide()
        self.region_toggle.toggled.connect(region_options.setVisible)
        row = QtWidgets.QHBoxLayout()
        pixel_label = QtWidgets.QLabel(tr('Tile pixels'))
        self.pixel_label = pixel_label
        row.addWidget(pixel_label)
        self.tile_pixels = QtWidgets.QComboBox()
        self.tile_pixels.addItem(tr('Processed / active tile'), 'active')
        self.tile_pixels.addItem(tr('Original (no filters)'), 'original')
        attach_help(self.tile_pixels, 'training_annotations')
        self.tile_pixels.setToolTip(tr('The selected tile opens automatically. Original pixels use the saved boundaries and active validity mask.'))
        row.addWidget(self.tile_pixels, 1)
        prefs = getattr(parent, 'preferences', None)
        self._editor_preferences = prefs
        defaults = read_profile(prefs)['mask'] if prefs is not None else editor_factory('mask')
        self.sam_grid = GridSelector(prefer_model=not defaults['annotate_native_tiles'])
        self.sam_grid.currentIndexChanged.connect(self._grid_changed)
        self.grid_label = QtWidgets.QLabel(self.sam_grid.accessibleName())
        row.addWidget(self.grid_label)
        row.addWidget(self.sam_grid, 1)
        pixel_label.setHidden(microscopy)
        self.tile_pixels.setHidden(microscopy)
        self.channel = self._spin(0, 100, 0)
        self.plane = self._spin(0, 100000, 0)
        for title, field in (('Channel', self.channel), ('Plane', self.plane)):
            if embedded:
                # These are fixed on tiles and are displayed in tile_details.
                field.setParent(region_options)
                field.hide()
            else:
                row.addWidget(QtWidgets.QLabel(tr(title))); row.addWidget(field)
        if embedded:
            row.addWidget(self.show_reference)
        options.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.region_fields = []
        for title, value in (('X', 0), ('Y', 0), ('Width', DEFAULTS['region_size']), ('Height', DEFAULTS['region_size'])):
            spin = self._spin(0 if title in ('X', 'Y') else 1,
                              1_000_000 if title in ('X', 'Y') else DEFAULTS['max_region_side'], value)
            if embedded:
                spin.setMinimumWidth(round(72 * self._interface_scale))
            self.region_fields.append(spin)
            row.addWidget(QtWidgets.QLabel(tr(title))); row.addWidget(spin)
        self.load_button = self._button('Apply region', self.load_region)
        if embedded:
            self.back_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        else:
            self.load_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Minimum,
                                           QtWidgets.QSizePolicy.Policy.Preferred)
        row.addWidget(self.load_button)
        row.addWidget(self.back_button)
        options.addLayout(row)
        self._draft_tools = self._annotation_toolbar()
        self.guide = None
        if not microscopy:
            self.guide = MaskGuide(self)
            if not embedded:
                outer.addWidget(self.guide)
        if embedded:
            navigation_row.insertWidget(navigation_row.indexOf(self.help_button), self._draft_tools)
        else:
            outer.addWidget(self._draft_tools)
        splitter = QtWidgets.QSplitter()
        views = QtWidgets.QSplitter()
        self.viewer = ImageViewer()
        self.viewer.set_view_help(self._help_topic)
        from .training_gestures import SAM_PROPOSAL_RGB, TrainingGestures
        # Restoring a saved SAM profile can trigger a redraw during construction.
        swatch = QtGui.QColor(*SAM_PROPOSAL_RGB).name()
        self.proposal_legend = QtWidgets.QLabel(
            f'<span style="color:{swatch}">■</span> ' + tr('Temporary SAM proposal'))
        self.proposal_legend.setAccessibleName(tr('Temporary SAM proposal'))
        self.proposal_legend.hide()
        self.gestures = TrainingGestures(self)
        self.viewer.polygon.changed.connect(self._sync_tools)
        self.viewer.ruler.changed.connect(self._sync_tools)
        views.addWidget(self.viewer)
        self.reference_viewer = ImageViewer(show_contour_readout=False)
        self.reference_viewer.set_view_help(self._help_topic)
        views.addWidget(self.reference_viewer)
        views.setChildrenCollapsible(False)
        views.setStretchFactor(0, 1)
        views.setStretchFactor(1, 1)
        self.reference_viewer.hide()
        self.pair = TilePairView(self, defaults)
        if embedded:
            options.addWidget(self.pair)
        else:
            outer.addWidget(self.pair)
        splitter.addWidget(views)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setMinimumWidth(round((314 if embedded else 360) * self._interface_scale))
        controls = tab_page(self.tabs, 'Annotate')
        settings = tab_page(self.tabs, 'Model')
        exports = tab_page(self.tabs, '2D Microscopy' if microscopy else 'Dataset')
        self.brush = self._spin(1, 101, DEFAULTS['brush_width'])
        self.brush.setSingleStep(2)
        action_help(self.brush, self._help_topic, 'Brush diameter in original image pixels. Use a smaller value near narrow edges.')
        self.brush.valueChanged.connect(lambda value:self.brush.setValue(min(101,value+1)) if value%2 == 0 else None)
        self.brush_controls = QtWidgets.QWidget()
        brush_row = QtWidgets.QHBoxLayout(self.brush_controls)
        brush_row.setContentsMargins(0, 0, 0, 0)
        brush_row.addWidget(QtWidgets.QLabel(tr('Width (native px)'))); brush_row.addWidget(self.brush)
        controls.addWidget(self.brush_controls)
        self.apply_split = self._button('Confirm separation', self._commit_split)
        self.cancel_split = self._button('Cancel separation', self._discard_split)
        controls.addWidget(self.apply_split)
        controls.addWidget(self.cancel_split)
        self._build_sam(settings, controls)
        if self.guide and not embedded:
            self.guide.add_intro(controls)
        row = QtWidgets.QHBoxLayout()
        self.new_button = self._button('New object', self.new_object)
        self.draw_button = self._button('Draw contour', self.start_contour)
        row.addWidget(self.new_button)
        row.addWidget(self.draw_button)
        self.contour_button = self._button('Use contour', self._contour)
        row.setStretch(0, 1)
        row.setStretch(1, 1)
        controls.addLayout(row)
        controls.addWidget(self.contour_button)
        if embedded:
            self.tabs.setTabVisible(1, False)
        comparison_row = QtWidgets.QHBoxLayout()
        comparison_label = QtWidgets.QLabel(tr('Comparison key'))
        self.comparison_key = QtWidgets.QLineEdit()
        self.comparison_key.setMaxLength(120)
        comparison_label.setBuddy(self.comparison_key)
        action_help(self.comparison_key, 'training_annotations',
                    'Use the same comparison key for separate attempts on the same object.')
        comparison_row.addWidget(comparison_label)
        comparison_row.addWidget(self.comparison_key, 1)
        if microscopy:
            controls.addLayout(comparison_row)
        heading = QtWidgets.QLabel(tr('Objects'))
        self.object_heading = heading
        heading.setObjectName('sectionTitle')
        controls.addWidget(heading)
        self.undo_button = self._button('Undo', self.undo)
        self.redo_button = self._button('Redo', self.redo)
        self.objects = QtWidgets.QListWidget()
        self.objects.setMaximumHeight(175)
        self.objects.currentItemChanged.connect(self._selected)
        self.objects.itemDoubleClicked.connect(self._rename_object)
        controls.addWidget(self.objects)
        row = QtWidgets.QHBoxLayout()
        self.rename_button = self._button('Rename', self._rename_object)
        self.delete_button = self._button('Delete object', self.delete_object)
        row.addWidget(self.rename_button)
        row.addWidget(self.delete_button)
        controls.addLayout(row)
        self.shape_button = self._button('Confirm mask', self._confirm_shape)
        controls.addWidget(self.shape_button)
        self.classes = QtWidgets.QComboBox()
        self.classes.addItem(tr('Unclassified'), None)
        from .training_gestures import ANNOTATION_CLASS_COLORS
        for item in OBJECT_CLASS_CATALOG:
            swatch = QtGui.QPixmap(12, 12)
            swatch.fill(QtGui.QColor(*ANNOTATION_CLASS_COLORS[item['id']]))
            self.classes.addItem(QtGui.QIcon(swatch), tr(item['label_en']), item['id'])
        self.classes.currentIndexChanged.connect(self._class_changed)
        controls.addWidget(self.classes)
        self.confirm_button = self._button('Confirm mask and class', self.confirm_object)
        controls.addWidget(self.confirm_button)
        if not embedded:
            controls.addWidget(self.pair.auto_save)
            controls.addWidget(self.pair.save_button)
        self.classes.setHidden(microscopy)
        self.confirm_button.setHidden(microscopy)
        if microscopy:
            action_help(self.shape_button, self._help_topic, 'Export confirmed shapes and measurements from the source image region.')
        self.merge_button = self._button('Merge marked objects', self._merge_objects)
        extra = controls
        if not microscopy:
            self.extra_toggle = disclosure(tr('More editing options'), 'training_annotations')
            controls.addWidget(self.extra_toggle)
            panel = QtWidgets.QWidget()
            extra = QtWidgets.QVBoxLayout(panel)
            extra.setContentsMargins(0, 0, 0, 0)
            controls.addWidget(panel)
            panel.hide()
            self.extra_toggle.toggled.connect(panel.setVisible)
            self.library_save = self._button('Save fiber to library', self._save_fiber)
            self.library_many = self._button('Save multiple fibers…', self._save_multiple_fibers)
            self.library_auto = QtWidgets.QCheckBox(tr('Save fibers on confirmation'))
            self.library_auto.setChecked(SYNTHETIC_DEFAULTS['auto_add'])
            attach_help(self.library_auto, 'synthetic_data')
            extra.addWidget(self.library_save)
            extra.addWidget(self.library_many)
            extra.addWidget(self.library_auto)
            self.synthetic_tiles = self._button('Synthetic tiles…', self._open_synthetic)
            extra.addWidget(self.synthetic_tiles)
            if embedded:
                extra.addWidget(self.pair.auto_save)
                extra.addWidget(self.pair.save_button)
        extra.addWidget(self.merge_button)
        self.missed_button = self._button('Mark as a missed object', self._mark_missed)
        extra.addWidget(self.missed_button)
        self.ambiguous = QtWidgets.QCheckBox(tr('Exclude uncertain shape' if microscopy else 'Unresolved crossing'))
        if microscopy:
            action_help(self.ambiguous, self._help_topic,
                        'Keep an uncertain object in the draft and exclude its mask from measurements.')
        else:
            action_help(self.ambiguous, 'training_annotations', 'Exclude this unresolved shape from segmentation supervision.')
        self.ambiguous.toggled.connect(self._mark_ambiguous)
        extra.addWidget(self.ambiguous)
        if not microscopy:
            extra.addLayout(comparison_row)
        if embedded:
            controls.addWidget(self.guide)
        if microscopy:
            self._build_microscopy_controls(exports)
        else:
            measurement_heading = QtWidgets.QLabel(tr('Measurement masks'))
            measurement_heading.setObjectName('sectionTitle')
            exports.addWidget(measurement_heading)
            self.import_button = self._button('Import measurement masks', self._import_measurements)
            exports.addWidget(self.import_button)
        self.publication_status = QtWidgets.QLabel()
        self.publication_status.setWordWrap(True)
        exports.addWidget(self.publication_status)
        self.publish_button = self._button('Publish to measurements', self.publish_annotations)
        exports.addWidget(self.publish_button)
        if not microscopy:
            training_heading = QtWidgets.QLabel(tr('Training dataset'))
            training_heading.setObjectName('sectionTitle')
            exports.addWidget(training_heading)
            exports.addWidget(self._button('Synthetic tiles…', self._open_synthetic))
            exports.addWidget(self._button('Train segmentation model…', self._open_training))
            snapshot_button = self._button('View training snapshot…', self._open_snapshot_viewer)
            snapshot_button.setObjectName('viewTrainingSnapshot')
            exports.addWidget(snapshot_button)
        self.shape_complete = QtWidgets.QCheckBox(tr('All shapes and background reviewed'))
        action_help(self.shape_complete,'training_annotations','Confirm binary coverage after checking every object in the valid region.')
        self.shape_complete.toggled.connect(self._shape_coverage)
        exports.addWidget(self.shape_complete)
        self.complete = QtWidgets.QCheckBox(tr('Entire valid region reviewed (background is known)'))
        self.complete.setText(tr('Entire valid region reviewed (background is known)').replace(' (', '\n('))
        action_help(self.complete, 'training_annotations', 'Mark the background as known after reviewing every object in the valid region.')
        self.complete.toggled.connect(self._complete_changed)
        exports.addWidget(self.complete)
        self.save_button = self._button('Save draft', self.save_annotations)
        self.dataset_export_button = self._button('Export dataset…', self._export_dataset)
        exports.addWidget(self.dataset_export_button)
        self.export_progress = QtWidgets.QProgressBar()
        self.export_progress.hide()
        exports.addWidget(self.export_progress)
        self.stop_export = QtWidgets.QPushButton(tr('Stop export'))
        self.stop_export.setProperty('buttonIcon', 'close')
        self.stop_export.setIcon(tool_icon(self, 'close'))
        action_help(self.stop_export, 'training_annotations', 'Cancel the export and discard its unfinished output.')
        self.stop_export.clicked.connect(lambda: self._export_stop.set())
        self.stop_export.setVisible(False)
        exports.addWidget(self.stop_export)
        region_export = self._button('Export this region…', self._export)
        exports.addWidget(region_export)
        self.effort_export_button = self._button('Export annotation effort CSV…', self._export_effort)
        exports.addWidget(self.effort_export_button)
        exports.addWidget(self._button('Open saved version…', self._reopen))
        if microscopy:
            for widget in (self.complete, self.dataset_export_button, self.effort_export_button,
                           self.publication_status, self.publish_button, region_export):
                widget.hide()
        if microscopy or initial_tab == 'dataset':
            self.tabs.setCurrentIndex(2)
        controls.addStretch()
        settings.addStretch()
        exports.addStretch()
        sidebar = QtWidgets.QWidget()
        self._draft_sidebar = sidebar
        sidebar_layout = QtWidgets.QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        model_controls = QtWidgets.QFormLayout()
        model_controls.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        model_controls.addRow(tr('Model'), self.sam_profile)
        model_controls.addRow(tr('SAM mode'), self.sam_mode)
        self.model_options = QtWidgets.QWidget()
        if embedded:
            self.model_options.hide()
            for field in (self.sam_mode, self.sam_profile, self.proposal_list):
                field.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(6)
            model_controls.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        model_box = QtWidgets.QVBoxLayout(self.model_options)
        model_box.setContentsMargins(0, 0, 0, 0)
        model_box.addLayout(model_controls)
        model_box.addWidget(self.sam_mode_hint)
        model_box.addWidget(self.use_installed_weights)
        sidebar_layout.addWidget(self.model_options)
        sidebar_layout.addWidget(self.tabs)
        footer = QtWidgets.QHBoxLayout()
        for button in (self.undo_button, self.redo_button):
            button.setText('')
            button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Preferred)
            footer.addWidget(button)
        footer.addWidget(self.save_button, 1)
        sidebar_layout.addLayout(footer)
        splitter.addWidget(sidebar)
        if embedded:
            self._mask_splitter = splitter
            splitter.setChildrenCollapsible(False)
            splitter.setStretchFactor(0, 1)
            splitter.setStretchFactor(1, 0)
            splitter.setSizes([900, round(342 * self._interface_scale)])
        else:
            splitter.setSizes([round(900 * self._interface_scale), round(390 * self._interface_scale)])
        outer.addWidget(splitter, 1)
        self.tile_details = QtWidgets.QLabel()
        self.tile_details.setObjectName('muted')
        self.tile_details.setWordWrap(True)
        self.tile_details.hide()
        (options if embedded else outer).addWidget(self.tile_details)
        outer.addWidget(self.proposal_legend)
        self.status = QtWidgets.QLabel(self._region_hint())
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        if embedded:
            self.status.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored,
                                      QtWidgets.QSizePolicy.Policy.Preferred)
        outer.addWidget(self.status)
        self._recovery_bar = QtWidgets.QWidget()
        actions = QtWidgets.QHBoxLayout(self._recovery_bar)
        actions.setContentsMargins(0, 0, 0, 0)
        self.retry_button = QtWidgets.QPushButton(tr('Retry reading drafts'))
        self.retry_button.clicked.connect(self.retry_recovery)
        self.review_button = QtWidgets.QPushButton(tr('Open saved version…'))
        self.review_button.clicked.connect(self._reopen)
        self.continue_button = QtWidgets.QPushButton(tr('Continue from this version…'))
        self.continue_button.clicked.connect(self.continue_recovery)
        for button in (self.retry_button, self.review_button, self.continue_button):
            button.setAutoDefault(False)
            actions.addWidget(button)
        self._recovery_bar.hide()
        outer.addWidget(self._recovery_bar)
        self._shortcuts = []
        for sequence, callback in [('Ctrl+Z', self.undo), ('Ctrl+Shift+Z', self.redo), ('Ctrl+Y', self.redo),
                                   ('Ctrl+S', self.save_annotations), ('F2', self._rename_object)]:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(sequence), self)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback); self._shortcuts.append(shortcut)
        for sequence,tool in [('B','paint'),('E','erase'),('H','select')]:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(sequence), self.viewer.view)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda t=tool:self._set_tool(t)); self._shortcuts.append(shortcut)
        self._help_shortcut = install_image_help(self, self._help_topic, get_language())
        if embedded:
            self._help_shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        if source_id is None and dataset and record:
            for i in range(self.targets.count()):
                t = self.targets.itemData(i)
                if t == dict(kind='tile', id=dataset['id'], tile_name=record['filename']):
                    self.targets.setCurrentIndex(i); break
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._poll_sam)
        self.targets.currentIndexChanged.connect(self._target_changed)
        self.tile_pixels.currentIndexChanged.connect(self._queue_tile_region)
        for field in (self.channel, self.plane, *self.region_fields):
            field.valueChanged.connect(self._region_geometry_changed)
        from .input_safety import install_parameter_wheel_guard
        install_parameter_wheel_guard(self)
        if self.guide:
            self.guide.connect_editor()
        # Restoring a profile emits signals that update all drawing and split controls.
        self._load_model_preferences()
        self._target_changed()
        try:
            if not microscopy and not embedded:
                self._apply_deployment()
        except (OSError, ValueError, RuntimeError) as error:
            # A detached or altered model must be explicitly selected again.
            self.sam_checkpoint.clear()
            from .segmentation_messages import operator_error
            self._error(operator_error(error))

    @property
    def current_tile_name(self):
        return (self.targets.currentData() or {}).get('tile_name', '')

    def select_tile(self, filename):
        """Return whether navigation succeeded, including draft save and busy checks."""
        if self.current_tile_name == filename:
            return True
        for index in range(self.targets.count()):
            if self.targets.itemData(index).get('tile_name') == filename:
                self.targets.setCurrentIndex(index)
                return self.current_tile_name == filename
        return False

    def sync_tile_version(self, active_edit):
        """Keep edits with their original acquisition when the tile changes in another window."""
        if (self.session is None or self._recovery_error
                or self.session.context.get('active_edit') == active_edit):
            return True
        if self._job is not None or self._preview_queued:
            self.cancel_sam()
        if not self._can_switch_editing():
            self.status.setText(tr(_VERSION_CHANGED))
            return False
        self._set_region_controls(self.session.context)
        if self._leave_region():
            self._read_selected_region()
        else:
            self._recovery_error = tr(_VERSION_SAVE_FAILED, reason=self.status.text())
            self._show_recovery()
        return True

    def keyPressEvent(self, event):
        if self.embedded and event.key() in (QtCore.Qt.Key.Key_Escape, QtCore.Qt.Key.Key_Enter,
                                              QtCore.Qt.Key.Key_Return):
            # The active tool handles contour shortcuts first. Never close the host
            # or run an unrelated dialog default button for an unhandled key.
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_tool_labels()

    def update_embedded_scale(self, scale):
        """Keep the user's panel width in proportion when the host font changes."""
        if not self.embedded or self._interface_scale == scale:
            return
        splitter = self._mask_splitter
        canvas, panel = splitter.sizes()
        width = round((panel / self._interface_scale if panel else 342) * scale)
        self._interface_scale = scale
        self.tabs.setMinimumWidth(round(314 * scale))
        for spin in self.findChildren(QtWidgets.QSpinBox):
            spin.setMinimumWidth(round((72 if spin in self.region_fields else 90) * scale))
        splitter.setSizes([max(1, canvas + panel - width), width])
        self._fit_tool_labels()

    def event(self, event):
        result = super().event(event)
        if event.type() == QtCore.QEvent.Type.LayoutRequest:
            # A new UI scale or a change of SAM mode can change the toolbar's
            # required width without resizing the editor.
            self._fit_tool_labels()
        return result

    def _fit_tool_labels(self):
        guide = getattr(self, 'guide', None)
        if not (guide and guide.ready and self.embedded):
            return
        # Leave room for the tile name, navigation, region and help controls.
        icon_width = self.previous_tile_button.sizeHint().width()
        available = (self.width() - 3 * icon_width - self.region_toggle.sizeHint().width()
                     - self.targets.fontMetrics().averageCharWidth() * 28 - 60)
        tools = [button for button in guide.tools.values() if button.isVisibleTo(self)]
        available -= (len(tools) + 1) * (icon_width + 5)
        style = QtCore.Qt.ToolButtonStyle
        # Keep brush and eraser labels at intermediate widths.
        for group in ([b for b in tools if b.defaultAction().data() in ('paint', 'erase')],
                      [b for b in tools if b.defaultAction().data() not in ('paint', 'erase')],
                      [self._more_tools]):
            available -= sum(b.fontMetrics().horizontalAdvance(b.text()) + 8 for b in group)
            for button in group:
                full = style.ToolButtonTextOnly if button is self._more_tools else style.ToolButtonTextBesideIcon
                desired = full if available >= 0 else style.ToolButtonIconOnly
                if button.toolButtonStyle() != desired:
                    button.setToolButtonStyle(desired)

    def _draft_hint(self):
        if self.annotation_mode == 'manual':
            return tr('Check the mask and save the draft (Ctrl+S).')
        if self.annotation_mode == 'deep':
            return tr('Review each SAM proposal before adding it to the draft.')
        return tr('Manual draft. Create a contour or paint a new object. Model confidence never marks it reviewed.')

    def _can_switch_editing(self):
        if (self._contour_effort or self.gestures.points or self._split_preview is not None
                or self.viewer.polygon.active or self.viewer.polygon.closed):
            self._error(tr('Finish or cancel the current mask edit first.'))
            return False
        return self.can_leave()

    def set_annotation_mode(self, mode):
        """Show either manual tools or SAM over the same native pixels and draft."""
        if not self.embedded or mode not in ('manual', 'deep'):
            raise ValueError('Unknown embedded annotation mode')
        if self.annotation_mode == mode:
            return True
        if not self._can_switch_editing():
            return False
        old_hint = self._draft_hint()
        deep = mode == 'deep'
        if self.tools.currentData() != 'select':
            self._set_tool('select')
        self.annotation_mode = mode
        if deep and not getattr(self, '_deployment_checked', False):
            self._deployment_checked = True
            try:
                self._apply_deployment()
            except (OSError, ValueError, RuntimeError) as error:
                self.sam_checkpoint.clear()
                from .segmentation_messages import operator_error
                self._error(operator_error(error))
        self.tabs.setCurrentIndex(0)
        self.tabs.setTabVisible(1, deep)
        self.model_options.setVisible(deep)
        self.guide.select(('sam' if self.sam_mode.currentData() == 'interactive' else 'auto')
                          if deep else 'manual')
        if not deep and self._proposal is not None:
            self._paused_proposal = (self._proposal_undo, self._proposal_redo)
        self._proposal_selected()
        if deep and self._paused_proposal is not None:
            self._proposal_undo, self._proposal_redo = self._paused_proposal
            self._paused_proposal = None
            self._draw()
        self._sync_tools()
        if self.session and self.status.text() in ('', old_hint):
            self.status.setText(self._draft_hint())
        self._fit_tool_labels()
        return True

    def _annotation_toolbar(self):
        manual, prompts = QtWidgets.QWidget(self), QtWidgets.QWidget(self)
        manual_row, prompt_row = QtWidgets.QHBoxLayout(manual), QtWidgets.QHBoxLayout(prompts)
        for row in (manual_row, prompt_row):
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(5)
        self._more_tools = QtWidgets.QToolButton(self)
        self._more_tools.setObjectName('annotationMoreTools')
        self._more_tools.setProperty('annotationTool', True)
        self._more_tools.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
        self._more_tools.setText(tr('More tools'))
        if self.embedded:
            self._more_tools.setProperty('buttonIcon', 'grid')
            self._more_tools.setIcon(tool_icon(self, 'grid'))
        self._more_tools.setAccessibleName(tr('More tools'))
        self._more_tools.setCheckable(True)
        self._more_tools.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        action_help(self._more_tools, self._help_topic, 'More tools')
        menu = QtWidgets.QMenu(self._more_tools)
        self._more_tools.setMenu(menu)
        toolbar = _AnnotationToolStrip(manual, prompts, self._more_tools, self)

        # Keep the selector used by the drawing gestures and existing shortcuts.
        self.tools = QtWidgets.QComboBox(self)
        self.tools.hide()
        self._tool_group = QtGui.QActionGroup(toolbar)
        self._tool_actions = {}
        tools = (
            ('select', 'Select object / Pan', 'pointer', 'Select / Pan', 'H'),
            ('paint', 'Brush', 'edit', 'Brush', 'B'),
            ('erase', 'Eraser', 'erase', 'Eraser', 'E'),
            ('positive', 'SAM positive point', 'positive', 'SAM +', ''),
            ('negative', 'SAM negative point', 'negative', 'SAM −', ''),
            ('box', 'SAM box', 'box', 'SAM box', ''),
            ('ignore', 'Exclude pixels from training', 'edit', '', ''),
            ('unignore', 'Clear pixel exclusion', 'erase', '', ''),
            ('split_line', 'Split with a line', 'edit', '', ''),
            ('split_markers', 'Split by markers', 'edit', '', ''),
            ('trace_fiber', 'Trace one crossing fiber', 'edit', '', ''),
        )
        for key, title, icon, label, shortcut in tools:
            if self.microscopy and key == 'trace_fiber':
                continue
            action = QtGui.QAction(tool_icon(self, icon), tr(label or title), self._tool_group)
            action.setCheckable(True)
            action.setData(key)
            self._tool_actions[key] = action
            self.tools.addItem(tr(title), key)
            if label:
                tip = f'{tr(title)} ({shortcut})' if shortcut else tr(title)
                is_prompt = key in ('positive', 'negative', 'box')
                if is_prompt:
                    tip += '\n' + tr('Right-click a positive or negative point to remove only that point.')
                action.setToolTip(tip)
                action.setWhatsThis(tip)
                button = QtWidgets.QToolButton(toolbar)
                button.setProperty('annotationTool', True)
                button.setDefaultAction(action)
                button.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
                button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly if self.embedded
                                          else QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                button.setAccessibleName(tr(title))
                action_help(button, 'local_sam' if is_prompt else self._help_topic, tip)
                row = prompt_row if is_prompt else manual_row
                row.addWidget(button)
            else:
                menu.addAction(action)
        self._tool_group.triggered.connect(self._choose_toolbar_tool)
        self.tools.currentIndexChanged.connect(self._tool_changed)
        from .sam_prompt_style import AnnotationToolStyle
        self._annotation_style = AnnotationToolStyle(toolbar)
        return toolbar

    def _choose_toolbar_tool(self, action):
        tool = action.data()
        self._set_tool(tool)
        if tool != 'select':
            self.tabs.setCurrentIndex(0)
        if tool in _SPLIT_TOOLS:
            self.tabs.widget(0).verticalScrollBar().setValue(0)

    def _spin(self, low, high, value):
        spin = ParameterSpinBox(); spin.setRange(low, high); spin.setValue(value)
        spin.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        spin.setMinimumWidth(round(90 * self._interface_scale)); return spin

    def _button(self, title, callback):
        primary = self.embedded and title in ('Draw contour', 'Use contour')
        return action_button(self, title, callback, primary=primary)

    def _tile_button(self, title, step):
        button = QtWidgets.QToolButton(self)
        button.setText(tr(title))
        icon = 'forward' if (step > 0) != self.isRightToLeft() else 'back'
        button.setProperty('buttonIcon', icon)
        button.setIcon(tool_icon(self, icon))
        button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        action_help(button, 'training_annotations',
                    'Open the adjacent active tile in this dataset. The current draft is saved first.')
        button.clicked.connect(lambda: self._step_tile(step))
        return button

    def _adjacent_tile(self, step):
        """Return a neighbour from the current prepared dataset, if present."""
        current = self.targets.currentData()
        index = self.targets.currentIndex() + step
        other = self.targets.itemData(index)
        if (current and other and current['kind'] == other['kind'] == 'tile'
                and current['id'] == other['id']):
            return index
        return None

    def _step_tile(self, step):
        index = self._adjacent_tile(step)
        if index is not None:
            self.targets.setCurrentIndex(index)

    def _sync_tile_controls(self):
        target = self.targets.currentData()
        is_tile = bool(target and target['kind'] == 'tile')
        for step, button in ((-1, self.previous_tile_button), (1, self.next_tile_button)):
            button.setVisible(is_tile)
            button.setEnabled(self._adjacent_tile(step) is not None)
        self.tile_pixels.setEnabled(is_tile)
        self.pixel_label.setVisible(is_tile)
        self.tile_pixels.setVisible(is_tile)
        self.grid_label.setVisible(is_tile)
        self.sam_grid.setVisible(is_tile)
        self.show_reference.setVisible(is_tile)
        self.pair.set_tile(is_tile)
        if self.embedded and self.current_tile_name != self._last_tile:
            self._last_tile = self.current_tile_name
            self.targets.setToolTip(self._last_tile)
            self.tileChanged.emit(self._last_tile)

    def _update_reference_view(self):
        self.pair.update_reference()

    @property
    def annotation_scale(self):
        """Scene units per native pixel, with both origins at the upper left."""
        return 1.0 if self._grid is None else self._grid.scale

    def _grid_changed(self):
        self.set_native_tiles(self.sam_grid.currentData() == 'native')

    def set_native_tiles(self, native):
        """Apply a grid preference without reloading or replacing the native draft."""
        self.sam_grid.prefer_model = not native
        if self._tile_frame is None or self.sam_grid.findData('model') < 0 or native == (self._grid is None):
            return
        if not self._can_switch_editing():
            self.sam_grid.prefer_model = self._grid is not None
            self.sam_grid.reflect(self._grid)
            return
        self._show_tile_frame()
        self._update_reference_view()
        self._draw()

    def model_frame(self, grid):
        """Preserve the black background of the prepared model tile."""
        return grayscale_image(self._annotation_display(grid.image, grid.valid))

    def _show_tile_frame(self):
        """Replace only the view and SAM input. Keep the same draft and edit history."""
        self.gestures.cancel()
        self._grid = None
        if self.sam_grid.prefer_model and self.sam_grid.findData('model') >= 0:
            from .sam_grid import SamGrid
            self._grid = SamGrid(self.session, for_display=True)
        frame = self.model_frame(self._grid) if self._grid else self._tile_frame
        self.sam_grid.reflect(self._grid)
        self._items.clear()
        self._prompt_items.clear()
        step = 1 / self.annotation_scale
        caption = self.sam_grid.model_caption() if self._grid else tr('Annotated tile')
        self.viewer.set_image_frame(frame, caption, ruler_scale=(step, step, None))

    def _error(self, error):
        self.status.setText(str(error))

    def _region_hint(self):
        if self.microscopy:
            return tr('Open a source image region to annotate cells or nuclei.')
        return tr('Choose an image or native tile and open a bounded region.')

    def _build_microscopy_controls(self, layout):
        kind_label = QtWidgets.QLabel(tr('Cell or nucleus'))
        self.microscopy_kind = QtWidgets.QComboBox()
        self.microscopy_kind.addItem(tr('Nucleus'), 'nucleus')
        self.microscopy_kind.addItem(tr('Cell'), 'cell')
        self.microscopy_kind.setCurrentIndex(self.microscopy_kind.findData(MICROSCOPY_DEFAULTS['object_kind']))
        kind_label.setBuddy(self.microscopy_kind)
        layout.addWidget(kind_label)
        layout.addWidget(attach_help(self.microscopy_kind, self._help_topic))
        self.microscopy_contrast = QtWidgets.QCheckBox(tr('Percentile contrast for display and SAM'))
        self.microscopy_contrast.setChecked(MICROSCOPY_DEFAULTS['percentile_contrast'])
        action_help(self.microscopy_contrast, self._help_topic,
                    'Stretch the selected channel between the 1st and 99.8th percentiles. Original intensities stay available for measurements.')
        self.microscopy_contrast.toggled.connect(self._microscopy_contrast_changed)
        layout.addWidget(self.microscopy_contrast)
        self.microscopy_import = self._button('Import instance mask TIFF…', self._import_microscopy_masks)
        self.microscopy_export = self._button('Export microscopy measurements…', self._export_microscopy_measurements)
        layout.addWidget(self.microscopy_import)
        layout.addWidget(self.microscopy_export)

    def _annotation_display(self, image, valid):
        if self.microscopy_contrast is not None and self.microscopy_contrast.isChecked():
            from .sam_backend import microscopy_preview
            return microscopy_preview(image, valid)
        return _processing_uint8(image)

    def _annotation_sam_context(self):
        context = self.session.context
        if self.microscopy_contrast is not None and self.microscopy_contrast.isChecked():
            from .sam_backend import MICROSCOPY_PERCENTILE
            return dict(context, model_input_normalization=MICROSCOPY_PERCENTILE)
        return context

    def _microscopy_contrast_changed(self, _checked):
        if self.session is not None:
            from .image_levels import grayscale_image
            self._invalidate()
            preview = self._annotation_display(self.session.image, self.session.valid)
            self.viewer.replace_display_pixels(grayscale_image(preview))

    def _microscopy_region_matches(self):
        if self.session is None:
            return False
        context = self.session.context
        target = context.get('target') or {}
        x, y, width, height = (field.value() for field in self.region_fields)
        return (context.get('workflow') == MICROSCOPY_WORKFLOW
                and target.get('kind') == 'source' and target == self.targets.currentData()
                and context.get('local_bounds') == [x, y, x + width, y + height]
                and context.get('channel') == self.channel.value() and context.get('plane') == self.plane.value())

    def _check_microscopy_region(self):
        if not self._microscopy_region_matches():
            raise ValueError(tr('Apply the selected image region before importing, running SAM, or exporting.'))
        if not self._active_image_matches():
            raise ValueError(tr('The image changed. Reopen the region.'))
        if self._job is not None or self._preview_queued:
            raise ValueError(tr('Finish or cancel SAM before importing or exporting microscopy masks.'))
        if self.viewer.polygon.active or self.viewer.polygon.closed or self._split_preview is not None:
            raise ValueError(tr('Finish or cancel the current mask edit first.'))

    def _import_microscopy_masks(self):
        from .microscopy_import import import_microscopy_instances
        try:
            self._check_microscopy_region()
            filename, _ = QtWidgets.QFileDialog.getOpenFileName(self, tr('Import instance mask TIFF…'),
                                                               '', 'TIFF (*.tif *.tiff)')
            if filename:
                self._check_microscopy_region()
                count = import_microscopy_instances(self.session, filename)
                self._changed()
                self.status.setText(tr('Imported {count} draft masks. Use Confirm mask after inspecting each mask.', count=count))
        except (OSError, ValueError) as error:
            self._error(error)

    def _export_microscopy_measurements(self):
        if self.recovery_pending:
            self._show_recovery()
            return
        from .microscopy_measurements import export_microscopy_measurements
        from .source_options import source_options
        try:
            self._check_microscopy_region()
            parent = QtWidgets.QFileDialog.getExistingDirectory(self, tr('Choose export parent folder'),
                                                                str(self.project.workspace))
            if not parent:
                return
            self._check_microscopy_region()
            source_id = self.session.context['target']['id']
            source = next((s for s in self.project.sources if s['id'] == source_id), None)
            if source is None:
                raise ValueError(tr('The image changed. Reopen the region.'))
            _, calibration = source_options(self.project, self.project.settings, source=source)
            if calibration['mode'] == 'manual':
                calibration.update(status='manual', source='Project manual pixel size')
            self._check_microscopy_region()
            result = export_microscopy_measurements(self.session, parent, calibration,
                                                    object_kind=self.microscopy_kind.currentData(),
                                                    project=self.project)
            self.status.setText(tr('Exported {count} confirmed microscopy objects to {path}.',
                                   count=result['objects'], path=result['path']))
        except (OSError, ValueError) as error:
            self._error(error)

    def _confirm_shape(self):
        if self.session:
            action = self._review_microscopy_shape if self.microscopy else self._review_shape
            self._feedback_action(action, self.session.confirm_shape, save=not self.microscopy)

    def _review_microscopy_shape(self, confirm):
        self._check_microscopy_region()
        selected = self.session.objects.get(self.session.selected_id)
        if selected is not None and selected.get('ambiguous_crossing'):
            raise ValueError(tr('Clear the uncertain-shape exclusion before confirming this mask.'))
        if selected is not None and any(
                other is not selected and other['shape_reviewed'] and not other.get('ambiguous_crossing')
                and np.any(selected['mask'] & other['mask']) for other in self.session.objects.values()):
            raise ValueError(tr('This mask shares pixels with another confirmed object. Adjust the boundary and confirm again.'))
        self._review_shape(confirm)
        next_draft = next((ident for ident, obj in self.session.objects.items()
                           if not obj['shape_reviewed'] and not obj.get('ambiguous_crossing')), None)
        if next_draft is not None:
            self.session.select(next_draft)

    def _review_shape(self, confirm):
        confirm()
        ident = self.session.selected_id
        self.record_mask_effort('confirm_shape', object_id=ident, **self._effort_shape_state(ident))

    def _effort_shape_state(self, ident):
        obj = self.session.objects.get(ident)
        if obj is None:
            return dict(shape_reviewed=False)
        feedback = self.session.feedback
        initial = feedback.generated.get(obj.get('proposal_id'), {}).get('target')
        final = feedback.by_id.get(obj['revision_id'], {}).get('target')
        return dict(shape_reviewed=obj['shape_reviewed'],
                    mask_changed=initial != final if initial and final else None)

    def _shape_coverage(self, checked):
        if self.session:
            if self.microscopy:
                self._feedback_action(self._set_microscopy_coverage, checked, save=False)
            else:
                self._feedback_action(self.session.set_shape_complete, checked)

    def _set_microscopy_coverage(self, checked):
        self._check_microscopy_region()
        self.session.set_shape_complete(checked)

    def _mark_ambiguous(self, checked):
        if self.session and self.session.selected_id:
            def mark():
                self.session.set_ambiguous_crossing(checked)
                ident = self.session.selected_id
                self.record_mask_effort('crossing_flag', object_id=ident,
                                        ambiguous=checked, **self._effort_shape_state(ident))
            self._feedback_action(mark)

    def _mark_missed(self):
        def mark():
            self.session.mark_missed_object()
            self.record_mask_effort('missed_object', object_id=self.session.selected_id)
        self._feedback_action(mark)

    def _feedback_action(self, action, *args, save=True, **kwargs):
        try:
            action(*args, **kwargs)
            self._changed()
            if save:
                self.save_annotations()
        except (ValueError, OSError, KeyError) as error:
            self._refresh()
            self._error(error)

    def _import_measurements(self):
        from .segmentation_measurements import import_measurement_masks
        if self.session:
            try:
                result = import_measurement_masks(self.project,self.session)
                if result['imported']:
                    self._changed()
                    if self.save_annotations() is None: return
                self.status.setText(tr('Imported {imported} masks. Already linked: {existing}. Skipped: {skipped}.', **result))
            except (OSError, ValueError, KeyError) as error:
                self._error(error)

    def _open_training(self):
        from .segmentation_panel import SegmentationPanel
        if self._dirty and self.save_annotations() is None: return
        if not hasattr(self, 'training_panel'):
            self.training_panel = SegmentationPanel(self)
        self.training_panel.refresh()
        self.training_panel.show()
        self.training_panel.raise_()

    def _open_snapshot_viewer(self):
        from .segmentation_snapshot_view import TrainingSnapshotViewer
        if not hasattr(self, 'snapshot_viewer'):
            self.snapshot_viewer = TrainingSnapshotViewer(self)
        self.snapshot_viewer.refresh()
        self.snapshot_viewer.show()
        self.snapshot_viewer.raise_()

    def _discard_split(self):
        if self._split_marks:
            self._remove_items(self._split_marks)
            self.status.setText(tr(_MARKER_HINT))
        if self._split_overlay is not None:
            try:
                self.viewer.scene.removeItem(self._split_overlay)
            except RuntimeError:
                pass
        self._split_preview = self._split_overlay = None
        if hasattr(self,'apply_split'):
            self.apply_split.setEnabled(False)
            self.cancel_split.setEnabled(False)

    def _place_split_marker(self, point):
        """Stage one seed, then let each new click move the nearer of two seeds."""
        from .segmentation_split import split_by_markers
        ident = self.session.selected_id
        if ident is None or self._proposal is not None:
            raise ValueError(tr(_MARKER_HINT))
        if ident in self.pair.edit_masks.hidden:
            self.pair.edit_masks.show_object(ident)
        mask = self.session.objects[ident]['mask']
        if not mask[point[1], point[0]]:
            raise ValueError(tr('Choose two different pixels inside the selected mask.'))
        if np.any(mask & (~self.session.valid | self.session.ignore)):
            raise ValueError(tr('The mask includes excluded pixels. Check the exclusions before splitting.'))
        markers = []
        if self._split_preview:
            session, parent, _, previous = self._split_preview
            if session is self.session and ident == parent:
                markers = list(previous.get('markers_xy', ()))
        if len(markers) < 2:
            markers.append(list(point))
        else:
            nearest = min(range(2), key=lambda i: math.dist(point, markers[i]))
            markers[nearest] = list(point)
        if len(markers) == 1:
            # Block publication and grid changes even while waiting for the second click.
            self._discard_split()
            self._split_preview = (self.session, ident, [], dict(markers_xy=markers))
            self.cancel_split.setEnabled(True)
            self.status.setText(tr('Click inside the second particle. Esc cancels.'))
        else:
            children, geometry = split_by_markers(mask, markers)
            self.record_mask_effort('split_preview', object_id=ident, points_xy=markers, tool='split_markers')
            self._show_split(ident, children, geometry)
            a, b = (int(child.sum()) for child in children)
            self.status.setText(tr('Blue {a} + orange {b} = {total} px. Click to move the nearest marker, confirm or cancel (Esc).',
                                   a=a, b=b, total=a+b))
        for (x, y), color in zip(markers, _SPLIT_COLORS):
            mark = self.viewer.scene.addEllipse(-5, -5, 10, 10, QtGui.QPen(QtGui.QColor('black'), 2),
                                                QtGui.QBrush(QtGui.QColor(*color)))
            mark.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            mark.setPos((x+.5)*self.annotation_scale, (y+.5)*self.annotation_scale)
            mark.setZValue(5)
            self._split_marks.append(mark)

    def _preview_split(self, points, trace_width=None, *, gesture_ms=None):
        from .segmentation_split import split_by_trace, split_with_line
        ident = self.session.selected_id
        mask = self.session.objects[ident]['mask']
        children, geometry = (split_with_line(mask, points) if trace_width is None else
                              split_by_trace(mask, points, trace_width))
        if gesture_ms is not None:
            geometry['gesture_ms'] = gesture_ms
        self._show_split(ident, children, geometry)
        self.status.setText(tr('Check both colored parts. Confirm separation or draw the line again.'))

    def _show_split(self, ident, children, geometry):
        self._discard_split()
        self._split_preview = (self.session, ident, children, geometry)
        h, w = children[0].shape
        rgba = np.zeros((h,w,4),np.uint8)
        for child, color in zip(children, _SPLIT_COLORS):
            rgba[child] = (*color, 195)
        image = QtGui.QImage(rgba.tobytes(),w,h,w*4,QtGui.QImage.Format.Format_RGBA8888).copy()
        self._split_overlay = self.viewer.scene.addPixmap(QtGui.QPixmap.fromImage(image))
        self._split_overlay.setScale(self.annotation_scale)
        self._split_overlay.setZValue(4)
        self.apply_split.setEnabled(True)
        self.cancel_split.setEnabled(True)

    def _commit_split(self):
        if self._split_preview:
            session, ident, children, geometry = self._split_preview
            if children and self.session is session and session.selected_id == ident:
                self._feedback_action(self._replace_effort_objects, [ident], children, 'split', geometry)

    def _merge_objects(self):
        session = self.session
        ident = session.selected_id
        others = [i for i in session.objects if i != ident]
        if not ident or not others: return
        names = [f"{session.object_display_name(i)} ({session.objects[i]['number']})" for i in others]
        name, ok = QtWidgets.QInputDialog.getItem(self,tr('Merge marked objects'),tr('Second object'),names,0,False)
        if ok:
            other = others[names.index(name)]
            merged = session.objects[ident]['mask'] | session.objects[other]['mask']
            self._feedback_action(self._replace_effort_objects, [ident, other], [merged], 'merge')

    def _replace_effort_objects(self, parents, masks, operation, geometry=None):
        parent_efforts = [self._mask_effort(object_id=ident) for ident in parents]
        children = self.session.replace_objects(parents, masks, operation=operation, geometry=geometry)
        self.effort.record(parent_efforts[0], operation, object_id=parents[0],
                           parent_object_ids=parents, child_object_ids=children,
                           geometry=geometry, changed=True)
        for effort, ident in zip(parent_efforts[1:], parents[1:]):
            self.effort.record(effort, 'replaced', object_id=ident, child_object_ids=children)
        for ident in children:
            self.effort.replacement(ident, parent_efforts)

    def _invalidate(self, *_):
        self._discard_split()
        self.gestures.cancel()
        self._token += 1
        self.cancel_sam()
        if hasattr(self, 'viewer'): self._draw()

    def _region_geometry_changed(self, *_):
        if self._region_timer.isActive() or self._region_token is not None:
            self._region_timer.stop()
            self._region_token = None
            message = self._region_hint()
            self.viewer.set_caption(message)
            self.status.setText(message)
        self._invalidate()
        if self.microscopy and self.session is not None and not self._microscopy_region_matches():
            self.status.setText(tr('Apply the selected image region before importing, running SAM, or exporting.'))

    def _leave_region(self):
        if self.embedded and self.session is not None and not self._can_switch_editing():
            self._set_region_controls(self.session.context)
            return False
        self.gestures.cancel()
        if self._job is not None:
            self.cancel_sam()
        self._end_effort_prompt('region_closed')
        self._abandon_contour()
        if self._dirty and self.save_annotations() is None:
            self._set_region_controls(self.session.context)
            return False
        self.navigation.remember(self.session)
        self._region_timer.stop()
        self._region_token = None
        self.session = None
        self._grid = None
        self.sam_grid.bind(None)
        self._recovery_error = ''
        self._show_recovery()
        self.effort = None
        self._items, self.points, self.box = [], [], None
        self._prompt_items.clear()
        self._proposals = []
        self._invalidate()
        self.viewer.clear()
        self._tile_frame = None
        self._update_reference_view()
        self.tile_details.hide()
        self._update_proposals()
        self._refresh()
        return True

    def _configure_target(self, target):
        w, h, channels, planes = target_size(self.project, target)
        if target['kind'] == 'tile':
            saved = tile_source_settings(self.project.get_dataset(target['id']))
            channel, plane = int(saved.get('channel', 0)), int(saved.get('plane', 0))
            self.channel.setRange(channel, channel)
            self.plane.setRange(plane, plane)
            self.channel.setEnabled(False)
            self.plane.setEnabled(False)
        else:
            self.channel.setRange(0, channels-1)
            self.plane.setRange(0, planes-1)
            self.channel.setEnabled(channels > 1)
            self.plane.setEnabled(planes > 1)
        if max(w, h) <= DEFAULTS['max_region_side'] and (
                target['kind'] == 'tile' or self.microscopy and w * h <= DEFAULTS['max_sam_pixels']):
            region_size = (w, h)
        else:
            region_size = (min(w, DEFAULTS['region_size']), min(h, DEFAULTS['region_size']))
        for field, value in zip(self.region_fields, (0, 0, *region_size)):
            field.setValue(value)

    def _target_changed(self, *_):
        if not self._leave_region():
            return
        target = self.targets.currentData()
        self._sync_tile_controls()
        if target is None: return
        try:
            self._configure_target(target)
            if target['kind'] == 'tile':
                self._schedule_tile_read()
            else:
                self.region_toggle.setChecked(True)
                self.status.setText(self._region_hint())
        except Exception as error:
            self._error(error)
            self.viewer.set_caption(str(error))

    def _queue_tile_region(self, *_):
        if self._leave_region():
            self._schedule_tile_read()

    def _schedule_tile_read(self):
        self.status.setText(tr('Reading native region…'))
        self.viewer.set_caption(self.status.text())
        self._region_timer.start(75)

    def load_region(self):
        if self.navigation.keep_current():
            return
        if self._leave_region():
            self._read_selected_region()

    @property
    def recovery_pending(self):
        return bool(self._recovery_error or self.session and self.session.recovery_warning)

    def _show_recovery(self):
        blocked = self.recovery_pending
        for widget in (self._draft_tools, self._draft_sidebar, self.viewer.view):
            widget.setEnabled(not blocked)
        for shortcut in self._shortcuts:
            shortcut.setEnabled(not blocked)
        self._recovery_bar.setVisible(blocked)
        if blocked:
            self.continue_button.setVisible(bool(self.session and self.session.recovery_warning))
            self.status.setText(self._recovery_error or self.session.recovery_warning)
        if self.guide:
            self.guide.refresh()

    def retry_recovery(self):
        if self.recovery_pending:
            if self.session is not None:
                self._set_region_controls(self.session.context)
            self.load_region()

    def continue_recovery(self):
        if not self.recovery_pending or self.session is None:
            return
        session = self.session
        message = tr('Continue from {version}? Saving will create a new draft. Existing versions will be kept.',
                     version=Path(session.saved_path).name)
        answer = QtWidgets.QMessageBox.StandardButton
        if QtWidgets.QMessageBox.question(self, self.windowTitle(), message, answer.Yes | answer.No,
                                          answer.No) != answer.Yes or self.session is not session:
            return
        try:
            if not self._active_image_matches():
                raise ValueError(tr('The image changed. Reopen the region.'))
            path = session.continue_from_review(self.project)
            self._show_recovery()
            self._refresh()
            self.status.setText(tr('Annotations saved: {path}', path=str(path)))
        except Exception as error:
            if session.history_pending:
                self._dirty = True
                self._show_recovery()
                self._refresh()
                self._error(tr('Draft already saved. Press Ctrl+S to finish the history entry. {reason}',
                               reason=str(error)))
            else:
                self._error(error)

    @property
    def history_pending(self):
        return self.session is not None and self.session.history_pending

    def has_pending_changes(self):
        return bool(self._dirty or self.history_pending or self._contour_effort or self.gestures.points
                    or (self.effort and self.effort.prompt_id))

    def can_leave(self):
        """A running operation owns the draft until its result is handled."""
        busy = self._tasks.keys() - self._region_reads if self.embedded else self._tasks
        if (self._job is not None or self._preview_queued or busy
                or self._publication_task is not None or self._export_task is not None):
            self.status.setText(tr('Wait for the annotation operation to finish before continuing.'))
            return False
        return True

    def save_active_draft(self):
        """Saving the host project does not end an ongoing annotation session."""
        return (not self.recovery_pending and self._can_switch_editing()
                and self.save_annotations() is not None)

    def save_for_transition(self):
        if not self.can_leave() or self.recovery_pending:
            return False
        if self._contour_effort or self.gestures.points:
            self.status.setText(tr('Finish or cancel the current contour before saving.'))
            return False
        # Complete the effort record before the single save, never during teardown.
        self._end_effort_prompt('editor_closed')
        return self.save_annotations() is not None

    def discard_pending_changes(self):
        """Stop producers before releasing the effort journal, without recording new changes."""
        self._region_token = None
        self._region_timer.stop()
        self.gestures.cancel(completed=True)
        self._contour_effort = None
        self._invalidate()
        self.effort = None
        self._dirty = False

    def _read_selected_region(self):
        target = self.targets.currentData()
        if target is None: return
        target = deepcopy(target)
        if target['kind'] == 'tile' and self.tile_pixels.currentData() == 'original':
            target['pixel_source'] = 'original'
        self._invalidate()
        token = self._region_token = self._token
        x, y, w, h = [field.value() for field in self.region_fields]
        channel, plane = self.channel.value(), self.plane.value()
        task = _RegionTask(token, lambda: restored_region(self.project, *read_annotation_region(
            self.project, target, channel, plane, [x, y, x+w, y+h], microscopy=self.microscopy)))
        self._region_reads.add(token)
        self._tasks[token] = task; task.signals.done.connect(self._region_ready)
        self.status.setText(tr('Reading native region…'))
        self.viewer.set_caption(self.status.text())
        image_pool().start(task)

    def _region_ready(self, token, result, error):
        self._region_reads.discard(token)
        self._tasks.pop(token, None)
        if token != self._region_token: return
        self._region_token = None
        if error:
            self._recovery_error = error
            self._show_recovery()
            self._error(error)
            self.viewer.set_caption(error)
        else:
            self.open_region(*result)
            self.regionOpened.emit()

    def _set_region_controls(self, context):
        target=context.get('target')
        if target:
            selection = {key:value for key,value in target.items() if key != 'pixel_source'}
            for index in range(self.targets.count()):
                if self.targets.itemData(index) == selection:
                    if self.targets.currentIndex() != index:
                        with QtCore.QSignalBlocker(self.targets):
                            self.targets.setCurrentIndex(index)
                        self._configure_target(selection)
                    break
            with QtCore.QSignalBlocker(self.tile_pixels):
                self.tile_pixels.setCurrentIndex(self.tile_pixels.findData(target.get('pixel_source', 'active')))
            bounds=context.get('local_bounds',context['bounds'])
            values=(bounds[0],bounds[1],bounds[2]-bounds[0],bounds[3]-bounds[1])
            for field,value in zip(self.region_fields,values):
                with QtCore.QSignalBlocker(field): field.setValue(value)
            for field,key in ((self.channel,'channel'),(self.plane,'plane')):
                with QtCore.QSignalBlocker(field): field.setValue(context.get(key,0))
        self._sync_tile_controls()

    def open_region(self, image, valid, context, restored=None):
        """Open immutable native pixels as a new independent annotation draft."""
        from .training_annotations import AnnotationSession
        if (context.get('workflow') == MICROSCOPY_WORKFLOW) != self.microscopy:
            raise ValueError(tr('Open this draft in the editor mode that saved it.'))
        if self.microscopy and (context.get('target') or {}).get('kind') != 'source':
            raise ValueError(tr('Open an annotation saved from a source image.'))
        if self.history_pending:
            raise ValueError(tr('A draft is already on disk. Choose Save changes to complete the project history.'))
        self._region_timer.stop()
        self._region_token = None
        self._invalidate()
        self._set_region_controls(context)
        self.pair.edit_masks.hidden.clear()
        self.pair.peer_masks.hidden.clear()
        self._recovery_error = ''
        self.session = restored if restored is not None else AnnotationSession(image, valid, context)
        self.effort = AnnotationEffort(self.session)
        self._contour_effort = None
        self._proposals=[]; self._proposal=None
        self._proposal_undo,self._proposal_redo=[],[]
        self.points, self.box, self._items = [], None, []
        self._prompt_items.clear()
        # Rebuilding proposal controls can emit a draw. Replace the image first:
        # ImageViewer clears its scene and destroys all previous native items.
        is_tile = (context.get('target') or {}).get('kind') == 'tile'
        details = (str(context.get('source_name',''))+' · '+
            (tr('Original (no filters)')+' · ' if context.get('pixel_source') == 'original' else '')+
            tr('Native region · {w} × {h} px · {dtype}', w=image.shape[1], h=image.shape[0], dtype=str(image.dtype))+
            f" · C={context.get('channel',0)}, P={context.get('plane',0)} · XY={tuple(context.get('source_offset', context.get('bounds',[0,0])[:2]))}")
        # Live brush patches sample the native frame even on a reduced grid.
        frame = grayscale_image(self._annotation_display(image, valid))
        self._tile_frame = frame if is_tile else None
        self._grid = None
        self.sam_grid.bind(self.session if is_tile else None)
        if is_tile:
            self._show_tile_frame()
        else:
            self.viewer.set_image_frame(frame, details, ruler_scale=(1, 1, None))
        self.tile_details.setVisible(is_tile)
        if is_tile:
            self.tile_details.setText(details)
        self._update_reference_view()
        self._restore_proposals()
        self._dirty = False
        self.status.setText(self._draft_hint())
        if restored is not None:
            self.status.setText(tr('Saved annotations restored for this region.'))
        self.navigation.update_button()
        self._refresh()
        self._show_recovery()

    def _restore_proposals(self):
        self._proposals=[p['mask'].copy() for p in self.session.pending_proposals]
        self._update_proposals()

    def _save_proposal_changes(self):
        self._dirty=True
        return self.save_annotations()

    def create_contour(self, points):
        """Create an exact native-grid mask without intensity thresholding."""
        ident = self.session.create_object(points=points)
        if self._contour_effort:
            self.effort.record(self._contour_effort, 'contour', object_id=ident, points_xy=points, changed=True)
            self._contour_effort = None
        else:
            self.record_mask_effort('contour', object_id=ident, points_xy=points, changed=True)
        self.proposal_list.setCurrentIndex(-1)
        self._changed(); return ident

    def new_object(self):
        if self.session:
            ident = self.session.create_object()
            self.record_mask_effort('create_object', object_id=ident)
            self.proposal_list.setCurrentIndex(-1)
            self._set_tool('paint'); self._changed()

    def delete_object(self):
        if self.session and self.session.selected_id:
            # Object deletion belongs to annotation history even while a SAM proposal is visible.
            self.proposal_list.setCurrentIndex(-1)
            if self.viewer.measurement_active:
                self._set_tool('select')
            ident = self.session.selected_id
            effort = self._mask_effort(object_id=ident)
            self.session.delete_object()
            self.effort.record(effort, 'delete', object_id=ident, changed=True)
            self._changed()

    def start_contour(self):
        if self.session is None:
            return
        if self.guide:
            self.guide.select('manual')
        self._set_tool('select')
        self.viewer.polygon.start('path')
        self._contour_effort = self._mask_effort()
        self._dirty = True

    def record_contour_effort(self, action, **details):
        self.effort.record(self._contour_effort, action, **details)
        self._dirty = True

    def _abandon_contour(self):
        if self._contour_effort:
            self.record_contour_effort('abandon', reason='contour_closed')
            self._contour_effort = None

    def _contour(self):
        try:
            polygon = self.viewer.polygon
            if not polygon.closed:
                raise ValueError(tr('Close a simple contour with Enter or a double-click first.'))
            scale = self.annotation_scale
            points = [[p.x()/scale, p.y()/scale] for p in polygon.points]
            self.create_contour(points)
            polygon.set_active(False)
        except Exception as error:
            self._error(error)

    def native_point(self, viewport_point):
        """Map the scene to native XY without stretching the tile into its padding."""
        p = self.viewer.view.mapToScene(viewport_point)
        scale = self.annotation_scale
        return math.floor(p.x()/scale), math.floor(p.y()/scale)

    def source_point(self, local_point):
        origin = self.session.context.get('source_offset', self.session.context.get('bounds', [0, 0])[:2])
        return int(origin[0])+local_point[0], int(origin[1])+local_point[1]

    def _prompt_effort(self):
        from .sam_backend import installed_model_files

        backend, profile = self.sam_profile.currentData()
        checkpoint = self.sam_checkpoint.text()
        if not checkpoint:
            local = installed_model_files(profile, self.project.workspace)
            checkpoint = (local or {}).get('checkpoint', '')
        settings = (backend, profile, self.sam_mode.currentData(), self.device.currentText(),
                    checkpoint, self.comparison_key.text().strip())
        return self.effort.prompt(settings, self.points, self.box)

    def record_prompt_effort(self, action, **details):
        self.effort.record(self._prompt_effort(), action, **details)
        self._dirty = True

    def _end_effort_prompt(self, reason, *, accepted_effort=None):
        if self.effort and self.effort.end_prompt(reason, accepted_effort=accepted_effort):
            self._dirty = True

    def _mask_effort(self, *, object_id=None, proposal=None):
        obj = self.session.objects.get(object_id, {})
        proposal_id = proposal['id'] if proposal else obj.get('proposal_id')
        origin = (proposal if proposal else obj).get('provenance')
        return self.effort.target(self.comparison_key.text().strip(), object_id=object_id,
                                  proposal_id=proposal_id, provenance=origin)

    def record_mask_effort(self, action, *, object_id=None, proposal=None, **details):
        ident = self._mask_effort(object_id=object_id, proposal=proposal)
        self.effort.record(ident, action, object_id=object_id,
                           proposal_id=proposal['id'] if proposal else None, **details)
        self._dirty = True

    def _set_tool(self, tool):
        index = self.tools.findData(tool)
        if index == self.tools.currentIndex():
            self._tool_changed()
        else:
            self.tools.setCurrentIndex(index)

    def _tool_changed(self, *_):
        self._discard_split()
        self.viewer.polygon.set_active(False); self.viewer.ruler.set_active(False)
        self.gestures.cancel()
        if self.guide:
            self.guide.follow_tool(self.tools.currentData())
        self._sync_tools()
        tool = self.tools.currentData()
        sam_hint = tr('Add a point inside one object or drag a box around it.')
        trace_hint = tr('Trace the first fiber from end to end and adjust the width.')
        if self.session and tool in ('positive', 'negative', 'box') and not (self.points or self.box):
            self.status.setText(sam_hint)
        elif tool == 'trace_fiber':
            self.status.setText(trace_hint)
        elif tool == 'split_markers':
            self.status.setText(tr(_MARKER_HINT))
        elif self.status.text() in (sam_hint, trace_hint, tr(_MARKER_HINT)):
            self.status.clear()

    def _sync_tools(self, *_):
        if not self.viewer.polygon.active:
            self._abandon_contour()
        measuring = self.viewer.measurement_active
        if measuring:
            self.gestures.cancel()
            if self._split_marks:
                self._discard_split()
        tool = self.tools.currentData()
        action = self._tool_actions.get(tool) if not measuring else None
        checked = self._tool_group.checkedAction()
        if action is not None:
            action.setChecked(True)
        elif checked is not None:
            checked.setChecked(False)
        in_menu = action is not None and action in self._more_tools.menu().actions()
        self._more_tools.setChecked(in_menu)
        menu_label = tr('More tools')
        name = action.text() if in_menu else menu_label
        metrics = self._more_tools.fontMetrics()
        self._more_tools.setText(metrics.elidedText(name, QtCore.Qt.TextElideMode.ElideRight,
                                                    metrics.horizontalAdvance(menu_label)))
        self._more_tools.setToolTip(name)
        self._more_tools.setAccessibleDescription(name)
        self.brush_controls.setVisible(tool in ('paint', 'erase', 'ignore', 'unignore', 'trace_fiber'))
        if self.microscopy:
            self.sam_panel.setVisible(tool in ('positive', 'negative', 'box')
                                      or bool(self._proposals) or self.sam_mode.currentData() != 'interactive')
        self.contour_button.setVisible(self.viewer.polygon.active or self.viewer.polygon.closed)
        self.contour_button.setEnabled(bool(self.session and self.viewer.polygon.closed))
        self.apply_split.setVisible(tool in _SPLIT_TOOLS)
        self.apply_split.setEnabled(bool(self._split_preview and self._split_preview[2]))
        self.cancel_split.setVisible(tool in _SPLIT_TOOLS)
        self.cancel_split.setEnabled(self._split_preview is not None)
        if self.guide:
            self.guide.refresh()
        for shortcut in getattr(self, '_shortcuts', ())[:3]:
            shortcut.setEnabled(not measuring)
        drawing = tool != 'select' and not measuring
        self.viewer.view.setDragMode(QtWidgets.QGraphicsView.DragMode.NoDrag if drawing else QtWidgets.QGraphicsView.DragMode.ScrollHandDrag)
        if drawing: self.viewer.view.viewport().setCursor(QtCore.Qt.CursorShape.CrossCursor)


    def _changed(self):
        self._discard_split()
        self._token += 1
        self.cancel_sam()
        self._dirty = True; self._refresh()

    def undo(self):
        if self._split_marks:
            self._discard_split()
            return
        if self._proposal is not None and self._proposal_undo:
            self._proposal_redo.append(self._proposal.copy()); self._proposal = self._proposal_undo.pop()
            self._proposals[self.proposal_list.currentIndex()] = self._proposal.copy()
            self.session.update_proposal(self.proposal_list.currentIndex(),self._proposal,self._proposal_provenance,edit={'tool':'undo'})
            self.record_mask_effort('undo', proposal=self.session.pending_proposals[self.proposal_list.currentIndex()],
                                    changed=True)
            self._save_proposal_changes()
            self._draw(); return
        if self.session and not self.viewer.measurement_active:
            self._restore_history('undo', self.session.undo_changes_proposals)

    def redo(self):
        if self._proposal is not None and self._proposal_redo:
            self._proposal_undo.append(self._proposal.copy()); self._proposal = self._proposal_redo.pop()
            self._proposals[self.proposal_list.currentIndex()] = self._proposal.copy()
            self.session.update_proposal(self.proposal_list.currentIndex(),self._proposal,self._proposal_provenance,edit={'tool':'redo'})
            self.record_mask_effort('redo', proposal=self.session.pending_proposals[self.proposal_list.currentIndex()],
                                    changed=True)
            self._save_proposal_changes()
            self._draw(); return
        if self.session and not self.viewer.measurement_active:
            self._restore_history('redo', self.session.redo_changes_proposals)

    def _restore_history(self, action, restores_proposals):
        if self._proposal is not None and not restores_proposals:
            return
        session = self.session
        before = {ident: obj['revision_id'] for ident, obj in session.objects.items()}
        pending_before = {proposal['id'] for proposal in session.pending_proposals}
        false_before = set(session.feedback.false_positives)
        selected = session.selected_id
        if not getattr(session, action)():
            if selected:
                self.record_mask_effort(action, object_id=selected, changed=False)
            return
        after = {ident: obj['revision_id'] for ident, obj in session.objects.items()}
        affected = sorted(ident for ident in before.keys() | after.keys()
                          if before.get(ident) != after.get(ident))
        ident = next((key for key in (selected, session.selected_id, *affected) if key in affected),
                     session.selected_id)
        proposals = session.pending_proposals if restores_proposals else []
        shape_state = self._effort_shape_state(ident) if ident else {}
        history = session.feedback.by_id
        changed = any(history.get(before.get(key), {}).get('target') !=
                      history.get(after.get(key), {}).get('target') for key in affected)
        self.record_mask_effort(action, object_id=ident,
                                proposal=proposals[0] if ident is None and len(proposals) == 1 else None,
                                affected_object_ids=affected, changed=changed, **shape_state)
        pending_after = {proposal['id'] for proposal in session.pending_proposals}
        false_after = set(session.feedback.false_positives)
        proposal_changes = pending_before ^ pending_after
        proposal_changes.update(history[key]['proposal_id'] for key in false_before ^ false_after)
        self._record_restored_effort(affected, proposal_changes, pending_after, false_after)
        if restores_proposals:
            self._restore_proposals()
        self._changed()

    def _record_restored_effort(self, objects, proposals, pending, false_positives):
        trials = {self.effort.objects.get(ident) for ident in objects}
        trials.update(self.effort.proposals.get(ident) for ident in proposals)
        present = {self.effort.objects[ident]: ident for ident in self.session.objects if ident in self.effort.objects}
        pending_trials = {self.effort.proposals.get(ident) for ident in pending}
        false_trials = {self.effort.proposals.get(self.session.feedback.by_id[key]['proposal_id'])
                        for key in false_positives}
        for trial in sorted(trials - {None}):
            obj = present.get(trial)
            self.effort.record(trial, 'state_restored', object_id=obj, object_present=obj is not None,
                               proposal_present=trial in pending_trials, false_positive=trial in false_trials,
                               **self._effort_shape_state(obj))

    def _selected(self, item, previous=None):
        if item and self.session:
            self._discard_split()
            self.proposal_list.setCurrentIndex(-1)
            if self.guide and self.guide.task.currentData() in ('sam', 'auto'):
                self.guide.select('review')
            self.session.select(item.data(QtCore.Qt.ItemDataRole.UserRole)); self._refresh()

    def _rename_object(self, *_):
        if self.session is None or self.session.selected_id is None:
            return
        ident = self.session.selected_id
        name, ok = QtWidgets.QInputDialog.getText(self, tr('Rename'), tr('Object name'),
                                                  text=self.session.object_display_name(ident))
        if ok:
            try:
                if self.session.rename_object(name):
                    self._changed()
            except ValueError as error:
                self._error(error)

    def _class_changed(self, *_):
        if self.session and self.session.selected_id is not None:
            self.session.set_class(self.classes.currentData()); self._changed()

    def _complete_changed(self, value):
        if self.session:
            try:
                self.session.set_complete(value); self._changed()
            except Exception as error:
                with QtCore.QSignalBlocker(self.complete): self.complete.setChecked(self.session.complete)
                self._error(error)

    def _open_synthetic(self):
        if not self.can_leave() or self.recovery_pending:
            return
        from .synthetic_dialog import SyntheticDialog
        try:
            SyntheticDialog(self.project, self, session=self.session).exec()
        except (OSError, ValueError, RuntimeError) as error:
            self._error(error)

    def _store_fibers(self, ids):
        from .mask_library import add_objects
        if not ids or not self.can_leave() or self.recovery_pending:
            return
        try:
            if self._dirty and self.save_annotations() is None:
                return
            saved = add_objects(self.project, self.session, ids)
            self.status.setText(tr('Fibers available in the library from this selection: {count}', count=len(saved)))
        except Exception as error:
            self._error(error)

    def _save_fiber(self):
        if self.session and self.session.selected_id:
            self._store_fibers([self.session.selected_id])

    def _save_multiple_fibers(self):
        if not self.session or not self.can_leave():
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(tr('Mask library'))
        layout = QtWidgets.QVBoxLayout(dlg)
        layout.addWidget(QtWidgets.QLabel(tr('Choose confirmed isolated fibers.')))
        options = QtWidgets.QListWidget()
        layout.addWidget(options)
        for ident, obj in self.session.objects.items():
            if measurement_ready(obj) and obj['class_id'] == 1:
                row = QtWidgets.QListWidgetItem(self.session.object_display_name(ident), options)
                row.setData(QtCore.Qt.ItemDataRole.UserRole, ident)
                row.setCheckState(QtCore.Qt.CheckState.Checked)
        flags = QtWidgets.QDialogButtonBox.StandardButton
        buttons = QtWidgets.QDialogButtonBox(flags.Ok | flags.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        if dlg.exec():
            self._store_fibers([row.data(QtCore.Qt.ItemDataRole.UserRole) for row in
                                (options.item(i) for i in range(options.count()))
                                if row.checkState() == QtCore.Qt.CheckState.Checked])

    def confirm_object(self):
        try:
            self._review_shape(self.session.confirm)
            self._changed()
            if self._tile_frame is not None and self.pair.auto_save.isChecked():
                self.pair.save_selected()
            if (not self.microscopy and self.library_auto.isChecked()
                    and self.session.objects[self.session.selected_id]['class_id'] == 1):
                self._save_fiber()
        except Exception as error: self._error(error)

    def save_annotations(self):
        if self.session is None: return None
        try:
            path = self.session.save(self.project)
            self._dirty = False
            self.status.setText(tr('Annotations saved: {path}', path=str(path)))
            if self.guide:
                self.guide.refresh()
            return path
        except Exception as error:
            if self.history_pending:
                self._dirty = True
            self._error(error)
            return None

    def reopen_annotations(self, path):
        from .training_annotations import AnnotationSession, reopen_active
        document = filesystem_path(path)
        if document.is_dir(): document = document/'annotation.json'
        context = json.loads(document.read_text(encoding='utf-8'))['context']
        if self.embedded:
            target = {k: v for k, v in (context.get('target') or {}).items() if k != 'pixel_source'}
            if not any(self.targets.itemData(i) == target for i in range(self.targets.count())):
                raise ValueError(tr('Choose a saved draft for an active tile in this dataset.'))
            if not self._can_switch_editing():
                return
        if (context.get('workflow') == MICROSCOPY_WORKFLOW) != self.microscopy:
            raise ValueError(tr('Open this draft in the editor mode that saved it.'))
        if self.microscopy and (context.get('target') or {}).get('kind') != 'source':
            raise ValueError(tr('Open an annotation saved from a source image.'))
        self.gestures.cancel()
        self.cancel_sam()
        self._end_effort_prompt('version_opened')
        self._abandon_contour()
        if self._dirty and self.save_annotations() is None:
            return
        self._invalidate()
        if context.get('target'):
            reopened = reopen_active(self.project, path)
            from .training_versions import review_message
            try:
                current = restored_region(self.project, reopened.image, reopened.valid, reopened.context,
                                          strict=True)[3]
            except (ValueError, OSError) as error:
                reopened.recovery_warning = review_message(reopened.saved_path, str(error))
            else:
                if current is None or Path(current.saved_path) != Path(reopened.saved_path):
                    reopened.recovery_warning = review_message(reopened.saved_path, '')
            if self.session is not None and self.session.context != reopened.context:
                self.navigation.remember(self.session)
            self.open_region(reopened.image, reopened.valid, reopened.context, restored=reopened)
            return
        elif self.session is not None:
            reopened = AnnotationSession.load(path, self.session.image, self.session.valid, self.session.context)
            self.open_region(reopened.image, reopened.valid, reopened.context, restored=reopened)
        else:
            raise ValueError(tr('Open the matching image region first.'))

    def _reopen(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, tr('Reopen annotations…'),
                      str(Path(self.project.workspace)/'annotations'), 'Annotations (annotation.json)')
        if path:
            try: self.reopen_annotations(Path(path).parent)
            except Exception as error: self._error(error)

    def _export_dataset(self):
        if self.recovery_pending:
            self._show_recovery()
            return
        from threading import Event
        from .training_dataset_export import export_training_dataset
        from .storage_names import version_path
        if self._export_task is not None:
            return
        parent = QtWidgets.QFileDialog.getExistingDirectory(self, tr('Choose export parent folder'))
        if not parent or (self._dirty and self.save_annotations() is None):
            return
        path = version_path(Path(parent), 'Training_dataset')
        prefs = self._editor_preferences
        defaults = read_profile(prefs)['mask'] if prefs is not None else editor_factory('mask')
        native = defaults['export_native_dataset']
        self._export_stop = Event()
        self._export_task = _RegionTask(0, lambda: export_training_dataset(
            self.project, path, native=native, progress=self._export_task.signals.progress.emit,
            cancelled=self._export_stop.is_set))
        self._export_task.signals.progress.connect(self._dataset_progress)
        self._export_task.signals.done.connect(self._dataset_exported)
        self.dataset_export_button.setEnabled(False)
        self.export_progress.setRange(0, 0)
        self.export_progress.show()
        self.stop_export.show()
        self.status.setText(tr('Exporting training dataset…'))
        image_pool().start(self._export_task)

    def _dataset_progress(self, done, total):
        self.export_progress.setRange(0, total)
        self.export_progress.setValue(done)

    def _dataset_exported(self, token, result, error):
        self._export_task = None
        self.dataset_export_button.setEnabled(True)
        self.export_progress.hide()
        self.stop_export.hide()
        if error:
            self._error(error)
        else:
            message = tr('Dataset saved to {path}. Regions: {regions}, objects: {objects}, COCO images: {coco_images}.', **result)
            side = result.get('export_side')
            size = tr('Dataset size: {side} × {side} px.', side=side) if side else tr('Native region sizes.')
            message = size + ' ' + message
            if result.get('lost_objects') or result.get('empty_regions'):
                warning = tr('Check manifest.json. Objects missing on the export grid: {lost}. Regions without known pixels: {empty}.',
                             lost=result['lost_objects'], empty=result['empty_regions'])
                message = warning + ' ' + message
            elif not result['coco_images']:
                message += ' ' + tr('For Mask R-CNN, review the whole valid region and export again. See manifest.json for exclusions.')
            self.status.setText(message)

    def _export_effort(self):
        if self.recovery_pending:
            self._show_recovery()
            return
        from .annotation_effort import export_annotation_effort

        if self._export_task is not None:
            return
        default = str(Path(self.project.workspace) / 'Annotation_effort.csv')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, tr('Export annotation effort CSV…'), default, tr('CSV files (*.csv)'),
            options=QtWidgets.QFileDialog.Option.DontConfirmOverwrite)
        if not path or self._dirty and self.save_annotations() is None:
            return
        destination = Path(path)
        if destination.suffix.casefold() != '.csv':
            destination = destination.with_suffix('.csv')
        self._export_task = _RegionTask(0, lambda: export_annotation_effort(self.project, destination))
        self._export_task.signals.done.connect(self._effort_exported)
        self.effort_export_button.setEnabled(False)
        self.status.setText(tr('Exporting annotation effort…'))
        image_pool().start(self._export_task)

    def _effort_exported(self, token, result, error):
        self._export_task = None
        self.effort_export_button.setEnabled(True)
        if error:
            self._error(error)
            return
        self.status.setText(tr('Exported {rows} annotation attempts to {path}. Skipped versions: {skipped_versions}.',
                               **result))

    def _export(self):
        if self.session is None: return
        if self.recovery_pending:
            self._show_recovery()
            return
        session = self.session
        parent = QtWidgets.QFileDialog.getExistingDirectory(self, tr('Choose export parent folder'))
        if parent:
            try:
                from .storage_names import version_path
                if session is not self.session or not self._active_image_matches():
                    raise ValueError(tr('The image changed. Reopen the region.'))
                path = version_path(Path(parent), 'Training_export')
                session.export(path, project=self.project)
                self.status.setText(tr('Reviewed training set exported: {path}', path=str(path)))
            except Exception as error: self._error(error)

    def _publication_state(self):
        objects = self.session.objects if self.session else {}
        context = self.session.context if self.session else {}
        if not context.get('dataset_id') or not context.get('tile_name'):
            return 0, tr('Measurement publication requires an active native tile. TIFF annotations can be saved and exported directly.')
        if not objects:
            return 0, tr('Create a mask or add a SAM proposal to the draft.')
        ready = sum(measurement_ready(obj) for obj in objects.values())
        return ready, '' if ready else tr('Select a class and click “Confirm mask and class”.')

    def publish_annotations(self, *, open_features=False):
        if self.recovery_pending:
            self._show_recovery()
            return
        if self.microscopy or self._publication_task is not None or self.request is not None:
            return
        if self._export_task is not None:
            self._error(tr('Finish or cancel the dataset export before closing.'))
            return
        ready, reason = self._publication_state()
        if not ready:
            self._error(reason)
            return
        if self.viewer.polygon.active or self.viewer.polygon.closed or self._split_preview is not None:
            self._error(tr('Finish or cancel the current mask edit first.'))
            return
        try:
            from .training_annotations import AnnotationSession
            from .training_publication import validate_publication
            self.gestures.cancel()
            self.cancel_sam()
            self._end_effort_prompt('publication_requested')
            path = self.save_annotations()
            if path is None:
                return
            context = self.session.context
            dataset = self.project.get_dataset(context['dataset_id'])
            request = dict(dataset_id=context['dataset_id'], tile_name=context['tile_name'],
                           expected_signature=dataset.get('measurement_signature'))

            def check():
                # Check exactly the saved version that the measurement worker will read.
                plan = validate_publication(self.project, session=AnnotationSession.load(path), **request)
                return dict(request, session_path=str(path)), plan

            self.feature_annotation = self.session.selected_id if open_features else None
            self._publication_task = _RegionTask(0, check)
            self._publication_task.signals.done.connect(self._publication_checked)
            self.status.setText(tr('Checking masks and existing measurements…'))
            self.setEnabled(False)
            image_pool().start(self._publication_task)
        except Exception as error:
            self._publication_checked(0, None, str(error))

    def _confirm_replacements(self, plan):
        dialog = QtWidgets.QMessageBox(self)
        dialog.setWindowTitle(tr('Update measured objects?'))
        dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        dialog.setText(tr('Measured IDs on the left will be replaced by the masks on the right. Changed masks receive new IDs.'))
        updates = [', '.join(f'#{i}' for i in ids) + ' → ' + name for name, ids in plan if ids]
        added = [name for name, ids in plan if not ids]
        if added:
            updates.append(tr('New objects') + ' · ' + ', '.join(added))
        dialog.setInformativeText('\n'.join(updates[:6]))
        if len(updates) > 6:
            dialog.setDetailedText('\n'.join(updates))
        buttons = QtWidgets.QMessageBox.StandardButton
        dialog.setStandardButtons(buttons.Yes | buttons.No)
        dialog.setDefaultButton(buttons.No)
        return dialog.exec() == buttons.Yes

    def _publication_checked(self, _token, result, error):
        self._publication_task = None
        self.setEnabled(True)
        if result is None:
            self._error(error)
            return
        request, plan = result
        if any(ids for name, ids in plan):
            if not self._confirm_replacements(plan):
                self.status.setText(self.publication_status.text())
                return
        self._release_sam_worker()
        self.request = ('publish_training_annotations', request)
        if self.embedded:
            self.published.emit()
        else:
            self.accept()

    def _refresh(self):
        selected = self.session.selected_id if self.session else None
        self.pair.refresh()
        with QtCore.QSignalBlocker(self.objects):
            self.objects.clear()
            if self.session:
                for ident,obj in self.session.objects.items():
                    if obj.get('ambiguous_crossing'):
                        state = tr('Exclude uncertain shape' if self.microscopy else 'Unresolved crossing')
                    else:
                        state = tr('Reviewed') if measurement_ready(obj) else tr('Shape reviewed') if obj.get('shape_reviewed') else tr('Draft')
                    class_name = self.classes.itemText(max(0, self.classes.findData(obj['class_id'])))
                    name = self.session.object_display_name(ident)
                    text = f'{name} · {state}' if self.microscopy else f'{name} · {class_name} · {state}'
                    item=QtWidgets.QListWidgetItem(text)
                    item.setData(QtCore.Qt.ItemDataRole.UserRole, ident); self.objects.addItem(item)
                    if ident == selected: self.objects.setCurrentItem(item)
        obj = self.session.objects.get(selected) if self.session else None
        for control in (self.ambiguous,self.missed_button):
            control.setEnabled(obj is not None)
        self.merge_button.setEnabled(bool(obj and len(self.session.objects)>1))
        if self.guide:
            if self.embedded:
                self.import_button.setEnabled(self.session is not None)
            for control in (self.object_heading, self.objects, self.rename_button, self.delete_button,
                            self.shape_button, self.classes, self.confirm_button):
                control.setVisible(bool(self.objects.count()))
            self.new_button.setEnabled(self.session is not None)
            self.draw_button.setEnabled(self.session is not None)
            self.guide.update_object(obj)
            if obj and obj.get('ambiguous_crossing'):
                self.extra_toggle.setChecked(True)
        with QtCore.QSignalBlocker(self.ambiguous):
            self.ambiguous.setChecked(bool(obj and obj.get('ambiguous_crossing')))
        with QtCore.QSignalBlocker(self.shape_complete):
            self.shape_complete.setChecked(bool(self.session and self.session.shape_complete))
        self.shape_complete.setEnabled(self.session is not None)
        with QtCore.QSignalBlocker(self.classes):
            self.classes.setCurrentIndex(max(0, self.classes.findData(obj['class_id'] if obj else None)))
        with QtCore.QSignalBlocker(self.complete):
            self.complete.setChecked(self.session.complete if self.session else False)
        can_confirm = bool(obj and not obj.get('ambiguous_crossing'))
        self.shape_button.setEnabled(can_confirm)
        self.confirm_button.setEnabled(can_confirm and obj['class_id'] is not None)
        if not self.microscopy:
            self.library_save.setEnabled(bool(obj and measurement_ready(obj) and obj['class_id'] == 1))
            self.library_many.setEnabled(bool(self.session and any(
                measurement_ready(o) and o['class_id'] == 1 for o in self.session.objects.values())))
        for button in (self.classes, self.rename_button, self.delete_button):
            button.setEnabled(obj is not None)
        self.save_button.setEnabled(self.session is not None)
        if not self.microscopy:
            ready, reason = self._publication_state()
            count = tr('Ready for measurement: {ready} of {total}', ready=ready, total=self.objects.count())
            self.publication_status.setText(count + ('\n' + reason if reason else ''))
            caption = tr('Publish reviewed objects ({n})', n=ready)
            self.publish_button.setAccessibleName(caption)
            self.publish_button.wrap_caption()
            self.publish_button.setAccessibleDescription(self.publication_status.text())
            self.publish_button.setEnabled(bool(ready))
        else:
            self.microscopy_import.setEnabled(self.session is not None)
            if self.session is None:
                self.microscopy_export.setEnabled(False)
            else:
                reviewed = any(o['shape_reviewed'] and not o.get('ambiguous_crossing')
                               for o in self.session.objects.values())
                confirmed_empty = self.session.shape_complete and not self.session.objects and not self.session.pending_proposals
                self.microscopy_export.setEnabled(reviewed or confirmed_empty)
        self.undo_button.setEnabled(bool(self.session and self.session.can_undo))
        self.redo_button.setEnabled(bool(self.session and self.session.can_redo))
        self._draw(); self._sync_tools()

    def _remove_items(self, items):
        for item in items:
            try:
                if item.scene() is self.viewer.scene: self.viewer.scene.removeItem(item)
            except RuntimeError: pass
        items.clear()

    def _sam_mask_opacity(self):
        return 0 if self.sam_mask_visibility.isChecked() else self.sam_mask_opacity.value()

    def _set_sam_mask_hidden(self, hidden):
        caption = tr('Show SAM mask' if hidden else 'Hide SAM mask')
        self.sam_mask_visibility.setText(caption)
        self.sam_mask_visibility.setAccessibleName(caption)
        self._draw()

    def _draw(self):
        self.proposal_legend.setVisible(self._proposal is not None and self._sam_mask_opacity() > 0)
        self._remove_items(self._items)
        self._draw_prompts()
        has_proposal = self._proposal is not None
        self.sam_mask_visibility.setEnabled(has_proposal)
        self.sam_mask_opacity.setEnabled(has_proposal and not self.sam_mask_visibility.isChecked())
        if self.guide:
            self.proposal_actions.setVisible(has_proposal)
            self.guide.refresh()
        if not self.session or self.viewer._pixmap_item is None: return
        h,w=self.session.image.shape
        from .training_gestures import annotation_overlay
        rgba = annotation_overlay(self.session, self._proposal, hidden=self.pair.edit_masks.hidden,
                                  shade_invalid=self._grid is None,
                                  proposal_opacity=self._sam_mask_opacity())
        image=QtGui.QImage(rgba.tobytes(),w,h,w*4,QtGui.QImage.Format.Format_RGBA8888).copy()
        overlay=self.viewer.scene.addPixmap(QtGui.QPixmap.fromImage(image)); overlay.setZValue(1)
        overlay.setScale(self.annotation_scale)
        self._items.append(overlay)
        self.undo_button.setEnabled(self.session.can_undo if self._proposal is None else
                                    bool(self._proposal_undo or self.session.undo_changes_proposals))
        self.redo_button.setEnabled(self.session.can_redo if self._proposal is None else
                                    bool(self._proposal_redo or self.session.redo_changes_proposals))

    def _point_limit(self):
        from .sam_backend import EFFICIENT_SAM_POINT_LIMIT
        if self.sam_profile.currentData()[0] == 'efficient_sam':
            return EFFICIENT_SAM_POINT_LIMIT - (2 if self.box else 0)
        return None

    def _draw_prompts(self):
        self._remove_items(self._prompt_items)
        if self.annotation_mode == 'manual':
            return
        if hasattr(self, 'prompt_hint'):
            limit = self._point_limit()
            count = len(self.points)
            self.prompt_hint.setText(tr('Points: {count}/{limit} · Right-click a point to remove it.', count=count, limit=limit)
                                     if limit is not None else tr('Points: {count} · Right-click a point to remove it.', count=count))
            self.prompt_hint.setVisible(self.sam_mode.currentData() == 'interactive')
            self.sam_run.setEnabled(limit is None or count <= limit)
            self._sync_accept_button()
        if not self.session or self.viewer._pixmap_item is None or self.sam_mode.currentData() != 'interactive':
            return
        scale = self.annotation_scale
        for x,y,label in self.points:
            color=QtGui.QColor('#4eeb79' if label else '#ef576a')
            mark=self.viewer.scene.addEllipse(-4,-4,8,8,QtGui.QPen(color),QtGui.QBrush(color))
            mark.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            mark.setPos((x+.5)*scale,(y+.5)*scale); mark.setZValue(3); self._prompt_items.append(mark)
        if self.box:
            x0,y0,x1,y1=self.box
            pen=QtGui.QPen(QtGui.QColor('#4ec7df'),1); pen.setCosmetic(True)
            rectangle = self.viewer.scene.addRect(x0,y0,x1-x0,y1-y0,pen)
            rectangle.setScale(scale)
            rectangle.setZValue(3)
            self._prompt_items.append(rectangle)

    def _build_sam(self, settings, controls):
        from .sam_backend import SAM_PROFILES, installed_model_files, installed_worker_python
        self.sam_panel = QtWidgets.QGroupBox('SAM')
        prompt_layout = QtWidgets.QVBoxLayout(self.sam_panel)
        controls.addWidget(self.sam_panel)
        form = settings
        self.sam_profile=QtWidgets.QComboBox()
        for profile, spec in SAM_PROFILES.items():
            if profile == 'sam3' and installed_model_files(profile, self.project.workspace) is None:
                continue
            self.sam_profile.addItem(spec['label'], (spec['backend'],profile))
            if self.microscopy and profile == MICROSCOPY_DEFAULTS['sam_profile']:
                self.sam_profile.setCurrentIndex(self.sam_profile.count() - 1)
        self.use_installed_weights = self._button('Use installed weights', self._use_installed_weights)
        self.sam_python=QtWidgets.QLineEdit()
        default_python = installed_worker_python('cpu')
        if default_python:
            self.sam_python.setText(default_python)
        self.sam_checkpoint=QtWidgets.QLineEdit()
        self.sam_decoder=QtWidgets.QLineEdit()
        for title,field in [('Worker Python',self.sam_python),('Checkpoint',self.sam_checkpoint),('Instance decoder (optional)',self.sam_decoder)]:
            label=QtWidgets.QLabel(tr(title)); label.setWordWrap(True); form.addWidget(label)
            row=QtWidgets.QHBoxLayout()
            row.addWidget(field,1)
            browse=QtWidgets.QToolButton()
            browse.setProperty('buttonIcon', 'open')
            browse.setIcon(tool_icon(self, 'open'))
            tip = {self.sam_python: 'Choose a Python executable for the model worker.',
                   self.sam_checkpoint: 'Choose the local weights for this model.',
                   self.sam_decoder: 'Choose an instance decoder for automatic μSAM segmentation.'}[field]
            action_help(browse, 'local_sam', tip)
            browse.setAccessibleName(tr(tip))
            browse.clicked.connect(lambda checked=False,f=field:self._browse_sam(f))
            row.addWidget(browse); form.addLayout(row)
        self.device=QtWidgets.QComboBox(); self.device.addItems(['cpu','cuda'])
        form.addWidget(self.device)
        self.use_gpu_environment = self._button('Use GPU environment', self._use_gpu_environment)
        form.addWidget(self.use_gpu_environment)
        self.sam_mode=QtWidgets.QComboBox()
        self.sam_mode_hint = QtWidgets.QLabel()
        self.sam_mode_hint.setWordWrap(True)
        self.sam_mode_hint.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.amg_grid=self._spin(1,64,DEFAULTS['amg_points_per_side'])
        self.amg_batch=self._spin(1,64,DEFAULTS['amg_points_per_batch'])
        self._amg_rows=[]
        for title,spin in [('AMG grid per side',self.amg_grid),('AMG batch size',self.amg_batch)]:
            container=QtWidgets.QWidget(); row=QtWidgets.QHBoxLayout(container); row.setContentsMargins(0,0,0,0)
            row.addWidget(QtWidgets.QLabel(tr(title)),1); row.addWidget(spin); form.addWidget(container)
            self._amg_rows.append(container)
            spin.valueChanged.connect(self._invalidate)
            action_help(spin, 'local_sam',
                        'More points sample the region more densely. Doubling the grid side gives four times as many points.'
                        if spin is self.amg_grid else
                        'How many points to process at once. Reduce this if memory runs out. The grid stays the same.')
        self.auto_preview = QtWidgets.QCheckBox(tr('Preview after each prompt'))
        action_help(self.auto_preview, 'local_sam', 'Update the proposed mask after each point or completed box. Turn this off to use Generate mask manually.')
        self.auto_preview.setChecked(DEFAULTS['sam_auto_preview'])
        self.auto_preview.toggled.connect(self._preview_toggled)
        prompt_layout.addWidget(self.auto_preview)
        row=QtWidgets.QHBoxLayout()
        self.sam_run=self._button('Generate mask',self.run_sam)
        row.addWidget(self.sam_run)
        self.clear_prompts_button = self._button('Clear prompts', self.clear_prompts)
        row.addWidget(self.clear_prompts_button)
        prompt_layout.addLayout(row)
        self.prompt_hint = QtWidgets.QLabel()
        self.prompt_hint.setWordWrap(True)
        prompt_layout.addWidget(self.prompt_hint)
        self.proposal_list=QtWidgets.QComboBox(); self.proposal_list.currentIndexChanged.connect(self._proposal_selected)
        prompt_layout.addWidget(self.proposal_list)
        self.proposal_actions = QtWidgets.QWidget()
        prompt_layout.addWidget(self.proposal_actions)
        prompt_layout = QtWidgets.QVBoxLayout(self.proposal_actions)
        prompt_layout.setContentsMargins(0, 0, 0, 0)
        self.sam_mask_visibility = self._button('Hide SAM mask', self._set_sam_mask_hidden)
        self.sam_mask_visibility.setCheckable(True)
        self.sam_mask_visibility.setChecked(not DEFAULTS['sam_mask_visible'])
        self.sam_mask_visibility.setEnabled(False)
        prompt_layout.addWidget(self.sam_mask_visibility)
        opacity_row = QtWidgets.QHBoxLayout()
        opacity_label = QtWidgets.QLabel(tr('SAM mask opacity'))
        opacity_label.setWordWrap(True)
        self.sam_mask_opacity = self._spin(5, 100, DEFAULTS['sam_mask_opacity'])
        self.sam_mask_opacity.setSingleStep(5)
        self.sam_mask_opacity.setSuffix(' %')
        self.sam_mask_opacity.setAccessibleName(tr('SAM mask opacity'))
        self.sam_mask_opacity.setEnabled(False)
        opacity_label.setBuddy(self.sam_mask_opacity)
        action_help(self.sam_mask_opacity, 'local_sam',
                    'Adjust how much of the image shows through the cyan SAM mask.')
        self.sam_mask_opacity.valueChanged.connect(self._draw)
        opacity_row.addWidget(opacity_label, 1)
        opacity_row.addWidget(self.sam_mask_opacity)
        prompt_layout.addLayout(opacity_row)
        row = QtWidgets.QHBoxLayout()
        self.accept_button = self._button('Add to draft', self.accept_proposal)
        self.reject_button = self._button('Reject proposal', self.reject_proposal)
        row.addWidget(self.accept_button)
        row.addWidget(self.reject_button)
        prompt_layout.addLayout(row)
        self.false_button = self._button('Confirm false positive',self._confirm_false_positive)
        prompt_layout.addWidget(self.false_button)
        if self.microscopy:
            self.microscopy_accept = self._button('Accept AIS proposals as drafts', self._accept_microscopy_proposals)
            prompt_layout.addWidget(self.microscopy_accept)
        self.cancel_button = self._button('Cancel SAM', self.cancel_request)
        form.addWidget(self.cancel_button)
        self.download_weights = self._button('Download official weights…', self._download_weights)
        form.addWidget(self.download_weights)
        self.download_decoder=self._button('Download official decoder…',lambda:self._download_weights(decoder=True))
        form.addWidget(self.download_decoder)
        self.sam_help = image_help_button(self, 'local_sam', get_language())
        form.addWidget(self.sam_help)
        for widget in (self.sam_python,self.sam_checkpoint,self.sam_decoder,self.sam_profile,self.device,self.sam_mode):
            attach_help(widget,'local_sam')
        action_help(self.sam_profile, 'local_sam', 'To compare models, keep the points and box, switch models, then choose Generate mask.')
        action_help(self.sam_mode, 'local_sam', 'Interactive prompts mark one object. AMG and AIS search the region automatically when supported by the model.')
        action_help(self.device, 'local_sam', 'CPU uses the processor. CUDA uses a compatible GPU and requires a GPU worker.')
        for field in (self.sam_python,self.sam_checkpoint,self.sam_decoder):
            field.textChanged.connect(self._sam_changed)
        self.sam_profile.currentIndexChanged.connect(self._sam_profile_changed)
        self.device.currentIndexChanged.connect(self._sam_changed)
        self.sam_mode.currentIndexChanged.connect(self._sam_mode_changed)
        self._model_modes()

    def _browse_sam(self, field):
        if field is self.sam_checkpoint and self.sam_profile.currentData()[0] == 'sam3':
            path = QtWidgets.QFileDialog.getExistingDirectory(self, tr('Select SAM 3 model folder'), self.project.workspace)
        else:
            path,_=QtWidgets.QFileDialog.getOpenFileName(self,tr('Select local model file'),self.project.workspace)
        if path: field.setText(path)

    def _use_installed_weights(self):
        from .sam_backend import installed_model_files
        _, profile = self.sam_profile.currentData()
        selected = installed_model_files(profile, self.project.workspace)
        if selected is None:
            if profile == 'sam3':
                self.status.setText(tr('SAM 3 weights were not found. Choose the downloaded folder with … or open SAM 3 setup….'))
            else:
                self.status.setText(tr('No installed weights for this profile. Select a local checkpoint with … or use Download official weights….'))
            return False
        self._invalidate()
        self.sam_checkpoint.setText(selected['checkpoint'])
        self._managed_checkpoint = selected['checkpoint']
        self.sam_decoder.setText(selected['decoder'] or '')
        self.status.setText(tr('Installed weights selected: {path}. Open a region and request a proposal.',
                               path=selected['checkpoint']))
        return True

    def _use_gpu_environment(self):
        from .sam_backend import installed_worker_python
        profile = self.sam_profile.currentData()[1]
        python = installed_worker_python('cuda', profile=profile)
        if python is None:
            if profile == 'sam3':
                self.status.setText(tr('SAM 3 environment not found. Run tools/install_sam3.ps1 or choose its Worker Python.'))
            else:
                self.status.setText(tr('GPU environment not found. Run tools/install_sam.ps1 with -Device cuda, or select a CUDA-enabled Worker Python.'))
            return
        self._invalidate()
        self.sam_python.setText(python)
        self.device.setCurrentText('cuda')
        self.status.setText(tr('GPU environment selected. Choose a model and request a proposal to verify CUDA execution.'))

    def _model_modes(self):
        backend,profile=self.sam_profile.currentData()
        old=self.sam_mode.currentData()
        with QtCore.QSignalBlocker(self.sam_mode):
            self.sam_mode.clear()
            self.sam_mode.addItem(mode_label('interactive'), 'interactive')
            active_candidate = getattr(self,'_deployed_candidate',None)
            on_candidate = active_candidate and active_candidate['checkpoint'] == self.sam_checkpoint.text()
            if backend == 'micro_sam' and not on_candidate:
                self.sam_mode.addItem(mode_label('amg'), 'amg')
                if profile == 'vit_b_lm' and Path(self.sam_decoder.text()).is_file():
                    self.sam_mode.addItem(mode_label('ais'), 'ais')
            self.sam_mode.setCurrentIndex(max(0,self.sam_mode.findData(old)))
        describe_mode(self.sam_mode, self.sam_mode_hint)
        self.sam_decoder.setEnabled(backend == 'micro_sam' and profile == 'vit_b_lm')
        self.download_decoder.setEnabled(backend == 'micro_sam' and profile == 'vit_b_lm')
        self.download_weights.setVisible(backend != 'sam3')
        self.sam_help.setText(tr('SAM 3 setup…') if backend == 'sam3' else '?')
        for row in self._amg_rows: row.setVisible(self.sam_mode.currentData() == 'amg')

    def _sam_mode_changed(self,*_):
        describe_mode(self.sam_mode, self.sam_mode_hint)
        self._invalidate()
        self._release_sam_worker()
        for row in self._amg_rows: row.setVisible(self.sam_mode.currentData() == 'amg')
        self._sync_tools()
        if self.session is not None and not self.history_pending:
            self.status.setText(self._draft_hint())

    def _sam_parameters(self):
        if self.sam_mode.currentData() == 'amg':
            return dict(points_per_side=self.amg_grid.value(),points_per_batch=self.amg_batch.value(),
                        max_proposals=DEFAULTS['max_proposals'])
        return {}

    def _sam_changed(self,*_):
        # Rebuild first so the redraw reflects any switch back to interactive.
        self._model_modes()
        self._invalidate()
        self._release_sam_worker()
        if hasattr(self, 'apply_split'):
            self._sync_tools()

    def _sam_profile_changed(self):
        from .sam_backend import installed_worker_python
        # Switch managed environments with the profile. Keep a manually chosen
        # external interpreter until the user explicitly selects another one.
        current = self.sam_python.text()
        managed = (installed_worker_python('cpu'), installed_worker_python('cuda'),
                   installed_worker_python('cuda', profile='sam3'))
        if not current or current in managed:
            profile = self.sam_profile.currentData()[1]
            python = installed_worker_python(self.device.currentText(), profile=profile)
            with QtCore.QSignalBlocker(self.sam_python):
                self.sam_python.setText(python or '')
        if self._managed_checkpoint and self.sam_checkpoint.text() == self._managed_checkpoint:
            from .sam_backend import installed_model_files
            selected = installed_model_files(self.sam_profile.currentData()[1], self.project.workspace)
            self._managed_checkpoint = selected['checkpoint'] if selected else None
            self.sam_checkpoint.setText(self._managed_checkpoint or '')
            self.sam_decoder.setText((selected or {}).get('decoder') or '')
        self._sam_changed()
        if hasattr(self, 'status') and self.session is not None and (self.points or self.box):
            self.status.setText(tr('Prompts are kept. Choose Generate mask to compare the selected model.'))

    def _release_sam_worker(self):
        if self._sam_worker_session is not None:
            self._sam_worker_session.close()

    def _load_model_preferences(self):
        path = self._sam_settings_path()
        if not path.is_file(): return
        try:
            settings=json.loads(path.read_text(encoding='utf-8'))
            if isinstance(settings,dict): self._restore_settings(settings)
        except (OSError,ValueError,TypeError): pass

    def _sam_settings_path(self):
        name = 'microscopy_sam_settings.json' if self.microscopy else 'sam_settings.json'
        return Path(self.project.workspace) / 'models' / name

    def _current_model_settings(self):
        return dict(python=self.sam_python.text(),checkpoint=self.sam_checkpoint.text(),decoder=self.sam_decoder.text(),
                    profile=list(self.sam_profile.currentData()),device=self.device.currentText(),auto_preview=self.auto_preview.isChecked())

    def _restore_settings(self, settings):
        from .project_relocation import resolve_project_path
        from .sam_backend import SAM_PROFILES, has_sam3_bundle, installed_model_files, restored_worker_python
        profile = settings.get('profile') or ['micro_sam',DEFAULTS['sam_profile']]
        checkpoint = resolve_project_path(self.project, settings.get('checkpoint') or '')
        if profile == ['sam3', 'sam3']:
            if not has_sam3_bundle(checkpoint):
                installed = installed_model_files('sam3', self.project.workspace)
                if installed is None:
                    return
                checkpoint = installed['checkpoint']
            spec = SAM_PROFILES['sam3']
            if self.sam_profile.findText(spec['label']) < 0:
                self.sam_profile.addItem(spec['label'], tuple(profile))
        for i in range(self.sam_profile.count()):
            if list(self.sam_profile.itemData(i)) == profile:
                self.sam_profile.setCurrentIndex(i)
                break
        else:
            return
        self.device.setCurrentText(settings.get('device', DEFAULTS['sam_device']))
        saved = resolve_project_path(self.project, settings.get('python') or '')
        python = restored_worker_python(saved, self.device.currentText(), profile=profile[1])
        self.sam_checkpoint.setText(checkpoint)
        self.sam_python.setText(python or '')
        self.sam_decoder.setText(resolve_project_path(self.project, settings.get('decoder') or ''))
        self.auto_preview.setChecked(settings.get('auto_preview',DEFAULTS['sam_auto_preview']) is True)
        installed = installed_model_files(profile[1],self.project.workspace)
        self._managed_checkpoint = installed['checkpoint'] if installed and installed['checkpoint']==self.sam_checkpoint.text() else None

    def _apply_deployment(self):
        from .segmentation_runs import selected_model,verified_candidate
        selected = selected_model(self.project.workspace)
        if selected is None: return
        if selected['kind']=='previous':
            self._deployed_candidate = None
            self._restore_settings(selected['settings'])
        else:
            candidate = verified_candidate(self.project.workspace,selected['run'])
            if selected['sha256'] != candidate['checkpoint_sha256']:
                raise ValueError(tr('Candidate weights or training identity changed.'))
            settings = self._current_model_settings()
            settings.update(profile=['micro_sam',candidate['profile']],checkpoint=candidate['checkpoint'],decoder='',python='')
            self._deployed_candidate = candidate
            self._restore_settings(settings)
            self._model_modes()
            self.status.setText(tr('Active: {run} · snapshot {snapshot}',run=selected['run'],snapshot=selected['snapshot_sha256'][:12]))

    def clear_prompts(self):
        if self.session and (self.points or self.box):
            self.record_prompt_effort('point_clear', points=self.points, box_xyxy=self.box)
            self._end_effort_prompt('prompts_cleared')
        self.points, self.box = [], None
        self._invalidate()

    def _preview_toggled(self, enabled):
        if enabled and self.session is not None and (self.points or self.box):
            self.prompt_changed()
        else:
            self._preview_timer.stop()
            self._preview_queued = False
            self._sync_accept_button()

    def prompt_changed(self):
        if self.guide and (self.points or self.box):
            self.guide.select('sam')
        if self._job is not None:
            self._job_generation = None
        self._draw_prompts()
        self._preview_timer.stop()
        self._preview_queued = False
        self._sync_accept_button()
        if self._proposal is not None and self._proposal_provenance.get('manually_modified'):
            self.status.setText(tr('Accept or reject the edited proposal before generating another mask.'))
            return
        if not self.box and not any(point[2] for point in self.points):
            self.status.setText(tr('Add a positive point or a rectangle before requesting SAM.')
                                if self.points else tr('Point removed.'))
            return
        limit = self._point_limit()
        if limit is not None and len(self.points) > limit:
            self.status.setText(tr('Too many points for EfficientSAM. Right-click the extra points or switch models.'))
            return
        if self.auto_preview.isChecked() and self.sam_mode.currentData() == 'interactive':
            self._preview_queued = True
            self._sync_accept_button()
            self._preview_timer.start(100)
            self.status.setText(tr('Updating the mask with the latest prompts…'))
        else:
            self.status.setText(tr('Prompts ready. Choose Generate mask.'))

    def _auto_preview(self):
        if self._preview_queued and self._job is None:
            self.run_sam(automatic=True)

    def _sam_model(self):
        from .sam_backend import SamModel
        backend,profile=self.sam_profile.currentData()
        decoder=self.sam_decoder.text() if backend == 'micro_sam' and profile == 'vit_b_lm' else None
        return SamModel(backend=backend,profile=profile,checkpoint=self.sam_checkpoint.text(),
                        device=self.device.currentText(),python=self.sam_python.text(),decoder=decoder or None)

    def _active_image_matches(self):
        context = self.session.context
        if context.get('target', {}).get('kind') == 'tile':
            selected = self.targets.currentData()
            target = {key:value for key,value in context['target'].items() if key != 'pixel_source'}
            if selected != target or self.tile_pixels.currentData() != context.get('pixel_source', 'active'):
                return False
        path = context.get('image_path')
        if path and list(file_revision(filesystem_path(path))) != context.get('image_revision'):
            return False
        validity = context.get('validity_path')
        if validity and list(file_revision(filesystem_path(validity))) != context.get('validity_revision'):
            return False
        target = context.get('target', {})
        if target.get('kind') == 'tile':
            dataset = self.project.get_dataset(target['id'])
            manifest = dataset_manifest(dataset)
            record = next(iter(tile_records(dataset, filename=target['tile_name'], manifest=manifest)), None)
            if not record or record['excluded'] or record.get('edit_reference') != context.get('active_edit'):
                return False
            if self._grid is not None and record.get('transform') != context.get('transform'):
                return False
            if context.get('pixel_source') == 'original':
                from .service import fingerprint
                if fingerprint(manifest) != context.get('geometry_signature'):
                    return False
        return True

    def _sam_request(self):
        from .sam_backend import SamRequest
        mode, parameters = self.sam_mode.currentData(), self._sam_parameters()
        points, box = (self.points, self.box) if mode == 'interactive' else ([], None)
        if self._grid is not None:
            return self._grid.request(self.session, points, box, mode, parameters)
        return SamRequest(image=self.session.image, valid=self.session.valid & ~self.session.ignore,
                          context=self._annotation_sam_context(), points=deepcopy(points), box=deepcopy(box),
                          mode=mode, parameters=parameters)

    def run_sam(self, *, automatic=False):
        if self.session is None: return
        trigger = 'auto_preview' if automatic else 'button'
        try:
            from .sam_backend import SamWorkerSession
            from .storage_names import new_version
            self.cancel_sam()
            if self._proposal is not None and self._proposal_provenance.get('manually_modified'):
                self.record_prompt_effort('request_blocked', trigger=trigger, reason='edited_proposal')
                self.status.setText(tr('Accept or reject the edited proposal before generating another mask.'))
                return
            if not self.sam_checkpoint.text().strip() and not self._use_installed_weights():
                self.record_prompt_effort('request_blocked', trigger=trigger, reason='missing_weights')
                return
            if not self._active_image_matches():
                raise ValueError(tr('The image changed. Reopen the region.'))
            if self.microscopy and not self._microscopy_region_matches():
                raise ValueError(tr('Apply the selected image region before importing, running SAM, or exporting.'))
            model=self._sam_model()
            request = self._sam_request()
            request.validate()
            folder = new_version(Path(self.project.workspace) / 'jobs', 'SAM')
            metadata = dict(model.identity(), mode=request.mode,
                            points=deepcopy(self.points) if request.mode == 'interactive' else [],
                            box=deepcopy(self.box) if request.mode == 'interactive' else None,
                            job=folder.relative_to(self.project.workspace).as_posix(), effort_id=self._prompt_effort())
            if self._grid is not None:
                metadata.update(sam_input_grid=request.context['sam_input_grid'], model_points=request.points,
                                model_box=request.box)
            deployed = getattr(self,'_deployed_candidate',None)
            if deployed and model.checkpoint == deployed['checkpoint']:
                if metadata['checkpoint_sha256'] != deployed['checkpoint_sha256']:
                    raise ValueError(tr('Candidate weights or training identity changed.'))
                metadata.update(candidate_run=deployed['run'],candidate_dataset=deployed['snapshot_sha256'])
            self._attempt = dict(request_id=str(uuid.uuid4()),request_key=request.key(model),
                                 mode=request.mode,parameters=deepcopy(request.parameters),provenance=metadata)
            self.session.record_attempt(**self._attempt,status='started')
            self.effort.record(metadata['effort_id'], 'request', request_id=self._attempt['request_id'],
                               trigger=trigger)
            self._dirty = True
            if self.save_annotations() is None:
                self._finish_attempt('save_failed')
                return
            if self._sam_worker_session is None:
                worker = SamWorkerSession()
                self._sam_worker_session = worker
                # The worker can also outlive a normal request when the parent
                # window deletes this dialog or publication accepts it directly.
                self.finished.connect(lambda *_: worker.close())
                self.destroyed.connect(lambda *_: worker.close())
            self._job = self._sam_worker_session.start(model, request, folder)
            self._sync_accept_button()
            self._job_generation=self._token
            # The resident worker reports progress in memory. One-shot jobs
            # read a log file, so their progress checks run less frequently.
            self.timer.start(30 if model.backend in ('sam2', 'sam3', 'efficient_sam') and request.mode == 'interactive' else 150)
            atomic_json(self._sam_settings_path(),
                        dict(python=model.python,checkpoint=model.checkpoint,decoder=model.decoder,
                             profile=list(self.sam_profile.currentData()), device=model.device,
                             auto_preview=self.auto_preview.isChecked()))
            self.status.setText(tr('SAM runs locally. The proposed mask remains unreviewed.'))
        except Exception as error:
            if self._attempt is not None:
                self._finish_attempt('failed',error=error)
                self.save_annotations()
            else:
                self.record_prompt_effort('request_blocked', trigger=trigger, reason='preflight')
            self._error(error)

    def _finish_attempt(self, status, *, error=None):
        attempt, self._attempt = self._attempt, None
        if attempt is None or self.session is None: return
        if error:
            attempt['provenance'] = {**attempt['provenance'],'error':str(error)}
        self.session.record_attempt(**attempt,status=status)
        self._dirty = True

    def _poll_sam(self):
        if not self._job: self.timer.stop(); return
        try:
            result=self._job.poll()
            if result is None:
                if self._job_generation == self._token:
                    self.status.setText(tr('SAM: {progress}',progress=tr(self._job.progress)))
                return
            generation=self._job_generation
            self._job=None; self.timer.stop()
            self._sync_accept_button()
            attempt = self._attempt
            if attempt and result.key != attempt['request_key']:
                self._finish_attempt('stale')
                self._save_proposal_changes()
                if self._preview_queued and not self._preview_timer.isActive(): self._auto_preview()
                return
            if self._grid is not None:
                result = self._grid.restore(result, self.session)
            if attempt and (self._preview_queued or generation != self._token):
                previous_status = self.status.text()
                info = {**attempt, 'provenance':{**attempt['provenance'], **result.provenance}}
                self.session.set_proposals(result.masks, raw_masks=result.raw_masks, scores=result.scores, present=False, **info)
                self._attempt = None
                if self._save_proposal_changes() is not None:
                    self.status.setText(previous_status)
            if self._preview_queued:
                if not self._preview_timer.isActive():
                    self._auto_preview()
                return
            if generation != self._token:
                return
            current_request = self._sam_request()
            current=result.is_current(self._sam_model(),current_request)
            if not current:
                self._finish_attempt('stale')
                self._save_proposal_changes()
                return
            if not self._active_image_matches():
                raise ValueError(tr('The image changed. Reopen the region.'))
            info = dict(attempt or {})
            info['provenance'] = {**info.get('provenance',{}), **result.provenance}
            self.session.set_proposals(result.masks,raw_masks=result.raw_masks,scores=result.scores,**info)
            self._attempt = None
            self._restore_proposals()
            # Display this exact result before persisting the full annotation snapshot.
            self.viewer.view.viewport().repaint()
            if self._save_proposal_changes() is None:
                return
            if not self._proposals:
                self.status.setText(empty_result(current_request.mode))
                return
            self.status.setText(tr('Review the cyan proposal before adding it to the draft.')+' '+
                                tr('Returned: {count} · Omitted by memory limit: {omitted}',
                                   count=len(self._proposals),omitted=result.provenance.get('omitted_proposals',0)))
        except Exception as error:
            self._finish_attempt('failed',error=error)
            self._job=None; self.timer.stop()
            self._sync_accept_button()
            if self._preview_queued:
                if not self._preview_timer.isActive():
                    self._auto_preview()
                return
            if self._job_generation != self._token:
                return
            self.save_annotations()
            self._error(error)

    def cancel_sam(self):
        self._preview_timer.stop()
        self._preview_queued = False
        self._download_cancelled = True
        if self._job:
            self._job.cancel(); self._job=None
            self._finish_attempt('cancelled')
        self._sync_accept_button()
        if hasattr(self,'timer'): self.timer.stop()

    def cancel_request(self):
        """Cancel pending work and release the model held by an idle worker."""
        if self.session and self.effort.prompt_id:
            self.record_prompt_effort('cancel_request')
        self._token += 1
        self.cancel_sam()
        self._release_sam_worker()
        if self._dirty: self.save_annotations()
        self.status.setText(tr('SAM was cancelled; the draft is unchanged.'))

    def _update_proposals(self):
        from .sam_backend import SAM_PROFILES
        self._paused_proposal = None
        with QtCore.QSignalBlocker(self.proposal_list):
            self.proposal_list.clear()
            for i in range(len(self._proposals)):
                profile=self.session.pending_proposals[i]['provenance'].get('profile','') if self.session and i<len(self.session.pending_proposals) else ''
                model_name = SAM_PROFILES.get(profile, {}).get('label', profile)
                self.proposal_list.addItem(tr('Proposal {n}',n=i+1)+(' · '+model_name if model_name else ''),i)
        self._proposal_selected()

    def _proposal_selected(self,*_):
        i=self.proposal_list.currentIndex()
        if i < 0:
            self._paused_proposal = None
        self._proposal = (self._proposals[i].copy() if self.annotation_mode != 'manual'
                          and 0 <= i < len(self._proposals) else None)
        if self._proposal is not None and self._split_marks:
            self._discard_split()
        if self.session and 0 <= i < len(self.session.pending_proposals):
            self._proposal_provenance=deepcopy(self.session.pending_proposals[i]['provenance'])
        self._proposal_undo, self._proposal_redo = [], []
        self._sync_accept_button()
        self.reject_button.setEnabled(self._proposal is not None)
        self.false_button.setEnabled(self._proposal is not None)
        self.proposal_list.setVisible(bool(self._proposals))
        self._draw()

    def _sync_accept_button(self):
        if hasattr(self, 'accept_button'):
            can_keep = self.sam_run.isEnabled() or self._proposal_provenance.get('manually_modified')
            self.accept_button.setEnabled(bool(can_keep and self._proposal is not None and self._job is None and not self._preview_queued))
        if self.guide:
            self.guide.refresh()
        if self.microscopy and hasattr(self, 'microscopy_accept'):
            pending = self.session.pending_proposals if self.session is not None else []
            self.microscopy_accept.setEnabled(bool(pending and self._job is None and not self._preview_queued
                                                   and all(p['provenance'].get('mode') == 'ais' for p in pending)))

    def _accept_microscopy_proposals(self):
        try:
            self._check_microscopy_region()
            proposals = {entry['id']: entry for entry in self.session.pending_proposals}
            accepted = self.session.accept_microscopy_proposals()
            for object_id, proposal_id in accepted:
                proposal = proposals[proposal_id]
                effort = self._mask_effort(proposal=proposal)
                self.effort.record(effort, 'accept', object_id=object_id, proposal_id=proposal_id)
            if accepted:
                self._end_effort_prompt('different_proposal_accepted')
                self.points, self.box = [], None
                self._restore_proposals()
                self._changed()
                self.status.setText(tr('Accepted {count} AIS proposals as draft masks.', count=len(accepted)))
        except (ValueError, OSError, KeyError) as error:
            self._error(error)

    def accept_proposal(self):
        if self.session is None or not self.accept_button.isEnabled(): return
        try:
            if self.microscopy:
                self._check_microscopy_region()
            index = self.proposal_list.currentIndex()
            proposal = self.session.pending_proposals[index]
            effort = self._mask_effort(proposal=proposal)
            ident = self.session.accept_proposal(index)
            self.effort.record(effort, 'accept', object_id=ident, proposal_id=proposal['id'])
            self._end_effort_prompt('different_proposal_accepted', accepted_effort=effort)
            self.points, self.box = [], None
            if self.guide:
                if self.tools.currentData() in ('positive', 'negative', 'box') and not self.viewer.measurement_active:
                    self._set_tool('select')
                self.guide.select('review')
            self._restore_proposals(); self._changed(); self.save_annotations()
        except Exception as error: self._error(error)

    def _confirm_false_positive(self):
        if QtWidgets.QMessageBox.question(self,tr('Confirm false positive'),
                tr('Confirm that the proposed pixels contain no target object?')) == QtWidgets.QMessageBox.StandardButton.Yes:
            self.reject_proposal(false_positive=True)

    def reject_proposal(self, checked=False, *, false_positive=False):
        if self._job is not None or self._preview_queued:
            self.cancel_sam()
        i=self.proposal_list.currentIndex()
        if 0 <= i < len(self._proposals):
            proposal = self.session.pending_proposals[i]
            self.record_mask_effort('false_positive' if false_positive else 'reject', proposal=proposal)
            del self._proposals[i]
            self.session.reject_proposal(i,false_positive=false_positive)
        self._update_proposals()
        self._save_proposal_changes()

    def _download_weights(self,checked=False,*,decoder=False):
        try:
            from .sam_backend import download_official
            _,profile=self.sam_profile.currentData()
            folder=QtWidgets.QFileDialog.getExistingDirectory(self,tr('Choose model storage folder'),self.project.workspace)
            if not folder: return
            self._invalidate(); token=self._token
            self._download_cancelled = False
            task=_RegionTask(token,lambda:download_official(profile,folder,
                                                           decoder=decoder,cancelled=lambda:token != self._token or self._download_cancelled))
            self._tasks[token]=task
            task.signals.done.connect(self._weights_ready)
            self.status.setText(tr('Downloading official weights. No image is transmitted.'))
            image_pool().start(task)
        except Exception as error: self._error(error)

    def _weights_ready(self,token,result,error):
        self._tasks.pop(token,None)
        if token != self._token: return
        if error: self._error(error)
        elif result:
            if isinstance(result,dict) and result.get('path'):
                field=self.sam_decoder if 'decoder' in result.get('filename','') else self.sam_checkpoint
                field.setText(str(result['path']))
            self.status.setText(tr('Official weights saved: {path}',path=str(result)))

    def _prepare_close(self):
        if self._publication_task is not None:
            return False
        if self._export_task is not None:
            self._error(tr('Finish or cancel the dataset export before closing.'))
            return False
        guard = getattr(self, '_session_close_guard', None)
        if guard is not None:
            if not guard():
                return False
        else:
            # Standalone editors still checkpoint their draft on close.
            self.gestures.cancel()
            self.cancel_sam()
            self._end_effort_prompt('editor_closed')
            self._abandon_contour()
            if self._dirty and self.save_annotations() is None:
                return False
        self._region_timer.stop()
        self._region_token = None
        self._invalidate()
        self._release_sam_worker()
        return True

    def closeEvent(self, event):
        if not self._prepare_close():
            event.ignore()
            return
        # QDialog.closeEvent calls reject again. Finish the accepted close only once.
        super().reject()
        event.accept()

    def reject(self):
        if self._prepare_close():
            super().reject()
