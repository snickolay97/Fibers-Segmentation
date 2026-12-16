"""Measure reviewed 2D microscopy instances on the original image grid."""

import csv
from errno import EEXIST, ENOTEMPTY
import json
import math
import os
from pathlib import Path
import tempfile

import numpy as np
import tifffile

from src.image_io import inspect_tiff, read_tiff_region
from src.mask_metrics import METHODS, METRIC_FIELDS, mask_metrics
from src.tile_edits import file_sha256
from .export_safety import require_export_folder
from .file_revision import file_revision
from .i18n import register_translations, tr
from .project import timestamp
from .provenance import runtime_provenance
from .segmentation_feedback import mask_key
from .storage_names import filesystem_path
from .tile_pixels import source_storage
from .training_annotations import image_fingerprint


_SOURCE = 'Open a region of an original image to export microscopy measurements.'
_CHANGED = 'The original image changed or cannot be read. Reopen the region.'
_NO_REVIEW = 'No shape-reviewed microscopy objects are available to export.'
_BAD_REVIEW = 'A reviewed microscopy mask is empty, damaged, or outside valid pixels.'
_OVERLAP = 'Reviewed microscopy objects overlap. Correct their masks before exporting.'
_BAD_STATE = 'The microscopy annotation state is inconsistent. Reopen the region and review its masks.'
_BAD_CALIBRATION = 'The microscopy calibration is invalid. Check the pixel sizes and try again.'
_BAD_KIND = 'Choose nuclei or cells for the microscopy measurements.'
_DESTINATION = 'Choose an existing folder for the microscopy measurements.'
_WRITE = 'The microscopy measurements could not be saved ({error}).'
_TEXT = {
    _SOURCE: ('Для экспорта измерений откройте область исходного снимка.',
              'כדי לייצא מדידות מיקרוסקופיה, יש לפתוח אזור בתמונת המקור.'),
    _CHANGED: ('Исходный снимок изменился или недоступен для чтения. Откройте область заново.',
               'תמונת המקור השתנתה או אינה קריאה. פתחו מחדש את האזור.'),
    _NO_REVIEW: ('Нет объектов с проверенной формой для экспорта измерений.',
                 'אין עצמים שצורתם נבדקה לייצוא מדידות מיקרוסקופיה.'),
    _BAD_REVIEW: ('Проверенная маска пуста, повреждена или выходит за действительные пиксели.',
                  'מסכה שנבדקה ריקה, פגומה או חורגת מהפיקסלים התקפים.'),
    _OVERLAP: ('Проверенные объекты перекрываются. Исправьте маски перед экспортом.',
               'עצמים שנבדקו חופפים. תקנו את המסכות לפני הייצוא.'),
    _BAD_STATE: ('Состояние разметки несогласованно. Откройте область заново и проверьте маски.',
                 'מצב התיוג אינו עקבי. פתחו את האזור מחדש ובדקו את המסכות.'),
    _BAD_CALIBRATION: ('Некорректная калибровка микроскопии. Проверьте размеры пикселя и повторите экспорт.',
                       'כיול המיקרוסקופיה אינו תקין. בדקו את מידות הפיקסל ונסו שוב.'),
    _BAD_KIND: ('Выберите ядра или клетки для измерений.',
                'בחרו גרעינים או תאים למדידות המיקרוסקופיה.'),
    _DESTINATION: ('Выберите существующую папку для измерений микроскопии.',
                   'בחרו תיקייה קיימת לשמירת מדידות המיקרוסקופיה.'),
    _WRITE: ('Не удалось сохранить измерения микроскопии ({error}).',
             'לא ניתן לשמור את מדידות המיקרוסקופיה ({error}).'),
}
register_translations({key: item[0] for key, item in _TEXT.items()},
                      hebrew={key: item[1] for key, item in _TEXT.items()})

_FIELDS = ('instance_id', 'object_id', 'object_kind', 'object_number', 'object_name',
           'source_x', 'source_y', 'width', 'height', 'source_centroid_x', 'source_centroid_y',
           'touches_region_edge', 'area_px2', 'area_um2',
           'mean_intensity', 'median_intensity')
_EXTENDED_FILE = 'extended_measurements.csv'
_IDENTITY = ('instance_id', 'object_id', 'object_kind', 'touches_region_edge')


