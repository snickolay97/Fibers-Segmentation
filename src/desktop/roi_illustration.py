"""A calibrated, presentation-only PNG of the active region preview channel."""
import json
import math
from pathlib import Path
import tempfile

import numpy as np

from src.default_settings import TIFF_VIEW_DEFAULTS
from . import roi_sets, service
from .export_safety import publish_new, require_new_export
from .i18n import tr
from .qt import QtCore, QtGui


def _render(pixels, grid, channel, metadata, scale, display_range):
    sizes = roi_sets.scales(metadata, scale)
    if sizes is None:
        raise ValueError(tr('Set a scale to export an illustrated preview.'))
    h, w = pixels.shape
    # Enlarge tiny examples for legibility, keeping memory bounded for tall scans.
    zoom = max(1., min(480 / w, TIFF_VIEW_DEFAULTS['preview_side'] / max(w, h)))
    width, height = round(w * zoom), round(h * zoom)
    field_um = sizes[0] * grid['width']
    if width < 32 or not 0 < field_um / 3 < math.inf:
        raise ValueError(tr('The image is too narrow or its scale is out of range.'))
    # A 1, 2 or 5 multiple no longer than a third of the horizontal field.
    unit = 10. ** math.floor(math.log10(field_um / 3))
    length = max(mult * unit for mult in (1, 2, 5) if mult * unit <= field_um / 3)
    bar_px = width * (length / field_um)
    font_size = max(15, width // 48)
    footer = 3 * font_size
    image = QtGui.QImage(max(width, 260), height + footer, QtGui.QImage.Format.Format_RGB32)
    if image.isNull():
        raise MemoryError()
    image.fill(QtGui.QColor('#12222d'))
    x = (image.width() - width) // 2
    raw = np.ascontiguousarray(pixels)
    source = QtGui.QImage(raw.data, w, h, w, QtGui.QImage.Format.Format_Grayscale8)
    p = QtGui.QPainter(image)
    try:
        p.drawImage(QtCore.QRect(x, 0, width, height), source)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        p.setPen(QtCore.Qt.GlobalColor.white)
        font = p.font()
        font.setPixelSize(font_size)
        p.setFont(font)
        p.drawText(QtCore.QRect(0, height, image.width(), 2 * font_size),
                   QtCore.Qt.AlignmentFlag.AlignCenter, f'{length:.6g} µm')
        p.fillRect(QtCore.QRectF(x + (width - bar_px)/2, height + 2 * font_size,
                                 bar_px, max(3, font_size // 4)), QtGui.QColor('white'))
    finally:
        p.end()
    details = dict(format='solodata-roi-illustration-v1', grid=grid, channel=channel,
                   pixel_size_xy_um=sizes, scale_source='reference_line' if scale else 'metadata',
                   reference=scale, display_range_dn=display_range, display_only=True,
                   image_xywh=[x, 0, width, height], bar_axis='X', bar_um=length, bar_px=bar_px)
    image.setText('SoLoData', json.dumps(details, allow_nan=False))
    return image


def export_scale_bar(target, project, path, grid, channel, scale, cancelled=None):
    """Revalidate the selected plane and never replace a previous illustration."""
    target = require_new_export(target, project=project, extension='png')
    current, metadata, pixels, display = roi_sets.open_image(
        project, path, channel, grid['plane'], cancelled, with_display=True)
    if current != grid:
        raise ValueError(tr('The source TIFF changed or does not match the ROI set. Reopen the original file.'))
    image = _render(pixels, grid, channel, metadata, scale, display[:2])
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / 'overview.png'
        if not image.save(str(staged)):
            raise OSError(tr('Could not save the PNG illustration.'))
        service._check_cancel(cancelled)
        publish_new(staged, target, project=project)
    return target
