"""Publish a new exact stack result and its source/position manifest together."""

import csv
import json
from pathlib import Path
import tempfile

import tifffile

from src.imagej_roi import write_rois
from src.stack_settings import STACK_DEFAULTS_VERSION
from .export_safety import publish_new, require_export_folder
from .provenance import runtime_provenance
from .stack_data import PROFILES, StackError, check_cancelled, check_source, sha256
from .storage_names import version_path


def _profile_roi(result):
    """ImageJ uses one-based positions and zero to leave the sampled axis unbound."""
    s = result.selection
    position = dict(c=0 if 'S' in result.series.axes else s.c + 1,
                    z=0 if result.axes == 'Z' else s.z + 1, t=0 if result.axes == 'T' else s.t + 1)
    points = [[s.x, s.y]]
    if s.width != 1 or s.height != 1:
        points.append([s.x + s.width, s.y + s.height])
    return dict(name='Profile', kind='point' if len(points) == 1 else 'rectangle',
                points=points, position=position)


def _profile(result, stage, cancelled):
    roi = _profile_roi(result)
    if write_rois(stage / 'profile.roi', [roi]):
        raise StackError('roi')
    s = result.selection
    with (stage / 'profile.csv').open('x', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(('series', 'c', 'z', 't', 'x', 'y', 'width', 'height', 'intensity_mean'))
        for i, value in zip(result.indices, result.values, strict=True):
            check_cancelled(cancelled)
            z, t = (s.z, i) if result.axes == 'T' else (i, s.t)
            writer.writerow((result.series.index, s.c, z, t, s.x, s.y, s.width, s.height, float(value)))
    return roi


def export_stack(result, folder, *, project=None, cancelled=None):
    """Export the exact result viewed by the user, preserving all previous bundles."""
    series, s = result.series, result.selection
    check_source(series, cancelled)
    folder = require_export_folder(folder, project=project, source=series.path)
    target = version_path(folder, 'Stack')
    selection = dict(method=s.method, channel=s.c, index_base=0)
    if s.method == 'profile_t':
        selection.update(z=s.z, t_range_inclusive=[result.indices.start, result.indices[-1]])
    else:
        selection.update(t=s.t, z_range_inclusive=[result.indices.start, result.indices[-1]])
    if s.method in PROFILES:
        selection.update(x=s.x, y=s.y, width=s.width, height=s.height, statistic='arithmetic_mean')
    elif s.method == 'xz':
        selection.update(y=s.y)
    elif s.method == 'yz':
        selection.update(x=s.x)
    source = dict(filename=series.path.name, sha256=sha256(series.path, cancelled), series=series.index,
                  axes=series.axes, shape=series.shape, dtype=series.dtype, metadata=series.metadata)
    derived = dict(axes=result.axes, shape=result.values.shape, dtype=result.values.dtype.name,
                   volumetric_measurement=False)
    with tempfile.TemporaryDirectory(dir=folder, prefix='.stack_') as tmp:
        stage = Path(tmp) / 'result'
        stage.mkdir()
        check_source(series, cancelled)
        if s.method in PROFILES:
            derived['imagej_roi'] = _profile(result, stage, cancelled)
        else:
            tifffile.imwrite(stage / 'image.tif', result.values, photometric='minisblack',
                             metadata={'axes': result.axes})
        files = {path.name: sha256(path, cancelled) for path in stage.iterdir()}
        manifest = dict(schema='solodata.stack.v1', settings_version=STACK_DEFAULTS_VERSION,
                        source=source, selection=selection, result=derived, files_sha256=files,
                        runtime=runtime_provenance())
        (stage / 'manifest.json').write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        check_source(series, cancelled)
        publish_new(stage, target, project=project, source=series.path)
    return target
