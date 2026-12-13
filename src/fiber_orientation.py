"""Length-weighted axial statistics and an independent intensity-based reference."""
import math

import cv2
import numpy as np

from .default_settings import FIBER_DEFAULTS

_BINS = FIBER_DEFAULTS['orientation_bins']
_BIN = 180. / _BINS
# Reconstruct the 5x5 inverse-radius gradient stencil analytically.
# Reference: fiji/Directionality 738176d, local_gradient_orientation.
_Y, _X = np.mgrid[-2:3, -2:3]
_KERNEL = 20 * _X / np.maximum(1, _X**2 + _Y**2)


def _histogram(x, y_up, weight):
    angle = np.degrees(np.arctan2(y_up, x)) % 180.
    # The two traversals can straddle an exact bin edge by a few ulps.
    bins = angle / _BIN
    nearest = np.rint(bins)
    indices = np.floor(np.where(np.abs(bins-nearest) < 1e-12, nearest, bins)).astype(np.int32) % _BINS
    return np.bincount(indices.ravel(), weights=weight.ravel(), minlength=_BINS)


def _fractions(values):
    total = math.fsum(values)
    return (values/total).tolist() if total else [None] * _BINS


def tangent_distribution(points, scale=(1., 1.)):
    """Use every nonzero segment once. Opposite traversal gives the same direction."""
    xy = np.asarray(points, np.float64)
    scale = np.asarray(scale, np.float64)
    if scale.shape != (2,) or not np.isfinite(scale).all() or np.any(scale <= 0):
        raise ValueError('invalid_scale')
    if xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all():
        raise ValueError('invalid_axis')
    dx, dy = (np.diff(xy, axis=0)*scale).T
    return _fractions(_histogram(dx, -dy, np.hypot(dx, dy)))


def gradient_distribution(image, check=None, block=768):
    """Measure brightness structure in the full supplied rectangle, including background.

    Tiles share a two-pixel halo. Only true image borders are extended by replication.
    The angle is the tangent of an isophote. Weights are squared gradient magnitudes.
    """
    if (image.ndim != 2 or not image.size or image.dtype.kind != 'u'
            or image.dtype.itemsize > 2 or block < 1):
        raise ValueError('Invalid intensity grid')
    height, width = image.shape
    acc = np.zeros(_BINS)
    for top in range(0, height, block):
        y = max(0, top-2)
        for left in range(0, width, block):
            if check is not None:
                check()
            x = max(0, left-2)
            patch = np.asarray(image[y:top+block+2, x:left+block+2], dtype=np.float64, order='C')
            rect = np.s_[top-y:top-y+block, left-x:left-x+block]
            gx = cv2.filter2D(patch, -1, _KERNEL, borderType=cv2.BORDER_REPLICATE)[rect]
            gy = cv2.filter2D(patch, -1, _KERNEL.T, borderType=cv2.BORDER_REPLICATE)[rect]
            acc += _histogram(gy, gx, gx*gx + gy*gy)
    return _fractions(acc)


def distributions(points, image, scale=None, whole=None, check=None):
    """Do not mix selection-dependent length weights with image gradient weights."""
    axis = tangent_distribution(points)
    physical = tangent_distribution(points, scale) if scale is not None else [None]*_BINS
    brightness = gradient_distribution(image, check)
    return [dict(start_deg=k*_BIN, stop_deg=(k+1)*_BIN, axis_px=axis[k], axis_um=physical[k],
                 gradient_crop=brightness[k], gradient_plane=whole[k] if whole is not None else None)
            for k in range(_BINS)]
