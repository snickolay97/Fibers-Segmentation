"""Measure thresholded object components in the prepared dataset's pixel space."""
import os
import hashlib
import json
import re
import cv2
import numpy as np
import pandas as pd
import warnings
import shutil
import tempfile
from pathlib import Path
from typing import Tuple, List, Optional, Union
from skimage import measure, morphology
import scipy.ndimage as ndi

from src import config
from src.label_profiles import (CHANGED, PROFILE_FILENAME, annotation_snapshot, content_signature,
                                read_annotation, resolve_profile, verify_profile)
from src.measurement_method import LOCAL_OTSU_METHOD
from src.measurement_row import measurement_metadata
from src.desktop.dataset_identity import INVALID_REVISION, dataset_revision, file_sha256, published_revision_matches
from src.desktop.i18n import register_translations, tr
from src.desktop.source_options import imported_options
from src.desktop.storage_names import filesystem_path
from src.object_classes import OBJECT_CLASS_CATALOG
from src.partition_geometry import dataset_path, find_dataset_manifest, png_shape, checked_imwrite
from src.tile_scale import scale_metadata
from src.tile_edits import (EDIT_ARTIFACTS, active_tile_edits, effective_tile_record, tile_artifact_path,
                            tile_edit_signature)
from src.yolo_polygons import iter_polygons, rasterize_polygon, read_yolo_polygons, validate_indices

warnings.filterwarnings("ignore")

_INVALID_OWNERSHIP = 'Invalid native ownership mask for {tile}. Restore the complete tile dataset.'
_INVALID_POLYGON = '{path}, line {line}. {reason}'
_DUPLICATE = ('{file}, lines {first} and {second} (classes {a} and {b}). '
              'The measured masks share all {pixels} pixels. Check the contours before publishing.')
register_translations({
    _INVALID_OWNERSHIP: 'Неверная маска принадлежности пикселей тайла {tile}. Восстановите полный набор тайлов.',
    _DUPLICATE: ('{file}, строки {first} и {second} (классы {a} и {b}). '
                 'После измерения совпали все {pixels} пикселей. Проверьте контуры перед публикацией.'),
}, hebrew={
    _INVALID_OWNERSHIP: 'מסכת שיוך הפיקסלים של האריח {tile} אינה תקינה. שחזרו את מערך האריחים המלא.',
    _DUPLICATE: ('{file}, שורות {first} ו־{second} (מחלקות {a} ו־{b}). '
                 'לאחר המדידה כל {pixels} הפיקסלים זהים. בדקו את קווי המתאר לפני הפרסום.'),
})

CLASS_MAP = {item['id']: item['source_label'] for item in OBJECT_CLASS_CATALOG}
CLASS_MAP[-1] = 'Unknown'
FEATURE_COLUMNS = ['Large_Image', 'Tile_Name', 'Object_ID', 'Class_ID', 'Class_Name',
                   'Measurement_Space', 'Source_Pixels_Per_Output_Pixel', 'Area',
                   'Aspect_Ratio', 'Solidity', 'Euler_Number', 'Endpoints', 'Branch_Points']


def _input_hashes(record, prepared, edits):
    """Resolve the input digests pinned by the preparation and active edit versions."""
    key = str(record['id'])
    original = prepared.get(key)
    edit = edits.get(key)
    if (not original or original['filename'] != record['filename']
            or (edit or {}).get('version') != record.get('edit_reference')):
        raise ValueError(tr(INVALID_REVISION))
    if not edit:
        return original['image_sha256'], original['validity_sha256'], None
    files = edit['sha256']
    return (files[EDIT_ARTIFACTS['native_filename']], files[EDIT_ARTIFACTS['valid_mask']],
            original['validity_sha256'])


def _read_ownership(path, shape, filename, expected_hash):
    """Decode the exact bytes used for provenance without grayscale conversion."""
    data = filesystem_path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_hash:
        raise ValueError(tr(INVALID_REVISION))
    mask = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if mask is None or mask.shape != shape or np.any((mask != 0) & (mask != 255)):
        raise ValueError(tr(_INVALID_OWNERSHIP, tile=filename))
    return mask > 0, digest


