"""Immutable defaults and input limits for portable, declarative recipes."""
from types import MappingProxyType

RECIPE_VERSION = 1
RECIPE_DEFAULTS = MappingProxyType(dict(
    channel=0, plane=0, review=True, bounds=None, max_index=2**31 - 1,
    max_components=10_000, max_recipe_bytes=64 * 1024, max_manifest_bytes=2 * 1024**2,
))
