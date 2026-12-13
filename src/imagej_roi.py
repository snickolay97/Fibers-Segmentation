"""Bounded ImageJ 1.x ROI geometry exchange without image or file extraction.

Layout: imagej/ImageJ a376e43, ij/io/RoiDecoder.java and RoiEncoder.java.
Only geometry, name and position travel between applications. Point and line
coordinates address pixel centres. Area coordinates address pixel boundaries.
The caller must independently verify source identity, size and plane binding.
"""
import io
import math
from pathlib import Path, PureWindowsPath
import stat
import struct
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

from .roi_geometry import MAX_VERTICES, is_simple_polygon


_TYPES = {0: 'polygon', 1: 'rectangle', 3: 'line', 10: 'point'}
_CODES = {kind: number for number, kind in _TYPES.items()}
_SUBPIXEL = 128
_POSITION = ('c', 'z', 't', 'legacy')
_MAX_ROI = 512 * 1024
_MAX_ZIP = 16 * 1024 * 1024
_MAX_ENTRIES = 2048
_MAX_POINTS = 100_000


def _position(values):
    if not isinstance(values, dict) or set(values).difference(_POSITION):
        raise ValueError('Invalid ImageJ position')
    pos = {key: values.get(key, 0) for key in _POSITION}
    if any(type(n) is not int or not 0 <= n <= 0x7fffffff for n in pos.values()):
        raise ValueError('Invalid ImageJ position')
    # Roi.setPosition(c,z,t) clears the linear stack index.
    if pos['legacy'] and any(pos[key] for key in 'czt'):
        raise ValueError('Conflicting C/Z/T and linear stack positions')
    return pos


def _name(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 1024
            or any(ord(ch) < 32 for ch in value)):
        raise ValueError('Invalid ROI name')
    return value


def _coordinate(value, area):
    if type(value) not in (int, float) or not 0 <= value <= 2**24:
        raise ValueError('Invalid or out-of-range ROI coordinate')
    if area and value != int(value):
        raise ValueError('Area coordinates must be integers')
    if value != struct.unpack('>f', struct.pack('>f', value))[0]:
        raise ValueError('Coordinate requires rounding to ImageJ float32')
    return int(value) if value == int(value) else value


def _geometry(kind, points):
    if not isinstance(kind, str) or kind not in _CODES:
        raise ValueError('Unsupported ROI type')
    if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= MAX_VERTICES:
        raise ValueError('Invalid ROI vertex count')
    if kind != 'polygon' and len(points) != (1 if kind == 'point' else 2):
        raise ValueError('Unexpected number of vertices for ' + kind)
    result = []
    for pair in points:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError('Expected an XY pair')
        result.append([_coordinate(v, kind in ('rectangle', 'polygon')) for v in pair])
    if kind == 'rectangle' and any(a >= b for a, b in zip(*result)):
        raise ValueError('Rectangle needs ordered, distinct corners')
    if kind == 'line' and result[0] == result[1]:
        raise ValueError('Zero-length line')
    if kind == 'polygon' and not is_simple_polygon(result):
        raise ValueError('Polygon must be simple and non-degenerate')
    return result


def _short(value):
    # RoiDecoder.getShort treats signed values below -5000 as unsigned.
    return value if value < 65536 - 5000 else value - 65536


