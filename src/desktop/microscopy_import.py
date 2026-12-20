"""Import exact instance IDs on the currently displayed microscopy source grid."""
import hashlib
import struct

import numpy as np
import tifffile

from src.default_settings import ANNOTATION_DEFAULTS
from src.ome_metadata import read_ome
from .file_revision import file_revision
from .i18n import register_translations, tr
from .storage_names import filesystem_path


_MAX_INSTANCES = 1024
_SOURCE_ONLY = 'Open a TIFF source region to import a microscopy instance map.'
_EMPTY_REGION = ('Use an empty region without objects, proposals, ignored pixels, '
                 'confirmed coverage, or actions to redo.')
_FILE_LAYOUT = 'Choose one single-channel 2D TIFF with YX axes and top-left orientation.'
_FILE_READ = 'The microscopy instance TIFF could not be read.'
_FILE_CHANGED = 'The microscopy instance TIFF changed while it was being read. Try again.'
_REGION_SHAPE = 'The label TIFF dimensions must match this region exactly ({width} × {height} px).'
_LABEL_TYPE = 'Use nonnegative 8-, 16-, or 32-bit integer labels with 0 as background.'
_NO_INSTANCES = 'The label TIFF contains only background. Use positive IDs for instances.'
_INVALID_PIXELS = 'The label TIFF contains foreground outside the valid pixels of this region.'
_TOO_MANY = 'This label TIFF has too many instances for this region size (maximum {maximum}).'

register_translations({
    _SOURCE_ONLY: 'Откройте область исходного TIFF, чтобы импортировать карту объектов микроскопии.',
    _EMPTY_REGION: ('Выберите пустую область без объектов, предложений, исключённых пикселей, '
                    'подтверждённой полноты разметки и действий, доступных для повтора.'),
    _FILE_LAYOUT: 'Выберите один одноканальный двумерный TIFF с осями YX и началом координат в левом верхнем углу.',
    _FILE_READ: 'Не удалось прочитать TIFF с картой объектов микроскопии.',
    _FILE_CHANGED: 'TIFF с картой объектов микроскопии изменился при чтении. Повторите импорт.',
    _REGION_SHAPE: 'Размеры TIFF с метками должны точно совпадать с размерами области ({width} × {height} пикс.).',
    _LABEL_TYPE: 'Используйте неотрицательные 8-, 16- или 32-битные целые метки и 0 для фона.',
    _NO_INSTANCES: 'TIFF с метками содержит только фон. Задайте положительные идентификаторы объектов.',
    _INVALID_PIXELS: 'В TIFF с метками есть пиксели объектов за пределами допустимых пикселей области.',
    _TOO_MANY: 'Для области такого размера в TIFF слишком много объектов (не более {maximum}).',
}, hebrew={
    _SOURCE_ONLY: 'יש לפתוח אזור בתמונת TIFF מקורית כדי לייבא מפת עצמים ממיקרוסקופיה.',
    _EMPTY_REGION: ('יש לבחור אזור ריק ללא עצמים, הצעות, פיקסלים שהוחרגו, '
                    'אישור כיסוי מלא או פעולות שאפשר לבצע מחדש.'),
    _FILE_LAYOUT: 'יש לבחור קובץ TIFF דו־ממדי יחיד עם ערוץ אחד, צירי YX וראשית בפינה השמאלית העליונה.',
    _FILE_READ: 'אי אפשר לקרוא את קובץ ה־TIFF עם מפת העצמים ממיקרוסקופיה.',
    _FILE_CHANGED: 'קובץ ה־TIFF עם מפת העצמים השתנה במהלך הקריאה. יש לנסות שוב.',
    _REGION_SHAPE: 'מידות קובץ ה־TIFF עם התוויות חייבות להתאים בדיוק למידות האזור ({width} × {height} פיקסלים).',
    _LABEL_TYPE: 'יש להשתמש בתוויות שלמות לא שליליות בעומק 8, 16 או 32 סיביות, וב־0 לרקע.',
    _NO_INSTANCES: 'קובץ ה־TIFF עם התוויות מכיל רק רקע. יש להשתמש במזהים חיוביים לעצמים.',
    _INVALID_PIXELS: 'קובץ ה־TIFF עם התוויות מכיל פיקסלים של עצמים מחוץ לפיקסלים התקפים של האזור.',
    _TOO_MANY: 'קובץ ה־TIFF מכיל יותר מדי עצמים לגודל האזור הזה (לכל היותר {maximum}).',
})


