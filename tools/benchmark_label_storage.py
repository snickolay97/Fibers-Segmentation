"""Compare the previous JSON assignment implementation with incremental targets.

Only synthetic object tables are created in a new output directory. The baseline
uses the published pre-optimization label module with current project services.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

if __package__:
    from .local_executables import find_program
else:
    from local_executables import find_program

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.desktop.project import Project, atomic_json
from src.desktop.object_labels import _measurement, RF_PREDICTORS, LABELS_FILENAME
from src.desktop import service
from src.measurement_method import LOCAL_OTSU_METHOD


BASELINE_COMMIT = '407af850898759bb35461281e541c7392ef4f776'
BASELINE_SHA256 = '759294c1b01404038bdc62261b3bd483ee1c15f25b58f37dc1eecb3cf173984b'


def load_baseline():
    """Read the pinned module from local Git without switching branches."""
    blob = BASELINE_COMMIT + ':src/desktop/object_labels.py'
    source = subprocess.check_output(  # noqa: S603 - Absolute Git path, fixed local blob and arguments, no shell or user-supplied revision.
        [find_program('git'), '--no-replace-objects', 'cat-file', 'blob', blob],
        cwd=ROOT, env={**os.environ, 'GIT_NO_LAZY_FETCH': '1'})
    if hashlib.sha256(source).hexdigest() != BASELINE_SHA256:
        raise RuntimeError('Historical label module does not match the published baseline')
    with tempfile.TemporaryDirectory(prefix='label_baseline_') as temporary:
        path = Path(temporary) / 'object_labels.py'
        path.write_bytes(source)
        spec = importlib.util.spec_from_file_location('src.desktop.benchmark_previous_labels', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def fixture(root, count):
    project = Project.create(root/'project.json', 'SIMULATED labeling benchmark')
    base = root/'tiles'; (base/'overview').mkdir(parents=True)
    manifest = dict(schema_version=3, source_name='simulated', image_shape=[4,4],
                    tiles=[dict(id=1, filename='Tile_001.png')])
    atomic_json(base/'overview/simulated_tiles_coords.json', manifest)
    (base/'Tile_001.png').write_bytes(b'synthetic inclusion marker; not an image')
    output = root/'measurements'/'simulated'/'Measurement_001'; output.mkdir(parents=True)
    csv_path = output/'features.csv'
    with csv_path.open('w',encoding='utf-8',newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['Large_Image','Tile_Name','Object_ID','Class_ID','Class_Name',*RF_PREDICTORS])
        writer.writeheader()
        for ident in range(1,count+1):
            writer.writerow(dict(Large_Image='SIMULATED', Tile_Name='Tile_001', Object_ID=ident,
                Class_ID=-1, Class_Name='Unknown', Area=100, Aspect_Ratio=2, Solidity=.9,
                Euler_Number=1, Endpoints=2, Branch_Points=0))
    run = dict(manifest_signature=service.fingerprint(manifest),
               annotation_signature=service.content_signature(None), active_tile_ids=[1],
               csv_sha256=hashlib.sha256(csv_path.read_bytes()).hexdigest(),
               local_otsu_method=LOCAL_OTSU_METHOD)
    atomic_json(output/'measurement_run.json', run)
    dataset = dict(id='simulated',name='simulated',path=str(base),results_dir=str(output),
                   last_csv=str(csv_path),measurement_signature=service.fingerprint(run),results_current=True)
    project.datasets.append(dataset); project.save()
    identity = _measurement(dataset)[-1]
    document = dict(schema_version=1,class_catalog_version=2,**identity,labels={
        'Tile_001/'+str(ident): dict(Tile_Name='Tile_001',Object_ID=ident,Manual_Class='fiber',
            Manual_Class_ID=1,Reviewed=True,updated_at='synthetic') for ident in range(1,int(count*.8)+1)})
    atomic_json(output/LABELS_FILENAME, document)
    return project,dataset


def measure(operation, class_key):
    start = time.perf_counter()
    result = operation(class_key)
    return (time.perf_counter() - start) * 1000, result


def benchmark_case(root, count, baseline):
    old, old_dataset = fixture(root / str(count) / 'Previous_JSON', count)
    new, new_dataset = fixture(root / str(count) / 'Incremental_SQLite', count)
    legacy = Path(new_dataset['results_dir']) / LABELS_FILENAME
    legacy_sha = hashlib.sha256(legacy.read_bytes()).hexdigest()
    csv_path = Path(new_dataset['last_csv'])
    csv_sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    def old_assign(class_key):
        # Preserve the previous service's freshness check and history checkpoint.
        dataset = old.get_dataset('simulated')
        if not service.results_are_current(dataset):
            raise RuntimeError('Synthetic measurement is stale')
        report = baseline.save_object_class(dataset, 'Tile_001', count, class_key)
        old.add_history('assign_object_class', dataset_id=old_dataset['id'],
                        measurement_reference=report['measurement_reference'],
                        tile_name='Tile_001', object_id=count, class_key=class_key,
                        previous_class=report['previous_class'], assigned=report['assigned'])
        return report

    def new_assign(class_key):
        return service.assign_object_class(new, 'simulated', 'Tile_001', count, class_key, compact=True)

    old_assign('fiber')
    cold, _ = measure(new_assign, 'fiber')
    previous, current = [], []
    for class_key in ('particle', 'fiber', 'particle', 'fiber', 'particle', 'fiber', 'particle'):
        duration, a = measure(old_assign, class_key)
        previous.append(duration)
        duration, b = measure(new_assign, class_key)
        current.append(duration)
        if a['assigned'] != b['assigned'] or a['manual_class'] != b['manual_class']:
            raise RuntimeError('Label assignment results differ')
    if (hashlib.sha256(legacy.read_bytes()).hexdigest() != legacy_sha
            or hashlib.sha256(csv_path.read_bytes()).hexdigest() != csv_sha):
        raise RuntimeError('Incremental assignment modified a source file')
    return dict(objects=count, initial_reviewed=int(count * .8),
                first_import_ms=round(cold, 3), previous_json_median_ms=round(statistics.median(previous), 3),
                incremental_sqlite_median_ms=round(statistics.median(current), 3),
                old_json_samples_ms=[round(x, 3) for x in previous],
                sqlite_samples_ms=[round(x, 3) for x in current])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='New directory, never an existing project')
    args = parser.parse_args()
    root = Path(args.output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    baseline = load_baseline()
    results = [benchmark_case(root, count, baseline) for count in (1000, 10000, 50000)]
    report = dict(synthetic=True, baseline_commit=BASELINE_COMMIT, baseline_sha256=BASELINE_SHA256,
                  repetitions=7, results=results,
                  scope='Historical JSON label module with current project services vs current SQLite '
                        'assignment. Excludes Qt rendering and segmentation.')
    (root / 'Benchmark_results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__=='__main__':
    main()
