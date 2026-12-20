"""Bounded OME-XML reader for the ImageDescription of an open TIFF."""
import os
from pathlib import Path, PureWindowsPath
from xml.etree.ElementTree import TreeBuilder
from xml.parsers import expat

from tifffile import TiffFileError

from src.desktop.i18n import register_translations, tr


MAX_XML_BYTES = 16 * 1024**2
MAX_DEPTH = 64
MAX_ELEMENTS = 200_000
MAX_ATTRIBUTES = 1_000_000
MAX_NAME_BYTES = 64 * 1024**2
MAX_NAMESPACE_BYTES = 1024
_INVALID = 'Invalid or unsupported OME-XML. Export the image again without a DTD or large embedded annotations.'
_COMPANION = 'A linked OME plane is missing or unsupported. Export the complete image as a single TIFF.'
_SERIES = 'The OME series is incomplete or inconsistent. Export a TIFF with all declared planes.'
register_translations({
    _INVALID: 'Некорректный или неподдерживаемый OME-XML. Экспортируйте изображение заново без DTD и крупных встроенных аннотаций.',
    _COMPANION: 'Связанная плоскость OME отсутствует или не поддерживается. Экспортируйте всё изображение в один TIFF.',
    _SERIES: 'Серия OME неполна или противоречит метаданным. Экспортируйте TIFF со всеми указанными плоскостями.',
}, hebrew={
    _INVALID: 'נתוני OME-XML פגומים או לא נתמכים. ייצאו שוב את התמונה ללא DTD וללא הערות מוטמעות גדולות.',
    _COMPANION: 'מישור OME מקושר חסר או לא נתמך. ייצאו את התמונה המלאה לקובץ TIFF יחיד.',
    _SERIES: 'סדרת OME אינה מלאה או אינה תואמת למטא־נתונים. ייצאו קובץ TIFF עם כל המישורים המוצהרים.',
})


def _reject(*args):
    raise ValueError(tr(_INVALID))


def _qualified(name):
    """Convert Expat's URI}local to the expanded name expected by ElementTree."""
    return '{' + name if '}' in name else name


def _namespace(prefix, uri):
    # Bound each URI before Expat expands it into individual attribute names.
    if uri and len(uri.encode('utf8')) > MAX_NAMESPACE_BYTES:
        _reject()


def _check_references(tif, root, allow_companions):
    """Match tifffile's UUID and self-reference rules before it opens another file."""
    current = root.get('UUID')
    verified = set()
    # The TIFF reader tests suffixes, including names with a namespace.
    for data in root.iter():
        if not data.tag.endswith('TiffData'):
            continue
        for entry in data:
            if not entry.tag.endswith('UUID'):
                continue
            filename = entry.get('FileName', '')
            if not entry.text:
                raise ValueError(tr(_COMPANION))
            if current is None and filename.lower() == tif.filename.lower():
                current = entry.text
            if entry.text == current or (entry.text in verified and not filename):
                continue
            if (not allow_companions or not filename or PureWindowsPath(filename).anchor
                    or ':' in filename):
                raise ValueError(tr(_COMPANION))
            try:
                folder = Path(tif.filehandle.dirname).resolve(strict=True)
                if not Path(os.path.abspath(folder / filename)).is_relative_to(folder):
                    raise ValueError(tr(_COMPANION))
                path = (folder / filename).resolve(strict=True)
            except (OSError, RuntimeError) as error:
                raise ValueError(tr(_COMPANION)) from error
            if not path.is_relative_to(folder) or not path.is_file():
                raise ValueError(tr(_COMPANION))
            verified.add(entry.text)


def read_ome(tif, *, allow_companions=False):
    """Validate before tifffile accesses series, which itself parses the XML.

    Disable DTDs at the parser event boundary, before any declaration can be
    expanded. Built-in escapes and character references remain available.
    Limit expanded names separately because a namespace URI can be reused.
    """
    xml = tif.ome_metadata
    if not xml:
        return None
    if not isinstance(xml, (str, bytes)) or len(xml) > MAX_XML_BYTES:
        _reject()
    tree = TreeBuilder()
    depth = elements = attributes = name_bytes = 0

    def start(name, attrs):
        nonlocal depth, elements, attributes, name_bytes
        depth += 1
        elements += 1
        attributes += len(attrs)
        name_bytes += len(name.encode('utf8')) + sum(len(k.encode('utf8')) for k in attrs)
        if (depth > MAX_DEPTH or elements > MAX_ELEMENTS or attributes > MAX_ATTRIBUTES
                or name_bytes > MAX_NAME_BYTES):
            _reject()
        tree.start(_qualified(name), {_qualified(k): v for k, v in attrs.items()})

    def end(name):
        nonlocal depth
        depth -= 1
        tree.end(_qualified(name))

    parser = expat.ParserCreate(namespace_separator='}')
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _reject
    parser.EntityDeclHandler = _reject
    parser.ExternalEntityRefHandler = _reject
    parser.StartNamespaceDeclHandler = _namespace
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = tree.data
    try:
        if isinstance(xml, str) and len(xml.encode('utf8')) > MAX_XML_BYTES:
            _reject()
        parser.Parse(xml, True)
    except (expat.ExpatError, LookupError, UnicodeError) as error:
        raise ValueError(tr(_INVALID)) from error
    root = tree.close()
    _check_references(tif, root, allow_companions)
    return root


def _single_local_plane(tif, root, pixels, series):
    """Recognize an unambiguous local page with OME metadata but no IFD mapping."""
    if (series.kind != 'generic' or series.axes not in ('YX', 'YXS', 'SYX')
            or len(tif.pages) != 1 or len(series) != 1 or root.find('.//{*}TiffData') is not None):
        return False
    page = series[0]
    if (page is None or page.parent is not tif or page.index != 0
            or page.shape != series.shape or pixels.get('Type') != series.dtype.name):
        return False
    # Some instruments write one nominal Channel for RGB. The actual samples
    # in the single TIFF page must account for every declared channel.
    try:
        grid = tuple(int(pixels.attrib['Size' + axis]) for axis in 'XYZCT')
    except (KeyError, ValueError):
        return False
    return grid == (page.imagewidth, page.imagelength, 1, page.samplesperpixel, 1)


def checked_series(tif, root):
    """Reject ambiguous fallback and zero-filled holes, including single-file OME."""
    if root is None:
        return tif.series
    try:
        series = tif.series
    except (OSError, ValueError, TiffFileError, IndexError, KeyError) as error:
        raise ValueError(tr(_SERIES)) from error
    # A missing page can become None even without UUID links. With all pages
    # missing, the reader may skip that series altogether or fall back to TIFF.
    pixels = root.findall('./{*}Image/{*}Pixels')
    if not series or len(pixels) != len(series):
        raise ValueError(tr(_SERIES))
    if len(series) == 1 and _single_local_plane(tif, root, pixels[0], series[0]):
        return series
    if any(s.kind != 'ome' or any(p is None for p in s) for s in series):
        raise ValueError(tr(_SERIES))
    if len(series) == 1:
        declared = pixels[0].get('Type')
        if declared in ('uint8', 'uint16') and series[0].dtype.name != declared:
            raise ValueError(tr(_SERIES))
    return series