class MicroscopyImportError(ValueError):
    """The selected TIFF or region does not meet the instance import contract."""


def _unavailable_reason(session):
    if session is None or (session.context.get('target') or {}).get('kind') != 'source':
        return _SOURCE_ONLY
    if (session.objects or session.pending_proposals or session.complete or session.shape_complete
            or session.can_redo or session.ignore.any()):
        return _EMPTY_REGION
    return None


def _read_instance_map(path, shape, *, allow_one_bit=False):
    try:
        before = file_revision(path)
        with path.open('rb') as stream:
            with tifffile.TiffFile(stream) as tiff:
                read_ome(tiff)
                if len(tiff.pages) != 1 or len(tiff.series) != 1:
                    raise MicroscopyImportError(tr(_FILE_LAYOUT))
                page = tiff.pages[0]
                series = tiff.series[0]
                orientation = page.tags.get('Orientation')
                if (series.axes != 'YX' or page.axes != 'YX' or page.samplesperpixel != 1
                        or page.subifds or len(series.levels) != 1
                        or orientation is not None and orientation.value != 1):
                    raise MicroscopyImportError(tr(_FILE_LAYOUT))
                if series.shape != shape or page.shape != shape:
                    height, width = shape
                    raise MicroscopyImportError(tr(_REGION_SHAPE, width=width, height=height))
                integer = series.dtype.kind in ('u', 'i') and series.dtype.itemsize in (1, 2, 4)
                if not integer and not (allow_one_bit and series.dtype.kind == 'b' and page.bitspersample == 1):
                    raise MicroscopyImportError(tr(_LABEL_TYPE))
                labels = series.asarray()
            stream.seek(0)
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024**2), b''):
                digest.update(block)
        if file_revision(path) != before:
            raise MicroscopyImportError(tr(_FILE_CHANGED))
    except MicroscopyImportError:
        raise
    except (tifffile.TiffFileError, OSError, ValueError, IndexError, KeyError, RuntimeError,
            struct.error) as error:
        raise MicroscopyImportError(tr(_FILE_READ)) from error
    return labels, digest.hexdigest()


def import_microscopy_instances(session, path) -> int:
    """Import one exact mask per positive ID and return the number imported."""
    reason = _unavailable_reason(session)
    if reason:
        raise MicroscopyImportError(tr(reason))
    path = filesystem_path(path)
    labels, digest = _read_instance_map(path, session.image.shape)
    if labels.dtype.kind == 'i' and labels.min() < 0:
        raise MicroscopyImportError(tr(_LABEL_TYPE))
    if np.any((labels != 0) & ~session.valid):
        raise MicroscopyImportError(tr(_INVALID_PIXELS))

    ids = np.unique(labels)
    ids = ids[ids != 0]
    if not ids.size:
        raise MicroscopyImportError(tr(_NO_INSTANCES))
    # AnnotationSession stores dense boolean masks and packs them for undo.
    maximum = min(_MAX_INSTANCES, ANNOTATION_DEFAULTS['max_undo_bytes'] // labels.size)
    if ids.size > maximum:
        raise MicroscopyImportError(tr(_TOO_MANY, maximum=maximum))

    source = dict(origin='microscopy_instance_map', mask_tiff_name=path.name, mask_tiff_sha256=digest)
    objects = session.import_microscopy_objects(
        (labels == ident, dict(source, source_instance_id=int(ident))) for ident in ids)
    return len(objects)