def _tile_files(dataset_dir):
    """Enumerate active model tiles; excluded models live in a subdirectory."""
    return sorted(p for p in Path(dataset_dir).glob('*.png')
                  if re.fullmatch(r'.+_tile_\d+\.png', p.name))


def inspect_labels(dataset_dir, labels_dir, polygon_profile=None):
    """Read-only annotation preflight. Empty files differ from missing files."""
    report, _ = _preflight(_tile_files(dataset_dir), Path(labels_dir), polygon_profile)
    return report


def _preflight(images, labels, polygon_profile):
    """Use the same active tile list and coordinate convention as extraction."""
    expected = {p.stem+'.txt' for p in images}
    matched = [labels / name for name in sorted(expected) if (labels / name).is_file()]
    profile = resolve_profile(labels, polygon_profile, matched=matched)
    # Replay the old fill only after validating the continuous geometry for a new run.
    validation_profile = 'pixel_edges' if profile == 'legacy' else profile
    result = dict(tiles=len(images), annotated=0, empty=0, missing=0, errors=[],
                  orphan_names=[], missing_names=[], empty_names=[], annotated_names=[])
    for image in images:
        label = labels/(image.stem+'.txt')
        if not label.is_file():
            result['missing'] += 1
            result['missing_names'].append(label.name)
            continue
        try:
            key = 'empty'
            output_shape = png_shape(image) if profile == 'pixel_indices' else None
            for line, _, points in iter_polygons(label, validation_profile):
                if output_shape is not None:
                    try:
                        validate_indices(points, output_shape)
                    except ValueError as error:
                        raise ValueError(tr(_INVALID_POLYGON, path=label.name, line=line, reason=error)) from error
                key = 'annotated'
            result[key] += 1
            result[key+'_names'].append(label.name)
        except (ValueError, OSError) as error:
            result['errors'].append(dict(file=str(label), error=str(error)))
    if labels.is_dir():
        result['orphan_names'] = sorted(p.name for p in labels.glob('*.txt') if p.name not in expected)
    return result, profile


def _check_unique_component(seen, folder, entry, pixels):
    """Compare staged masks at the same absolute location within this tile.

    Component crops have a fixed border. Only reread a PNG on a hash match
    so a large set of annotations does not keep all native masks in memory.
    """
    key = (tuple(entry['origin_xy']), pixels.shape, hashlib.sha256(pixels).digest())
    for other in seen.get(key, ()):
        data = (folder / other['mask']).read_bytes()
        previous = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if np.array_equal(previous, pixels):
            raise ValueError(tr(_DUPLICATE, file=entry['label_file'], first=other['label_line'],
                                second=entry['label_line'], a=other['label_class_id'],
                                b=entry['label_class_id'], pixels=int(np.count_nonzero(pixels))))
    seen.setdefault(key, []).append(entry)

