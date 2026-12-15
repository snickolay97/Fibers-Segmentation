"""Resolve per-source calibration without rewriting immutable factory defaults."""
import math

from src.app_settings import PipelineSettings
from src.image_io import inspect_tiff


def calibration_mode(project, settings=None):
    """Interpret older projects with a saved pixel size as manual overrides."""
    stored = getattr(project, '_extra_fields', {}).get('calibration_mode')
    if stored in ('auto', 'manual'):
        return stored
    return 'manual' if (settings or project.settings).get('pixel_size_um') is not None else 'auto'


def _positive(value):
    try:
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    except OverflowError:
        return False


def _same_scale(settings, expected):
    value = settings.get('pixel_size_um')
    return value == expected and (value is None or _positive(value))


def _supports_scale(record, value, manual):
    """Check the resolved scalar against its recorded evidence, including both axes."""
    if not isinstance(record, dict) or not _same_scale(record, value):
        return False
    if record.get('mode') not in (None, 'manual' if manual else 'auto'):
        return False
    if value is None:
        return record.get('status') != 'valid'
    if manual:
        return record.get('status') in (None, 'manual', 'valid')
    if record.get('status') != 'valid':
        return False
    if 'x_um' not in record and 'y_um' not in record:
        return True
    x, y = record.get('x_um'), record.get('y_um')
    return _positive(x) and _positive(y) and x == value and math.isclose(x, y, rel_tol=1e-6)


def _preparation(dataset, manifest):
    """Resolve only persisted evidence. The manifest travels with imported tiles."""
    run = manifest.get('run_info') or {}
    if not isinstance(run, dict):
        run = {'calibration': {'status': 'conflict'}}
    saved = run.get('settings') or {}
    # Older imports used the receiving project's defaults if no settings were
    # supplied by the manifest. Those defaults do not identify the original plane.
    local = {} if dataset.get('imported') else dataset.get('settings') or {}
    if not isinstance(saved, dict) or not isinstance(local, dict):
        return dict(channel=0, plane=0, pixel_size_um=None), dict(mode='auto', status='conflict', pixel_size_um=None)
    plane = {key: saved.get(key, local.get(key, 0)) for key in ('channel', 'plane')}
    conflict = any(key in local and (type(local[key]) is not int or local[key] != plane[key]) for key in plane)
    records = [value for value in (run.get('calibration'), dataset.get('calibration')) if value]
    manual = bool(records and isinstance(records[0], dict) and records[0].get('mode') == 'manual')
    # The original TIFF metadata is diagnostic only for an explicit manual setting.
    source = run.get('source_image') or {}
    metadata = source.get('calibration') if isinstance(source, dict) else {'status': 'conflict'}
    if metadata and not manual:
        records.append(metadata)
    if records and not isinstance(records[0], dict):
        calibration = dict(mode='auto', status='conflict', pixel_size_um=None)
    elif records:
        calibration = dict(records[0], mode='manual' if manual else 'auto')
    else:
        # Legacy standalone datasets may have just a saved scalar, without axes.
        value = saved.get('pixel_size_um', local.get('pixel_size_um'))
        calibration = dict(mode='manual' if value is not None else 'auto', pixel_size_um=value,
                           status='valid' if value is not None else 'missing',
                           source='Saved dataset calibration' if value is not None else None)
    value = calibration.get('pixel_size_um')
    if (conflict or (value is not None and not _positive(value))
            or any(not _supports_scale(item, value, manual) for item in records)
            or any('pixel_size_um' in item and not _same_scale(item, value) for item in (saved, local))):
        calibration.update(status='conflict', pixel_size_um=None)
    plane['pixel_size_um'] = calibration.get('pixel_size_um')
    return plane, calibration


def imported_options(manifest):
    """Keep the preparing run's settings, never the importing project's defaults."""
    fields, calibration = _preparation({}, manifest)
    run = manifest.get('run_info')
    settings = run.get('settings') if isinstance(run, dict) else None
    return dict(settings, **fields) if isinstance(settings, dict) else fields, calibration


def measurement_matches_preparation(dataset, run, manifest=None):
    """Verify source units before using or extending a previous measurement."""
    if manifest is None:
        from .service import dataset_manifest
        manifest = dataset_manifest(dataset)
    fields, calibration = _preparation(dataset, manifest)
    if not isinstance(run, dict):
        return False
    settings = run.get('settings', {})
    if not isinstance(settings, dict) or not _same_scale(settings, fields['pixel_size_um']):
        return False
    if any(type(settings.get(key, 0)) is not int or settings.get(key, 0) != fields[key]
           for key in ('channel', 'plane')):
        return False
    evidence = run.get('calibration')
    return evidence is None or _supports_scale(evidence, fields['pixel_size_um'], calibration['mode'] == 'manual')


def source_options(project, settings, source=None, dataset=None):
    """Inspect a TIFF for new work only. Existing tiles keep their own scale and plane."""
    options = PipelineSettings.from_dict(settings).to_dict()
    if dataset is not None:
        from .service import dataset_manifest
        fields, calibration = _preparation(dataset, dataset_manifest(dataset))
        options.update(fields)
        return PipelineSettings.from_dict(options), calibration
    mode = calibration_mode(project, options)
    if mode == 'manual':
        return PipelineSettings.from_dict(options), dict(mode=mode, source='manual', pixel_size_um=options['pixel_size_um'])
    calibration = inspect_tiff(source['path'])['calibration'] if source else {}
    options['pixel_size_um'] = calibration.get('pixel_size_um') if calibration.get('status') == 'valid' else None
    return PipelineSettings.from_dict(options), dict(calibration, mode=mode)
