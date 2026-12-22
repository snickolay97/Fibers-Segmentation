"""Source image inspection and explicit selection of spatial, channel and plane axes."""
from pathlib import Path
import numpy as np
import tifffile

from src.ome_metadata import checked_series, read_ome


STILL_FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.bmp': 'BMP', '.webp': 'WEBP'}
SOURCE_SUFFIXES = ('.tif', '.tiff', *STILL_FORMATS)
REGION_DECODE_BYTES = 64 * 1024**2
_DISPLAY_BAND_BYTES = 8_000_000


def _still_layout(source):
    """Read one image header in stored pixel coordinates, ignoring print DPI."""
    from PIL import Image

    fmt = STILL_FORMATS[source.suffix.lower()]
    with source.open('rb') as stream, Image.open(stream, formats=[fmt]) as image:
        if getattr(image, 'n_frames', 1) != 1:
            raise ValueError('Expected a single still image')
        # Pillow exposes 16-bit RGB PNG as RGB (8-bit). The PNG IHDR
        # bit depth is authoritative even for interleaved color samples.
        if fmt == 'PNG':
            stream.seek(24)
            if stream.read(1) == b'\x10':
                color_type = stream.read(1)[0]
                count = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
                shape = (image.height, image.width)
                return (shape if count == 1 else (*shape, count)), np.dtype('uint16')
        mode = _still_mode(image)
        shape = (image.height, image.width)
        return (shape if mode == 'L' else (*shape, len(mode))), np.dtype('uint8')


def _still_mode(image):
    if image.mode in ('1', 'L'):
        return 'L'
    if image.mode == 'LA':
        return 'LA'
    return 'RGBA' if 'A' in image.mode or 'transparency' in image.info else 'RGB'


def _read_still(info):
    """Decode one still without rotating, rescaling or compositing its channels."""
    from PIL import Image

    path = Path(info['path'])
    if info['dtype'] == 'uint16':
        import cv2
        pixels = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if pixels is None:
            raise ValueError('Cannot decode PNG')
        if pixels.ndim == 3:
            if info['channels'] == 2:  # OpenCV expands gray + alpha into BGRA.
                pixels = pixels[:, :, ::3]
            else:
                code = cv2.COLOR_BGRA2RGBA if pixels.shape[2] == 4 else cv2.COLOR_BGR2RGB
                pixels = cv2.cvtColor(pixels, code)
    else:
        with Image.open(path, formats=[info['still_format']]) as image:
            mode = _still_mode(image)
            pixels = np.asarray(image if mode == image.mode else image.convert(mode))
    if list(pixels.shape) != info['shape'] or pixels.dtype != np.dtype(info['dtype']):
        raise ValueError('Image does not match its header')
    return pixels


def _layout(shape, axes):
    """Identify explicit TIFF axes and reject ambiguous non-singleton dimensions."""
    axes = str(axes).upper()
    if len(shape) != len(axes) or axes.count('Y') != 1 or axes.count('X') != 1:
        raise ValueError('TIFF must identify exactly one X and Y spatial axis')
    # S is a pixel-sample axis (such as RGB); C is an explicit channel axis.
    channel_axes = [i for i, axis in enumerate(axes) if axis in 'SC']
    plane_axes = [i for i, axis in enumerate(axes) if axis in 'ZIT']
    if len(channel_axes) > 1 or len(plane_axes) > 1:
        raise ValueError('Ambiguous TIFF: select a file with one channel axis and at most one Z/I/T plane axis')
    unknown = [axis for axis, size in zip(axes, shape) if axis not in 'XYSCZIT' and size > 1]
    if unknown:
        raise ValueError('Ambiguous TIFF axes: ' + axes + '. Export with explicit spatial/channel/plane axes.')
    if any(axes.count(axis) > 1 for axis in axes):
        raise ValueError('Duplicate TIFF axes are not supported: ' + axes)
    return channel_axes, plane_axes