class TopologicalFeatureExtractor:
    """
    BLOCK 3: Topological Feature Extractor Node.
    Extracts geometric and graph descriptors from segmented objects.
    Protects against reading overview or excluded folders via strict white-list matching.
    """

    def __init__(self, image_dir: str, labels_dir: str, output_dir: str,
                 large_image_name: str = "dataset", mask_save_mode: str = 'gray_3filter',
                 settings=None, progress=None, cancelled=None, labels_mode='auto', allow_legacy=True,
                 polygon_profile=None, measurement_inputs=None):
        self.image_dir = image_dir
        self.labels_dir = labels_dir
        self.output_dir = output_dir
        self.large_image_name = large_image_name
        self.mask_save_mode = mask_save_mode
        self.verification_dir = os.path.join(self.output_dir, "verification_masks")
        if labels_mode not in ('auto', 'annotations_only', 'require_annotations'):
            raise ValueError('Invalid labels_mode')
        if not re.fullmatch(r'[^/\\:]+', large_image_name) or large_image_name in ('.', '..'):
            raise ValueError('Dataset name must be a safe filename')
        self.settings, self.progress, self.cancelled = settings, progress, cancelled
        self.labels_mode, self.allow_legacy = labels_mode, allow_legacy
        self.polygon_profile = polygon_profile
        self.measurement_inputs = measurement_inputs
        self.class_map = CLASS_MAP.copy()

    def _setting(self, name):
        return getattr(self.settings, name.lower(), getattr(config, name))

    def _check_cancelled(self):
        if self.cancelled and self.cancelled():
            from src.app_settings import PipelineCancelled
            raise PipelineCancelled('Operation cancelled')

    def _emit(self, **event):
        if self.progress:
            self.progress(dict(stage='features', **event))

    @staticmethod
    def _parse_yolo(label_path: str, img_w: int, img_h: int) -> list:
        """Retain the old integer-coordinate API for existing callers only."""
        return [(class_id, (points * (img_w, img_h)).reshape(-1, 1, 2).astype(np.int32))
                for class_id, points in read_yolo_polygons(label_path)]

    @staticmethod
    def _find_contours(binary_img: np.ndarray, min_area: int = 10) -> list:
        """Use outer contours as candidate envelopes and assign unknown classes."""
        contours, _ = cv2.findContours(binary_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        return [(-1, c) for c in contours if cv2.contourArea(c) >= min_area]

    def _create_local_mask(self, contour: np.ndarray, gray_tile: np.ndarray,
                           pad: int = 2, valid_mask=None) -> Tuple[np.ndarray, np.ndarray]:
        """Threshold the intensities inside one polygon in a bounded crop."""
        x, y, w, h = cv2.boundingRect(contour)
        img_h, img_w = gray_tile.shape

        y1, y2 = max(0, y), min(img_h, y + h)
        x1, x2 = max(0, x), min(img_w, x + w)
        raw_crop = gray_tile[y1:y2, x1:x2]

        stencil = np.zeros((y2 - y1, x2 - x1), dtype=np.uint8)
        shifted_contour = contour.copy()
        shifted_contour[:, 0, 0] -= x1
        shifted_contour[:, 0, 1] -= y1
        cv2.drawContours(stencil, [shifted_contour], -1, 255, thickness=-1)
        if valid_mask is not None:
            stencil[~valid_mask[y1:y2, x1:x2]] = 0
        return self._threshold_crop(raw_crop, stencil, pad)

    def _threshold_crop(self, raw_crop, stencil, pad=2):
        """Apply the same native-valid Otsu rule to all candidate supports."""
        isolated_gray = cv2.bitwise_and(raw_crop, raw_crop, mask=stencil)

        # Sample owned pixels inside the filled contour, including real zeros.
        samples = isolated_gray[stencil > 0]
        if not samples.size:
            empty = np.zeros((raw_crop.shape[0] + 2 * pad, raw_crop.shape[1] + 2 * pad), np.uint8)
            return empty, empty.copy()
        local_otsu, _ = cv2.threshold(samples, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        minimum = self._setting('MIN_CLEAN_THRESHOLD')
        clean_thresh = max(minimum, int(local_otsu * self._setting('TIER2_THRESHOLD_FACTOR'))) if local_otsu > 10 else minimum
        _, clean_binary = cv2.threshold(isolated_gray, clean_thresh, 255, cv2.THRESH_BINARY)

        padded_gray = cv2.copyMakeBorder(isolated_gray, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        padded_binary = cv2.copyMakeBorder(clean_binary, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        return padded_binary, padded_gray

    def _labeled_crops(self, label_path, profile, img, output_shape, valid, omitted, annotation):
        """Rasterize each normalized polygon on its declared grid before thresholding."""
        data = read_annotation(label_path, annotation['txt_sha256'])
        # Legacy filling is retained, but validate the actual buffer as in preflight.
        validation_profile = 'pixel_edges' if profile == 'legacy' else profile
        for line, class_id, points in iter_polygons(label_path, validation_profile, data=data):
            self._check_cancelled()
            annotation['polygons'] += 1
            annotation['state'] = 'annotated'
            try:
                x, y, mask = rasterize_polygon(points, profile, img.shape, output_shape, cancelled=self.cancelled)
            except ValueError as error:
                raise ValueError(tr(_INVALID_POLYGON, path=label_path.name, line=line, reason=error)) from error
            h, w = mask.shape
            source = dict(label_file=label_path.name, label_line=line, label_class_id=class_id)
            if not mask.any():
                omitted.append(dict(source, reason='padding' if not mask.size else 'no_center'))
                continue
            if valid is not None:
                mask &= valid[y:y+h, x:x+w]
                if not mask.any():
                    omitted.append(dict(source, reason='no_valid_pixels'))
                    continue
            binary, gray = self._threshold_crop(img[y:y+h, x:x+w], mask.astype(np.uint8))
            if not binary.any():
                omitted.append(dict(source, reason='no_signal'))
                continue
            yield class_id, x, y, binary, gray, source

    def _automatic_crops(self, img, valid):
        """Find coarse envelopes on the active native image, then apply local Otsu."""
        _, envelope = cv2.threshold(img, self._setting('MIN_CLEAN_THRESHOLD'), 255, cv2.THRESH_BINARY)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        envelope = cv2.morphologyEx(envelope, cv2.MORPH_CLOSE, kernel)
        if valid is not None:
            # Closing can bridge a narrow gap belonging to another tile.
            envelope[~valid] = 0
        for class_id, contour in self._find_contours(envelope, min_area=0):
            self._check_cancelled()
            x, y, _, _ = cv2.boundingRect(contour)
            binary, gray = self._create_local_mask(contour, img, valid_mask=valid)
            yield class_id, x, y, binary, gray, None

    def _decompose_sub_objects(self, binary_mask: np.ndarray, gray_mask: np.ndarray,
                              min_area: Optional[int] = None, pad: int = 2,
                              with_bounds: bool = False) -> List[Union[
                                  Tuple[np.ndarray, np.ndarray],
                                  Tuple[np.ndarray, np.ndarray, Tuple[int, int]]]]:
        """Extract surviving 8-connected objects with a background border.

        Optional XY offsets locate that returned border in the parent mask,
        so callers can undo both crop borders without matching image content.
        """
        min_area = self._setting('MIN_SUB_OBJECT_AREA') if min_area is None else min_area
        bin_u8 = (binary_mask > 0).astype(np.uint8)
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(bin_u8, connectivity=8)
        valid_labels = [lbl for lbl in range(1, num_labels) if stats[lbl, cv2.CC_STAT_AREA] >= min_area]

        decomposed = []
        for lbl in valid_labels:
            self._check_cancelled()
            # Comparing just the component bounds avoids a full image per object.
            bx, by, bw, bh = map(int, stats[lbl, :4])
            sub_mask = (labels[by:by + bh, bx:bx + bw] == lbl).astype(np.uint8) * 255
            sub_gray = cv2.bitwise_and(gray_mask[by:by + bh, bx:bx + bw], gray_mask[by:by + bh, bx:bx + bw], mask=sub_mask)
            component = (
                cv2.copyMakeBorder(sub_mask, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0),
                cv2.copyMakeBorder(sub_gray, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
            )
            decomposed.append((*component, (bx - pad, by - pad)) if with_bounds else component)

        return decomposed

    @staticmethod
    def _extract_geometry(mask: np.ndarray) -> Optional[dict]:
        """Measure area, equivalent-ellipse aspect ratio, solidity and Euler number."""
        props = measure.regionprops((mask > 0).astype(int))
        if not props:
            return None
        p = props[0]
        minor = p.minor_axis_length
        # Preserve the finite historical fallback for a degenerate minor axis.
        # Both axes come from second moments of the filled component.
        aspect_ratio = (p.major_axis_length / minor) if minor > 1e-6 else 1.0
        return {
            'Area': p.area,
            'Aspect_Ratio': aspect_ratio,
            'Solidity': p.solidity,
            'Euler_Number': p.euler_number
        }

    @staticmethod
    def _extract_topology(mask: np.ndarray) -> dict:
        """Count endpoint and branch pixels using each skeleton pixel's 8-neighbours."""
        skeleton = morphology.skeletonize(mask > 0)
        kernel = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], dtype=int)
        neighbor_count = ndi.convolve(skeleton.astype(int), kernel, mode='constant', cval=0)

        endpoints = np.sum((neighbor_count == 1) & skeleton)
        # A junction can span several pixels. The CSV feature counts the
        # individual pixels satisfying this rule.
        branch_points = np.sum((neighbor_count > 2) & skeleton)
        return {
            'Endpoints': int(endpoints),
            'Branch_Points': int(branch_points)
        }

    def _measurement_records(self, image_files):
        """Read native geometry and its preparation from the same manifest bytes."""
        base = Path(self.image_dir).resolve()
        manifests = sorted((base/'overview').glob('*_tiles_coords.json'))
        if len(manifests) > 1:
            raise ValueError('Multiple dataset manifests found')
        if not manifests:
            if (base/'native').exists() or not self.allow_legacy:
                raise ValueError('Native dataset requires a v3 manifest; re-slice or restore metadata')
            return {}, None, None
        manifest_path = dataset_path(base, manifests[0].relative_to(base).as_posix())
        content = manifest_path.read_bytes()
        manifest = json.loads(content)
        if not isinstance(manifest, dict) or manifest.get('schema_version') != 3:
            if (base/'native').exists() or not self.allow_legacy:
                raise ValueError('Native measurement requires a v3 manifest')
            return {}, None, None
        # Check metadata for every model, including currently excluded tiles.
        records = {}
        edits = active_tile_edits(base)
        for record in manifest.get('tiles', []):
            filename = record.get('filename')
            path = dataset_path(base, filename)
            if path.parent != base or filename in records:
                raise ValueError('Invalid or duplicate model filename in manifest')
            native = dataset_path(base, record.get('native_filename'))
            shape = png_shape(native)
            transform = record.get('transform', {})
            side = transform.get('padded_native_shape', [])
            factor = transform.get('source_pixels_per_output_pixel')
            if transform.get('native_crop_shape') != list(shape) or len(side) != 2 or side[0] != side[1] or side[0] < max(shape):
                raise ValueError('Invalid native transform for '+filename)
            if not isinstance(factor, (int,float)) or not np.isfinite(factor) or factor <= 0:
                raise ValueError('Invalid scale factor for '+filename)
            output_shape = transform.get('output_shape')
            if not isinstance(output_shape,list) or len(output_shape) != 2 or any(not isinstance(v,int) or v <= 0 for v in output_shape) or output_shape[0] != output_shape[1]:
                raise ValueError('Invalid output canvas for '+filename)
            if transform != scale_metadata(*shape, output_shape[0]):
                raise ValueError('Inconsistent measurement transform for '+filename)
            model_path = path if path.is_file() else dataset_path(base,'excluded_tiles/'+filename)
            if png_shape(model_path) != tuple(output_shape):
                raise ValueError('Model size differs from transform: '+filename)
            if not record.get('valid_mask') or png_shape(dataset_path(base, record['valid_mask'])) != shape:
                raise ValueError(tr(_INVALID_OWNERSHIP, tile=filename))
            records[filename] = effective_tile_record(base, record, edits)
        for image in image_files:
            if image.name not in records:
                raise ValueError('Active tile is absent from v3 manifest: '+image.name)
        return records, manifest.get('run_info'), hashlib.sha256(content).hexdigest()

    def _publish(self, stage, staged_csv, staged_masks, csv_path):
        """Publish the two outputs together, rolling back either on failure."""
        target_masks = filesystem_path(self.verification_dir)
        csv_path = filesystem_path(csv_path)
        old_csv, old_masks = stage/'previous.csv', stage/'previous_masks'
        for target in (target_masks, csv_path):
            if target.is_symlink():
                raise ValueError('Output destinations must not be symlinks')
        moved_csv = moved_masks = new_csv = new_masks = False
        try:
            if csv_path.exists():
                os.replace(csv_path, old_csv); moved_csv = True
            if target_masks.exists():
                os.replace(target_masks, old_masks); moved_masks = True
            os.replace(staged_masks, target_masks); new_masks = True
            os.replace(staged_csv, csv_path); new_csv = True
        except BaseException:
            if new_csv:
                csv_path.unlink()
            if new_masks:
                shutil.rmtree(target_masks)
            if moved_csv:
                os.replace(old_csv, csv_path)
            if moved_masks:
                os.replace(old_masks, target_masks)
            raise

    def execute(self):
        """Measure active tiles and publish their CSV and matching review crops."""
        self._check_cancelled()
        base = Path(self.image_dir).resolve()
        if not base.is_dir():
            raise ValueError('Dataset directory does not exist: '+str(base))
        image_files = _tile_files(base)
        edit_signature = tile_edit_signature(base)
        records, preparation, manifest_hash = self._measurement_records(image_files)
        inputs = self.measurement_inputs
        standalone = bool(records) and inputs is None
        if standalone:
            # Standalone v3 callers do not have the desktop's verified input map.
            inputs = {}
            revision = dataset_revision(base, measurement_inputs=inputs)
            if published_revision_matches(base, revision=revision) is False:
                raise ValueError(tr(INVALID_REVISION))
        labels = Path(self.labels_dir)
        signature, txt_hashes = annotation_snapshot(labels)
        preflight, profile = _preflight(image_files, labels, self.polygon_profile)
        if (labels / PROFILE_FILENAME).exists():
            verify_profile(labels, records.values())
        annotation_tiles = {}
        method = dict(polygon_profile=profile, annotation_signature=signature, annotation_tiles=annotation_tiles)
        if records:
            method['local_otsu_method'] = LOCAL_OTSU_METHOD
        pixel_size = getattr(self.settings, 'pixel_size_um', None)
        if standalone and preparation is not None:
            # Desktop callers already resolved the project and manifest together.
            # A direct v3 call has only the preparation, never the current TIFF.
            pinned, calibration = imported_options({'run_info': preparation})
            pixel_size = pinned['pixel_size_um']
            method.update(calibration=calibration, channel=pinned['channel'], plane=pinned['plane'])
        if preflight['errors']:
            raise ValueError(preflight['errors'][0]['error'])
        if self.labels_mode == 'require_annotations' and preflight['missing']:
            raise ValueError('Annotations missing for {} active tiles'.format(preflight['missing']))
        output = Path(self.output_dir).resolve()
        filesystem_path(output).mkdir(parents=True, exist_ok=True)
        self.verification_dir = str(output/'verification_masks')
        csv_path = output/(self.large_image_name+'_features.csv')
        if pixel_size is not None and (not np.isfinite(pixel_size) or pixel_size <= 0):
            raise ValueError('Pixel calibration must be positive and finite')
        columns = FEATURE_COLUMNS + (['Area_um2'] if pixel_size is not None else [])
        all_features, skipped = [], 0
        with tempfile.TemporaryDirectory(prefix='.features_', dir=filesystem_path(output)) as work:
            stage = Path(work)
            staged_masks = stage/'verification_masks'
            staged_masks.mkdir()
            locations = dict(schema_version=1, objects=[], omitted_labels=[], **method)
            for index, img_path in enumerate(image_files):
                self._check_cancelled()
                label_path = labels / (img_path.stem+'.txt')
                # Only a file absent from the original snapshot permits automatic detection.
                expected_hash = txt_hashes.get(label_path.name)
                annotation = dict(txt_sha256=expected_hash, state='empty', polygons=0, use='yolo')
                annotation_tiles[label_path.name] = annotation
                if expected_hash is None:
                    if label_path.is_file() or self.labels_mode == 'require_annotations':
                        raise ValueError(tr(CHANGED))
                    use = 'skipped' if self.labels_mode == 'annotations_only' else 'automatic'
                    annotation.update(state='missing', use=use)
                if annotation['use'] == 'skipped':
                    skipped += 1
                    self._emit(completed=index+1, total=len(image_files), tile=img_path.name, skipped=True)
                    continue
                record = records.get(img_path.name)
                metadata = measurement_metadata(self.large_image_name, img_path.stem, record)
                measurement_path = tile_artifact_path(base, record, 'native_filename') if record else img_path
                try:
                    image_bytes = filesystem_path(measurement_path).read_bytes()
                except OSError as error:
                    raise ValueError('Unreadable measurement image: '+str(measurement_path)) from error
                image_sha256 = hashlib.sha256(image_bytes).hexdigest()
                if record:
                    native_hash, valid_hash, prepared_hash = _input_hashes(record, inputs, edit_signature)
                    if image_sha256 != native_hash:
                        raise ValueError(tr(INVALID_REVISION))
                img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
                del image_bytes
                if img is None:
                    raise ValueError('Unreadable measurement image: '+str(measurement_path))
                img_h, img_w = img.shape
                valid = None
                validity_sha256 = None
                if record:
                    valid, validity_sha256 = _read_ownership(
                        tile_artifact_path(base, record, 'valid_mask'), img.shape, img_path.name, valid_hash)
                    if np.count_nonzero(valid) != record.get('valid_pixels'):
                        raise ValueError(tr(_INVALID_OWNERSHIP, tile=img_path.name))
                    if record.get('edit_reference'):
                        prepared, _ = _read_ownership(dataset_path(base, record['valid_mask']), img.shape,
                                                      img_path.name, prepared_hash)
                        if np.any(valid & ~prepared):
                            raise ValueError(tr(_INVALID_OWNERSHIP, tile=img_path.name))
                    # Keep foreign signal out of automatic candidate generation.
                    img[~valid] = 0
                if expected_hash is not None:
                    mask_origin = 'yolo_assisted_threshold'
                    output_shape = record['transform']['output_shape'] if record else img.shape
                    crops = self._labeled_crops(label_path, profile, img, output_shape, valid,
                                                locations['omitted_labels'], annotation)
                else:
                    mask_origin = 'automatic_threshold'
                    crops = self._automatic_crops(img, valid)
                saved_obj_idx = 0
                seen = {}
                for class_id, x, y, binary, gray, source in crops:
                    components = self._decompose_sub_objects(binary, gray, with_bounds=True)
                    if source and not components:
                        locations['omitted_labels'].append(dict(source, reason='below_minimum_area'))
                    for component, (sub_binary, sub_gray, offset) in enumerate(components, start=1):
                        self._check_cancelled()
                        geometry = self._extract_geometry(sub_binary)
                        if not geometry:
                            continue
                        saved_obj_idx += 1
                        class_name = self.class_map[class_id]
                        tile_dir = staged_masks/img_path.stem
                        tile_dir.mkdir(exist_ok=True)
                        mask_path = tile_dir/'obj_{:03d}_{}.png'.format(saved_obj_idx, class_name)
                        checked_imwrite(mask_path, sub_gray if self.mask_save_mode == 'gray_3filter' else sub_binary)
                        # Coordinates undo the local crop's 2-pixel border and
                        # the component crop's border. Keep the exact mask,
                        # including holes, in the same atomic review bundle.
                        location_mask = Path('object_locations')/img_path.stem/f'obj_{saved_obj_idx:03d}.png'
                        (staged_masks/location_mask).parent.mkdir(parents=True, exist_ok=True)
                        checked_imwrite(staged_masks/location_mask, sub_binary)
                        entry = dict(tile_name=img_path.stem, object_id=saved_obj_idx,
                            origin_xy=[int(x) - 2 + offset[0], int(y) - 2 + offset[1]],
                            tile_shape=[img_h, img_w], mask=location_mask.as_posix(),
                            mask_origin=mask_origin, input_image_sha256=image_sha256,
                            input_validity_sha256=validity_sha256,
                            mask_sha256=hashlib.sha256((staged_masks/location_mask).read_bytes()).hexdigest(),
                            measurement_space=metadata['Measurement_Space'])
                        if source:
                            entry.update(source, label_component=component)
                            _check_unique_component(seen, staged_masks, entry, sub_binary)
                        locations['objects'].append(entry)
                        row = dict(metadata, Object_ID=saved_obj_idx, Class_ID=class_id, Class_Name=class_name,
                                   **geometry, **self._extract_topology(sub_binary))
                        if pixel_size is not None:
                            # An isotropic length calibration contributes once
                            # per axis to the area of each foreground pixel.
                            row['Area_um2'] = row['Area']*pixel_size*pixel_size
                        all_features.append(row)
                self._emit(completed=index+1, total=len(image_files), tile=img_path.name, objects=len(all_features))
            staged_csv = stage/'features.csv'
            (staged_masks/'object_locations.json').write_text(json.dumps(locations, indent=2), encoding='utf-8')
            pd.DataFrame(all_features, columns=columns).to_csv(staged_csv, index=False)
            self._check_cancelled()
            if tile_edit_signature(base) != edit_signature:
                raise ValueError('Tile edits changed during measurement. Recalculate the features.')
            if content_signature(labels) != signature:
                raise ValueError(tr(CHANGED))
            if standalone and file_sha256(find_dataset_manifest(base)) != manifest_hash:
                raise ValueError(tr(INVALID_REVISION))
            self._publish(stage, staged_csv, staged_masks, csv_path)
        return dict(status='completed', objects=len(all_features), csv_path=str(csv_path),
                    tiles=len(image_files), skipped_unlabeled=skipped,
                    measurement_space='source_pixels' if records else 'tile_pixels', **method)

