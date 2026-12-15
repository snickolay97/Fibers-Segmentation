"""Versioned defaults and limits for native-grid draft layers."""
from types import MappingProxyType


CLASSIC_VERSION = 1
MAX_PIXELS = 8_000_000
MAX_PARTICLES = 250_000
DEFAULTS = MappingProxyType(dict(
    background='none', radius=5, filter='none', filter_radius=1, outlier_delta=20,
    method='otsu', low=1, high=65535, polarity='bright', morphology='none',
    morph_radius=1, min_area=1, max_area=0, min_circularity=0, exclude_source=False,
    exclude_roi=False,
))
CHOICES = MappingProxyType(dict(
    background=('none', 'rolling_ball', 'paraboloid', 'opening'),
    filter=('none', 'median', 'gaussian', 'outliers'),
    method=('manual', 'otsu', 'li', 'triangle', 'yen'),
    polarity=('bright', 'dark'),
    morphology=('none', 'erode', 'dilate', 'open', 'close', 'fill'),
))
LIMITS = MappingProxyType(dict(
    radius=(1, 64), filter_radius=(1, 5), outlier_delta=(0, 65535), low=(0, 65535),
    high=(0, 65535), morph_radius=(1, 16), min_area=(1, MAX_PIXELS), max_area=(0, MAX_PIXELS),
    min_circularity=(0, 100),
))
# Context required by opening followed by the largest Gaussian kernel.
MARGIN = 2*LIMITS['radius'][1] + 4*LIMITS['filter_radius'][1]
MAX_CROP_SIDE = int(MAX_PIXELS**0.5) - 2*MARGIN
