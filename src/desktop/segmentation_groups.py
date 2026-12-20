"""Version explicit experiment membership without editing the project acquisitions."""
import hashlib
import json
from pathlib import Path
import re
from collections import defaultdict
from functools import partial

from .i18n import tr
from .project import Project, atomic_json
from .project_display import source_display_name
from .segmentation_lock import OperationLock
from .storage_names import filesystem_path, version_file
from .file_revision import file_revision


class GroupConnections:
    """Keep transitive source, experiment and TIFF aliases together across versions."""

    def __init__(self):
        self._parents = {}

    def root(self, key):
        parents = self._parents
        parents.setdefault(key, key)
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    def connect(self, aliases):
        canonical = self.root(aliases[0])
        for key in aliases[1:]:
            self._parents[self.root(key)] = canonical

    def components(self):
        groups = defaultdict(list)
        for key in self._parents:
            groups[self.root(key)].append(key)
        return groups

    def expand(self, keys):
        """Add current aliases of frozen sources while retaining the original evidence."""
        roots = {self.root(key) for key in keys if key.startswith(('source:', 'tiff-sha256:'))}
        return keys | {key for root, aliases in self.components().items() if root in roots
                       for key in aliases if not key.startswith('frozen:')}


def _digest(value):
    if isinstance(value, str) and re.fullmatch('[0-9a-fA-F]{64}', value):
        return value.lower()
    return None


def _verify_source(path, cancelled=None):
    """Hash raw bytes only, also in the training environment without OpenCV."""
    from .segmentation_snapshot import _file_hash
    check = None
    if cancelled is not None:
        from .service import _check_cancel
        check = partial(_check_cancel, cancelled)
    path = filesystem_path(path)
    before = file_revision(path)
    actual = _file_hash(path, check)
    if file_revision(path) != before:
        raise ValueError(tr('The file changed during verification. Try again when writing has finished.'))
    return actual, before


def _project_connections(sources, datasets, assignments, *, legacy_digest):
    """Join recorded identities before selecting annotated or class-filtered rows.

    A recorded checksum may conservatively link copies. It cannot establish
    that the bytes to be used for a new measurement are still current.
    """
    links = GroupConnections()
    recorded = defaultdict(set)

    def add(source, checksum, experiment):
        keys = ['source:' + source] if source else []
        if (value := _digest(checksum)):
            keys.append('tiff-sha256:' + value)
        if keys and isinstance(experiment, str) and experiment.strip():
            keys.append('experiment:' + experiment.strip())
            if source:
                recorded[source].add(experiment.strip())
        if keys:
            links.connect(keys)

    for source, experiment in assignments.items():
        add(source, None, experiment)
    for source in sources:
        checksum = _digest(source.get('sha256'))
        if not checksum and source.get('path'):
            try:
                checksum = legacy_digest(source)
            except OSError:
                # Keep recorded experiment links even for an offline legacy TIFF.
                pass
        add(source['id'], checksum, source.get('experiment_id'))
    for dataset in datasets:
        signature = dataset.get('source_signature') or {}
        add(dataset.get('source_id'), signature.get('sha256'), dataset.get('experiment_id'))
    return links, recorded


def check_current_groups(workspace, manifest):
    """Reconcile frozen groups without decoding images or opening sample tensors.

    Frozen membership is a lower bound on dependence. A renamed experiment
    is harmless, but merging even two validation groups inflates their count.
    """
    path = Path(workspace) / 'project.json'
    project = json.loads(filesystem_path(path).read_bytes())
    sources = project.get('sources', [])
    if any(not _digest(item.get('sha256')) and item.get('path') for item in sources):
        # Resolve legacy TIFF paths relative to the active copy after a move.
        sources = Project.load(path, recover_labels=False).sources
    links, _ = _project_connections(sources, project.get('datasets', []), read_groups(workspace)['assignments'],
                                    legacy_digest=lambda item: _verify_source(item['path'])[0])
    keys = []
    for group in manifest['groups']:
        # Only the recorded sources/bytes are stable across label renames.
        aliases = [a for a in group['aliases'] if a.startswith(('source:', 'tiff-sha256:'))]
        aliases.append('frozen:' + group['id'])
        links.connect(aliases)
        keys.append(aliases[0])
    if len({links.root(key) for key in keys}) != len(keys):
        raise ValueError('Two previously separate experimental groups now share identity. Resolve grouping before reuse.')
    return links


