"""Read one TIFF series by native page. No pipeline imports or display conversions."""

from dataclasses import dataclass, replace
import hashlib
import math
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled
from src.stack_settings import STACK_DEFAULTS as D
from src.tiff_calibration import read_calibration
from .file_revision import file_revision


PROJECTIONS = ('max', 'mean', 'sum', 'median')
SECTIONS = ('xz', 'yz')
PROFILES = ('profile_z', 'profile_t')
METHODS = ('plane', *PROJECTIONS, *SECTIONS, *PROFILES)
BUDGET = D['memory_mib'] * 1024 ** 2


class StackError(ValueError):
    """Stable codes translated by the viewer."""


@dataclass(frozen=True)
class Series:
    path: Path
    revision: tuple
    index: int
    axes: str
    shape: tuple
    dtype: str
    metadata: dict
    error: str = ''

    def size(self, axis):
        if axis == 'C' and 'S' in self.axes:
            axis = 'S'
        return self.shape[self.axes.index(axis)] if axis in self.axes else 1


@dataclass(frozen=True)
class Selection:
    method: str = D['method']
    c: int = 0
    z: int = 0
    t: int = 0
    first: int = 0
    last: int | None = None
    x: int = 0
    y: int = 0
    width: int = D['roi_size']
    height: int = D['roi_size']


@dataclass(frozen=True)
class Result:
    series: Series
    selection: Selection
    axes: str
    indices: range
    values: np.ndarray


def check_cancelled(cancelled):
    if cancelled and cancelled():
        raise PipelineCancelled()


def sha256(path, cancelled=None):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 ** 2), b''):
            check_cancelled(cancelled)
            digest.update(block)
    return digest.hexdigest()


def _revision(path, cancelled):
    revision = file_revision(path)
    # A filesystem without a change-time token cannot prove identity by stat alone.
    return revision if revision[-1] else (*revision, sha256(path, cancelled))


def check_source(series, cancelled):
    check_cancelled(cancelled)
    if _revision(series.path, cancelled) != series.revision:
        raise StackError('changed')


def _ome_images(tif):
    if not tif.ome_metadata:
        return []
    try:
        root = ElementTree.fromstring(tif.ome_metadata)
    except ElementTree.ParseError as exc:
        raise StackError('metadata') from exc
    if (not root.tag.startswith(('{http://www.openmicroscopy.org/Schemas/OME/',
                                 '{https://www.openmicroscopy.org/Schemas/OME/'))
            or any(item.text != root.get('UUID') for item in root.findall('.//{*}TiffData/{*}UUID'))):
        raise StackError('metadata')
    images = root.findall('./{*}Image/{*}Pixels')
    if not images or len(images) != len(tif.series):
        raise StackError('metadata')
    return images


def _metadata(tif, ome, series):
    """Keep declared physical units separate from grid indices, including unequal X/Y."""
    if ome:
        attrs = ome[series.index].attrib
        try:
            if any(int(attrs['Size' + a]) != series.size(a) for a in 'XYZCT'):
                raise StackError('metadata')
            if attrs['Type'] != {'float32': 'float'}.get(series.dtype, series.dtype):
                raise StackError('metadata')
            result = {'source': 'OME', 'DimensionOrder': attrs['DimensionOrder']}
            for field in ('PhysicalSizeX', 'PhysicalSizeY', 'PhysicalSizeZ', 'TimeIncrement'):
                if field in attrs:
                    value = float(attrs[field])
                    if not math.isfinite(value) or value <= 0:
                        raise StackError('metadata')
                    result[field] = value
                    result[field + 'Unit'] = attrs.get(field + 'Unit', 's' if field == 'TimeIncrement' else 'µm')
            return result
        except (KeyError, ValueError) as exc:
            raise StackError('metadata') from exc
    if tif.imagej_metadata and len(tif.series) == 1:
        data = tif.imagej_metadata
        return dict(source='ImageJ', calibration=read_calibration(tif),
                    **{k: str(data[k]) for k in ('spacing', 'unit', 'finterval', 'tunit') if k in data})
    return {}


