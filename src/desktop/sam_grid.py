"""Display a prepared tile, run SAM and return proposals in native coordinates."""
from copy import deepcopy

import numpy as np

from src.default_settings import ANNOTATION_DEFAULTS
from src.tile_scale import fixed_canvas, scale_metadata
from .i18n import register_translations, tr
from .sam_backend import SamRequest, SamResult, array_hash


_GRID = 'model_tile_YX'
_FULL_TILE = 'Open a full v3 tile with its original scale metadata to use the model grid.'
_SIZE = 'The SAM model grid is limited to 4 MP and the native tile to 4096 pixels per side.'
_DISPLAY_SIZE = 'The annotation canvas and native tile are limited to 4096 pixels per side.'
_PROMPT = 'Place SAM prompts inside the tile and positive points on valid, unignored pixels.'
_RESULT = 'The SAM response does not match the model grid.'

register_translations({
    _FULL_TILE: 'Для сетки модели откройте тайл v3 целиком с исходными данными о масштабе.',
    _SIZE: 'Сетка модели SAM ограничена 4 Мп, а сторона исходного тайла — 4096 пикселями.',
    _DISPLAY_SIZE: 'Сторона холста разметки и исходного тайла ограничена 4096 пикселями.',
    _PROMPT: 'Ставьте подсказки SAM внутри тайла, а положительные точки на действительных пикселях вне игнорируемых областей.',
    _RESULT: 'Ответ SAM не соответствует сетке модели.',
}, hebrew={
    _FULL_TILE: 'כדי להשתמש ברשת המודל, יש לפתוח אריח v3 שלם עם נתוני קנה המידה המקוריים.',
    _SIZE: 'רשת המודל של SAM מוגבלת ל־4 מגה פיקסל ואורך כל צלע באריח המקורי מוגבל ל־4096 פיקסלים.',
    _DISPLAY_SIZE: 'אורך כל צלע במשטח הסימון ובאריח המקורי מוגבל ל־4096 פיקסלים.',
    _PROMPT: 'יש למקם את הנחיות SAM בתוך האריח ואת הנקודות החיוביות על פיקסלים תקינים מחוץ לאזורי ההתעלמות.',
    _RESULT: 'התשובה של SAM אינה מתאימה לרשת המודל.',
})


def model_side(session, *, for_display=False) -> int:
    """Validate the saved v3 transform without allocating a canvas or reading a PNG."""
    context = getattr(session, 'context', None)
    image = getattr(session, 'image', None)
    if (not isinstance(context, dict) or not isinstance(context.get('target'), dict)
            or context['target'].get('kind') != 'tile' or not isinstance(image, np.ndarray)
            or image.ndim != 2 or not image.size or image.dtype not in (np.uint8, np.uint16)):
        raise ValueError(tr(_FULL_TILE))
    h, w = image.shape
    transform = context.get('transform')
    output = transform.get('output_shape') if isinstance(transform, dict) else None
    if (context.get('local_bounds') != [0, 0, w, h] or not isinstance(output, list)
            or len(output) != 2 or type(output[0]) is not int or output[0] <= 0):
        raise ValueError(tr(_FULL_TILE))
    side = output[0]
    if max(h, w, side) > ANNOTATION_DEFAULTS['max_region_side']:
        raise ValueError(tr(_DISPLAY_SIZE))
    if not for_display and side * side > ANNOTATION_DEFAULTS['max_sam_pixels']:
        raise ValueError(tr(_SIZE))
    # JSON permits 5.0 where OpenCV requires an integer, despite 5.0 == 5.
    dimensions = ('native_crop_shape', 'padded_native_shape', 'output_shape', 'padding_native_ltrb')
    if (transform != scale_metadata(h, w, side)
            or any(type(value) is not int for field in dimensions for value in transform[field])):
        raise ValueError(tr(_FULL_TILE))
    return side


def _canvas(image, domain, transform):
    pixels = image.copy()
    pixels[~domain] = 0
    if transform['downsampling_is_lossless']:
        # Padding alone preserves the exact domain without a float coverage image.
        return fixed_canvas(pixels, transform), fixed_canvas(domain.astype(np.uint8), transform).view(bool)
    # Keep even very small islands: uint8 coverage can round a fraction to zero.
    coverage = fixed_canvas(domain.astype(np.float32), transform, mask=True) > 0
    return fixed_canvas(pixels, transform), coverage


