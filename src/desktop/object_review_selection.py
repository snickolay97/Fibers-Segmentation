"""Persist an unlabelled review pool, scoped to immutable measurement bytes."""
import json
from pathlib import Path

from .i18n import register_translations, tr
from .object_labels import _load_document, _measurement, object_key
from .project import atomic_json, timestamp

FILENAME = 'model_review_selection.json'
SELECTION_ERROR = 'Save only current, active objects without a manual class for model review.'
_BAD = 'The saved mask selection belongs to another measurement or is damaged.'
_TEXT = {
    _BAD: ('Подборка масок повреждена или относится к другой версии измерений.',
           'בחירת המסכות פגומה או שייכת לגרסת מדידות אחרת.'),
    SELECTION_ERROR: (
        'Для проверки модели сохраняйте только актуальные активные объекты без ручного класса.',
        'שמרו לבדיקה רק עצמים עדכניים ופעילים ללא מחלקה ידנית.'),
    'Another window is saving the mask selection. Try again.': (
        'Другое окно сохраняет подборку масок. Повторите попытку.',
        'חלון אחר שומר את בחירת המסכות. נסו שוב.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


def load_review_selection(dataset):
    """Read references only; never infer matching objects in another version."""
    output, _, _, _, indexed, identity = _measurement(dataset)
    path = output / FILENAME
    if path.is_symlink():
        raise ValueError(tr(_BAD))
    if not path.exists():
        return dict(schema_version=1, **identity, object_keys=[])
    try:
        document = json.loads(path.read_text(encoding='utf-8'))
        keys = document['object_keys']
        if (type(document.get('schema_version')) is not int or document['schema_version'] != 1
                or any(document.get(key) != value for key, value in identity.items())
                or not isinstance(keys, list) or any(not isinstance(key, str) or key not in indexed for key in keys)
                or len(set(keys)) != len(keys)):
            raise ValueError()
        return document
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError(tr(_BAD)) from error


def review_selection_rows(dataset, *, project=None):
    """Resolve the pool against live manual labels and active tile ownership."""
    from .service import tile_records
    output, _, _, _, indexed, identity = _measurement(dataset)
    keys = set(load_review_selection(dataset)['object_keys'])
    labels = _load_document(output, indexed, identity, project=project)['labels']
    active = {Path(r['filename']).stem for r in tile_records(dataset) if not r.get('excluded')}
    return [row for key, row in indexed.items()
            if key in keys and key not in labels and row['Tile_Name'] in active]


def save_review_selection(project, dataset_id, tile_name, object_id, selected):
    """Atomically add/remove a reference without changing masks or training targets."""
    from .qt import QtCore
    from .service import results_are_current, tile_records
    dataset = project.get_dataset(dataset_id)
    output, _, _, _, indexed, identity = _measurement(dataset)
    key = object_key(tile_name, object_id)
    if (type(selected) is not bool or key not in indexed
            or Path(project.workspace).resolve() not in output.parents or not results_are_current(dataset)):
        raise ValueError(tr(SELECTION_ERROR))
    path = output / FILENAME
    lock_path = path.with_suffix('.lock')
    if lock_path.is_symlink():
        raise ValueError(tr(_BAD))
    lock = QtCore.QLockFile(str(lock_path))
    if not lock.tryLock(0):
        raise ValueError(tr('Another window is saving the mask selection. Try again.'))
    try:
        document = load_review_selection(dataset)
        if any(document.get(field) != value for field, value in identity.items()):
            raise ValueError(tr(_BAD))
        keys = set(document['object_keys'])
        if selected:
            labels = _load_document(output, indexed, identity, project=project)['labels']
            active = {Path(r['filename']).stem for r in tile_records(dataset) if not r.get('excluded')}
            if key in labels or tile_name not in active:
                raise ValueError(tr(SELECTION_ERROR))
            keys.add(key)
        else:
            keys.discard(key)
        document.update(object_keys=sorted(keys), updated_at=timestamp())
        if _measurement(dataset)[5] != identity or not results_are_current(dataset):
            raise ValueError(tr(_BAD))
        atomic_json(path, document)
        return document
    finally:
        lock.unlock()
