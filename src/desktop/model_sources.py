"""Bind training rows to source content and experiment aliases before splitting."""

from collections import defaultdict
import hashlib
from pathlib import Path

from .dataset_identity import CHANGED_FILE
from .file_revision import file_revision
from .i18n import tr
from . import model_evaluation_text as model_evaluation_text  # Register training diagnostics.
from .segmentation_groups import GroupConnections, SourceGroups
from .service import _check_cancel, dataset_manifest, results_are_current
from .storage_names import filesystem_path


def _sha256(path, cancelled):
    digest = hashlib.sha256()
    with filesystem_path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            _check_cancel(cancelled)
            digest.update(block)
    return digest.hexdigest()


def source_digest(dataset, cancelled=None, cache=None):
    """Verify the TIFF against the revision used to prepare these measurements."""
    path = dataset.get('source_path')
    # The project record may be updated during relocation. When present the
    # preparation manifest is separately pinned by the measurement signature.
    prepared = (dataset_manifest(dataset).get('run_info') or {}).get('source')
    signatures = (prepared, dataset.get('source_signature'))
    recorded = next((s['sha256'].lower() for s in signatures
                     if isinstance(s, dict) and isinstance(s.get('sha256'), str) and s['sha256']), None)
    # Imported tiles retain the original TIFF identity for duplicate detection.
    # The manifest alone cannot confirm the acquisition or experiment.
    if not dataset.get('source_id') or not path or not filesystem_path(path).is_file():
        return recorded, False
    source = filesystem_path(path)
    revision = file_revision(source)
    key = (source, revision)
    actual = cache.get(key) if cache is not None and revision[-1] is not None else None
    if actual is None:
        actual = _sha256(source, cancelled)
        if file_revision(source) != revision:
            raise ValueError(tr(CHANGED_FILE))
        if cache is not None:
            cache[key] = actual
    if any(isinstance(s, dict) and s.get('sha256') and str(s['sha256']).lower() != actual for s in signatures):
        raise ValueError(tr('The source TIFF differs from the preparation. Restore the original TIFF or prepare and measure it again.'))
    # Legacy data can identify duplicates but cannot establish independence.
    return actual, recorded is not None


def export_source(dataset, project):
    """Keep a portable duplicate key even for an import whose TIFF cannot be verified."""
    digest, _ = source_digest(dataset)
    source = dataset.get('source_id')
    names = [dataset['experiment_id']] if dataset.get('experiment_id') else []
    if project is not None:
        names.extend(SourceGroups(project).linked_experiments(source_id=source, sha256=digest))
    return dict(Source_ID=source or '', Source_SHA256=digest or '',
                Experiment_Group=min(names, key=str.casefold) if names else '')


def _table_sources(project, audits, rows, features, cancelled):
    """Use project measurements to recover old exports without trusting names or user-entered hashes."""
    from .evaluation_crops import EvaluationCrops
    from .object_labels import _measurement

    datasets = {d['id'].casefold(): d for d in project.datasets}
    workspace = Path(project.workspace).resolve()
    hashes = {}
    by_dataset = defaultdict(list)
    for row in rows:
        by_dataset[row['dataset_id']].append(row)
    for entry in audits:
        _check_cancel(cancelled)
        ref = entry['measurement_reference']
        ident = entry['export_dataset_id']
        ref_id, separator, _ = ref.partition(':')
        if separator and ident and ref_id != ident:
            raise ValueError(tr('Conflicting source identity in the training table.'))
        dataset = datasets.get(ident or (ref_id if separator else ''))
        if not dataset:
            continue
        # A historical measurement shares the dataset's TIFF. Its file may no
        # longer be accessible, so never certify it as a current measurement.
        try:
            actual, verified = source_digest(dataset, cancelled, hashes)
        except (FileNotFoundError, NotADirectoryError):
            continue
        source = dataset.get('source_id')
        if (actual and entry['source_sha256'] and actual != entry['source_sha256']
                or source and entry['source_id'] and source.casefold() != entry['source_id']):
            raise ValueError(tr('Conflicting source identity in the training table.'))
        entry.update(source_sha256=actual or entry['source_sha256'], source_id=source or entry['source_id'])
        if (not verified or not ref or ref != f"{dataset['id']}:{dataset.get('measurement_signature')}".casefold()
                or not results_are_current(dataset)):
            continue
        # Never compare only the imported and local numbers. The local CSV
        # itself must still match the digest recorded for this measurement.
        output, _, _, _, indexed, identity = _measurement(dataset, fresh=True)
        if workspace in output.parents and all(EvaluationCrops.matches_object(indexed, row, features)
                                               for row in by_dataset[entry['dataset_id']]):
            entry.update(source_verified=True, csv_sha256=identity['csv_sha256'])


def bind_groups(project, audits, rows, cancelled, *, table_features=None):
    """Honor project groups transitively. Explicit group names can combine groups, never separate them."""
    if table_features is not None:
        _table_sources(project, audits, rows, table_features, cancelled)
    current = SourceGroups(project, cancelled)
    links = GroupConnections()
    seen_hashes, seen_ids = set(), set()
    grouped = {}
    for entry in audits:
        if 'group' not in entry:
            continue
        _check_cancel(cancelled)
        digest, source = entry.get('source_sha256'), entry.get('source_id')
        if digest in seen_hashes or source in seen_ids:
            raise ValueError(tr('Select only one measurement dataset per original TIFF, including copies.'))
        if digest:
            seen_hashes.add(digest)
        if source:
            seen_ids.add(source)
        names = current.linked_experiments(source_id=source, sha256=digest)
        entry['experiment_groups'] = names
        aliases = [entry['group'], *('group:' + name.casefold() for name in names)]
        links.connect(aliases)
        grouped[entry['dataset_id']] = entry

    # A stable canonical group name makes a preview reproducible independently of row order.
    canonical = {key: min(names, key=lambda name: (not name.startswith('group:'), name))
                 for key, names in links.components().items()}
    for entry in grouped.values():
        entry['group'] = canonical[links.root(entry['group'])]
    for row in rows:
        row['group'] = grouped[row['dataset_id']]['group']
    if not current.unchanged(project):
        raise ValueError(tr('The data or split changed. Preview the plan again.'))
