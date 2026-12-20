"""Exact partition geometry shared by slicing and overview reconstruction."""
import json
import os
import re
import struct
import tempfile
from pathlib import Path
import cv2
import numpy as np
from src.desktop.i18n import register_translations, tr
from src.desktop.storage_names import filesystem_path


_MISSING_FOLDER = 'Dataset folder is missing. Restore the complete dataset to {path}.'
_MISSING_COORDS = 'Tile coordinates are missing. Expected {path}. Restore the complete dataset folder.'
_MULTIPLE_COORDS = 'Found {count} tile coordinate files in {path} ({names}). Restore the folder from a copy with one matching manifest.'
_OVERLAP = 'Overlapping valid masks at tile {tile}. Restore the original tile coordinates and masks.'
_GAP = 'Valid masks leave uncovered source pixels.'
_BAD_MASK = 'Unreadable or nonbinary valid mask: {path}'
_BAD_COUNT = 'The number of owned pixels differs from valid_pixels for {path}.'
_BAD_IMAGE = 'Unreadable native or model image, or nonzero pixels outside ownership: {path}'
_BAD_RENDER = 'Model does not match native transform: {path}'

register_translations({
    _OVERLAP: 'Маски принадлежности пересекаются на тайле {tile}. Восстановите исходные координаты и маски тайлов.',
    _GAP: 'Часть пикселей исходника не принадлежит ни одному тайлу.',
    _BAD_MASK: 'Маска принадлежности недоступна или не является двоичной. Файл {path}',
    _BAD_COUNT: 'Число пикселей маски {path} не совпадает с valid_pixels.',
    _BAD_IMAGE: 'Не удалось прочитать native или модельное изображение, либо за пределами маски есть ненулевые пиксели. Файл {path}',
    _BAD_RENDER: 'Модельное изображение не соответствует преобразованию native-тайла. Файл {path}',
    _MISSING_FOLDER: 'Папка набора отсутствует. Восстановите полный набор по адресу {path}.',
    _MISSING_COORDS: 'Отсутствует файл координат тайлов. Ожидаемый путь: {path}. Восстановите папку набора целиком.',
    _MULTIPLE_COORDS: 'В {path} найдено несколько файлов координат тайлов ({count}): {names}. Восстановите папку из копии с одним манифестом этого набора.',
}, hebrew={
    _OVERLAP: 'יש חפיפה בין מסכות השיוך באריח {tile}. שחזרו את הקואורדינטות והמסכות המקוריות.',
    _GAP: 'חלק מהפיקסלים במקור אינם משויכים לאף אריח.',
    _BAD_MASK: 'מסכת השיוך אינה קריאה או אינה בינרית. קובץ {path}',
    _BAD_COUNT: 'מספר הפיקסלים במסכה {path} אינו תואם לערך valid_pixels.',
    _BAD_IMAGE: 'לא ניתן לקרוא את תמונת המקור או המודל, או שיש ערכים שאינם אפס מחוץ למסכה. קובץ {path}',
    _BAD_RENDER: 'תמונת המודל אינה תואמת להתמרה של האריח המקורי. קובץ {path}',
    _MISSING_FOLDER: 'תיקיית המערך חסרה. שחזרו את המערך המלא אל {path}.',
    _MISSING_COORDS: 'קובץ קואורדינטות האריחים חסר. הנתיב הצפוי הוא {path}. שחזרו את תיקיית המערך בשלמותה.',
    _MULTIPLE_COORDS: 'נמצאו {count} קובצי קואורדינטות אריחים בתיקייה {path} ({names}). שחזרו את התיקייה מעותק עם קובץ קואורדינטות יחיד המתאים למערך.',
})


