"""Local Windows pilot profile, version 1. No project or machine-specific data."""
from types import MappingProxyType

from src.default_settings import DEFAULTS_VERSION, factory_defaults
from src.desktop.editor_preferences import write_profile, write_factory_profile

PILOT_PROFILE_VERSION = 1
OVERRIDES = MappingProxyType(dict(target_size=1024, enable_gamma=False))


def initialize(preferences):
    if DEFAULTS_VERSION != 4:
        raise RuntimeError("Review the pilot profile for this catalog")
    values = factory_defaults()
    values.update(OVERRIDES)
    if not preferences.contains('personal_scientific_settings'):
        write_profile(preferences, dict(processing=values, calibration_mode='auto'))
    if not preferences.contains('local_factory_processing_settings'):
        write_factory_profile(preferences, values, 'auto')