class SourceGroups:
    """Resolve source aliases identically for frozen snapshots and dataset exports."""

    def __init__(self, project, cancelled=None):
        self.grouping = (read_groups(project.workspace) if getattr(project, 'workspace', None)
                         else dict(assignments={}, version=None, sha256=None))
        self._cancelled = cancelled
        self._sources = {s['id']: s for s in getattr(project, 'sources', ())}
        self._datasets = {d['id']: d for d in getattr(project, 'datasets', ())}
        self._digests = {}
        self._revisions = {}
        links, self._recorded = _project_connections(
            self._sources.values(), self._datasets.values(), self.grouping['assignments'],
            legacy_digest=lambda item: self._file_digest(item['id']))
        self._aliases = {key: values for values in links.components().values() for key in values}

    def _file_digest(self, source):
        if source not in self._digests:
            self._digests[source], self._revisions[source] = _verify_source(self._sources[source]['path'],
                                                                            self._cancelled)
        return self._digests[source]

    def linked_experiments(self, *, source_id=None, sha256=None):
        keys = []
        if source_id:
            keys.append('source:' + source_id)
        if (value := _digest(sha256)):
            keys.append('tiff-sha256:' + value)
        return sorted({alias.removeprefix('experiment:') for key in keys
                       for alias in self._aliases.get(key, ()) if alias.startswith('experiment:')})

    def experiments(self, context):
        """Only direct assignments belong in an individual sample's provenance."""
        return sorted(self._recorded[context.get('source_id')])

    def identify(self, context):
        """Return source aliases. Imported TIFF hashes can link copies but require confirmation."""
        source = context.get('source_id')
        if not source:
            # The snapshot builder excludes these imports. In the portable
            # export, keep known copies together even without a local TIFF.
            recorded = context.get('source_identity', {}).get('recorded_source')
            digest = recorded.get('sha256') if isinstance(recorded, dict) else None
            if _digest(digest):
                return digest.lower(), self.linked_experiments(sha256=digest)
        if source not in self._sources:
            return None, []
        digest = self._file_digest(source)
        dataset = self._datasets.get(context.get('dataset_id'), {})
        signatures = (dataset.get('source_signature'), context.get('source_identity', {}).get('recorded_source'))
        if any(isinstance(s, dict) and s.get('sha256') and _digest(s['sha256']) != digest for s in signatures):
            raise ValueError(tr('The source changed during import. Import it again.'))
        return digest, self.linked_experiments(source_id=source, sha256=digest)

    def unchanged(self, project):
        return ((not getattr(project, 'workspace', None) or read_groups(project.workspace) == self.grouping)
                and all(file_revision(filesystem_path(self._sources[key]['path'])) == stamp
                        for key, stamp in self._revisions.items()))


def read_groups(workspace):
    root = filesystem_path(workspace) / 'models' / 'segmentation' / 'Groups'
    versions = [(int(m.group(1)), p) for p in root.glob('Grouping_*.json')
                if (m := re.fullmatch(r'Grouping_(\d+)\.json', p.name))]
    if not versions:
        return dict(assignments={}, version=None, sha256=None)
    _, path = max(versions)
    data = path.read_bytes()
    doc = json.loads(data)
    pairs = doc.get('assignments')
    if (doc.get('schema_version') != 1 or not isinstance(pairs, dict)
            or any(not isinstance(v, str) or not v.strip() for v in pairs.values())):
        raise ValueError(tr('Invalid experiment group file.'))
    return dict(assignments=pairs, version=path.name, sha256=hashlib.sha256(data).hexdigest())


def save_groups(project, assignments, previous_sha):
    if (not isinstance(assignments, dict) or set(assignments) - {s['id'] for s in project.sources}
            or any(not isinstance(v, str) or not v.strip() or len(v) > 256 for v in assignments.values())):
        raise ValueError(tr('Invalid experiment group file.'))
    root = Path(project.workspace) / 'models' / 'segmentation' / 'Groups'
    with OperationLock(root / '.write.lock'):
        before = read_groups(project.workspace)
        if before['sha256'] != previous_sha:
            raise ValueError(tr('Experiment groups changed. Reopen the table.'))
        normalized = {k:v.strip() for k,v in assignments.items()}
        if normalized != before['assignments']:
            atomic_json(version_file(root, 'Grouping'), dict(schema_version=1, parent_sha256=previous_sha,
                                                             assignments=normalized))
        return read_groups(project.workspace)


def edit_groups(parent, project):
    from .qt import QtCore, QtWidgets
    from .training_controls import action_help
    topic = 'segmentation_feedback_training'
    previous = read_groups(project.workspace)
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle(tr('Experiment groups…'))
    layout = QtWidgets.QVBoxLayout(dialog)
    description = QtWidgets.QLabel(tr('Use the same experiment name for related TIFFs. Leave unknown membership empty.'))
    description.setWordWrap(True)
    layout.addWidget(description)
    sources = project.sources
    table = QtWidgets.QTableWidget(len(sources), 2)
    table.setHorizontalHeaderLabels([tr('Source TIFF'), tr('Experiment group')])
    table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
    for row, source in enumerate(sources):
        label = QtWidgets.QTableWidgetItem(source_display_name(source, row + 1))
        label.setFlags(label.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
        if source.get('path'):
            label.setToolTip(str(source['path']))
        table.setItem(row, 0, label)
        table.setItem(row, 1, QtWidgets.QTableWidgetItem(previous['assignments'].get(source['id'], '')))
    layout.addWidget(table)
    buttons = QtWidgets.QDialogButtonBox()
    save = buttons.addButton(tr('Save experiment groups'), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
    cancel = buttons.addButton(tr('Cancel'), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
    action_help(save, topic, 'Assign sources from one experiment to the same group before splitting.')
    action_help(cancel, topic, 'Close without saving experiment groups.')
    layout.addWidget(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    dialog.resize(680, 400)
    if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return False
    updates = {source['id']:table.item(row, 1).text().strip() for row, source in enumerate(sources)}
    save_groups(project, {k:v for k,v in updates.items() if v}, previous['sha256'])
    return True
