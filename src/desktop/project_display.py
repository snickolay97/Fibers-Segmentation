"""Human-readable labels for project records, using their order in the project."""
from pathlib import PureWindowsPath

from .i18n import tr


def _numbered_name(record, number, fallback):
    name = record.get('name')
    if not name or name == record.get('id'):
        name = PureWindowsPath(record.get('path') or '').name
    if not name or name == record.get('id'):
        name = tr(fallback)
    return f'{number}. {name}'


def dataset_display_name(record, number):
    return _numbered_name(record, number, 'Dataset')


def source_display_name(record, number):
    return _numbered_name(record, number, 'TIFF')
