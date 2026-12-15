"""Source identity and scale metadata for measurement rows. Areas stay in their own grid."""
from math import isfinite
from pathlib import Path

from src.desktop.i18n import register_translations, tr
from src.tile_scale import scale_metadata


_INVALID = 'Cannot verify the image name or scale of tile {tile}. Check the dataset and its manifest.'
register_translations({
    _INVALID: 'Не удалось проверить имя изображения или масштаб тайла {tile}. Проверьте набор и его манифест.',
}, hebrew={
    _INVALID: 'לא ניתן לאמת את שם התמונה או את קנה המידה של האריח {tile}. בדקו את מערך הנתונים ואת קובץ המניפסט שלו.',
})


def measurement_metadata(image_name, tile_name, record):
    """Derive row metadata from one validated transform, never from a parent CSV row."""
    if (not isinstance(image_name, str) or not image_name.strip()
            or not isinstance(tile_name, str) or not tile_name.strip()):
        raise ValueError(tr(_INVALID, tile=tile_name))
    if record is None:
        # Only the explicit legacy extractor path may pass None.
        return dict(Large_Image=image_name, Tile_Name=tile_name,
                    Measurement_Space='tile_pixels', Source_Pixels_Per_Output_Pixel=1.0)
    try:
        transform = record['transform']
        height, width = transform['native_crop_shape']
        output, _ = transform['output_shape']
        factor = transform['source_pixels_per_output_pixel']
        if (Path(record['filename']).stem != tile_name or record.get('excluded')
                or any(type(n) is not int or n <= 0 for n in (height, width, output))
                or type(factor) not in (float, int) or not isfinite(factor) or factor <= 0
                or transform != scale_metadata(height, width, output)):
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise ValueError(tr(_INVALID, tile=tile_name)) from error
    return dict(Large_Image=image_name, Tile_Name=tile_name,
                Measurement_Space='source_pixels', Source_Pixels_Per_Output_Pixel=factor)


def native_contexts(image_name, records, tile_names):
    """Require one active v3 record for every requested tile, including retained rows."""
    remaining = set(tile_names)
    contexts = {}
    for record in records:
        tile = Path(record['filename']).stem
        if tile in contexts:
            raise ValueError(tr(_INVALID, tile=tile))
        if tile in remaining:
            contexts[tile] = measurement_metadata(image_name, tile, record)
            remaining.remove(tile)
    if remaining:
        raise ValueError(tr(_INVALID, tile=next(iter(remaining))))
    return contexts


def child_rows(rows, contexts):
    """Repair prior missing names and stale factors only in the new immutable version."""
    result = []
    for row in rows:
        tile = row['Tile_Name']
        context = contexts[tile]
        if (row.get('Measurement_Space') != context['Measurement_Space']
                or row.get('Large_Image') not in ('', context['Large_Image'])):
            raise ValueError(tr(_INVALID, tile=tile))
        result.append(dict(row, **context))
    return result
