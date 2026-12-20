"""Resolve visual evidence in the exact measurement recorded by an evaluation."""

import json
from math import isclose
from pathlib import Path
import re

from .file_revision import file_revision
from .i18n import register_translations, tr
from .object_labels import _measurement, object_key
from .storage_names import filesystem_path


_INVALID = 'A saved mask, index or review image changed or is missing. Restore the original measurement files.'
register_translations({
    _INVALID: 'Сохранённая маска, индекс или контрольный фрагмент изменены либо отсутствуют. Восстановите файлы исходного измерения.',
}, hebrew={
    _INVALID: 'מסכה שמורה, אינדקס או תמונת ביקורת השתנו או חסרים. שחזרו את קובצי המדידה המקוריים.',
})


class EvidenceError(ValueError):
    def __init__(self):
        super().__init__(tr(_INVALID))


class EvaluationCrops:
    """Index recorded masks and legacy review crops without consulting live results."""

    def __init__(self, workspace):
        self.root = Path(workspace).resolve()
        self._manifests = {}
        self._legacy = {}
        self._scales = {}

    def table_measurements(self, references, project_datasets):
        """Resolve export references to project-owned versions, never by TIFF name."""
        from .service import fingerprint

        references = set(references) - {None, ''}
        found = {}

        def record(reference, directory, filename):
            if reference not in references or not directory or not filename:
                return
            try:
                output = (self.root / directory).resolve()
                source = (output / Path(filename).name).resolve()
                if self.root in output.parents and source.parent == output and source.is_file():
                    found.setdefault(reference, set()).add((output, source))
            except (OSError, TypeError, ValueError, RuntimeError):
                pass

        for dataset in project_datasets:
            record(f"{dataset.get('id')}:{dataset.get('measurement_signature')}",
                   dataset.get('results_dir'), dataset.get('last_csv'))
        if references - found.keys():
            # Old versions remain on disk after a later extraction or edit.
            # The digest of their saved provenance is the exported signature.
            for path in (self.root / 'measurements').glob('*/*/measurement_run.json'):
                try:
                    path = path.resolve()
                    if self.root not in path.parents:
                        continue
                    run = json.loads(path.read_text(encoding='utf-8'))
                    reference = f"{run['dataset_id']}:{fingerprint(run)}"
                    record(reference, path.parent, run['summary']['csv_path'])
                except (OSError, TypeError, ValueError, KeyError, RuntimeError):
                    continue
        return {reference: next(iter(paths)) for reference, paths in found.items() if len(paths) == 1}

    @staticmethod
    def matches_object(indexed, row, features):
        if row.get('image_identity_missing'):
            return False
        try:
            saved = indexed.get(object_key(row['tile_name'], row['object_id']))
            return bool(saved) and all(isclose(float(saved[key]), value, rel_tol=1e-12)
                                       for key, value in zip(features, row['values'], strict=True))
        except (ValueError, KeyError, TypeError):
            return False

    @staticmethod
    def table_object_paths(snapshot, measurements):
        """Bind table rows only when their saved object keys and predictors agree."""
        features = snapshot['features']
        datasets = {item['dataset_id']: item.get('measurement_reference') for item in snapshot['datasets']}
        indexed = {}
        for reference, (output, path) in measurements.items():
            try:
                dataset_id, signature = reference.split(':', 1)
                historical = dict(id=dataset_id, measurement_signature=signature,
                                  results_dir=output, last_csv=path)
                _, _, _, _, rows, _ = _measurement(historical)
                indexed[reference] = output, rows
            except (OSError, ValueError, KeyError, TypeError):
                continue
        result = {}
        for index, row in enumerate(snapshot['rows']):
            reference = datasets[row['dataset_id']]
            if reference not in indexed:
                continue
            output, rows = indexed[reference]
            if EvaluationCrops.matches_object(rows, row, features):
                result[index] = output
        return result

    def _manifest(self, base, signature=None):
        from .object_merging import decode_locations
        from .service import fingerprint

        metadata = base.parent / 'measurement_run.json'
        index = base / 'object_locations.json'
        paths = metadata, index
        if any(path.resolve() != path for path in paths):
            raise EvidenceError()
        versions = tuple(file_revision(path) if path.exists() else () for path in paths)
        cached = self._manifests.get(base)
        if not cached or cached[0] != versions or any(v and v[-1] is None for v in versions):
            run = json.loads(filesystem_path(metadata).read_bytes()) if versions[0] else {}
            if not isinstance(run, dict) or ('object_locations_sha256' in run and not versions[1]):
                raise EvidenceError()
            entries = {}
            if versions[1]:
                document = decode_locations(filesystem_path(index).read_bytes(), run)
                for entry in document['objects']:
                    key = object_key(entry['tile_name'], entry['object_id'])
                    if key in entries:
                        raise EvidenceError()
                    entries[key] = entry
            cached = versions, fingerprint(run), 'object_locations_sha256' in run, entries
            self._manifests[base] = cached
        if signature and signature != cached[1]:
            raise EvidenceError()
        return cached[2], cached[3]

    @staticmethod
    def _png(base, path):
        if not isinstance(path, (str, Path)):
            return None
        try:
            file = (base / path).resolve()
            if base in file.parents and file.suffix.casefold() == '.png' and file.is_file():
                return file
        except (OSError, ValueError, RuntimeError):
            pass
        return None

    def checked_paths(self, results_dir, tile_name, object_id, *, signature=None):
        """Check the saved measurement and return a mask digest only for a verified index."""
        from .object_merging import read_exact_masks

        try:
            key = object_key(tile_name, object_id)
            result = (self.root / results_dir).resolve()
            base = result / 'verification_masks'
            if self.root not in result.parents or base.resolve() != base:
                raise EvidenceError()
            folder = (base / tile_name).resolve()
            if base not in folder.parents:
                raise EvidenceError()
            indexed, entries = self._manifest(base, signature)
            entry = entries.get(key)
            mask = self._png(base, entry['mask']) if entry else None
            verified = None
            if indexed and entry is None:
                raise EvidenceError()
            if entry and 'mask_sha256' in entry:
                if not mask:
                    raise EvidenceError()
                _, _, digest = read_exact_masks(base, entry, allow_unverified_manual=True)
                if indexed and ('manual_added_mask' not in entry or entry.get('manual_added_sha256')):
                    verified = digest
            if folder not in self._legacy:
                legacy = {}
                for file in folder.glob('obj_*.png'):
                    match = re.fullmatch(r'obj_(\d+)_.+\.png', file.name)
                    if match:
                        ident = int(match.group(1))
                        legacy[ident] = None if ident in legacy else self._png(folder, file)
                self._legacy[folder] = legacy
            crop = self._legacy[folder].get(int(object_id))
            if crop and self._png(folder, crop) != crop:
                raise EvidenceError()
            return mask, crop, verified
        except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
            raise EvidenceError() from error

    def paths(self, results_dir, tile_name, object_id, *, signature=None):
        """Return image paths only when the available integrity checks passed."""
        try:
            return self.checked_paths(results_dir, tile_name, object_id, signature=signature)[:2]
        except EvidenceError:
            return None, None

    def resolve(self, results_dir, tile_name, object_id, *, signature=None):
        """Prefer the saved binary mask, with a labeled review-crop fallback."""
        try:
            mask, crop, verified = self.checked_paths(results_dir, tile_name, object_id, signature=signature)
        except EvidenceError:
            return None, None
        if mask:
            return mask, 'exact' if verified else 'unverified'
        return (crop, 'legacy') if crop else (None, None)

    def ruler_scale(self, results_dir, tile_name, object_id):
        """Resolve a crop's units against the same frozen measurement as its image."""
        from .image_ruler import measurement_ruler_scale

        if not results_dir:
            return None
        try:
            result = (self.root / results_dir).resolve()
            base = (result / 'verification_masks').resolve()
            if self.root not in result.parents or result not in base.parents:
                return None
            _, entries = self._manifest(base)
            location = entries.get(object_key(tile_name, object_id))
            space = location.get('measurement_space') if location else None
            key = result, space
            if key not in self._scales:
                self._scales[key] = measurement_ruler_scale(result, space)
            return self._scales[key]
        except (OSError, KeyError, TypeError, ValueError, RuntimeError):
            return None
