"""Immutable, independently versioned secondary measurements of exact masks."""
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import uuid

from src.mask_metrics import INTENSITY_FIELDS, METHODS, METRIC_FIELDS
from src.tile_edits import file_sha256
from .export_safety import publish_new, require_export_folder
from . import service
from .i18n import register_translations, tr
from .mask_measurement_inputs import inputs_are_current, iter_measurements
from .project import timestamp
from .provenance import runtime_provenance
from .storage_names import filesystem_path, version_path


_VERSION = 'pixel-cells-v2'
_FORMAT = 'solodata-mask-measurements-v1'
_IDENTITY = ('Tile_Name', 'Object_ID', 'status', 'reason')
_FILTERS = ('area_px2', 'circularity', 'touches_source_edge')
_CHANGED = 'The measurement inputs changed. Refresh the dataset and measure again.'
_INVALID = 'Choose valid measurement fields and existing objects without duplicates.'
_BAD_REPORT = 'This measurement report is missing or damaged. Choose another version or measure again.'
_OUTPUT = 'Choose an existing export folder outside the scientific data directories.'
_TEXT = {
    _CHANGED: ('Исходные данные изменились. Обновите набор и выполните измерение заново.',
               'נתוני הקלט השתנו. יש לרענן את מערך הנתונים ולמדוד שוב.'),
    _INVALID: ('Выберите доступные показатели и существующие объекты без повторов.',
               'בחרו מדדים זמינים ועצמים קיימים ללא כפילויות.'),
    _BAD_REPORT: ('Отчёт отсутствует или повреждён. Выберите другую версию или повторите измерение.',
                  'דוח המדידות חסר או פגום. בחרו גרסה אחרת או מדדו שוב.'),
    _OUTPUT: ('Выберите существующую папку экспорта за пределами каталогов научных данных.',
              'יש לבחור תיקיית ייצוא קיימת מחוץ לתיקיות הנתונים המדעיים.'),
    'Measuring saved masks': ('Измерение сохранённых масок', 'מדידת מסכות שמורות'),
    'Exporting mask measurements': ('Экспорт измерений масок', 'ייצוא מדידות מסכות'),
}
register_translations({key: pair[0] for key, pair in _TEXT.items()},
                      hebrew={key: pair[1] for key, pair in _TEXT.items()})


def _key(row):
    return row['Tile_Name'], int(row['Object_ID'])


def _selection(rows, requested):
    available = {_key(row) for row in rows}
    if not available or len(available) != len(rows):
        raise ValueError(tr(_INVALID))
    if requested is None:
        return available
    if not isinstance(requested, (list, tuple)) or not requested:
        raise ValueError(tr(_INVALID))
    found = set()
    for pair in requested:
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or
                type(pair[0]) is not str or type(pair[1]) is not int or
                tuple(pair) not in available or tuple(pair) in found):
            raise ValueError(tr(_INVALID))
        found.add(tuple(pair))
    return found


def _fields(fields):
    if (not isinstance(fields, (list, tuple)) or not fields or
            any(key not in METRIC_FIELDS for key in fields) or len(fields) != len(set(fields))):
        raise ValueError(tr(_INVALID))
    return list(fields)