def _calibration_record(calibration, region_size):
    if type(calibration) is not dict:
        raise ValueError(tr(_BAD_CALIBRATION))
    status = calibration.get('status', 'missing')
    source = calibration.get('source')
    if type(status) is not str or (source is not None and type(source) is not str):
        raise ValueError(tr(_BAD_CALIBRATION))
    values = {}
    for key in ('x_um', 'y_um', 'pixel_size_um'):
        value = calibration.get(key)
        if value is not None:
            try:
                if type(value) not in (int, float):
                    raise ValueError()
                value = float(value)
                if not math.isfinite(value) or value <= 0:
                    raise ValueError()
            except (ValueError, OverflowError) as error:
                raise ValueError(tr(_BAD_CALIBRATION)) from error
        values[key] = value

    x, y, scalar = (values[key] for key in ('x_um', 'y_um', 'pixel_size_um'))
    if status == 'manual' and scalar is not None:
        scales, method = (scalar, scalar), 'manual_scalar_squared'
    elif status in ('valid', 'anisotropic'):
        if x is None or y is None:
            raise ValueError(tr(_BAD_CALIBRATION))
        scales, method = (x, y), 'metadata_x_times_y'
    else:
        scales, method = None, 'unavailable'
    pixel_area = None if scales is None else scales[0] * scales[1]
    if pixel_area is not None and (pixel_area <= 0 or not math.isfinite(pixel_area * region_size)):
        raise ValueError(tr(_BAD_CALIBRATION))
    return dict(values, status=status, source=source, area_method=method, pixel_area_um2=pixel_area), scales


def _source_path(session):
    context = session.context
    target = context.get('target') if isinstance(context, dict) else None
    if not isinstance(target, dict) or target.get('kind') != 'source':
        raise ValueError(tr(_SOURCE))
    try:
        image = session.image
        x0, y0, x1, y1 = context['bounds']
        bounds = (x0, y0, x1, y1)
        channel, plane = context['channel'], context['plane']
        if (not all(type(value) is int and value >= 0 for value in (*bounds, channel, plane))
                or image.shape != (y1 - y0, x1 - x0) or not image.size
                or tuple(context['local_bounds']) != bounds or tuple(context['source_offset']) != (x0, y0)
                or context.get('source_id') != target['id']):
            raise ValueError()
        return filesystem_path(context['image_path'])
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(tr(_CHANGED)) from error


def _verify_source(session, path):
    context = session.context
    try:
        revision = file_revision(path)
        if revision != tuple(context['image_revision']):
            raise ValueError()
        source = inspect_tiff(path)
        original = read_tiff_region(path, context['channel'], context['plane'], context['bounds'])
        if original.dtype != session.image.dtype or not np.array_equal(original, session.image):
            raise ValueError()
        sha256 = file_sha256(path)
        if file_revision(path) != revision:
            raise ValueError()
    except (OSError, ValueError, TypeError, KeyError, IndexError, BufferError) as error:
        raise ValueError(tr(_CHANGED)) from error
    return revision, sha256, source


