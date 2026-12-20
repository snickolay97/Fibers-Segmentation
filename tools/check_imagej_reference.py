"""Compare synthetic SoLoData measurements and ROI exchange to headless ImageJ.

Requires a local JDK with java.applet (tested on JDK 25) and the ZIP from SOURCE_URL.
No fetching, build scripts, plugins, project data or GUI settings are needed.
Example from the repository root
with java and javac on PATH:

    python tools/check_imagej_reference.py --archive ImageJ.zip --output .scratch/ImageJ_001

The output directory must be new. It contains the synthetic uint16 TIFF, 12 x 10 byte
rasters, double-precision results, both sets of ROI files and a completion report.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

import numpy as np
import tifffile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'test')]

from src.desktop.provenance import runtime_provenance
from src.imagej_roi import read_rois, write_rois
from src.roi_geometry import line_profile, raster
from test_imagej_mask_reference import RECTANGLES, SAMPLES, measure_fixture
from test_imagej_roi import roi
from tools.local_executables import find_program


COMMIT = 'a376e43fad41a7337f7f01433c9673ed376b40e6'
SOURCE_URL = 'https://codeload.github.com/imagej/ImageJ/zip/' + COMMIT
JAVA_DIGEST = 'a60a3bdbaacfc50236cb52d94a43b3215daa3bf749578d00b360ed03dbaa6869'
SHAPE = (10, 12)
TOLERANCE = 1e-9


def compile_control(archive, work, javac):
    """Pin the Java tree independently of ZIP timestamps or compression."""
    source, classes = work / 'source', work / 'classes'
    classes.mkdir()
    prefix = f'ImageJ-{COMMIT}/'
    digest = hashlib.sha256()
    with ZipFile(archive) as bundle:
        names = sorted(name for name in bundle.namelist()
                       if name.startswith(prefix + 'ij/') and name.endswith('.java'))
        if (bundle.comment != COMMIT.encode() or len(names) != 355
                or sum(bundle.getinfo(name).file_size for name in names) > 16 * 1024**2):
            raise ValueError(f'Expected ImageJ source archive from {SOURCE_URL}')
        files = {name: bundle.read(name) for name in names}
    for name, data in files.items():
        digest.update(name.encode() + b'\0' + hashlib.sha256(data).digest())
    if digest.hexdigest() != JAVA_DIGEST:
        raise ValueError('ImageJ Java sources differ from the pinned revision')
    for name, data in files.items():
        target = source / name.removeprefix(prefix)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    subprocess.run(  # noqa: S603 - The selected JDK compiles only the pinned Java tree and our local control, without a shell.
        [javac, '-proc:none', '-nowarn', '--release', '17', '-encoding', 'UTF-8',
         '-d', classes, '-classpath', classes, '-sourcepath', source,
         ROOT / 'tools' / 'ImageJReference.java'], cwd=work, check=True, timeout=120)
    return classes


def export_regions(folder):
    czt = dict(c=2, z=3, t=4)
    records = [
        roi('point', [[4.25, 2.75]], 'Point', **czt),
        roi('line', [[4.25, 3], [0, 7.5]], 'Line', **czt),
        roi('rectangle', [[4, 2], [7, 6]], 'Rectangle', **czt),
        roi('polygon', [[4, 1], [7, 1], [4, 4]], 'Triangle', **czt),
        roi('polygon', [[1, 1], [9, 1], [8, 7], [5, 4], [1, 7]], 'Concave', legacy=9),
        roi('rectangle', [[0, 0], [1, 1]], 'Corner'),
    ]
    errors = write_rois(folder / 'solodata.zip', records)
    for record in records:
        errors.extend(write_rois(folder / f"solodata-{record['name']}.roi", [record]))
    if errors:
        raise AssertionError(errors)
    return records


def check_raster(folder, name, mask):
    raw = np.fromfile(folder / (name + '.raw'), np.uint8).reshape(SHAPE)
    np.testing.assert_array_equal(raw, mask.astype(np.uint8) * 255, err_msg=name)


def check_number(key, actual, expected):
    if not math.isfinite(actual) or abs(actual - expected) > TOLERANCE * max(1., abs(expected)):
        raise AssertionError(f'{key}: ImageJ {actual}, expected {expected}')


def check_regions(folder, records, source):
    if read_rois(folder / 'imagej.zip') != (records, []):
        raise AssertionError('Unexpected ImageJ ZIP geometry or position')
    for record in records:
        name = record['name']
        if read_rois(folder / f'imagej-{name}.roi') != ([record], []):
            raise AssertionError(f'Unexpected ImageJ ROI geometry or position for {name}')
        if record['kind'] == 'line':
            # SoLoData lines are paths rather than area masks. Java also checks
            # that the painted line is unchanged after loading SoLoData files.
            length = line_profile(record, source)['distance_px'][-1]
            check_number(name, float((folder / 'line-length-px.txt').read_text()), length)
        else:
            x, y, crop = raster(record, SHAPE)
            mask = np.zeros(SHAPE, bool)
            mask[y:y+crop.shape[0], x:x+crop.shape[1]] = crop
            check_raster(folder, name, mask)


def check_rectangle(folder, index, row):
    x, y, w, h = RECTANGLES[index]
    mask = np.zeros(SHAPE, bool)
    mask[y:y+h, x:x+w] = True
    check_raster(folder, f'rectangle-{index}', mask)
    result = measure_fixture(index)
    scaled = index == 3
    sx, sy = (0.5, 0.25) if scaled else (1., 1.)
    unit = 'um' if scaled else 'px'
    area = result['area_' + unit + '2']
    perimeter = result['perimeter_' + unit]
    expected = {
        'Area': area, 'Perim.': perimeter, 'Feret': result['feret_max_' + unit],
        'MinFeret': result['feret_min_' + unit], 'IntDen': area * result['intensity_mean'],
        'BX': result['bbox_x'] * sx, 'BY': result['bbox_y'] * sy,
        'Width': result['bbox_width'] * sx, 'Height': result['bbox_height'] * sy,
        'X': (result['centroid_x'] + 0.5) * sx, 'Y': (result['centroid_y'] + 0.5) * sy,
        'Min': result['intensity_min'], 'Max': result['intensity_max'],
        'Mode': result['intensity_mode'], 'Mean': result['intensity_mean'],
    }
    if row['RawIntDen'] != result['intensity_sum'] or result['intensity_count'] != mask.sum():
        raise AssertionError('Raw integer sum or sample count changed')
    # Keep distinct definitions explicit. A documented difference must not hide
    # drift in either implementation.
    if result['feret_angle_deg'] is not None:
        raise AssertionError('SoLoData should flag an ambiguous maximum diagonal')
    angle = math.degrees(math.atan2(h * sy, w * sx))
    check_number('FeretAngle', min(row['FeretAngle'], 180 - row['FeretAngle']), angle)
    differences = ['Feret diagonal tie']
    if scaled:
        check_number('Circ. in physical units', row['Circ.'], 4 * math.pi * area / perimeter**2)
        check_number('Circ. in pixels', result['circularity'], 4 * math.pi * w * h / (2*w+2*h)**2)
        if (row['Major'] != 0 or row['Minor'] != 0 or row['Round'] != math.inf
                or not result['ellipse_major_um'] > result['ellipse_minor_um'] > 0):
            raise AssertionError('Unexpected anisotropic ellipse convention')
        differences.extend(['Physical vs pixel circularity', 'Anisotropic ellipse and roundness'])
    else:
        expected.update({'Circ.': result['circularity'], 'Major': result['ellipse_major_px'],
                         'Minor': result['ellipse_minor_px'], 'Round': result['roundness']})
    if index == 1:
        if row['Median'] != 512 or result['intensity_median'] != 384:
            raise AssertionError('Unexpected even-sample median convention')
        differences.append('Upper middle vs average of the two middle samples')
    else:
        expected['Median'] = result['intensity_median']
    if index == 2:
        if row['StdDev'] != 0 or result['intensity_std'] is not None:
            raise AssertionError('Unexpected single-pixel deviation convention')
        differences.append('Single-pixel standard deviation')
    else:
        expected.update(StdDev=result['intensity_std'], Skew=result['intensity_skewness'],
                        Kurt=result['intensity_excess'], XM=(result['intensity_center_x'] + 0.5) * sx,
                        YM=(result['intensity_center_y'] + 0.5) * sy)
    for key, value in expected.items():
        check_number(f'row {index+1} {key}', row[key], value)
    return dict(rectangle_xywh=[x, y, w, h], unit=unit, pixel_size_xy_um=[sx, sy] if scaled else None,
                solodata=result, matching_fields=[*expected, 'RawIntDen'], conventions=differences)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True, help=SOURCE_URL)
    parser.add_argument('--jdk-bin', type=Path, help='JDK bin directory if not already on PATH')
    parser.add_argument('--output', type=Path, required=True, help='New synthetic output directory')
    args = parser.parse_args()
    try:
        java, javac = (find_program(name, args.jdk_bin) for name in ('java', 'javac'))
    except FileNotFoundError:
        parser.error('Supply the bin folder of a JDK with Java 17 bytecode support via --jdk-bin')
    folder = args.output.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        classes = compile_control(args.archive, Path(tmp), javac)
        records = export_regions(folder)
        run = subprocess.run(  # noqa: S603 - Use the absolute Java path and the fresh control classpath, without a shell.
            [java, '-Djava.awt.headless=true', f'-Duser.home={tmp}',
             f'-Djava.io.tmpdir={tmp}', '-classpath', classes, 'ImageJReference'],
            cwd=folder, check=True, text=True, stdout=subprocess.PIPE, timeout=60)
    source = tifffile.imread(folder / 'synthetic.tif')
    control = np.zeros(SHAPE, np.uint16)
    control[2:6, 4:7] = np.asarray(SAMPLES).reshape(4, 3)
    np.testing.assert_array_equal(source, control, strict=True)
    check_regions(folder, records, source)
    with (folder / 'imagej.tsv').open(encoding='utf-8') as stream:
        rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(stream, delimiter='\t')]
    if len(rows) != len(RECTANGLES):
        raise AssertionError('Unexpected number of ImageJ rectangles')
    checks = [check_rectangle(folder, i, row) for i, row in enumerate(rows)]
    report = dict(imagej=run.stdout.strip(), source_url=SOURCE_URL, java_tree_sha256=JAVA_DIGEST,
                  runtime=runtime_provenance(), shape_yx=SHAPE, y_axis='down',
                  signal_file='synthetic.tif', signal_dtype=source.dtype.name,
                  signal='Original unsigned 16-bit samples, including zero. No intensity conversion.',
                  mask_files='*.raw', mask_dtype='uint8',
                  masks='ImageJ row-major masks with 0 outside and 255 inside. Line.raw is a painted stroke.',
                  geometry='Compared exact vertices and positions. SoLoData compares line length. '
                           'ImageJ also compares the painted stroke before and after exchange.',
                  coordinates='Area centroid and signal center in ImageJ = (SoLoData index + 0.5) × axis scale.',
                  numerical_checks='Identical rasters and integer sums. For other matching fields, '
                                   'absolute error ≤ 1e-9 × max(1, |reference|).',
                  imagej_table='imagej.tsv', relative_tolerance=TOLERANCE, rectangles=checks, regions=records)
    (folder / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    print(run.stdout.strip())
    print(f'PASS: {len(checks)} synthetic rectangles, {len(records)} ROIs in both directions (.roi and ZIP).')
    print('Checked differences include median, sample deviation, Feret ties and calibrated shape metrics.')
    print(folder / 'report.json')


if __name__ == '__main__':
    main()