def _decode(data, fallback):
    if len(data) < 64 or data[:4] != b'Iout':
        raise ValueError('Invalid ImageJ ROI header')
    version, code, top, left, bottom, right, count = struct.unpack_from('>HBx5H', data, 4)
    if not 200 <= version <= 229:
        raise ValueError(f'Unsupported ImageJ ROI version {version}')
    kind = _TYPES.get(code)
    if kind is None:
        raise ValueError(f'Unsupported ImageJ ROI type {code}')
    subtype, options = struct.unpack_from('>HH', data, 48)
    if subtype or options & 1 or any(data[36:40]):
        raise ValueError('Unsupported ROI subtype, spline or composite')
    if kind == 'rectangle' and any(data[54:56]):
        raise ValueError('Rounded rectangles are unsupported')
    floating = bool(options & _SUBPIXEL)
    if floating and version < (223 if kind == 'rectangle' else 222):
        raise ValueError('Invalid subpixel ROI version')
    legacy, header2 = struct.unpack_from('>ii', data, 56)
    end = 64
    if kind in ('point', 'polygon'):
        if count == 0:
            count = struct.unpack_from('>i', data, 18)[0]
        if kind == 'point' and count != 1:
            raise ValueError('Only single-point ROIs are supported')
        if not 1 <= count <= MAX_VERTICES:
            raise ValueError('Invalid ROI vertex count')
        end += (12 if floating else 4) * count
        if end > len(data):
            raise ValueError('Truncated ROI vertices')
        if floating:
            # Absolute X array then Y array follow the legacy relative shorts.
            xy = struct.unpack_from(f'>{2*count}f', data, 64 + 4*count)
            points = list(zip(xy[:count], xy[count:]))
        else:
            xy = struct.unpack_from(f'>{2*count}H', data, 64)
            if any(_short(v) < 0 for v in xy):
                raise ValueError('Ambiguous signed ROI vertex')
            points = [(_short(left) + x, _short(top) + y) for x, y in zip(xy[:count], xy[count:])]
    elif kind == 'line':
        x1, y1, x2, y2 = struct.unpack_from('>4f', data, 18)
        points = [(x1, y1), (x2, y2)]
    elif floating:
        x, y, w, h = struct.unpack_from('>4f', data, 18)
        points = [(x, y), (x + w, y + h)]
    else:
        points = [(_short(left), _short(top)), (_short(right), _short(bottom))]

    name, pos = fallback, {'legacy': legacy}
    if header2:
        if header2 < end or header2 + 36 > len(data):
            raise ValueError('Invalid secondary ROI header')
        c, z, t, offset, length = struct.unpack_from('>5i', data, header2 + 4)
        pos.update(c=c, z=z, t=t)
        if length:
            if not 1 <= length <= 2048 or offset < header2 + 36 or offset + length*2 > len(data):
                raise ValueError('Invalid ROI name offset or length')
            name = data[offset:offset+length*2].decode('utf-16-be')
        if kind == 'point' and version >= 227 and header2 + 52 <= len(data):
            counters = struct.unpack_from('>i', data, header2 + 48)[0]
            if counters:
                if counters < header2 + 52 or counters + 4 > len(data):
                    raise ValueError('Invalid point counter offset')
                point = struct.unpack_from('>i', data, counters)[0]
                if point & 255 or point >> 8 != legacy:
                    raise ValueError('Unsupported point category or conflicting slice')
    return dict(kind=kind, points=_geometry(kind, points), name=_name(name), position=_position(pos))