class SamGrid:
    """One full tile, shared by preview and SAM. All draft arrays stay native."""

    def __init__(self, session, *, for_display=False):
        side = model_side(session, for_display=for_display)
        self._context = deepcopy(session.context)
        self._fingerprint = session.image_fingerprint
        self._transform = self._context['transform']
        self.scale = self._transform['output_pixels_per_source_pixel']
        self.image, self.valid = _canvas(session.image, session.valid, self._transform)
        self.image.flags.writeable = self.valid.flags.writeable = False
        self._submitted_domain = None
        # Same half-open cell convention as yolo_polygons._indexed_crop.
        padded = self._transform['padded_native_shape'][0]
        i = np.arange(max(session.image.shape), dtype=np.int64)
        self._indices = ((2*i + 1) * side) // (2*padded)

    def _check_session(self, session):
        if getattr(session, 'image_fingerprint', None) != self._fingerprint or session.context != self._context:
            raise ValueError(tr(_FULL_TILE))

    def request(self, session, points, box, mode, parameters) -> SamRequest:
        """Map native pixel indices and half-open box edges into the SAM input."""
        self._check_session(session)
        if self.image.size > ANNOTATION_DEFAULTS['max_sam_pixels']:
            raise ValueError(tr(_SIZE))
        h, w = session.image.shape
        domain = session.valid & ~session.ignore
        model_points = []
        if not isinstance(points, (list, tuple)):
            raise ValueError(tr(_PROMPT))
        for point in points:
            if (not isinstance(point, (list, tuple)) or len(point) != 3
                    or any(type(value) is not int for value in point)):
                raise ValueError(tr(_PROMPT))
            x, y, label = point
            if not (0 <= x < w and 0 <= y < h and label in (0, 1)) or (label and not domain[y, x]):
                raise ValueError(tr(_PROMPT))
            model_points.append((int(self._indices[x]), int(self._indices[y]), label))
        model_box = None
        if box is not None:
            if (not isinstance(box, (list, tuple)) or len(box) != 4
                    or any(type(value) not in (int, float) for value in box)
                    or not (0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h)):
                raise ValueError(tr(_PROMPT))
            padded = self._transform['padded_native_shape'][0]
            model_box = [edge * self.image.shape[0] / padded for edge in box]
        image, valid = self.image, self.valid
        if session.ignore.any():
            image, valid = _canvas(session.image, domain, self._transform)
        # Different native domains can collapse onto identical image and coverage arrays.
        context = dict(deepcopy(self._context), sam_input_grid=_GRID, native_image_fingerprint=self._fingerprint,
                       native_domain_sha256=array_hash(domain))
        self._submitted_domain = domain
        return SamRequest(image, valid, context, model_points, model_box, mode, deepcopy(parameters))

    def restore(self, result, session) -> SamResult:
        """Sample the worker masks at native pixel centres before clipping to exact ownership."""
        self._check_session(session)
        raw = result.raw_masks
        count = len(result.masks)
        if (len(result.scores) != count or raw is not None and len(raw) != count
                or any(not isinstance(mask, np.ndarray) or mask.shape != self.image.shape or mask.dtype != bool
                       for masks in (result.masks, raw or ()) for mask in masks)):
            raise ValueError(tr(_RESULT))
        # Late results are archived against the domain recorded at submission.
        domain = self._submitted_domain
        if domain is None:
            domain = session.valid & ~session.ignore
        h, w = domain.shape
        sample = np.ix_(self._indices[:h], self._indices[:w])
        limit = max(1, ANNOTATION_DEFAULTS['max_proposal_pixels'] // domain.size)
        masks, clipped = [], 0
        originals = [] if raw is not None else None
        for model_mask in (raw if raw is not None else result.masks)[:limit]:
            projected = model_mask[sample]
            visible = projected & domain
            clipped += int(np.count_nonzero(projected) - np.count_nonzero(visible))
            masks.append(visible)
            if originals is not None:
                originals.append(projected)

        metadata = deepcopy(result.provenance)
        # The worker echoes model coordinates. Keep native prompt fields from the editor.
        for field in ('points', 'box'):
            if field in metadata:
                metadata['model_' + field] = metadata.pop(field)
        prior = metadata.get('clipped_invalid_pixels', 0)
        # Legacy visible-only responses have no recoverable pre-clip model samples.
        # Their model count must remain visible to the feedback history (p0_domain).
        use_model_count = raw is None and prior > 0
        metadata.update(sam_input_grid=_GRID, sam_grid_transform=deepcopy(self._transform),
                        native_image_fingerprint=self._fingerprint, native_domain_sha256=array_hash(domain),
                        mask_grid='native_region_YX', mask_projection='sample_at_native_pixel_centers',
                        mask_domain='native_before_validity' if raw is not None else 'visible_only',
                        model_clipped_invalid_pixels=prior, clipped_invalid_pixels=prior if use_model_count else clipped,
                        clipped_invalid_grid=_GRID if use_model_count else 'native_region_YX',
                        omitted_proposals=metadata.get('omitted_proposals', 0) + count - len(masks), reviewed=False)
        return SamResult(result.key, masks, result.scores[:limit], metadata, originals)
