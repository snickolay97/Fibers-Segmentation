"""Read-only measurements of source-grid ROIs across registered TIFF channels."""
from contextlib import contextmanager
import math
from numbers import Integral
from xml.etree import ElementTree as ET

import numpy as np
import tifffile

from src.channel_composite import MAX_COMPRESSED_BYTES
from src.image_io import _close_mapping, inspect_tiff, open_tiff_array, tiff_plane
from src.mask_metrics import METRIC_FIELDS, mask_metrics
from src.roi_geometry import line_profile, raster
from src.tiff_calibration import _UM
from src.tile_edits import file_sha256
from .file_revision import file_revision
from .i18n import register_translations, tr
from .service import _check_cancel
from .storage_names import filesystem_path


MAX_ROI_ROWS = 10_000
MAX_PROFILE_ROWS = 250_000
_KEY = ('roi_id', 'name', 'kind', 'channel', 'plane', 'creation_channel', 'alignment')
_SAMPLES = ('distance_px', 'distance_um', 'x', 'y', 'intensity', 'count')
ROI_FIELDS = _KEY + METRIC_FIELDS + ('length_px', 'length_um')
PROFILE_FIELDS = _KEY + _SAMPLES

_SOURCE = 'The source TIFF changed or does not match the ROI set. Reopen the original file.'
_GRID = 'The TIFF grid, plane or channel metadata is invalid or unsupported.'
_POSITION = 'The selected channels have conflicting OME positions. Register them before measuring.'
_CONFIRM = 'OME positions are incomplete. Verify that the channels are aligned before measuring.'
_INPUT = 'Check the selected ROIs, channel numbers, pixel sizes and line profile settings.'
_LIMIT = 'Select fewer ROIs or channels. The limit is 10,000 rows and 250,000 profile samples.'
_DECODE = 'This TIFF requires decoding more than 512 MiB. Use an uncompressed TIFF.'
_TEXT = {
    _SOURCE: ('Исходный TIFF изменился или не соответствует набору областей. Откройте исходный файл заново.',
              'קובץ המקור TIFF השתנה או אינו תואם לקבוצת האזורים. פתחו שוב את קובץ המקור.'),
    _GRID: ('Сетка TIFF, плоскость или метаданные каналов некорректны либо не поддерживаются.',
            'רשת ה־TIFF, המישור או נתוני הערוצים שגויים או אינם נתמכים.'),
    _POSITION: ('Координаты OME выбранных каналов не совпадают. Перед измерением совместите каналы.',
                'מיקומי OME של הערוצים שנבחרו אינם תואמים. יש ליישר את הערוצים לפני המדידה.'),
    _CONFIRM: ('Координаты OME неполны. Перед измерением проверьте совмещение каналов.',
               'מיקומי OME חלקיים. בדקו שהערוצים מיושרים לפני המדידה.'),
    _INPUT: ('Проверьте выбранные области, номера каналов, размеры пикселей и параметры профиля линии.',
             'בדקו את האזורים שנבחרו, מספרי הערוצים, מידות הפיקסלים והגדרות פרופיל הקו.'),
    _LIMIT: ('Выберите меньше областей или каналов. Предел — 10 000 строк и 250 000 отсчётов профиля.',
             'בחרו פחות אזורים או ערוצים. המגבלה היא 10,000 שורות ו־250,000 דגימות פרופיל.'),
    _DECODE: ('Для распаковки TIFF требуется более 512 МиБ. Используйте несжатый TIFF.',
              'פריסת קובץ TIFF זה דורשת יותר מ־512 MiB. השתמשו בקובץ TIFF לא דחוס.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


class AlignmentRequired(ValueError):
    """The TIFF does not establish registration. Only this error can be confirmed."""


def _position(attrs, axis):
    key = 'Position' + axis
    if key not in attrs:
        return None
    value = float(attrs[key])
    # OME Plane coordinates default to reference frame, unlike PhysicalSizeX/Y.
    unit = attrs.get(key + 'Unit', 'reference frame')
    if unit in _UM:
        value, unit = value * _UM[unit], 'µm'
    if unit not in ('µm', 'reference frame', 'pixel') or not math.isfinite(value):
        raise ValueError('Invalid stage position')
    return unit, value


def _plane_positions(xml, info, plane, channels):
    if not xml:
        return {}
    root = ET.fromstring(xml)
    if not root.tag.startswith(('{http://www.openmicroscopy.org/Schemas/OME/',
                                '{https://www.openmicroscopy.org/Schemas/OME/')):
        raise ValueError('Unsupported OME namespace')
    pixels, = root.findall('./{*}Image/{*}Pixels')
    sizes = dict(zip(info['axes'], info['shape']))
    sizes['C'] = info['channels']
    if any(int(pixels.attrib['Size' + a]) != sizes.get(a, 1) for a in 'XYZCT'):
        raise ValueError('Incompatible OME dimensions')
    z, t = (plane if info['plane_axis'] == a else 0 for a in 'ZT')
    positions = {}
    for item in pixels.findall('./{*}Plane'):
        attrs = item.attrib
        if int(attrs['TheZ']) != z or int(attrs['TheT']) != t:
            continue
        channel = int(attrs['TheC'])
        if channel not in channels:
            continue
        if channel in positions:
            raise ValueError('Duplicate OME plane')
        positions[channel] = tuple(_position(attrs, a) for a in 'XYZ')
    return positions


def _check_grid(path, info, plane, channels):
    """Check the selected IFDs themselves, including frames sharing a keyframe."""
    if info.get('still_format'):
        # All samples of a raster pixel share one grid without OME positions.
        return {0}, {}
    with tifffile.TiffFile(path, _multifile=False) as tif:
        series, = tif.series
        if series.axes != info['axes'] or list(series.shape) != info['shape']:
            raise ValueError('Different series')
        pages = series.pages
        if pages[0] is None:
            raise ValueError('Missing page')
        outer = series.axes[:-len(pages[0].shape)]
        if math.prod(series.shape[:len(outer)]) != len(pages):
            raise ValueError('Unsupported page layout')
        for channel in channels:
            index = 0
            for axis, size in zip(outer, series.shape):
                index = index * size + (channel if axis in 'CS' else plane if axis in 'ZIT' else 0)
            page = pages[index]
            if page is None or page.parent is not tif:
                raise ValueError('Missing or external plane')
            page = page.keyframe if page.is_virtual else page.aspage()
            orientation = page.tags.get('Orientation')
            if (page.shape != pages[0].shape or page.dtype != series.dtype
                    or orientation is not None and orientation.value != 1):
                raise ValueError('Incompatible page grid')
        # RGB samples share their acquisition plane in OME.
        logical = {0} if 'S' in info['axes'] else channels
        positions = _plane_positions(tif.ome_metadata, info, plane, logical)
    return logical, positions


def _alignment(path, info, plane, channels, confirmed):
    try:
        logical, positions = _check_grid(path, info, plane, channels)
    except (ValueError, TypeError, IndexError, KeyError, ET.ParseError) as error:
        raise ValueError(tr(_GRID)) from error
    if len(channels) == 1:
        return 'single_channel'
    complete = True
    for axis in range(3):
        # A missing channel must not hide a mismatch between two known positions.
        values = [p[axis] for p in positions.values() if p[axis] is not None]
        complete &= len(values) == len(logical)
        if values:
            unit, value = values[0]
            if any(u != unit or not math.isclose(v, value, rel_tol=1e-12, abs_tol=1e-9)
                   for u, v in values[1:]):
                raise ValueError(tr(_POSITION))
    if complete:
        return 'ome_positions'
    if not confirmed:
        raise AlignmentRequired(tr(_CONFIRM))
    return 'user_confirmed'


def _index(value, size):
    if not isinstance(value, Integral) or isinstance(value, bool) or not 0 <= value < size:
        raise ValueError(tr(_INPUT))
    return int(value)


def _bindings(rois, info, plane, digest):
    ids, channels = set(), set()
    for roi in rois:
        if (not isinstance(roi, dict) or not isinstance(roi.get('id'), str) or not roi['id']
                or roi['id'] in ids or not isinstance(roi.get('name'), str)
                or not isinstance(roi.get('kind'), str)):
            raise ValueError(tr(_INPUT))
        if (roi.get('source_sha256', digest) != digest
                or _index(roi.get('plane', plane), info['plane_count']) != plane):
            raise ValueError(tr(_SOURCE))
        ids.add(roi['id'])
        channels.add(_index(roi.get('creation_channel'), info['channels']))
    return channels


def _histogram(crop, mask, cancelled):
    """Count native DNs in row bands, including all valid zero samples."""
    counts = np.zeros(1 << (8 * crop.itemsize), dtype=np.int64)
    step = max(1, 1_000_000 // crop.shape[1])
    for start in range(0, crop.shape[0], step):
        _check_cancel(cancelled)
        band = slice(start, start + step)
        occupied = crop[band][mask[band]]
        counts += np.bincount(occupied, minlength=len(counts))
    return counts


def _area(roi, shape):
    try:
        x, y, mask = raster(roi, shape)
    except ValueError as error:
        raise ValueError(tr(_INPUT)) from error
    manual = roi.get('manual_added') if roi['kind'] == 'mask' else None
    if manual is not None:
        if (not isinstance(manual, np.ndarray) or manual.dtype != np.bool_
                or manual.shape != roi['mask'].shape or np.any(manual & ~roi['mask'])):
            raise ValueError(tr(_INPUT))
        # raster trims empty padding; trim the evidence layer by precisely the same offset.
        dx, dy = x - roi['origin'][0], y - roi['origin'][1]
        manual = manual[dy:dy+mask.shape[0], dx:dx+mask.shape[1]]
    return x, y, mask, manual


def _measure(owner, info, rois, channels, plane, alignment, scales, width, interpolation, cancelled):
    rows, samples = [], []
    shape = (info['height'], info['width'])
    for roi in rois:
        _check_cancel(cancelled)
        is_line = roi['kind'] in ('line', 'polyline')
        if not is_line:
            x, y, mask, manual = _area(roi, shape)
        for channel in channels:
            _check_cancel(cancelled)
            image = tiff_plane(owner, info, channel, plane)
            if image.shape != shape:
                raise ValueError(tr(_GRID))
            key = dict(roi_id=roi['id'], name=roi['name'], kind=roi['kind'], channel=channel,
                       plane=plane, creation_channel=int(roi['creation_channel']), alignment=alignment)
            row = dict.fromkeys(ROI_FIELDS)
            row.update(key)
            try:
                if is_line:
                    profile = line_profile(roi, image, width=width, interpolation=interpolation,
                                           pixel_size_xy_um=scales)
                else:
                    crop = image[y:y+mask.shape[0], x:x+mask.shape[1]]
                    row.update(mask_metrics(mask, origin_xy=(x, y), source_shape=shape,
                                            pixel_size_xy_um=scales, image=crop, manual_added=manual))
            except ValueError as error:
                raise ValueError(tr(_INPUT)) from error
            if is_line:
                values = profile['intensity']
                if len(samples) + len(values) > MAX_PROFILE_ROWS:
                    raise ValueError(tr(_LIMIT))
                row.update(length_px=profile['distance_px'][-1], length_um=profile['distance_um'][-1],
                           intensity_mean=math.fsum(values) / len(values))
                for i, point in enumerate(zip(*(profile[k] for k in _SAMPLES), strict=True)):
                    if i % 4096 == 0:
                        _check_cancel(cancelled)
                    samples.append(key | dict(zip(_SAMPLES, point)))
            rows.append(row)
    return rows, samples


def measure_rois(path, plane, rois, channels, *, source_sha256, pixel_size_xy_um=None,
                 width=1, interpolation='bilinear', alignment_confirmed=False, cancelled=None):
    """Return CSV-ready summaries and samples for one verified source plane.

    AlignmentRequired asks for explicit confirmation of incomplete positions.
    A known conflict, invalid selection or changed source raises ValueError.
    A cancellation or failed check returns no partial measurements.
    """
    with _verified_source(path, plane, rois, channels, source_sha256, alignment_confirmed, cancelled) as source:
        return _measure(*source, pixel_size_xy_um, width, interpolation, cancelled)


def region_histogram(path, roi, row, *, source_sha256, cancelled=None):
    """Recheck the selected ROI/channel without retaining a dense array for every row."""
    if (roi['kind'] in ('line', 'polyline') or roi['kind'] != row['kind']
            or roi['id'] != row['roi_id'] or roi['creation_channel'] != row['creation_channel']):
        raise ValueError(tr(_INPUT))
    with _verified_source(path, row['plane'], (roi,), (row['channel'],), source_sha256,
                          row['alignment'] == 'user_confirmed', cancelled) as source:
        owner, info, _, channels, plane, _ = source
        image = tiff_plane(owner, info, channels[0], plane)
        if image.shape != (info['height'], info['width']):
            raise ValueError(tr(_GRID))
        x, y, mask, _ = _area(roi, image.shape)
        counts = _histogram(image[y:y+mask.shape[0], x:x+mask.shape[1]], mask, cancelled)
    validate_histogram(counts, row)
    return counts


def validate_histogram(counts, row):
    """Reject mismatches with the native signal statistics in the measured row."""
    if (counts.shape not in ((256,), (65536,)) or counts.dtype.kind not in 'iu'
            or np.any(counts < 0) or int(counts.sum()) != row['intensity_count']
            or int(counts @ np.arange(len(counts), dtype=np.int64)) != row['intensity_sum']):
        raise ValueError(tr(_SOURCE))


@contextmanager
def _verified_source(path, plane, rois, channels, source_sha256, alignment_confirmed, cancelled):
    """Ensure the same grid, alignment and file checks for both measurement and histogram."""
    _check_cancel(cancelled)
    try:
        rois, channels = tuple(rois), tuple(channels)
    except TypeError as error:
        raise ValueError(tr(_INPUT)) from error
    if not rois or not channels or type(alignment_confirmed) is not bool:
        raise ValueError(tr(_INPUT))
    if len(rois) * len(channels) > MAX_ROI_ROWS:
        raise ValueError(tr(_LIMIT))
    path = filesystem_path(path)
    before = file_revision(path)
    if file_sha256(path) != source_sha256:
        raise ValueError(tr(_SOURCE))
    _check_cancel(cancelled)
    try:
        info = inspect_tiff(path)
    except (ValueError, KeyError, IndexError) as error:
        raise ValueError(tr(_GRID)) from error
    plane = _index(plane, info['plane_count'])
    channels = [_index(c, info['channels']) for c in channels]
    if len(set(channels)) != len(channels):
        raise ValueError(tr(_INPUT))
    creation = _bindings(rois, info, plane, source_sha256)
    alignment = _alignment(path, info, plane, creation.union(channels), alignment_confirmed)
    _check_cancel(cancelled)
    try:
        owner = open_tiff_array(info, max_decode_bytes=MAX_COMPRESSED_BYTES)
    except BufferError as error:
        raise ValueError(tr(_DECODE)) from error
    except (ValueError, KeyError, IndexError) as error:
        raise ValueError(tr(_GRID)) from error
    try:
        if list(owner.shape) != info['shape'] or owner.dtype.newbyteorder('=') != np.dtype(info['dtype']):
            raise ValueError(tr(_GRID))
        yield owner, info, rois, channels, plane, alignment
    finally:
        _close_mapping(owner)
    _check_cancel(cancelled)
    if file_sha256(path) != source_sha256 or file_revision(path) != before:
        raise ValueError(tr(_SOURCE))
    _check_cancel(cancelled)