def inspect_tiff(path):
    """Read layout and calibration metadata without decoding the source pixels."""
    source = Path(path).resolve()
    still_format = STILL_FORMATS.get(source.suffix.lower())
    synthetic = False
    if still_format:
        shape, dtype = _still_layout(source)
        axes = 'YX' if len(shape) == 2 else 'YXS'
        calibration = dict(status='missing', pixel_size_um=None, x_um=None, y_um=None, source=None)
    else:
        with tifffile.TiffFile(source) as tif:
            ome_root = read_ome(tif, allow_companions=True)
            if len(checked_series(tif, ome_root)) != 1:
                raise ValueError('TIFF contains multiple image series; export the intended series separately')
            series = tif.series[0]
            shape, axes, dtype = tuple(series.shape), series.axes, np.dtype(series.dtype)
            if tif.is_shaped:
                synthetic = any(isinstance(entry, dict) and entry.get('solodata_synthetic') is True
                                for entry in tif.shaped_metadata or ())
            from src.tiff_calibration import read_calibration
            calibration = read_calibration(tif, ome_root=ome_root)
    channels, planes = _layout(shape, axes)
    if dtype not in (np.dtype('uint8'), np.dtype('uint16')):
        raise ValueError('Supported TIFF data types are uint8 and uint16; found ' + str(dtype))
    info = dict(name=source.name, path=str(source), shape=list(shape), axes=axes,
                dtype=str(dtype), width=int(shape[axes.index('X')]),
                height=int(shape[axes.index('Y')]),
                channels=int(shape[channels[0]]) if channels else 1,
                plane_count=int(shape[planes[0]]) if planes else 1,
                plane_axis=axes[planes[0]] if planes else None,
                calibration=calibration)
    if still_format:
        info['still_format'] = still_format
    if synthetic:
        info['solodata_synthetic'] = True
    return info


def _select(path, channel=0, plane=0, *, max_decode_bytes=None):
    """Return a Y/X view and the backing array that owns its storage."""
    info = inspect_tiff(path)
    _validate_selection(info, channel, plane)
    image = open_tiff_array(info, max_decode_bytes=max_decode_bytes)
    return tiff_plane(image, info, channel, plane), image


def _validate_selection(info, channel, plane):
    for name, value, limit in (('Channel', channel, info['channels']), ('Plane', plane, info['plane_count'])):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or not 0 <= value < limit:
            raise ValueError(f'{name} index is outside this TIFF')


def _read_lzw_plane(tif, series, info):
    """Decode a plain grayscale plane without changing native values or coordinates."""
    shape, dtype = tuple(info['shape']), np.dtype(info['dtype'])
    if (info['axes'] != 'YX' or series.axes != 'YX' or series.shape != shape
            or series.dtype != dtype or dtype not in (np.dtype('uint8'), np.dtype('uint16'))
            or len(tif.series) != 1 or len(tif.pages) != 1 or len(series.pages) != 1):
        return None

    page = tif.pages[0]
    # OME metadata can reference the pixel-bearing page in a different file.
    if (series.pages[0] is not page or page.compression != tifffile.COMPRESSION.LZW or page.subifds
            or page.photometric != tifffile.PHOTOMETRIC.MINISBLACK or page.samplesperpixel != 1
            or page.shape != shape or page.dtype != dtype or page.bitspersample != dtype.itemsize * 8):
        return None

    from PIL import ExifTags, Image

    # Pillow can reorient a TIFF on load. Use the same file handle for both
    # readers and require top-left orientation before decoding any pixels.
    with Image.open(tif.filehandle, formats=('TIFF',)) as image:
        if (image.n_frames != 1 or image.size != shape[::-1]
                or image.getexif().get(ExifTags.Base.Orientation, 1) != 1):
            return None
        pixels = np.asarray(image)
    if pixels.shape != shape or pixels.dtype.newbyteorder('=') != dtype:
        return None
    return pixels.astype(dtype, copy=False)


