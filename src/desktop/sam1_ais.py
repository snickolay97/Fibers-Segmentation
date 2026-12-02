"""Standalone 2D AIS for the μSAM microscopy instance decoder.

The checkpoint layout and prediction order follow μSAM 1.8.14 and
torch-em 0.10.10's SAM UNETR without encoder skips. Gaussian smoothing and
marker flooding follow the 2D bioimage-cpp 0.10.0 numerical convention.
"""
# Adapted from the MIT-licensed μSAM, torch-em and bioimage-cpp implementations.
# Copyright (c) 2023 Computational Cell Analytics (Research Group of Prof. Dr. Constantin Pape)
# Copyright (c) 2021 Constantin Pape
# Copyright (c) 2026 bioimage-cpp contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
from math import ceil, exp
from pathlib import Path
from pickle import UnpicklingError

import numpy as np
import torch
from torch import nn

from .sam_backend import SamError


class _Upsample(nn.Module):
    def __init__(self, inputs, outputs, transpose):
        super().__init__()
        self.transpose = transpose
        if transpose:
            self.block = nn.ConvTranspose2d(inputs, outputs, kernel_size=2, stride=2)
        else:
            self.conv = nn.Conv2d(inputs, outputs, kernel_size=1)

    def forward(self, inputs):
        if self.transpose:
            return self.block(inputs)
        return self.conv(nn.functional.interpolate(inputs, scale_factor=2, mode='bilinear', align_corners=False))


class _ConvStack(nn.Module):
    def __init__(self, inputs, outputs):
        super().__init__()
        self.block = nn.Sequential(
            nn.InstanceNorm2d(inputs), nn.Conv2d(inputs, outputs, 3, padding=1), nn.ReLU(inplace=True),
            nn.InstanceNorm2d(outputs), nn.Conv2d(outputs, outputs, 3, padding=1), nn.ReLU(inplace=True),
        )

    def forward(self, inputs):
        return self.block(inputs)


class _SkipUpsample(nn.Module):
    def __init__(self, inputs, outputs, transpose):
        super().__init__()
        # The submodule names are part of the published decoder checkpoint.
        self.block = nn.Sequential(
            _Upsample(inputs, outputs, transpose), _SpatialProjection(outputs),
            nn.BatchNorm2d(outputs), nn.ReLU(inplace=True),
        )

    def forward(self, inputs):
        return self.block(inputs)