def _measure_instances(session, object_kind, pixel_area):
    valid, ignore, image = session.valid, session.ignore, session.image
    if (valid.shape != image.shape or ignore.shape != image.shape
            or valid.dtype != np.bool_ or ignore.dtype != np.bool_
            or type(session.shape_complete) is not bool
            or image_fingerprint(image, valid, session.context) != session.image_fingerprint):
        raise ValueError(tr(_BAD_STATE))

    usable = valid & ~ignore
    instances = np.zeros(image.shape, dtype=np.uint32)
    ambiguous_pixels = np.zeros(image.shape, dtype=bool)
    x0, y0 = session.context['source_offset']
    height, width = image.shape
    rows, provenance = [], []
    unreviewed, ambiguous = 0, 0
    for object_id, obj in session.objects.items():
        reviewed, unresolved = obj.get('shape_reviewed'), obj.get('ambiguous_crossing')
        if type(reviewed) is not bool or type(unresolved) is not bool:
            raise ValueError(tr(_BAD_STATE))
        if not (reviewed or unresolved):
            unreviewed += 1
            continue
        mask = obj['mask']
        if not isinstance(mask, np.ndarray) or mask.dtype != np.bool_ or mask.shape != image.shape:
            raise ValueError(tr(_BAD_REVIEW))
        if unresolved:
            ambiguous += 1
            ambiguous_pixels |= mask
            continue
        if not mask.any() or np.any(mask & ~usable):
            raise ValueError(tr(_BAD_REVIEW))
        if np.any(instances[mask]):
            raise ValueError(tr(_OVERLAP))
        revision_id = obj.get('revision_id')
        mask_sha256 = mask_key(mask)
        if revision_id:
            review = session.feedback.by_id.get(revision_id, {})
            if (review.get('object_id') != object_id or review.get('shape_reviewed') is not True
                    or review.get('ambiguous_crossing') or review.get('target') != mask_sha256):
                raise ValueError(tr(_BAD_REVIEW))

        instance_id = len(rows) + 1
        instances[mask] = instance_id
        x_counts, y_counts = np.count_nonzero(mask, axis=0), np.count_nonzero(mask, axis=1)
        x, y = np.flatnonzero(x_counts), np.flatnonzero(y_counts)
        left, top, right, bottom = int(x[0]), int(y[0]), int(x[-1]), int(y[-1])
        native_values = image[mask]
        area = native_values.size
        rows.append(dict(instance_id=instance_id, object_id=object_id, object_kind=object_kind,
                         object_number=obj['number'], object_name=obj['name'], source_x=x0 + left, source_y=y0 + top,
                         width=right - left + 1, height=bottom - top + 1,
                         source_centroid_x=x0 + float(x @ x_counts[x]) / area,
                         source_centroid_y=y0 + float(y @ y_counts[y]) / area,
                         touches_region_edge=int(left == 0 or top == 0 or right == width - 1 or bottom == height - 1),
                         area_px2=area,
                         area_um2=area * pixel_area if pixel_area is not None else None,
                         mean_intensity=float(native_values.mean()), median_intensity=float(np.median(native_values))))
        provenance.append(dict(instance_id=instance_id, object_id=object_id, revision_id=revision_id,
                               proposal_id=obj.get('proposal_id'), parent_object_ids=obj.get('parent_object_ids', []),
                               shape_reviewed=True, mask_key=mask_sha256, provenance=obj['provenance']))

    pending = len(session.pending_proposals)
    if session.shape_complete and (pending or unreviewed):
        raise ValueError(tr(_BAD_STATE))
    if not rows and (not session.shape_complete or session.objects or not usable.any()):
        raise ValueError(tr(_NO_REVIEW))
    # Completeness confirms background only in the usable, unambiguous part.
    # Without that confirmation, only explicitly reviewed foreground is known.
    known = instances > 0
    if session.shape_complete:
        known |= usable & ~ambiguous_pixels
    coverage = dict(shape_complete=session.shape_complete, instance_complete=session.shape_complete and not ambiguous,
                    unreviewed_objects=unreviewed, ambiguous_objects=ambiguous, pending_proposals=pending,
                    valid_pixels=int(np.count_nonzero(valid)), ignored_pixels=int(np.count_nonzero(valid & ignore)),
                    known_pixels=int(np.count_nonzero(known)))
    return instances, known, rows, provenance, coverage


def _write_extended_table(path, session, instances, rows, source, scales):
    """Measure only validated instance pixels, cropped to each object's bounds."""
    x0, y0 = session.context['source_offset']
    shape = (source['height'], source['width'])
    with path.open('w', newline='', encoding='utf8') as handle:
        writer = csv.DictWriter(handle, fieldnames=_IDENTITY + METRIC_FIELDS)
        writer.writeheader()
        for row in rows:
            x, y = row['source_x'], row['source_y']
            left, top = x - x0, y - y0
            crop = np.s_[top:top + row['height'], left:left + row['width']]
            mask = instances[crop] == row['instance_id']
            try:
                values = mask_metrics(mask, origin_xy=(x, y), source_shape=shape,
                                      pixel_size_xy_um=scales, image=session.image[crop])
            except ValueError as error:
                raise ValueError(tr(_BAD_STATE)) from error
            if values['area_px2'] != row['area_px2'] or values['intensity_count'] != row['area_px2']:
                raise ValueError(tr(_BAD_STATE))
            values['touches_source_edge'] = int(values['touches_source_edge'])
            values.update((key, row[key]) for key in _IDENTITY)
            writer.writerow(values)
    return dict(file=path.name, schema_version=1, methods=METHODS, series_index=0,
                source_shape_yx=shape, source_axes=source['axes'], pixel_size_xy_um=scales,
                valid_mask_key=mask_key(session.valid), ignore_mask_key=mask_key(session.ignore),
                manual_added_px='unavailable', runtime=runtime_provenance())


