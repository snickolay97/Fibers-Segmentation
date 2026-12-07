"""Version explicit experiment membership without editing the project acquisitions."""
import hashlib
import json
from pathlib import Path
import re

from .i18n import tr
from .project import atomic_json
from .project_display import source_display_name
from .segmentation_lock import OperationLock
from .storage_names import version_file


def read_groups(workspace):
    root = Path(workspace) / 'models' / 'segmentation' / 'Groups'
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