def filter_reasons(rows, filters):
    """Use identical inclusive limits and localized search in the UI and export audit."""
    query = filters.get('search', '')
    status, edge = filters.get('status'), filters.get('touches_source_edge')
    if (not isinstance(query, str) or status not in (None, 'ok', 'geometry_only', 'rejected')
            or edge is not None and type(edge) is not bool):
        raise ValueError(tr(_INVALID))
    limits = {}
    for key, field in (('area', 'area_px2'), ('circularity', 'circularity')):
        low, high = filters.get(key + '_min'), filters.get(key + '_max')
        if low is None and high is None:
            continue
        maximum = 1 if key == 'circularity' else math.inf
        for bound in (low, high):
            if bound is not None and (type(bound) not in (float, int)
                    or key == 'area' and type(bound) is not int or not math.isfinite(bound)):
                raise ValueError(tr(_INVALID))
        low = 0 if low is None else low
        high = maximum if high is None else high
        if not 0 <= low <= high <= maximum:
            raise ValueError(tr(_INVALID))
        limits[field] = low, high
    query = query.strip().casefold()
    reasons = {r['reason'] for r in rows if r.get('reason')} if query else set()
    matching = {s for s in reasons if any(query in tr(s, lang).casefold() for lang in ('en', 'ru', 'he'))}
    for row in rows:
        excluded = []
        if status and row['status'] != status:
            excluded.append('status')
        if edge is not None and row.get('touches_source_edge') != edge:
            excluded.append('touches_source_edge')
        for key, (low, high) in limits.items():
            value = row.get(key)
            if value is None:
                excluded.append(key + '_missing')
            elif value < low:
                excluded.append(key + '_below_min')
            elif value > high:
                excluded.append(key + '_above_max')
        if (query and query not in row['Tile_Name'].casefold() and query not in str(row['Object_ID'])
                and row.get('reason') not in matching):
            excluded.append('search')
        yield row, excluded


def _write_json(path, document):
    with path.open('w', encoding='utf-8') as stream:
        json.dump(document, stream, ensure_ascii=False, allow_nan=False, indent=2)


def _directory(project):
    # Keep references relative so that a copied project never reads the old report.
    root = Path(project.workspace).resolve()
    target = root / 'measurements' / 'Extended'
    if target.resolve() != target:
        raise ValueError(tr(_BAD_REPORT))
    return target


def _validate_overlay(overlay):
    if (not isinstance(overlay, dict) or type(overlay['tied']) is not bool
            or not isinstance(overlay['supports'], list) or len(overlay['supports']) != 2):
        raise ValueError
    for segment in [overlay['maximum'], overlay['minimum'], *overlay['supports']]:
        if not isinstance(segment, list) or len(segment) != 2:
            raise ValueError
        for point in segment:
            if (not isinstance(point, list) or len(point) != 2
                    or any(type(x) not in (int, float) or not abs(x) <= 2**31 for x in point)):
                raise ValueError


def read_report(project, dataset, report_id=None):
    """Resolve only issued version names. Corrupt reports never hide the feature table."""
    versions = dataset.get('mask_measurements', [])
    if not versions and report_id is None:
        return None
    try:
        ref = next(r for r in reversed(versions) if report_id is None or r['id'] == report_id)
        relative = ref['path']
        if not re.fullmatch(r'measurements/Extended/MaskMetrics_[0-9]{3,}/manifest\.json', relative):
            raise ValueError
        path = _directory(project) / Path(relative).parent.name / 'manifest.json'
        if path.resolve() != path:
            raise ValueError
        data = filesystem_path(path).read_bytes()
        if hashlib.sha256(data).hexdigest() != ref['sha256']:
            raise ValueError
        result = json.loads(data)
        if (result['format'] != _FORMAT or result['id'] != ref['id'] or
                result['dataset_id'] != dataset['id'] or not result['measurement_signature'] or
                not isinstance(result['rows'], list) or not isinstance(result['inputs'], dict)):
            raise ValueError
        fields = _fields(result['fields'])
        for row in result['rows']:
            if (type(row['Tile_Name']) is not str or type(row['Object_ID']) is not int or
                    not 0 < row['Object_ID'] <= 2_147_483_647 or
                    row['status'] not in ('ok', 'geometry_only', 'rejected') or
                    type(row['reason']) is not str or not isinstance(row['provenance'], dict)):
                raise ValueError
            if 'feret_overlay' in row['provenance']:
                _validate_overlay(row['provenance']['feret_overlay'])
            for key in (*fields, *_FILTERS):
                value = row[key]
                if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
                    raise ValueError
        _selection(result['rows'], None)
        return result
    except (OSError, ValueError, TypeError, OverflowError, KeyError, StopIteration) as exc:
        raise ValueError(tr(_BAD_REPORT)) from exc