def _page_axes(series):
    axes = series.axes
    if (len(axes) != len(set(axes)) or len(axes) != len(series.shape)
            or set(axes).difference('TZCSYX') or ('S' in axes and 'C' in axes)
            or not axes.endswith(('YX', 'YXS')) or ('S' in axes and not axes.endswith(('SYX', 'YXS')))
            or any(not 0 < n <= 2**31 - 1 for n in series.shape)):
        raise StackError('axes')
    return axes[-3:] if 'S' in axes else 'YX'


def inspect_stack(path, *, cancelled=None):
    """Describe independently selectable series. Never follow external OME references."""
    path = Path(path).resolve(strict=True)
    revision = _revision(path, cancelled)
    found = []
    with tifffile.TiffFile(path, _multifile=False) as tif:
        ome = _ome_images(tif)
        for index, source in enumerate(tif.series):
            check_cancelled(cancelled)
            series = Series(path, revision, index, source.axes, tuple(map(int, source.shape)),
                            np.dtype(source.dtype).name, {})
            try:
                inner = _page_axes(series)
                if series.dtype not in ('uint8', 'uint16', 'uint32', 'int8', 'int16', 'int32', 'float32'):
                    raise StackError('dtype')
                if math.prod(series.shape[:-len(inner)]) != len(source.pages):
                    raise StackError('layout')
                metadata = _metadata(tif, ome, series)
            except StackError as exc:
                found.append(replace(series, error=str(exc)))
            else:
                found.append(replace(series, metadata=metadata))
    if not found:
        raise StackError('layout')
    check_source(found[0], cancelled)
    return found


def _plane(tif, series, c, z, t, budget):
    inner = _page_axes(series)
    index = 0
    for axis, size in zip(series.axes[:-len(inner)], series.shape):
        index = index * size + {'C': c, 'Z': z, 'T': t}[axis]
    page = tif.series[series.index].pages[index]
    if page is None or page.parent is not tif:
        raise StackError('layout')
    # Re-read the actual IFD when tifffile uses a shared keyframe. A virtual
    # frame has its own data offset but reuses its keyframe's tags.
    header = page.keyframe if page.is_virtual else page.aspage()
    orientation = header.tags.get('Orientation')
    if (header.axes != inner or header.shape != series.shape[-len(inner):]
            or header.dtype != np.dtype(series.dtype) or orientation and orientation.value != 1
            or header.photometric not in (tifffile.PHOTOMETRIC.MINISBLACK, tifffile.PHOTOMETRIC.RGB)):
        raise StackError('layout')
    if header.is_tiled:
        tile_bytes = header.tilelength * header.tilewidth * header.samplesperpixel * header.dtype.itemsize
        if 3 * tile_bytes > budget:
            raise StackError('memory')
    if sum(page.databytecounts) > budget or any(not n for n in page.databytecounts):
        raise StackError('memory')
    pixels = (page if page.is_virtual else header).asarray(maxworkers=1, buffersize=1024**2)
    if pixels.shape != header.shape or pixels.dtype != header.dtype:
        raise StackError('layout')
    if inner == 'YXS':
        pixels = pixels[:, :, c]
    elif inner == 'SYX':
        pixels = pixels[c]
    if pixels.dtype.kind == 'f' and not np.isfinite(pixels).all():
        raise StackError('nonfinite')
    return pixels