def _publish(staged, parent):
    # Windows rename does not replace an existing destination. On POSIX a
    # competing export is already a nonempty directory by the time it appears.
    for index in range(1, 100000):
        target = parent / f'Microscopy_{index:03d}'
        write_target = filesystem_path(target)
        if os.path.lexists(write_target):
            continue
        try:
            staged.rename(write_target)
        except OSError as error:
            if error.errno not in (EEXIST, ENOTEMPTY) and not os.path.lexists(write_target):
                raise
        else:
            return target
    raise OSError('All microscopy version names are in use')


def export_microscopy_measurements(session, parent, calibration, *, object_kind='nucleus', project=None) -> dict:
    """Publish a versioned bundle of shape-reviewed nuclei or cells.

    Trusted TIFF calibration has status ``valid`` or ``anisotropic`` and X/Y
    sizes in micrometres. An explicit ``manual`` status uses ``pixel_size_um``
    for both axes. Other statuses retain pixel units. Record ``source`` with
    the calibration as supplied by the caller.
    """
    if object_kind not in ('nucleus', 'cell'):
        raise ValueError(tr(_BAD_KIND))
    source_path = _source_path(session)
    parent = require_export_folder(parent, project=project, source=session.context['image_path'])
    if not filesystem_path(parent).is_dir():
        raise ValueError(tr(_DESTINATION))
    session.require_current_draft()
    scale, scales = _calibration_record(calibration, session.image.size)
    instances, known, rows, provenance, coverage = _measure_instances(session, object_kind, scale['pixel_area_um2'])
    source_revision, source_sha256, source = _verify_source(session, source_path)
    manifest = dict(format='solodata-microscopy-measurements-v1', schema_version=1, time=timestamp(),
                    session_id=session.id, base_draft_path=session.saved_path, context=session.context,
                    source_sha256=source_sha256, image_fingerprint=session.image_fingerprint,
                    object_kind=object_kind, shape=list(session.image.shape), image_dtype=str(session.image.dtype),
                    instance_dtype='uint32', unassigned_instance_id=0,
                    coordinates='zero_based_source_xy_with_integer_pixel_centres',
                    bounds_format='half_open_source_x0_y0_x1_y1',
                    edge_flag='one_when_the_mask_meets_an_outer_row_or_column_of_the_selected_region',
                    known_mask='reviewed_instances_and_valid_nonignored_unambiguous_background_if_shape_complete',
                    intensity=f'unprocessed_{source_storage(source)}_digital_values', calibration=scale, coverage=coverage,
                    objects=provenance)
    try:
        with tempfile.TemporaryDirectory(prefix='.microscopy_', dir=filesystem_path(parent)) as temporary:
            staged = Path(temporary) / 'bundle'
            staged.mkdir()
            image_files = {'image.tif': session.image, 'instances.tif': instances, 'known.tif': known.astype(np.uint8)}
            for filename, pixels in image_files.items():
                tifffile.imwrite(staged / filename, pixels, photometric='minisblack', metadata={'axes': 'YX'})
            with (staged / 'objects.csv').open('w', newline='', encoding='utf8') as handle:
                writer = csv.DictWriter(handle, fieldnames=_FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            manifest['extended_measurements'] = _write_extended_table(
                staged / _EXTENDED_FILE, session, instances, rows, source, scales)
            manifest['files'] = {name: file_sha256(staged / name)
                                 for name in (*image_files, 'objects.csv', _EXTENDED_FILE)}
            (staged / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False),
                                                 encoding='utf8')
            try:
                unchanged = file_revision(source_path) == source_revision
            except OSError:
                unchanged = False
            if not unchanged:
                raise ValueError(tr(_CHANGED))
            session.require_current_draft()
            require_export_folder(parent, project=project, source=session.context['image_path'])
            destination = _publish(staged, parent)
    except OSError as error:
        raise OSError(tr(_WRITE, error=error)) from error
    return dict(path=str(destination), objects=len(rows), complete=coverage['instance_complete'], coverage=coverage)
