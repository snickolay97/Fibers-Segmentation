"""Immutable, portable fiber reports. A graph snapshot is independent of an axis decision."""
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import uuid

import numpy as np
import tifffile

from src.default_settings import FIBER_DEFAULTS as D, FIBER_DEFAULTS_VERSION
from src.tile_edits import file_sha256
from .export_safety import publish_new, require_export_folder
from . import service
from .fiber_measurements import comparison, require_current
from .project import timestamp
from .provenance import runtime_provenance
from .storage_names import version_path

_FORMAT = 'solodata-fiber-v1'
_FILES = {'summary.csv', 'sections.csv', 'axis.csv', 'orientation.csv', 'strip.tif'}
_LIMIT = 64 * 1024**2
_METHODS = dict(
    coordinates='Local crop pixel centres, XY, y down. CSV source_x,source_y add crop_origin_xy.',
    length='Open 2D polyline arc length. Physical coordinates scale X and Y separately.',
    widths='Pixel-cell intersections along the physical normal if calibrated. Linear quartiles of accepted widths.',
    manual_width='Fully hand-drawn annotations and contours are measured. Local manual additions exclude sections.',
    mean_width='Total mask area / projected axis length. Physical pixel area is X scale times Y scale.',
    fiber_ar='Projected axis length / mean width, dimensionless. Separate from the ellipse axis ratio.',
    edt='Twice bilinearly sampled distance to background pixel centres; separate from widths.',
    strip='Original intensity, bilinear; column k = section k, row radius = centre, NaN outside crop.',
    graph='8-connected skeleton, clustered junctions. Branch distances are not a single fiber length.',
    angles='Axial, CCW from +X with Y up, [0,180), length weights. Gradients in pixel coordinates.',
    gradients='Squared 5x5 local gradient magnitude, isophote direction, full rectangle including background.',
)


def _root(project):
    root = Path(project.workspace).resolve() / 'measurements' / 'Fibers'
    if root.resolve() != root:
        raise ValueError('invalid_version')
    return root


def _dataset(project, data):
    return project.get_dataset(data.info['reference']['dataset_id'])


def versions(project, data):
    return [v for v in _dataset(project, data).get('fiber_measurements', [])
            if isinstance(v, dict) and v.get('evidence_sha256') == data.info['evidence_sha256']
            and v.get('pixel_size_xy_um') == data.scales]


