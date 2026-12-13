"""Read the common instance benchmark's model-grid summaries without loading models."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from .i18n import register_translations, tr
from .model_catalog import INSTANCE_MODEL_IDS


_TEXT = {
    'Choose a folder containing result.json and metrics.json from the same evaluation.': (
        'Выберите папку с result.json и metrics.json от одной оценки.',
        'בחרו תיקייה עם result.json ו־metrics.json מאותה הערכה.'),
    'Cannot read {name}. Use valid UTF-8 JSON up to {limit} MiB.': (
        'Не удалось прочитать {name}. Нужен корректный JSON в UTF-8 размером до {limit} МиБ.',
        'לא ניתן לקרוא את {name}. נדרש JSON תקין בקידוד UTF-8 בגודל של עד {limit} MiB.'),
    'Select an evaluate or smoke report from a supported instance segmentation model.': (
        'Выберите отчёт evaluate или smoke для поддерживаемой модели сегментации экземпляров.',
        'בחרו דוח evaluate או smoke ממודל נתמך לפילוח עצמים נפרדים.'),
    'The report is incomplete or inconsistent. Check {field} in the original JSON files.': (
        'Отчёт неполный или противоречивый. Проверьте поле {field} в исходных файлах JSON.',
        'הדוח חסר או מכיל סתירות. בדקו את השדה {field} בקובצי ה־JSON המקוריים.'),
}
register_translations({key: pair[0] for key, pair in _TEXT.items()},
                      hebrew={key: pair[1] for key, pair in _TEXT.items()})

MAX_REPORT_MIB = 32
_FILES = ('result.json', 'metrics.json')
COMPARISON_FIELDS = ('command', 'fixture_only', 'dataset_hash', 'split', 'sample_ids',
                     'size', 'gt', 'threshold', 'boundary_tolerance', 'protocol')


@dataclass(frozen=True)
class InstanceReport:
    """All scores refer to the model grid. Matched overlap scores exclude misses."""

    path: Path
    backend: str
    command: str
    split: str
    fixture_only: bool
    dataset_hash: str
    sample_ids: tuple[str, ...]
    size: int
    threshold: float
    mask_ap: float | None
    ap50: float | None
    ap75: float | None
    f1: float | None
    dice: float | None
    iou: float | None
    gt: int
    tp: int
    fp: int
    fn: int
    boundary_tolerance: int
    boundary_f1: float | None
    protocol: str

    @property
    def comparison_key(self):
        # Equal-score detections retain their input order in the benchmark.
        return tuple(getattr(self, field) for field in COMPARISON_FIELDS)

    def differences(self, other):
        return [field for field, a, b in zip(COMPARISON_FIELDS, self.comparison_key, other.comparison_key)
                if a != b]


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


def _read_json(path):
    try:
        limit = MAX_REPORT_MIB * 1024 * 1024
        if path.stat().st_size > limit:
            raise ValueError
        with path.open('rb') as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError
        obj = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique_keys,
                         parse_float=_finite, parse_constant=_finite)
        if not isinstance(obj, dict):
            raise ValueError
        return obj
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        raise ValueError(tr('Cannot read {name}. Use valid UTF-8 JSON up to {limit} MiB.',
                            name=path.name, limit=MAX_REPORT_MIB)) from exc


def _require(condition, field):
    if not condition:
        raise ValueError(tr('The report is incomplete or inconsistent. Check {field} in the original JSON files.',
                            field=field))


def _integer(data, field, minimum=0):
    value = data.get(field)
    _require(type(value) is int and value >= minimum, field)
    return value


def _score(data, field, *, defined=True):
    value = data.get(field)
    if not defined:
        _require(field in data and value is None, field)
        return None
    _require(type(value) in (int, float) and 0 <= value <= 1, field)
    return float(value)


def read_report(path):
    """Accept a benchmark run directory or either member of its two-file summary.

    Only fixed sibling JSON files are read. Paths, checkpoints and imports named
    inside a report are never followed. No benchmark runtime is needed.
    """
    try:
        selected = Path(path)
        if selected.is_file() and selected.name in _FILES:
            selected = selected.parent
        folder = selected.resolve(strict=True)
        if not folder.is_dir() or any((folder / f).is_symlink() or not (folder / f).is_file() for f in _FILES):
            raise ValueError
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise ValueError(tr('Choose a folder containing result.json and metrics.json from the same evaluation.')) from exc

    result = _read_json(folder / 'result.json')
    command, backend = result.get('command'), result.get('backend')
    if command not in ('evaluate', 'smoke') or backend not in INSTANCE_MODEL_IDS:
        raise ValueError(tr('Select an evaluate or smoke report from a supported instance segmentation model.'))
    dataset_hash = result.get('dataset_hash')
    _require(isinstance(dataset_hash, str) and re.fullmatch('[0-9a-f]{64}', dataset_hash), 'dataset_hash')
    size = _integer(result, 'size', 1)
    n = _integer(result, 'samples', 1)
    metrics = _read_json(folder / 'metrics.json')
    split, fixture = metrics.get('split'), metrics.get('fixture_only')
    _require(split in ('train', 'val', 'test'), 'split')
    _require(type(fixture) is bool and (command != 'smoke' or (fixture and split == 'val')), 'fixture_only')
    ids = metrics.get('sample_ids')
    _require(isinstance(ids, list) and len(ids) == n and
             all(isinstance(key, str) and key.strip() and key.isprintable() for key in ids)
             and len(set(ids)) == n, 'sample_ids')
    # Reject conflicting metadata if a field is repeated across the pair.
    for field in ('command', 'backend', 'dataset_hash', 'size', 'samples', 'fixture_only', 'split', 'sample_ids'):
        if field in result and field in metrics:
            _require(type(result[field]) is type(metrics[field]) and result[field] == metrics[field], field)
    model = metrics.get('model')
    _require(isinstance(model, dict) and model.get('split') == split, 'model.split')
    _require(_integer(model, 'samples', 1) == n, 'model.samples')
    if 'samples_detail' in model:
        details = model['samples_detail']
        _require(isinstance(details, list) and len(details) == n and
                 all(isinstance(row, dict) and row.get('id') == key for row, key in zip(details, ids)),
                 'model.samples_detail')
    protocol = metrics.get('protocol')
    _require(isinstance(protocol, dict), 'protocol')
    threshold = _score(metrics, 'operating_threshold')
    _require(_score(protocol, 'confidence_threshold') == threshold, 'protocol.confidence_threshold')
    tolerance = _integer(protocol, 'boundary_tolerance_pixels')
    # Preserve all method descriptions, including any future changes, for comparison.
    methods = {k: v for k, v in protocol.items() if k not in ('confidence_threshold', 'boundary_tolerance_pixels')}
    _require('ap' in methods and all(isinstance(v, str) and v.strip() for v in methods.values()), 'protocol')

    gt = _integer(model, 'gt')
    tp, fp, fn = (_integer(model, key) for key in ('tp', 'fp', 'fn'))
    _require(tp + fn == gt, 'model.gt')
    matched = model.get('matched')
    _require(isinstance(matched, dict) and _integer(matched, 'count') == tp, 'model.matched.count')
    ap = _score(model, 'mask_ap', defined=gt > 0)
    _require(_score(result, 'mask_ap', defined=gt > 0) == ap, 'mask_ap')
    denominator = 2 * tp + fp + fn
    f1 = _score(model, 'f1', defined=denominator > 0)
    if denominator:
        _require(math.isclose(f1, (2 * tp) / denominator, abs_tol=1e-12), 'model.f1')

    return InstanceReport(
        path=folder, backend=backend, command=command, split=split, fixture_only=fixture,
        dataset_hash=dataset_hash, sample_ids=tuple(ids), size=size, threshold=threshold,
        mask_ap=ap, ap50=_score(model, 'ap50', defined=gt > 0), ap75=_score(model, 'ap75', defined=gt > 0),
        f1=f1, gt=gt, tp=tp, fp=fp, fn=fn, dice=_score(matched, 'dice', defined=tp > 0),
        iou=_score(matched, 'iou', defined=tp > 0),
        boundary_tolerance=tolerance, boundary_f1=_score(matched, 'boundary_f1', defined=tp > 0),
        protocol=json.dumps(methods, sort_keys=True, separators=(',', ':')),
    )