def read_tile_image(path, flags):
    """Keep Windows filenames out of OpenCV's narrow-character file API."""
    if os.name != 'nt' and str(path).isascii():
        return cv2.imread(str(path), flags)
    try:
        data = np.frombuffer(filesystem_path(path).read_bytes(), np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def checked_imwrite(path, image):
    """Raise on an unsuccessful OpenCV write so the caller can abort publication."""
    if os.name == 'nt' or not str(path).isascii():
        ok, data = cv2.imencode(Path(path).suffix, image)
        if ok:
            filesystem_path(path).write_bytes(memoryview(data))
            return
    elif cv2.imwrite(str(path), image):
        return
    raise IOError("Could not write image: {}".format(path))


def connected_components_striped(mask, labels, stripe_height=256):
    """Label the mask in stripes and return [x1, y1, x2, y2, area] per component.

    Label 0 is background. Label storage may be disk-backed, with OpenCV only
    holding the active stripe and the union table kept across stripes.
    """
    h, w = mask.shape
    parent = [0]
    boxes = [[0, 0, 0, 0, 0]]

    def find(a):
        # Path compression keeps repeated root lookups inexpensive.
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for y in range(0, h, stripe_height):
        block = np.ascontiguousarray(mask[y:min(y + stripe_height, h)] > 0, dtype=np.uint8)
        n, local, stats, _ = cv2.connectedComponentsWithStats(block, connectivity=8)
        # Give each stripe disjoint label IDs before merging across its boundary.
        offset = len(parent) - 1
        for k in range(1, n):
            x, yy, ww, hh, area = [int(v) for v in stats[k]]
            parent.append(offset + k)
            boxes.append([x, y + yy, x + ww, y + yy + hh, area])
        local[local > 0] += offset
        if y:
            # Vertical and both diagonal contacts are required for 8-connectivity.
            previous = labels[y - 1]
            current = local[0]
            for delta in (-1, 0, 1):
                a = previous[max(0, delta):min(w, w + delta)]
                b = current[max(0, -delta):min(w, w - delta)]
                valid = (a > 0) & (b > 0)
                if not valid.any():
                    continue
                for aa, bb in np.unique(np.stack((a[valid], b[valid]), axis=1), axis=0):
                    ra, rb = find(int(aa)), find(int(bb))
                    if ra != rb:
                        parent[rb] = ra
        labels[y:y + len(local)] = local
    # Compact union roots and aggregate half-open boxes plus pixel counts.
    roots = np.array([find(k) for k in range(len(parent))], dtype=np.int32)
    _, remap = np.unique(roots, return_inverse=True)
    remap = remap.astype(np.int32)
    count = int(remap.max()) + 1
    combined = np.zeros((count, 5), dtype=np.int64)
    combined[:, :2] = [w, h]
    for k in range(1, len(boxes)):
        j = remap[k]
        b = boxes[k]
        combined[j, :2] = np.minimum(combined[j, :2], b[:2])
        combined[j, 2:4] = np.maximum(combined[j, 2:4], b[2:4])
        combined[j, 4] += b[4]
    for y in range(0, h, stripe_height):
        labels[y:y + stripe_height] = remap[labels[y:y + stripe_height]]
    return combined


def ownership_boundary(owners):
    """One-pixel boundary on the lower/right side of each ownership transition."""
    edges = np.zeros(owners.shape, dtype=bool)
    edges[:, 1:] |= (owners[:, 1:] != owners[:, :-1]) & ((owners[:, 1:] > 0) | (owners[:, :-1] > 0))
    edges[1:, :] |= (owners[1:, :] != owners[:-1, :]) & ((owners[1:, :] > 0) | (owners[:-1, :] > 0))
    return edges


def render_overview(raw, owners, records, target_dim):
    """Render source intensities with boundaries from the final ownership map."""
    h, w = owners.shape
    scale = min(1.0, float(target_dim) / max(h, w))
    size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    canvas = cv2.resize(raw, size, interpolation=cv2.INTER_AREA)
    if canvas.dtype == np.uint16:
        # The annotation palette and display decoder use RGB8. Keep the saved
        # native tiles untouched and convert the resized display copy only.
        canvas = (canvas >> 8).astype(np.uint8)
    if canvas.ndim == 2:
        canvas = cv2.cvtColor(canvas, cv2.COLOR_GRAY2BGR)
    # OpenCV does not resize int32 labels. Exact nearest-neighbour index lookup
    # also avoids conversion to float, which would lose sufficiently large IDs.
    ys = np.minimum((np.arange(size[1]) / scale).astype(int), h - 1)
    xs = np.minimum((np.arange(size[0]) / scale).astype(int), w - 1)
    small = owners[np.ix_(ys, xs)]
    canvas[ownership_boundary(small)] = (0, 220, 220)
    for rec in records:
        x1, y1 = max(0, int(rec['x1'] * scale)), max(0, int(rec['y1'] * scale))
        x2, y2 = min(size[0], int(np.ceil(rec['x2'] * scale))), min(size[1], int(np.ceil(rec['y2'] * scale)))
        local = (small[y1:y2, x1:x2] == rec['id']).astype(np.uint8)
        if local.size == 0 or not local.any():
            continue
        dist = cv2.distanceTransform(cv2.copyMakeBorder(local, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 3)[1:-1, 1:-1]
        yy, xx = np.unravel_index(np.argmax(dist), dist.shape)
        text = '#{:04d}'.format(rec['id'])
        lines = [text,'EXCLUDED'] if rec.get('excluded') else [text]
        font_scale = max(0.35, min(0.8, size[0] / 7000.0))
        sizes = [cv2.getTextSize(line,cv2.FONT_HERSHEY_SIMPLEX,font_scale,1)[0] for line in lines]
        tw = max(s[0] for s in sizes); th = max(s[1] for s in sizes)
        total_height = len(lines)*(th+4)-4
        # Omit labels in slivers instead of placing them in a neighbouring tile.
        tx, top = x1 + xx - tw // 2, y1 + yy - total_height // 2
        if tx >= 0 and top >= 0 and tx+tw < size[0] and top+total_height < size[1] and np.all(small[top:top+total_height+1,tx:tx+tw+1] == rec['id']):
            color = (0,180,255) if rec.get('excluded') else (0,255,0)
            for i,line in enumerate(lines):
                at = (x1+xx-sizes[i][0]//2,top+th+i*(th+4))
                cv2.putText(canvas,line,at,cv2.FONT_HERSHEY_SIMPLEX,font_scale,(0,0,0),3,cv2.LINE_AA)
                cv2.putText(canvas,line,at,cv2.FONT_HERSHEY_SIMPLEX,font_scale,color,1,cv2.LINE_AA)
    return canvas


def read_manifest(path):
    """Load an exact-ownership v2 or v3 manifest."""
    with open(str(path), encoding='utf-8') as handle:
        manifest = json.load(handle)
    if not isinstance(manifest, dict) or manifest.get('schema_version') not in (2,3):
        raise ValueError('Exact reconstruction requires a v2/v3 manifest and valid masks. Re-slice the legacy dataset.')
    return manifest


def dataset_path(base_dir, relative_path):
    """Resolve an artifact path without permitting escape from its dataset."""
    base = Path(base_dir).resolve()
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ValueError('Dataset artifact path must be a nonempty relative path')
    normalized = relative_path.replace('\\', '/')
    if normalized.startswith('/') or ':' in normalized or any(p in ('', '.', '..') for p in normalized.split('/')):
        raise ValueError('Unsafe dataset artifact path: {}'.format(relative_path))
    path = (base / normalized).resolve()
    if base not in path.parents:
        raise ValueError('Dataset artifact path escapes its directory: {}'.format(relative_path))
    return path


def png_shape(path):
    """Read the PNG dimensions without decoding a potentially enormous crop."""
    file = filesystem_path(path)
    if not file.is_file():
        raise ValueError('Missing PNG: {}'.format(path))
    with file.open('rb') as handle:
        header = handle.read(24)
    if len(header) != 24 or header[:8] != b'\x89PNG\r\n\x1a\n' or header[12:16] != b'IHDR':
        raise ValueError('Invalid PNG header: {}'.format(path))
    width, height = struct.unpack('>II', header[16:24])
    if not width or not height:
        raise ValueError('Invalid PNG dimensions: {}'.format(path))
    return height, width


def find_dataset_manifest(base_dir):
    """Select the unique coordinate manifest for a prepared dataset."""
    base = Path(base_dir).resolve()
    if not base.is_dir():
        raise ValueError(tr(_MISSING_FOLDER, path=base))
    overview = dataset_path(base, 'overview')
    pattern = '*_tiles_coords.json'
    try:
        candidates = sorted(path for path in overview.iterdir() if path.match(pattern) and path.is_file())
    except (FileNotFoundError, NotADirectoryError):
        candidates = []
    if not candidates:
        raise ValueError(tr(_MISSING_COORDS, path=overview / pattern))
    if len(candidates) > 1:
        names = ', '.join(path.name for path in candidates[:3])
        if len(candidates) > 3:
            names += ', …'
        raise ValueError(tr(_MULTIPLE_COORDS, count=len(candidates), path=overview, names=names))
    return dataset_path(base, candidates[0].relative_to(base).as_posix())


def validate_first_revision(base_dir, *, manifest=None):
    """Check the full partition before trusting an unsealed v3 input.

    Modern preparations have a separate revision file. The caller must still
    verify its digest before copying or measuring a sealed dataset.
    """
    from src.desktop.dataset_identity import REVISION_FILE
    unsealed = not dataset_path(base_dir, REVISION_FILE).is_file()
    return validate_dataset(base_dir, manifest, require_v3=True, check_pixels=unsealed)


def validate_dataset(base_dir, manifest=None, require_v3=True, check_pixels=False):
    """Validate a saved dataset, including excluded models; never mutate it.

    The default validates file headers and metadata. ``check_pixels`` also
    decodes every image and verifies exact coverage and model rendering.
    """
    from src.tile_scale import scale_metadata, fixed_canvas
    base = Path(base_dir).resolve()
    if manifest is None:
        manifest = read_manifest(find_dataset_manifest(base))
    elif not base.is_dir():
        raise ValueError(tr(_MISSING_FOLDER, path=base))
    supported = (3,) if require_v3 else (2, 3)
    if not isinstance(manifest, dict) or manifest.get('schema_version') not in supported:
        raise ValueError('Dataset requires a {} manifest'.format('v3' if require_v3 else 'v2/v3'))
    version = manifest['schema_version']
    source_name = manifest.get('source_name')
    if source_name is not None and (not isinstance(source_name,str) or not re.fullmatch(r'[^/\\:]+',source_name) or source_name in ('.','..')):
        raise ValueError('Invalid manifest source_name')
    shape = manifest.get('image_shape')
    integer = lambda value: isinstance(value, int) and not isinstance(value, bool)
    if not isinstance(shape, list) or len(shape) != 2 or any(not integer(v) or v <= 0 for v in shape):
        raise ValueError('Manifest image_shape must contain two positive integers')
    h, w = shape
    records = manifest.get('tiles')
    if not isinstance(records, list) or not records:
        raise ValueError('Manifest must contain tile records')
    ids, filenames = set(), set()
    for rec in records:
        if not isinstance(rec, dict):
            raise ValueError('Invalid tile record')
        ident = rec.get('id')
        if not integer(ident) or ident <= 0 or ident in ids:
            raise ValueError('Tile IDs must be unique positive integers')
        ids.add(ident)
        coords = [rec.get(k) for k in ('x1', 'y1', 'x2', 'y2')]
        if any(not integer(v) for v in coords):
            raise ValueError('Tile {} has invalid coordinates'.format(ident))
        x1, y1, x2, y2 = coords
        if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
            raise ValueError('Tile {} coordinates lie outside source'.format(ident))
        # Boxes use half-open source coordinates; model sizes can differ.
        crop_shape = (y2-y1, x2-x1)
        filename = rec.get('filename')
        model = dataset_path(base, filename)
        match = re.fullmatch(r'[^/\\]+_tile_(\d+)\.png', filename)
        if not match or int(match.group(1)) != ident or filename in filenames:
            raise ValueError('Tile filename must contain its unique ID: {}'.format(filename))
        filenames.add(filename)
        excluded = dataset_path(base, 'excluded_tiles/' + filename)
        if model.is_file() and excluded.is_file():
            raise ValueError('Tile exists in both active and excluded folders: {}'.format(filename))
        model = model if model.is_file() else excluded
        model_shape = png_shape(model)
        valid = dataset_path(base, rec.get('valid_mask'))
        if png_shape(valid) != crop_shape:
            raise ValueError('Valid mask shape differs from crop: {}'.format(valid))
        count = rec.get('valid_pixels')
        if not integer(count) or not 0 < count <= crop_shape[0]*crop_shape[1]:
            raise ValueError('Invalid valid_pixels for tile {}'.format(ident))
        if version == 3:
            native = dataset_path(base, rec.get('native_filename'))
            if png_shape(native) != crop_shape:
                raise ValueError('Native image shape differs from crop: {}'.format(native))
            transform = rec.get('transform')
            if not isinstance(transform, dict):
                raise ValueError('Missing transform for tile {}'.format(ident))
            target = transform.get('output_shape')
            if not isinstance(target, list) or len(target) != 2 or any(not integer(v) or v <= 0 for v in target) or target[0] != target[1]:
                raise ValueError('Invalid model canvas for tile {}'.format(ident))
            if model_shape != tuple(target) or rec.get('canvas_shape') != target:
                raise ValueError('Model canvas shape mismatch: {}'.format(model))
            expected = scale_metadata(*crop_shape, target[0])
            for key, value in expected.items():
                if isinstance(value, float):
                    actual = transform.get(key)
                    if not isinstance(actual, (int, float)) or not np.isfinite(actual) or not np.isclose(actual, value, rtol=1e-12):
                        raise ValueError('Invalid {} for tile {}'.format(key, ident))
                elif transform.get(key) != value:
                    raise ValueError('Invalid {} for tile {}'.format(key, ident))
        elif model_shape[0] < crop_shape[0] or model_shape[1] < crop_shape[1]:
            raise ValueError('Legacy model smaller than crop: {}'.format(model))
        if rec.get('coverage_mask'):
            coverage = dataset_path(base, rec['coverage_mask'])
            if png_shape(coverage) != model_shape:
                raise ValueError('Coverage shape differs from model: {}'.format(coverage))
    if sum(rec['valid_pixels'] for rec in records) != h*w:
        raise ValueError('Manifest valid_pixels do not sum to source area')
    if check_pixels:
        # Occupancy needs one byte per source pixel. The mapped plane avoids
        # another large in-memory array while checking disjoint, full coverage.
        with tempfile.TemporaryDirectory(prefix='fiber_validation_') as tmp:
            owners = np.memmap(Path(tmp)/'coverage.dat', dtype=np.uint8, mode='w+', shape=(h,w))
            try:
                owners[:] = 0
                for rec in records:
                    x1, y1, x2, y2 = [rec[k] for k in ('x1','y1','x2','y2')]
                    mask = read_tile_image(dataset_path(base, rec['valid_mask']), cv2.IMREAD_UNCHANGED)
                    if mask is None or mask.ndim != 2 or np.any((mask != 0) & (mask != 255)):
                        raise ValueError(tr(_BAD_MASK, path=rec['valid_mask']))
                    valid = mask > 0
                    if int(valid.sum()) != rec['valid_pixels']:
                        raise ValueError(tr(_BAD_COUNT, path=rec['valid_mask']))
                    view = owners[y1:y2, x1:x2]
                    if np.any(view[valid]):
                        del view
                        raise ValueError(tr(_OVERLAP, tile=rec['id']))
                    view[valid] = 1
                    del view
                    if version == 3:
                        native = read_tile_image(dataset_path(base, rec['native_filename']), cv2.IMREAD_UNCHANGED)
                        model_path = dataset_path(base, rec['filename'])
                        if not model_path.is_file():
                            model_path = dataset_path(base, 'excluded_tiles/'+rec['filename'])
                        model = read_tile_image(model_path, cv2.IMREAD_UNCHANGED)
                        if native is None or model is None or np.any(native[~valid]):
                            raise ValueError(tr(_BAD_IMAGE, path=rec['filename']))
                        if not np.array_equal(fixed_canvas(native, rec['transform']), model):
                            raise ValueError(tr(_BAD_RENDER, path=rec['filename']))
                        del native, model
                    del mask, valid
                for y in range(0,h,256):
                    if np.any(owners[y:y+256] != 1):
                        raise ValueError(tr(_GAP))
            finally:
                owners.flush()
                owners._mmap.close()
    return manifest


def restore_ownership(base_dir, manifest, owners, active_ids=None):
    """Restore ownership by tile ID from native masks, leaving omitted IDs as 0."""
    base = Path(base_dir).resolve()
    owners[:] = 0
    for rec in manifest['tiles']:
        if active_ids is not None and rec['id'] not in active_ids:
            continue
        path = (base / rec['valid_mask']).resolve()
        if base not in path.parents:
            raise ValueError('Mask path must stay inside the dataset')
        mask = read_tile_image(path, cv2.IMREAD_GRAYSCALE)
        x1, y1, x2, y2 = [rec[k] for k in ('x1', 'y1', 'x2', 'y2')]
        if not (0 <= x1 < x2 <= owners.shape[1] and 0 <= y1 < y2 <= owners.shape[0]):
            raise ValueError('Invalid tile coordinates')
        if mask is None or mask.shape != (y2 - y1, x2 - x1):
            raise ValueError('Missing or incorrectly sized valid mask: {}'.format(path))
        view = owners[y1:y2, x1:x2]
        valid = mask > 0
        if np.any(view[valid]):
            raise ValueError(tr(_OVERLAP, tile=rec['id']))
        view[valid] = rec['id']
