"""Reversible dataset membership changes. Scientific files always stay in place."""
from .i18n import register_translations, tr


_KEY = 'dataset_trash'
_VERSION = 1
_BUSY = 'Finish or stop project processing before removing or restoring a dataset.'
_DAMAGED = 'The dataset list or its trash is inconsistent. Reopen an intact project copy.'
_MISSING = 'The selected dataset is no longer in this list. Refresh the project.'
_PENDING = 'Deletion was interrupted. Finish permanent deletion in the dataset trash.'
_TEXT = {
    _PENDING: ('Удаление прервано. Завершите окончательное удаление в корзине наборов.',
               'המחיקה הופסקה. השלימו את המחיקה לצמיתות בסל המחזור של המערכים.'),
    _BUSY: ('Перед удалением или восстановлением набора завершите или остановите обработку проекта.',
            'לפני הסרה או שחזור של מערך נתונים יש לסיים או לעצור את עיבוד הפרויקט.'),
    _DAMAGED: ('Нарушена целостность списка наборов или корзины. Откройте исправную копию проекта.',
               'יש בעיה ברשימת מערכי הנתונים או בסל המחזור. פתחו עותק תקין של הפרויקט.'),
    _MISSING: ('Выбранного набора больше нет в этом списке. Обновите проект.',
               'מערך הנתונים שנבחר כבר אינו ברשימה זו. רעננו את הפרויקט.'),
}
register_translations({key: values[0] for key, values in _TEXT.items()},
                      hebrew={key: values[1] for key, values in _TEXT.items()})


def _entries(project):
    """Positions count both active and removed datasets, even after multiple removals."""
    extra = getattr(project, '_extra_fields', {})
    if _KEY not in extra:
        return []
    trash = extra[_KEY]
    if (not isinstance(trash, dict) or type(trash.get('version')) is not int
            or trash['version'] != _VERSION or not isinstance(trash.get('items'), list)):
        raise ValueError(tr(_DAMAGED))
    items = trash['items']
    size = len(project.datasets) + len(items)
    occupied = set()
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get('dataset'), dict)
                or type(item.get('position')) is not int or not 0 <= item['position'] < size
                or item['position'] in occupied or item['dataset'].get('status') == 'running'):
            raise ValueError(tr(_DAMAGED))
        occupied.add(item['position'])
    _check_ids(project.datasets, items)
    return items


def _check_ids(datasets, items):
    ids = [d.get('id') for d in datasets] + [item['dataset'].get('id') for item in items]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError(tr(_DAMAGED))


def removed_datasets(project):
    """Return the original records in removal order, with their original identities."""
    return [item['dataset'] for item in _entries(project)]


def all_datasets(project):
    """Include hidden datasets for storage maintenance and archive verification only."""
    return [*project.datasets, *removed_datasets(project)]


def purge_pending(project, dataset_id):
    return any(item.get('purging') and item['dataset']['id'] == dataset_id for item in _entries(project))


def _purge_checkpoint(project, dataset_id, *, finished):
    """Persist intent before unlinking. An interrupted operation remains retryable."""
    project.require_current()
    items = _entries(project)
    target = next((i for i in items if i['dataset']['id'] == dataset_id), None)
    if target is None or (finished and not target.get('purging')):
        raise ValueError(tr(_MISSING))
    if any(d.get('status') == 'running' for d in project.datasets):
        raise ValueError(tr(_BUSY))
    if finished:
        pos = target['position']
        updated = [dict(i, position=i['position'] - int(i['position'] > pos))
                   for i in items if i is not target]
    else:
        updated = [dict(i, purging=True) if i is target else i for i in items]
    old = project._extra_fields.pop(_KEY)
    if updated:
        project._extra_fields[_KEY] = dict(version=_VERSION, items=updated)
    revision = project.revision
    try:
        project.add_history('purge_dataset' if finished else 'purge_dataset_start', dataset_id=dataset_id)
    except Exception:
        if project.revision == revision:
            project._extra_fields[_KEY] = old
        raise


def _change(project, dataset_id, *, restore):
    project.require_current()
    datasets = list(project.datasets)
    items = list(_entries(project))
    if not items:
        _check_ids(datasets, items)
    if any(dataset.get('status') == 'running' for dataset in datasets):
        raise ValueError(tr(_BUSY))
    previous = project.active_dataset_id
    positions = {item['position'] for item in items}
    if restore:
        item = next((entry for entry in items if entry['dataset']['id'] == dataset_id), None)
        if item is None:
            raise ValueError(tr(_MISSING))
        if item.get('purging'):
            raise ValueError(tr(_PENDING))
        dataset, position = item['dataset'], item['position']
        items.remove(item)
        datasets.insert(position - sum(i < position for i in positions), dataset)
        active = dataset_id
    else:
        index = next((i for i, dataset in enumerate(datasets) if dataset['id'] == dataset_id), None)
        if index is None:
            raise ValueError(tr(_MISSING))
        dataset = datasets.pop(index)
        position = index
        for hole in sorted(positions):
            if hole > position:
                break
            position += 1
        items.append(dict(position=position, dataset=dataset))
        active = previous
        if not any(d['id'] == previous for d in datasets):
            active = datasets[min(index, len(datasets)-1)]['id'] if datasets else None

    # Publish one JSON revision through the normal history and SQLite checkpoint.
    # Preserve list identity for open views and undo the in-memory change on failure.
    revision = project.revision
    before = project.datasets[:]
    extra = project._extra_fields
    old_trash = extra.get(_KEY)
    if items:
        extra[_KEY] = dict(version=_VERSION, items=items)
    else:
        extra.pop(_KEY)
    project.datasets[:] = datasets
    project.active_dataset_id = active
    try:
        project.add_history('restore_dataset' if restore else 'remove_dataset',
                            dataset_id=dataset_id, position=position)
    except Exception:
        if project.revision == revision:
            project.datasets[:] = before
            project.active_dataset_id = previous
            if old_trash is None:
                extra.pop(_KEY, None)
            else:
                extra[_KEY] = old_trash
        raise
    return dataset


def remove_dataset(project, dataset_id):
    """Remove exactly one dataset from the working list without changing its files."""
    return _change(project, dataset_id, restore=False)


def restore_dataset(project, dataset_id):
    """Restore at the original position and activate the same dataset ID."""
    return _change(project, dataset_id, restore=True)