def _encode(roi):
    if not isinstance(roi, dict):
        raise ValueError('Expected an ROI record')
    kind = roi.get('kind')
    points = _geometry(kind, roi.get('points'))
    name = _name(roi.get('name')).encode('utf-16-be')
    pos = _position(roi.get('position', {}))
    xs, ys = zip(*points)
    left, top = math.floor(min(xs)), math.floor(min(ys))
    right, bottom = math.ceil(max(xs)), math.ceil(max(ys))
    if kind in ('point', 'line'):
        right += 1
        bottom += 1
    # Large coordinates wrap the legacy fields. ImageJ then uses float32.
    floating = max(right, bottom) > 60000 or any(isinstance(v, float) for v in (*xs, *ys))
    count = len(points) if kind in ('point', 'polygon') else 0
    header2 = 64 + count * (12 if floating else 4)
    data = bytearray(header2 + 64)
    bounds = [v & 65535 for v in (top, left, bottom, right)]
    struct.pack_into('>4sHBx5H', data, 0, b'Iout', 229, _CODES[kind], *bounds, count)
    if kind == 'line':
        struct.pack_into('>4f', data, 18, *points[0], *points[1])
    elif kind == 'rectangle' and floating:
        struct.pack_into('>4f', data, 18, left, top, right-left, bottom-top)
    elif count:
        relative = [(int(x) - left) & 65535 for x in xs] + [(int(y) - top) & 65535 for y in ys]
        struct.pack_into(f'>{2*count}H', data, 64, *relative)
        if floating:
            struct.pack_into(f'>{2*count}f', data, 64 + 4*count, *xs, *ys)
    if floating:
        struct.pack_into('>H', data, 50, _SUBPIXEL)
    struct.pack_into('>ii', data, 56, pos['legacy'], header2)
    struct.pack_into('>5i', data, header2 + 4, pos['c'], pos['z'], pos['t'], header2 + 64, len(name)//2)
    return data + name


def _archive(path):
    suffix = path.suffix.lower()
    if suffix not in ('.roi', '.zip'):
        raise ValueError('Expected .roi or .zip')
    return suffix == '.zip'


def _member_data(archive, info):
    name = PureWindowsPath(info.filename)
    mode = stat.S_IFMT(info.external_attr >> 16)
    if (name.drive or name.root or '..' in name.parts or ':' in info.filename
            or info.orig_filename != info.filename or mode not in (0, stat.S_IFREG)):
        raise ValueError('Unsafe ZIP member')
    if name.suffix.lower() != '.roi':
        raise ValueError('Not an ROI file')
    if info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
        raise ValueError('Unsupported ZIP encryption or compression')
    if info.file_size > _MAX_ROI:
        raise ValueError('ROI file too large')
    return archive.read(info), name.stem


def read_rois(path):
    """Return (records, reasons). A rejected entry never becomes a partial ROI."""
    path = Path(path)
    archive = _archive(path)
    limit = _MAX_ZIP if archive else _MAX_ROI
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('ROI file or ZIP exceeds size limit')
    if not archive:
        try:
            return [_decode(data, path.stem)], []
        except ValueError as error:
            return [], [str(error)]

    records, reasons = [], []
    points = 0
    try:
        with ZipFile(io.BytesIO(data)) as source:
            entries = source.infolist()
            if len(entries) > _MAX_ENTRIES or sum(e.file_size for e in entries) > _MAX_ZIP:
                raise ValueError('ROI archive exceeds entry or expanded size limit')
            for i, info in enumerate(entries, 1):
                if info.is_dir():
                    continue
                try:
                    raw, stem = _member_data(source, info)
                    record = _decode(raw, stem)
                except (ValueError, BadZipFile, EOFError, NotImplementedError, zlib.error) as error:
                    reasons.append(f'Entry {i}: {error}')
                    continue
                points += len(record['points'])
                if points > _MAX_POINTS:
                    raise ValueError('Too many ROI vertices in archive')
                records.append(record)
    except BadZipFile as error:
        raise ValueError('Damaged ROI archive') from error
    if not records and not reasons:
        reasons.append('Empty ROI archive')
    return records, reasons


def _member_name(name, number, used):
    # RoiManager displays the member stem. The internal name remains exact.
    if (len(name) > 128 or any(ch in name for ch in '<>:"/\\|?*')
            or name.endswith((' ', '.')) or PureWindowsPath(name).is_reserved()):
        name = f'ROI_{number:04d}'
    stem = name
    suffix = 1
    while stem.casefold() in used:
        suffix += 1
        stem = f'{name}_{suffix}'
    used.add(stem.casefold())
    return stem + '.roi'


def write_rois(path, rois):
    """Create a new file. Report skipped records and write nothing if none fit."""
    path = Path(path)
    archive = _archive(path)
    if path.exists():
        raise FileExistsError(path)
    members, reasons, used = [], [], set()
    points = size = 0
    for i, roi in enumerate(rois, 1):
        if not archive and i > 1:
            raise ValueError('A .roi file accepts exactly one ROI')
        if i > _MAX_ENTRIES:
            raise ValueError('Too many ROIs')
        try:
            data = _encode(roi)
        except ValueError as error:
            reasons.append(f'ROI {i}: {error}')
            continue
        points += len(roi['points'])
        size += len(data)
        if points > _MAX_POINTS or size > _MAX_ZIP:
            raise ValueError('ROI collection exceeds size limit')
        members.append((_member_name(roi['name'], i, used), data))
    if not members:
        return reasons or ['Empty ROI collection']
    if archive:
        buffer = io.BytesIO()
        with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as target:
            for filename, data in members:
                target.writestr(filename, data)
        data = buffer.getvalue()
        if len(data) > _MAX_ZIP:
            raise ValueError('ROI archive exceeds size limit')
    else:
        data = members[0][1]
    with path.open('xb') as stream:
        stream.write(data)
    return reasons
