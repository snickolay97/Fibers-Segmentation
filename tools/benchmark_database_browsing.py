"""Compare full and routine catalog browsing checks on synthetic metadata only."""
import argparse
import json
from pathlib import Path
import platform
import sqlite3
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.desktop.project_catalog import ProjectCatalog


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='New report directory, never an existing project')
    args = parser.parse_args(argv)
    destination = Path(args.output).resolve()
    destination.mkdir(parents=True, exist_ok=False)
    results = []
    with tempfile.TemporaryDirectory(prefix='synthetic_', dir=destination) as temporary:
        for dataset_count, history_count in ((1000, 10000), (5000, 100000)):
            folder = Path(temporary) / str(history_count)
            folder.mkdir()
            path = folder / 'project.json'
            document = dict(schema_version=1, sources=[],
                datasets=[dict(id=str(i), name='SIMULATED ' + str(i), status='ready')
                          for i in range(dataset_count)],
                history=[dict(time='2026-11-24T00:00:00+00:00', action='SIMULATED_label',
                              dataset_id=str(i % dataset_count), object_id=i)
                         for i in range(history_count)])
            path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding='utf-8')
            catalog = ProjectCatalog(path)
            catalog.synchronize()

            def browse(check_integrity):
                report = catalog.status(check_integrity=check_integrity)
                if report['state'] != 'current':
                    raise RuntimeError(report)
                rows = catalog.records('datasets', offset=100, limit=100)
                assert rows == document['datasets'][100:200]

            # Warm both paths, then alternate their order across measurements.
            browse(True)
            browse(False)
            elapsed = {True: [], False: []}
            for repetition in range(7):
                for full in ((True, False) if repetition % 2 == 0 else (False, True)):
                    started = time.perf_counter()
                    browse(full)
                    elapsed[full].append((time.perf_counter() - started) * 1000)
            full_ms = statistics.median(elapsed[True])
            quick_ms = statistics.median(elapsed[False])
            results.append(dict(datasets=dataset_count, history_events=history_count,
                json_bytes=path.stat().st_size, sqlite_bytes=catalog.path.stat().st_size,
                full_check_and_page_ms=round(full_ms, 3),
                routine_check_and_page_ms=round(quick_ms, 3), speedup=round(full_ms / quick_ms, 3),
                full_samples_ms=elapsed[True], routine_samples_ms=elapsed[False]))
    report = dict(synthetic=True, repetitions=7, statistic='median',
        scope='Catalog status and one 100-row dataset page; excludes Qt rendering, images and project load',
        comparison='Same catalog; previous navigation behavior (full integrity scan) versus routine freshness check',
        python=sys.version, sqlite=sqlite3.sqlite_version, platform=platform.platform(), results=results)
    (destination / 'benchmark.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