def _csv(path, fields, rows, cancelled):
    with path.open('w', encoding='utf-8-sig', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for i, row in enumerate(rows):
            if i % 256 == 0:
                service._check_cancel(cancelled)
            writer.writerow(row)


def _section_rows(sections, ox, oy):
    for k, row in enumerate(sections):
        values = dict(index=k, source_x=row['x']+ox, source_y=row['y']+oy, **row)
        for name in ('start', 'end'):
            xy = values.pop(name)
            values[name+'_source_x'] = xy[0]+ox if xy else None
            values[name+'_source_y'] = xy[1]+oy if xy else None
        yield values


def _write(folder, data, result, reference, cancelled):
    doc = dict(format=_FORMAT, id=uuid.uuid4().hex, created_at=timestamp(), input=data.info,
               defaults_version=FIBER_DEFAULTS_VERSION, methods=_METHODS, runtime=runtime_provenance(),
               graph=data.graph, review_reason=data.reason, axis_confirmed=result is not None)
    fields = ['id', 'start', 'end', 'length_px', 'length_um']
    _csv(folder/'branches.csv', fields, ({k: b[k] for k in fields} for b in data.graph['branches']), cancelled)
    if result is not None:
        if (result['method'] not in ('manual', 'suggested', 'roi', 'trace')
                or result['method'] != 'manual' and (result['method'] != data.method
                                                     or result['points'] != data.candidate)
                or result['method'] == 'suggested' and data.reason
                or result['evidence_sha256'] != data.info['evidence_sha256']
                or result['pixel_size_xy_um'] != data.scales):
            raise ValueError('stale')
        if reference['unit'] == 'um' and not data.scales:
            raise ValueError('invalid_scale')
        report = {k: v for k, v in result.items() if k != 'strip'}
        report['summary'] = dict(result['summary'], **comparison(result['summary'], **reference))
        doc.update(report=report, manual_reference=reference)
        ox, oy = data.origin
        _csv(folder/'summary.csv', list(report['summary']), [report['summary']], cancelled)
        _csv(folder/'axis.csv', ['index', 'source_x', 'source_y'],
             (dict(index=i, source_x=x+ox, source_y=y+oy) for i, (x, y) in enumerate(result['points'])), cancelled)
        rows = _section_rows(result['sections'], ox, oy)
        _csv(folder/'sections.csv', list(next(rows)), _section_rows(result['sections'], ox, oy), cancelled)
        _csv(folder/'orientation.csv', list(result['orientation'][0]), result['orientation'], cancelled)
        tifffile.imwrite(folder/'strip.tif', result['strip'].astype(np.float32), photometric='minisblack',
                         metadata={'axes': 'YX'})
    doc['files'] = {f.name: file_sha256(f) for f in folder.iterdir()}
    raw = json.dumps(doc, allow_nan=False, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    if len(raw) > _LIMIT:
        raise ValueError('section_limit')
    (folder/'manifest.json').write_bytes(raw)
    return doc, hashlib.sha256(raw).hexdigest()


def save(project, data, result=None, *, reference=None, cancelled=None):
    """Called for a graph alone or after explicit confirmation of a preview."""
    service._check_cancel(cancelled)
    root = _root(project)
    root.mkdir(parents=True, exist_ok=True)
    target = version_path(root, 'Fiber')
    dataset = _dataset(project, data)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp)/'payload'
        staged.mkdir()
        doc, digest = _write(staged, data, result, reference or dict(unit='px', length=0, width=0), cancelled)
        require_current(project, data)
        service._check_cancel(cancelled)
        staged.rename(target)
    ref = dict(id=doc['id'], sha256=digest, created_at=doc['created_at'], axis_confirmed=doc['axis_confirmed'],
               path=f'measurements/Fibers/{target.name}/manifest.json', pixel_size_xy_um=data.scales,
               evidence_sha256=data.info['evidence_sha256'], tile_name=data.info['reference']['tile_name'],
               object_id=data.info['reference']['object_id'])
    entries = dataset.setdefault('fiber_measurements', [])
    previous = len(project.history)
    entries.append(ref)
    try:
        project.add_history('save_fiber', dataset_id=dataset['id'], fiber_id=doc['id'],
                            axis_confirmed=doc['axis_confirmed'])
    except Exception:
        del project.history[previous:]
        entries.pop()
        if not entries:
            dataset.pop('fiber_measurements', None)
        # Only our newly staged output is removed. Never touch earlier versions.
        for name in [*doc['files'], 'manifest.json']:
            (target/name).unlink()
        target.rmdir()
        raise
    return ref


def _verified(project, data, ref, cancelled):
    service._check_cancel(cancelled)
    if (ref not in versions(project, data)
            or not re.fullmatch(r'measurements/Fibers/Fiber_\d{3,5}/manifest\.json', ref['path'])):
        raise ValueError('invalid_version')
    require_current(project, data)
    folder = _root(project) / Path(ref['path']).parent.name
    path = folder/'manifest.json'
    if path.resolve() != path or path.stat().st_size > _LIMIT:
        raise ValueError('invalid_version')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('invalid_version')
    doc = json.loads(raw)
    names = {'branches.csv'} | (_FILES if ref['axis_confirmed'] else set())
    if (doc['format'] != _FORMAT or doc['id'] != ref['id'] or set(doc['files']) != names
            or doc['axis_confirmed'] is not ref['axis_confirmed'] or ('report' in doc) != ref['axis_confirmed']
            or any(doc['input'][k] != data.info[k] for k in
                   ('evidence_sha256', 'source_sha256', 'pixel_size_xy_um', 'crop_origin_xy', 'crop_shape_yx'))):
        raise ValueError('invalid_version')
    for name, digest in doc['files'].items():
        service._check_cancel(cancelled)
        file = folder/name
        if file.resolve() != file or file.stat().st_size > _LIMIT or file_sha256(file) != digest:
            raise ValueError('invalid_version')
    return folder, doc


def object_dimensions(project, dataset_id, key):
    """Prefer a verified confirmed axis for this exact input over a proposed path."""
    from src.fiber_sections import analyze_axis, area_metrics
    from .fiber_measurements import prepare_fiber
    data = prepare_fiber(project, dataset_id, key)
    points = data.candidate
    step, radius = D['step'], D['radius']
    state = 'Axis estimate'
    for ref in reversed(versions(project, data)):
        if ref.get('axis_confirmed'):
            _, doc = _verified(project, data, ref, None)
            report = doc['report']
            summary = report['summary']
            state = 'Confirmed axis'
            if ('mean_width_px' in summary or summary['accepted'] or data.manual is None
                    or data.section_exclusions is not None):
                summary.update(area_metrics(data.mask, summary, data.scales))
                return state, summary, False
            # Earlier versions rejected every section of a hand-drawn mask.
            # Preview using the verified saved path without rewriting its report.
            points, step, radius = report['points'], report['step'], report['radius']
            break
    if not points:
        return None
    summary, _, _ = analyze_axis(data.mask, points, image=data.image, pixel_size_xy_um=data.scales,
                                  manual_added=data.section_exclusions, clipped=data.clipped,
                                  step=step, radius=radius, geometry_only=True)
    return state, summary, True


def load(project, data, ref, cancelled=None):
    folder, doc = _verified(project, data, ref, cancelled)
    if doc['axis_confirmed']:
        report = doc['report']
        expected = (2 * report['radius'] + 1, len(report['sections']))
        with tifffile.TiffFile(folder/'strip.tif') as tif:
            if (len(tif.pages) != 1 or tif.pages[0].shape != expected or np.prod(expected) > D['max_strip_pixels']
                    or tif.pages[0].dtype != np.float32):
                raise ValueError('invalid_version')
            report['strip'] = tif.pages[0].asarray()
    return doc


def export(project, data, ref, parent, cancelled=None):
    folder, doc = _verified(project, data, ref, cancelled)
    parent = require_export_folder(parent, project=project)
    target = version_path(parent, 'FiberExport')
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        staged = Path(tmp)/'payload'
        staged.mkdir()
        for name, digest in {**doc['files'], 'manifest.json': ref['sha256']}.items():
            service._check_cancel(cancelled)
            shutil.copyfile(folder/name, staged/name)
            if file_sha256(staged/name) != digest:
                raise ValueError('invalid_version')
        service._check_cancel(cancelled)
        publish_new(staged, target, project=project)
    return target