def current(project, dataset, report):
    """Check active source revision, labels, tile inclusion, edits and individual artifacts."""
    return bool(report and report['dataset_id'] == dataset['id']
                and report['measurement_signature'] == dataset.get('measurement_signature')
                and service.results_are_current(dataset)
                and inputs_are_current(project, report['inputs']))


def measure_masks(project, dataset_id, expected_signature, fields, object_keys=None,
                  progress=None, cancelled=None):
    service._check_cancel(cancelled)
    dataset = project.get_dataset(dataset_id)
    if not expected_signature or expected_signature != dataset.get('measurement_signature'):
        raise ValueError(tr(_CHANGED))
    columns = _fields(fields)
    _, rows = service.read_results(dataset)
    selected = _selection(rows, object_keys)
    measures, snapshots = [], {}
    kept = (*_IDENTITY, 'provenance', *dict.fromkeys(columns + list(_FILTERS)))
    total = len(selected)
    service._event(progress, 'measure_masks', '', current=0, total=total)
    for row in iter_measurements(project, dataset, rows, selected, snapshots=snapshots,
                                 include_intensity=bool(set(columns).intersection(INTENSITY_FIELDS)),
                                 save_calipers=any(k.startswith('feret_') for k in columns),
                                 cancelled=cancelled):
        service._check_cancel(cancelled)
        measures.append({k: row[k] for k in kept})
        if len(measures) % max(1, total // 100) == 0 or len(measures) == total:
            service._event(progress, 'measure_masks', '', current=len(measures), total=total)
    service._check_cancel(cancelled)
    if len(measures) != total or {_key(row) for row in measures} != selected:
        raise ValueError(tr(_CHANGED))
    report = dict(format=_FORMAT, id=uuid.uuid4().hex, method_version=_VERSION,
                  dataset_id=dataset_id, source_id=dataset.get('source_id'), created_at=timestamp(),
                  measurement_signature=expected_signature, fields=columns,
                  methods={k: METHODS[k] for k in kept if k in METHODS},
                  coordinates='zero_based_source_xy_with_integer_pixel_centres',
                  rows=measures, inputs=snapshots, runtime=runtime_provenance())
    parent = _directory(project)
    parent.mkdir(parents=True, exist_ok=True)
    target = version_path(parent, 'MaskMetrics')
    with tempfile.TemporaryDirectory(dir=parent, prefix='.measuring_') as stage:
        bundle = Path(stage) / 'bundle'
        bundle.mkdir()
        manifest = bundle / 'manifest.json'
        _write_json(manifest, report)
        ref = dict(id=report['id'], path=(target/'manifest.json').relative_to(project.workspace).as_posix(),
                   sha256=file_sha256(manifest), created_at=report['created_at'], count=total)
        if not current(project, dataset, report):
            raise ValueError(tr(_CHANGED))
        service._check_cancel(cancelled)
        bundle.rename(target)
    # The JSON commit points only to a complete immutable directory. If it fails,
    # preserve the previous references and leave the unreferenced result intact.
    versions = dataset.setdefault('mask_measurements', [])
    versions.append(ref)
    previous = len(project.history)
    try:
        project.add_history('measure_masks', dataset_id=dataset_id, report_id=report['id'], count=total)
    except Exception:
        del project.history[previous:]
        versions.pop()
        if not versions:
            dataset.pop('mask_measurements', None)
        raise
    return dict(status='completed', dataset_id=dataset_id, report_id=report['id'], count=total)


def _export_directory(project, destination):
    if not destination:
        raise ValueError(tr(_OUTPUT))
    folder = require_export_folder(destination, project=project)
    root = Path(project.workspace).resolve()
    if not folder.is_dir() or (folder.is_relative_to(root) and folder != root and
            folder.relative_to(root).parts[0].casefold() in {
                'measurements', 'sources', 'annotations', 'runs', 'datasets', 'models', 'jobs', 'previews'}):
        raise ValueError(tr(_OUTPUT))
    if any(folder.is_relative_to(Path(ds[k]).resolve()) for ds in project.datasets
           for k in ('path', 'raw_path', 'labels_dir', 'results_dir') if ds.get(k)):
        raise ValueError(tr(_OUTPUT))
    return folder


def export_measurements(project, dataset_id, report_id, destination, object_keys, filters,
                        progress=None, cancelled=None):
    """Export the exact visible row set from disk, never calculations supplied by the UI."""
    from openpyxl import Workbook
    from .workbook_style import append_styled_table

    service._check_cancel(cancelled)
    dataset = project.get_dataset(dataset_id)
    report = read_report(project, dataset, report_id)
    if not report_id or not current(project, dataset, report):
        raise ValueError(tr(_CHANGED))
    if object_keys is None or not isinstance(filters, dict):
        raise ValueError(tr(_INVALID))
    chosen = _selection(report['rows'], object_keys)
    rows, excluded = [], []
    for row, reasons in filter_reasons(report['rows'], filters):
        if _key(row) in chosen:
            if reasons:
                raise ValueError(tr(_INVALID))
            rows.append(row)
        else:
            excluded.append(dict(Tile_Name=row['Tile_Name'], Object_ID=row['Object_ID'],
                                 reasons=reasons or ['not_selected']))
    if len(rows) >= 1_048_576:
        raise ValueError(tr('Too many rows for one Excel sheet. Export CSV instead.'))
    fields = [*_IDENTITY, *report['fields']]
    folder = _export_directory(project, destination)
    target = version_path(folder, 'MaskMeasurements')
    service._event(progress, 'export_mask_measurements', '', current=0, total=3)
    with tempfile.TemporaryDirectory(dir=folder, prefix='.export_') as stage:
        bundle = Path(stage) / 'bundle'
        bundle.mkdir()
        csv_path, book_path = bundle / 'measurements.csv', bundle / 'measurements.xlsx'
        with csv_path.open('w', newline='', encoding='utf-8-sig') as handle:
            writer = csv.DictWriter(handle, fields, extrasaction='ignore')
            writer.writeheader()
            for row in rows:
                service._check_cancel(cancelled)
                writer.writerow(row)
        service._event(progress, 'export_mask_measurements', '', current=1, total=3)
        service._check_cancel(cancelled)
        workbook = Workbook(write_only=True)
        values = ([r[k] for k in fields] for r in rows)
        append_styled_table(workbook.create_sheet('Measurements'), fields, values,
                            integer_fields={'Object_ID', 'area_px2', 'intensity_count', 'intensity_sum'})
        append_styled_table(workbook.create_sheet('Methods'), ['key', 'unit', 'method'],
                            ([k, report['methods'][k]['unit'], report['methods'][k]['method']]
                             for k in report['fields']))
        workbook.save(book_path)
        service._event(progress, 'export_mask_measurements', '', current=2, total=3)
        service._check_cancel(cancelled)
        # Exclude file revision tokens and paths for unrelated objects from portable exports.
        portable = {k: v for k, v in report.items() if k not in ('inputs', 'rows')}
        portable.update(format='solodata-mask-export-v1', filters=filters, rows=rows, excluded=excluded,
                        total_before_filter=len(report['rows']), exported_at=timestamp(),
                        files={path.name: file_sha256(path) for path in (csv_path, book_path)})
        _write_json(bundle / 'manifest.json', portable)
        if not current(project, dataset, report):
            raise ValueError(tr(_CHANGED))
        service._check_cancel(cancelled)
        publish_new(bundle, target, project=project)
    return dict(status='completed', path=str(target), count=len(rows))