def open_tiff_array(info, *, max_decode_bytes=None):
    if info.get('still_format'):
        from math import prod
        if max_decode_bytes is not None and prod(info['shape']) * np.dtype(info['dtype']).itemsize > max_decode_bytes:
            raise BufferError('Image exceeds the full decode limit')
        return _read_still(info)
    # Map the validated handle directly. tifffile.memmap(path) would reopen the
    # path and parse another ImageDescription before we could inspect it.
    with tifffile.TiffFile(info['path']) as tif:
        root = read_ome(tif, allow_companions=True)
        series = checked_series(tif, root)[0]
        external = series.is_multifile or series.keyframe.parent is not tif
        if series.dataoffset is not None and not external:
            dtype = series.dtype.newbyteorder(tif.byteorder)
            try:
                return tif.filehandle.memmap_array(dtype, series.shape, series.dataoffset, mode='r')
            except (ValueError, OSError):
                # A non-mappable file still permits a bounded full decode.
                pass
        if max_decode_bytes is not None and series.nbytes > max_decode_bytes:
            raise BufferError('TIFF cannot be mapped without decoding the entire series')
        try:
            if external:
                # An offset into a companion can point into the main file's
                # XML. Explicit pages force decoding from their owning files.
                handle = series.keyframe.parent.filehandle
                reopen = not series.is_multifile and handle.closed
                if reopen:
                    handle.open()
                try:
                    return series.asarray(key=slice(None)).reshape(series.shape)
                finally:
                    if reopen:
                        handle.close()
            return series.asarray()
        except ValueError as exc:
            if str(exc) != f"{tifffile.COMPRESSION.LZW!r} requires the 'imagecodecs' package":
                raise
            pixels = _read_lzw_plane(tif, series, info)
            if pixels is None:
                raise
            return pixels


def tiff_plane(image, info, channel, plane):
    """Select a YX channel/plane from an already opened backing array."""
    _validate_selection(info, channel, plane)
    selection = []
    remaining = []
    for axis in info['axes']:
        if axis in 'XY':
            selection.append(slice(None)); remaining.append(axis)
        elif axis in 'SC':
            selection.append(channel)
        elif axis in 'ZIT':
            selection.append(plane)
        else:
            selection.append(0)
    raw = image[tuple(selection)]
    # Downstream image operations always index rows before columns.
    if remaining == ['X', 'Y']:
        raw = raw.T
    return raw


def _close_mapping(image):
    if isinstance(image, np.memmap):
        image._mmap.close()


def _processing_uint8(raw):
    """Keep uint8 values and take the high byte of each uint16 pixel."""
    return raw if raw.dtype == np.uint8 else (raw >> 8).astype(np.uint8)


def load_tiff_channel(path, channel=0, plane=0):
    """Return native 2D pixels and their uint8 processing representation.

    Both outputs share storage for uint8 sources. The uint16 source copy retains
    every original bit, and its processing representation is a separate array.
    """
    view, owner = _select(path, channel, plane)
    try:
        # Public callers receive ordinary arrays with no live TIFF file handle.
        # Only the selected plane/channel is copied from a mapped stack.
        native_dtype = np.uint8 if view.dtype.itemsize == 1 else np.uint16
        raw = np.array(view, dtype=native_dtype, copy=True, order='C')
        return raw, _processing_uint8(raw)
    finally:
        _close_mapping(owner)


