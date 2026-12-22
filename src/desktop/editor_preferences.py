"""Validated personal defaults kept separate from the immutable factory catalogs."""

import json
import math

from src.app_settings import PipelineSettings
from src.default_settings import ANNOTATION_DEFAULTS, EDITOR_DEFAULTS, MASK_EDITOR_DEFAULTS, TILE_PAIR_DEFAULTS


EDITOR_LIMITS = {
    'tile': {'erase_radius': (0, 150), 'paint_radius': (0, 150),
             'background_radius': (1, 85), 'gamma': (.25, 4.)},
    'mask': {'connection_width': (1, 101), 'brush_width': (1, 101),
             'search_margin': (4, 256)},
}
_CATALOGS = {'tile': EDITOR_DEFAULTS, 'mask': MASK_EDITOR_DEFAULTS}
_KEY = 'personal_scientific_settings'
_LOCAL_FACTORY = 'local_factory_processing_settings'
_MASK_OPTIONS = ('annotate_native_tiles', 'export_native_dataset')


def editor_factory(kind):
    """Expose editable initial values, excluding fixed safety limits."""
    values = {key: _CATALOGS[kind][key] for key in EDITOR_LIMITS[kind]}
    if kind == 'mask':
        values.update({key: ANNOTATION_DEFAULTS[key] for key in _MASK_OPTIONS})
        values.update(TILE_PAIR_DEFAULTS)
    return values


def editor_value(kind, key, value):
    if kind == 'mask' and (key in _MASK_OPTIONS or key in TILE_PAIR_DEFAULTS):
        if type(value) is not bool:
            raise ValueError(key)
        return value
    default = _CATALOGS[kind][key]
    low, high = EDITOR_LIMITS[kind][key]
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(key)
    if type(default) is int and type(value) is not int:
        raise ValueError(key)
    if kind == 'mask' and key in ('brush_width', 'connection_width') and value % 2 == 0:
        raise ValueError(key)
    return value


def _read_object(preferences, key):
    try:
        data = json.loads(preferences.value(key, '{}'))
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _processing_profile(data):
    try:
        processing = PipelineSettings.from_dict(data.get('processing')).to_dict()
    except ValueError:
        return dict(processing=PipelineSettings().to_dict(), calibration_mode='auto')
    mode = 'manual' if data.get('calibration_mode') == 'manual' else 'auto'
    if mode == 'auto':
        processing['pixel_size_um'] = None
    return dict(processing=processing, calibration_mode=mode)


def read_factory_profile(preferences):
    """Load the local reset target, falling back to the shipped catalog."""
    return _processing_profile(_read_object(preferences, _LOCAL_FACTORY))


def write_factory_profile(preferences, processing, calibration_mode):
    values = dict(processing=processing, calibration_mode=calibration_mode)
    preferences.setValue(_LOCAL_FACTORY, json.dumps(values, allow_nan=False))


def read_profile(preferences):
    """An invalid personal value falls back locally without touching saved projects."""
    data = _read_object(preferences, _KEY)
    result = {}
    for kind in EDITOR_LIMITS:
        result[kind] = editor_factory(kind)
        stored = data.get(kind)
        if isinstance(stored, dict):
            for key, value in stored.items():
                if key in result[kind]:
                    try:
                        result[kind][key] = editor_value(kind, key, value)
                    except ValueError:
                        pass
    result.update(_processing_profile(data))
    return result


def write_profile(preferences, values):
    preferences.setValue(_KEY, json.dumps(values, allow_nan=False))
