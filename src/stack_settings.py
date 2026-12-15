"""Immutable settings for the stand-alone SoLoImage TIFF stack viewer."""

from types import MappingProxyType


STACK_DEFAULTS_VERSION = 1
STACK_DEFAULTS = MappingProxyType(dict(
    memory_mib=512,
    max_preview_side=1600,
    max_profile_samples=250_000,
    method='plane',
    roi_size=1,
))