def preview_tiff(path, channel=0, plane=0, max_size=1200, crop=False):
    """Read a bounded display preview, either a central crop or a strided view."""
    if not isinstance(max_size, int) or max_size <= 0:
        raise ValueError('max_size must be a positive integer')
    raw, owner = _select(path, channel, plane)
    try:
        h, w = raw.shape
        if crop:
            y, x = max(0, (h-max_size)//2), max(0, (w-max_size)//2)
            selected = raw[y:y+max_size, x:x+max_size]
        else:
            # Sample before conversion to avoid a full native uint8 allocation.
            step = max(1, int(np.ceil(max(h, w)/max_size)))
            selected = raw[::step, ::step]
        return np.array(_processing_uint8(selected), copy=True, order='C')
    finally:
        _close_mapping(owner)


def read_tiff_view(path, channel, plane, size, center=None, *, preserve_uint16=False):
    """Read a bounded overview or a native-pixel crop for interactive viewing."""
    raw, owner = _select(path, channel, plane, max_decode_bytes=64 * 1024**2)
    try:
        h, w = raw.shape
        if center is None:
            step = (max(h, w) + size - 1) // size
            pixels, location = raw[::step, ::step], (w, h)
        else:
            step = 1
            x = max(0, min(center[0] - size // 2, w - size))
            y = max(0, min(center[1] - size // 2, h - size))
            pixels, location = raw[y:y + size, x:x + size], (x, y)
        if preserve_uint16 and raw.dtype.kind == 'u' and raw.dtype.itemsize == 2:
            return np.array(pixels, dtype=np.uint16, order='C', copy=True), location, step
        return np.array(_processing_uint8(pixels), order='C', copy=True), location, step
    finally:
        _close_mapping(owner)


def fit_image_size(width, height, maximum):
    """Limit the long side without upscaling the image."""
    factor = min(1, maximum / max(width, height))
    return max(1, round(width * factor)), max(1, round(height * factor))


def _area_overview(raw, size, dtype):
    """Average overlapping source cells on one grid, rounding only the final result."""
    height, width = raw.shape
    dw, dh = size
    pixels = np.empty((dh, dw), dtype=dtype)
    # Scale edges to integer units. An input cell spans dw by dh, an output
    # cell spans width by height. All bands use these same global boundaries.
    left, cut = np.divmod(np.arange(dw, dtype=np.int64) * width, dw)
    # Bound the working arrays, including conversion of interleaved or
    # non-native samples and the split column contributions, to a row band.
    rows = max(1, _DISPLAY_BAND_BYTES // (8 * (width + 3 * dw)))
    total = np.zeros(dw, np.float64)
    for top in range(0, height, rows):
        bottom = min(top + rows, height)
        source = raw[top:bottom]
        # Initially assign each split column to the right-hand cell, then
        # move the fraction before its left edge back to the preceding cell.
        band = np.add.reduceat(source, left, axis=1, dtype=np.float64)
        band *= dw
        if width % dw:
            shared = source[:, left] * cut
            band -= shared
            band[:, :-1] += shared[:, 1:]
            del shared

        # Carry a partially accumulated output row across band boundaries.
        start = top * dh
        while start < bottom * dh:
            out = start // height
            stop = min((out + 1) * height, bottom * dh)
            first, skip = divmod(start, dh)
            last, tail = divmod(stop, dh)
            total += band[first - top:last - top].sum(axis=0) * dh
            if skip:
                total -= band[first - top] * skip
            if tail:
                total += band[last - top] * tail
            if stop == (out + 1) * height:
                pixels[out] = np.rint(total / (height * width))
                total.fill(0)
            start = stop
        del band
    return pixels


def _display_pixels(raw, size, *, binary=False):
    """Render one rectangle, keeping the native dtype and the mask values."""
    height, width = raw.shape
    dw, dh = size
    if not (1 <= dw <= width and 1 <= dh <= height):
        raise ValueError('TIFF display size must fit the source rectangle')
    dtype = np.dtype('uint8') if raw.dtype.itemsize == 1 else np.dtype('uint16')
    if size == (width, height):
        return np.array(raw, dtype=dtype, order='C', copy=True)
    if binary:
        x = np.arange(dw, dtype=np.int64) * width // dw
        y = np.arange(dh, dtype=np.int64) * height // dh
        return np.asarray(raw[np.ix_(y, x)], dtype=dtype, order='C')

    return _area_overview(raw, size, dtype)


def read_tiff_overview(path, channel, plane, maximum):
    """Area-resample the selected plane at native bit depth for display."""
    raw, owner = _select(path, channel, plane, max_decode_bytes=64 * 1024**2)
    try:
        height, width = raw.shape
        return _display_pixels(raw, fit_image_size(width, height, maximum)), (width, height)
    finally:
        _close_mapping(owner)


def read_tiff_region(path, channel, plane, bounds, *, size=None, binary=False):
    """Read native pixels, or render the requested rectangle on a smaller grid."""
    raw, owner = _select(path, channel, plane, max_decode_bytes=REGION_DECODE_BYTES)
    try:
        height, width = raw.shape
        x0, y0, x1, y1 = bounds
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError('TIFF region is outside the source image')
        return _display_pixels(raw[y0:y1, x0:x1], size or (x1 - x0, y1 - y0), binary=binary)
    finally:
        _close_mapping(owner)