def _range(series, s):
    if s.method not in METHODS:
        raise StackError('selection')
    for name in 'cztxy':
        value = getattr(s, name)
        if type(value) is not int or not 0 <= value < series.size(name.upper()):
            raise StackError('selection')
    if (type(s.width) is not int or type(s.height) is not int
            or not 1 <= s.width <= series.size('X') - s.x
            or not 1 <= s.height <= series.size('Y') - s.y):
        raise StackError('selection')
    if s.method == 'plane':
        return range(s.z, s.z + 1)
    size = series.size('T' if s.method == 'profile_t' else 'Z')
    last = size - 1 if s.last is None else s.last
    if type(s.first) is not int or type(last) is not int or not 0 <= s.first <= last < size:
        raise StackError('range')
    count = last - s.first + 1
    if s.method in PROFILES and count > D['max_profile_samples']:
        raise StackError('profile_limit')
    return range(s.first, last + 1)


def _output(series, method, n, budget):
    """Bound decoded page, scratch space, returned data and median workspace."""
    height, width = series.size('Y'), series.size('X')
    dtype = np.dtype(series.dtype)
    scale = series.size('S')
    page_bytes = height * width * scale * dtype.itemsize
    axes, shape, out = 'YX', (height, width), dtype
    if method in PROFILES:
        axes, shape, out = method[-1].upper(), (n,), np.dtype('float64')
    elif method in SECTIONS:
        axes = 'Z' + method[0].upper()
        shape = (n, series.size(axes[1]))
    elif method in ('mean', 'median') or method == 'sum' and dtype.kind == 'f':
        out = np.dtype('float64')
    elif method == 'sum':
        # Up to 2**31-1 pages of 32-bit integer input fit either wide accumulator.
        out = np.dtype('uint64' if dtype.kind == 'u' else 'int64')
    scratch = page_bytes * n if method == 'median' else 0
    remaining = budget - scratch - math.prod(shape) * out.itemsize
    if 4 * page_bytes > remaining:
        raise StackError('memory')
    return axes, np.empty(shape, dtype=out), remaining - 3 * page_bytes


def read_stack(series, selection=Selection(), *, cancelled=None, progress=None, max_bytes=BUDGET):
    """Read pages in file axis order and compute native results on an inclusive range."""
    if series.error:
        raise StackError(series.error)
    check_source(series, cancelled)
    s = selection
    indices = _range(series, s)
    axes, values, budget = _output(series, s.method, len(indices), min(max_bytes, BUDGET))
    if s.method == 'median':
        # Last axis permits in-place partition without another full stack copy.
        stack = np.empty((*values.shape, len(indices)), dtype=series.dtype)
    with tifffile.TiffFile(series.path, _multifile=False) as tif:
        source = tif.series[series.index]
        if (source.axes != series.axes or source.shape != series.shape
                or np.dtype(source.dtype).name != series.dtype):
            raise StackError('changed')
        for i, index in enumerate(indices):
            check_cancelled(cancelled)
            z, t = (s.z, index) if s.method == 'profile_t' else (index, s.t)
            plane = _plane(tif, series, s.c, z, t, budget)
            if s.method in PROFILES:
                values[i] = plane[s.y:s.y+s.height, s.x:s.x+s.width].mean(dtype=np.float64)
            elif s.method == 'xz':
                values[i] = plane[s.y, :]
            elif s.method == 'yz':
                values[i] = plane[:, s.x]
            elif s.method == 'median':
                stack[:, :, i] = plane
            elif i == 0:
                values[:] = plane
            elif s.method == 'max':
                np.maximum(values, plane, out=values)
            else:
                np.add(values, plane, out=values)
            del plane
            if progress:
                progress(i + 1, len(indices))
    check_source(series, cancelled)
    if s.method == 'mean':
        values /= len(indices)
    elif s.method == 'median':
        # Reduce into float64. Float32 medians can overflow when averaging two maxima.
        mid = len(indices) // 2
        low = (len(indices) - 1) // 2
        stack.partition((low, mid), axis=-1)
        values[:] = stack[:, :, low]
        if low != mid:
            values += stack[:, :, mid]
            values /= 2
    check_cancelled(cancelled)
    values.flags.writeable = False
    return Result(series, s, axes, indices, values)