class _SpatialProjection(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.block = nn.Conv2d(channels, channels, 3, padding=1)

    def forward(self, inputs):
        return self.block(inputs)


class _InstanceDecoder(nn.Module):
    def __init__(self, transpose):
        super().__init__()
        self.deconv1 = _SkipUpsample(256, 512, transpose)
        self.deconv2 = _SkipUpsample(512, 256, transpose)
        self.deconv3 = _SkipUpsample(256, 128, transpose)
        self.deconv4 = _SkipUpsample(128, 64, transpose)
        self.base = _ConvStack(256, 512)
        self.decoder = nn.Module()
        self.decoder.samplers = nn.ModuleList(
            _Upsample(inputs, outputs, transpose) for inputs, outputs in ((512, 256), (256, 128), (128, 64))
        )
        self.decoder.blocks = nn.ModuleList(_ConvStack(2 * channels, channels) for channels in (256, 128, 64))
        self.deconv_out = _Upsample(64, 64, transpose)
        self.decoder_head = _ConvStack(128, 64)
        self.out_conv = nn.Conv2d(64, 3, kernel_size=1)

    def forward(self, embedding, input_shape, original_shape, encoder_size):
        skip_first = self.deconv1(embedding)
        skip_second = self.deconv2(skip_first)
        skip_third = self.deconv3(skip_second)
        skip_last = self.deconv4(skip_third)
        features = self.base(embedding)
        for sampler, block, skip in zip(self.decoder.samplers, self.decoder.blocks,
                                        (skip_first, skip_second, skip_third), strict=True):
            features = sampler(features)
            channels = features.shape[1]
            start = (skip.shape[1] - channels) // 2
            features = block(torch.cat((features, skip[:, start:start+channels]), dim=1))
        features = self.decoder_head(torch.cat((self.deconv_out(features), skip_last), dim=1))
        maps = self.out_conv(features).sigmoid()
        options = dict(mode='bilinear', align_corners=False)
        maps = nn.functional.interpolate(maps, size=(encoder_size, encoder_size), **options)
        maps = maps[..., :input_shape[0], :input_shape[1]]
        return nn.functional.interpolate(maps, size=original_shape, **options)


def load_instance_decoder(checkpoint, device):
    """Load the published AIS tensor layout; reject incomplete or unsafe weights."""
    try:
        with Path(checkpoint).open('rb') as stream:
            weights = torch.load(stream, map_location='cpu', weights_only=True)
        # Full UNETR exports include an encoder. The selected SAM weights
        # always supply the encoder used to generate the input embedding.
        weights = {key: value for key, value in weights.items() if not key.startswith('encoder.')}
        transpose = any(key.startswith('decoder.samplers.') and '.block.' in key for key in weights)
        decoder = _InstanceDecoder(transpose)
        decoder.load_state_dict(weights, strict=True)
    except (OSError, ValueError, RuntimeError, UnpicklingError, TypeError, AttributeError, EOFError) as error:
        raise SamError('The selected μSAM checkpoint has no compatible instance decoder.', 'decoder') from error
    # μSAM AIS computes per-image BatchNorm statistics in inference; the
    # freshly loaded decoder is private to this one image.
    return decoder.to(device)


def _smooth(image, sigma):
    if sigma <= .01:
        return image
    radius = ceil(3 * sigma)
    inverse_variance = 0.5 * (1 / (sigma * sigma))
    weights = [exp(-offset * offset * inverse_variance) for offset in range(radius + 1)]
    total = weights[0]
    for weight in weights[1:]:
        total += 2 * weight
    coefficients = np.asarray([weight * (1 / total) for weight in weights], dtype=np.float32)
    for axis in (0, 1):
        current = np.moveaxis(image, axis, 0)
        padded = np.pad(current, ((radius, radius), (0, 0)), mode='reflect')
        size = current.shape[0]
        smooth = current * coefficients[0]
        for offset, coefficient in enumerate(coefficients[1:], 1):
            left = padded[radius-offset:radius-offset+size]
            right = padded[radius+offset:radius+offset+size]
            smooth += coefficient * (left + right)
        image = np.moveaxis(smooth, 0, axis)
    return image


def _seed_components(seed_mask):
    padded = np.full((seed_mask.shape[0]+2, seed_mask.shape[1]+2), -1, np.int32)
    padded[1:-1, 1:-1][seed_mask] = 0
    width = padded.shape[1]
    offsets = (-width-1, -width, -width+1, -1, 1, width-1, width, width+1)
    flat = memoryview(padded.ravel())
    number = 0
    for seed in np.flatnonzero(padded.ravel() == 0).tolist():
        if flat[seed] == 0:
            number += 1
            flat[seed] = number
            pending = [seed]
            while pending:
                point = pending.pop()
                for offset in offsets:
                    neighbor = point + offset
                    if flat[neighbor] == 0:
                        flat[neighbor] = number
                        pending.append(neighbor)
    return np.maximum(padded[1:-1, 1:-1], 0)


def _watershed(height, markers, foreground):
    if not markers.any():
        return markers
    # Marker assignment on padded arrays keeps both neighbor traversal and
    # flat plateau behavior identical to the upstream 2D flood.
    shape = (height.shape[0]+2, height.shape[1]+2)
    width = shape[1]
    maximum_level = 65535
    values = height[foreground].astype(np.float64)
    span = values.max() - values.min()
    quantized = np.zeros(shape, np.uint16)
    if span:
        levels = (values - values.min()) * (maximum_level / span)
        quantized[1:-1, 1:-1][foreground] = np.clip(levels, 0, maximum_level).astype(np.uint16)
    padded = np.full(shape, -1, dtype=np.int32)
    padded[1:-1, 1:-1][foreground] = markers[foreground]
    flat = memoryview(padded.ravel())
    levels = memoryview(quantized.ravel())
    buckets = [[] for _ in range(maximum_level+1)]
    first = maximum_level
    for index in np.flatnonzero(padded.ravel() > 0).tolist():
        level = levels[index]
        buckets[level].append(index)
        first = min(first, level)
    for current in range(first, maximum_level+1):
        bucket = buckets[current]
        while bucket:
            point = bucket.pop()
            label = flat[point]
            for neighbor in (point-width, point+width, point-1, point+1):
                if flat[neighbor] == 0:
                    flat[neighbor] = label
                    level = levels[neighbor]
                    buckets[level if level > current else current].append(neighbor)
    return np.maximum(padded[1:-1, 1:-1], 0)


def instance_labels(maps, *, center_distance_threshold=.5, boundary_distance_threshold=.5,
                    foreground_threshold=.5, foreground_smoothing=1., distance_smoothing=1.6, min_size=0):
    """Convert foreground, center and boundary maps into native instance labels."""
    for sigma in (foreground_smoothing, distance_smoothing):
        if type(sigma) not in (float, int) or not 0 <= sigma <= 64:
            raise SamError('AIS smoothing must be between 0 and 64 pixels.')
    foreground, center, boundary = maps
    visible = _smooth(foreground, foreground_smoothing) > foreground_threshold
    center = _smooth(center, distance_smoothing)
    boundary = _smooth(boundary, distance_smoothing)
    markers = _seed_components(visible & (center < center_distance_threshold) & (boundary < boundary_distance_threshold))
    labels = _watershed(boundary, markers, visible)
    if min_size:
        counts = np.bincount(labels.ravel())
        accepted = np.flatnonzero(counts[1:] >= min_size) + 1
        new_labels = np.zeros(len(counts), np.int32)
        new_labels[accepted] = np.arange(1, len(accepted)+1)
        labels = new_labels[labels]
    return labels


def generate_instance_masks(predictor, decoder_path, *, limit, **thresholds):
    """Decode one image embedding and transfer only the bounded native masks."""
    decoder = load_instance_decoder(decoder_path, predictor.device)
    with torch.inference_mode():
        maps = decoder(predictor.get_image_embedding(), predictor.input_size, predictor.original_size,
                       predictor.model.image_encoder.img_size)[0].cpu().numpy()
    if not np.isfinite(maps).all():
        raise SamError('SAM returned an invalid response.', 'protocol')
    labels = instance_labels(maps, **thresholds)
    objects = np.unique(labels)
    objects = objects[objects != 0]
    return [labels == label for label in objects[:limit]], len(objects)
