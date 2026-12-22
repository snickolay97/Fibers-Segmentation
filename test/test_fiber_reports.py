"""Immutable fiber reports bound to active measurements and original TIFF coordinates."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled
from src.default_settings import FIBER_DEFAULTS_VERSION
from src.desktop import fiber_measurements as fibers, fiber_reports as reports, service
from src.desktop.project import Project
from test.test_fiber_measurements import FiberFixture


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


class FiberReportTests(FiberFixture):
    def setUp(self):
        super().setUp()
        self.result = fibers.evaluate(self.data, self.points, 'manual', 2, 8)
        self.reference = dict(unit='um', length=24, width=4)
        self.folder = self.root/'measurements'/'Fibers'
        self.exports = self.root/'exports'
        self.exports.mkdir()

    def save(self, **kwargs):
        return reports.save(self.project, self.data, self.result, reference=self.reference, **kwargs)

    def test_fiber_export_cannot_enter_another_project(self):
        other = Project.create(self.root / 'other' / 'project.json')
        ref = self.save()
        with self.assertRaises(ValueError):
            reports.export(self.project, self.data, ref, Path(other.workspace))
        self.assertFalse(list(Path(other.workspace).glob('FiberExport_*')))

    def test_round_trip_versions_and_manual_comparison(self):
        raw = digest(self.path)
        features = digest(Path(self.dataset['last_csv']))
        first = self.save()
        original = (self.root/first['path']).read_bytes()
        suggested = fibers.evaluate(self.data, self.data.candidate, self.data.method, 2, 8)
        second = reports.save(self.project, self.data, suggested)
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(first['path'], 'measurements/Fibers/Fiber_001/manifest.json')
        self.assertEqual(second['path'], 'measurements/Fibers/Fiber_002/manifest.json')
        self.assertEqual((self.root/first['path']).read_bytes(), original)
        self.assertEqual(hashlib.sha256(original).hexdigest(), first['sha256'])
        project = Project.load(self.project.path)
        data = fibers.prepare_fiber(project, 'ds', self.key)
        self.assertEqual(reports.versions(project, data), [first, second])
        doc = reports.load(project, data, first)
        self.assertTrue(doc['axis_confirmed'])
        self.assertEqual(doc['input'], self.data.info)
        self.assertEqual(doc['graph'], self.data.graph)
        self.assertEqual(doc['defaults_version'], FIBER_DEFAULTS_VERSION)
        self.assertEqual(doc['manual_reference'], self.reference)
        self.assertTrue(doc['methods'] and doc['runtime'])
        report = doc['report']
        for key in ('method', 'points', 'sections', 'orientation', 'step', 'radius'):
            self.assertEqual(report[key], self.result[key])
        self.assertEqual(report['strip'].dtype, np.float32)
        np.testing.assert_array_equal(report['strip'], self.result['strip'].astype(np.float32))
        self.assertEqual(report['summary']['delta_length_um'], 1.)
        self.assertEqual(report['summary']['delta_median_um'], -.5)
        self.assertNotIn('delta_length_um', self.result['summary'])
        self.assertEqual(reports.load(project, data, second)['report']['method'], 'suggested')
        self.assertEqual(digest(self.path), raw)
        self.assertEqual(digest(Path(self.dataset['last_csv'])), features)

    def test_graph_without_confirmed_axis_never_exports_single_fiber_length(self):
        service.assign_object_class(self.project, 'ds', *self.key, 'crossed_tubes')
        data = fibers.prepare_fiber(self.project, 'ds', self.key)
        ref = reports.save(self.project, data)
        self.assertFalse(ref['axis_confirmed'])
        doc = reports.load(self.project, data, ref)
        self.assertEqual(doc['review_reason'], 'review_class')
        self.assertNotIn('report', doc)
        self.assertNotIn('manual_reference', doc)
        self.assertEqual(doc['graph'], data.graph)
        target = reports.export(self.project, data, ref, self.exports)
        self.assertEqual({p.name for p in target.iterdir()}, {'branches.csv', 'manifest.json'})
        branches = rows(target/'branches.csv')
        self.assertEqual(len(branches), len(data.graph['branches']))
        self.assertEqual(float(branches[0]['length_px']), data.graph['branches'][0]['length_px'])

    def test_exports_are_versioned_and_all_coordinates_reference_source_centers(self):
        ref = self.save()
        first = reports.export(self.project, self.data, ref, self.exports)
        second = reports.export(self.project, self.data, ref, self.exports)
        self.assertNotEqual(first, second)
        self.assertEqual(digest(first/'manifest.json'), ref['sha256'])
        doc = json.loads((first/'manifest.json').read_bytes())
        self.assertEqual(set(doc['files']), {'summary.csv', 'branches.csv', 'sections.csv',
                                             'axis.csv', 'orientation.csv', 'strip.tif'})
        for filename, checksum in doc['files'].items():
            self.assertEqual(digest(first/filename), checksum)
            self.assertEqual(digest(second/filename), checksum)
        axis = rows(first/'axis.csv')
        self.assertEqual([(float(r['source_x']), float(r['source_y'])) for r in axis],
                         [(64, 57), (114, 57)])
        sections = rows(first/'sections.csv')
        self.assertEqual(len(sections), 26)
        for i, section in enumerate(sections):
            self.assertEqual(int(section['index']), i)
            for prefix in ('', 'start_', 'end_'):
                self.assertEqual(float(section[prefix+'source_x']), 64+2*i)
            self.assertEqual(float(section['source_y']), 57)
            self.assertEqual({float(section[k+'_source_y']) for k in ('start', 'end')}, {53.5, 60.5})
        stats = rows(first/'summary.csv')[0]
        self.assertEqual(float(stats['median_um']), 3.5)
        self.assertAlmostEqual(float(stats['mean_width_um']), 51*7*.25/25)
        self.assertAlmostEqual(float(stats['fiber_ar_um']), 25**2/(51*7*.25))
        self.assertEqual(len(rows(first/'orientation.csv')), len(self.result['orientation']))
        np.testing.assert_array_equal(tifffile.imread(first/'strip.tif'), self.result['strip'].astype(np.float32))

    def test_all_file_digests_checked_before_reopening_or_exporting(self):
        ref = self.save()
        folder = (self.root/ref['path']).parent
        for path in folder.iterdir():
            with self.subTest(filename=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                with self.assertRaises(ValueError):
                    reports.load(self.project, self.data, ref)
                with self.assertRaises(ValueError):
                    reports.export(self.project, self.data, ref, self.exports)
                path.write_bytes(original)
        self.assertEqual(list(self.exports.iterdir()), [])
        self.assertTrue(reports.load(self.project, self.data, ref)['axis_confirmed'])

    def test_even_rehashed_wrong_strip_layout_is_rejected(self):
        ref = self.save()
        manifest = self.root/ref['path']
        doc = json.loads(manifest.read_bytes())
        strip = manifest.parent/'strip.tif'
        tifffile.imwrite(strip, np.zeros((4, 4), np.float32), photometric='minisblack')
        doc['files']['strip.tif'] = digest(strip)
        manifest.write_text(json.dumps(doc), encoding='utf8')
        ref['sha256'] = digest(manifest)
        with self.assertRaises(ValueError):
            reports.load(self.project, self.data, ref)

    def test_stale_bindings_invalid_method_and_traversal_cannot_publish_or_open(self):
        ref = self.save()
        wrong = dict(ref, path='../manifest.json')
        self.dataset['fiber_measurements'].append(wrong)
        for invalid in (dict(ref, id='unregistered'), wrong):
            with self.assertRaises(ValueError):
                reports.load(self.project, self.data, invalid)
        for fields in (dict(evidence_sha256='0'*64), dict(pixel_size_xy_um=[1., 1.]),
                       dict(method='trace'), dict(method='roi')):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                reports.save(self.project, self.data, dict(self.result, **fields))
        service.assign_object_class(self.project, 'ds', *self.key, 'particle')
        fresh = fibers.prepare_fiber(self.project, 'ds', self.key)
        self.assertEqual(reports.versions(self.project, fresh), [])
        with self.assertRaises(ValueError):
            reports.load(self.project, self.data, ref)
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_cancel_during_staging_does_not_leave_partial_output(self):
        ref = self.save()
        with self.assertRaises(PipelineCancelled):
            reports.load(self.project, self.data, ref, cancelled=lambda: True)
        calls = iter([False, False, True])
        with self.assertRaises(PipelineCancelled):
            self.save(cancelled=lambda: next(calls, True))
        self.assertEqual(reports.versions(self.project, self.data), [ref])
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        with patch.object(reports.shutil, 'copyfile', wraps=shutil.copyfile) as copy:
            with self.assertRaises(PipelineCancelled):
                reports.export(self.project, self.data, ref, self.exports, cancelled=lambda: copy.called)
        self.assertTrue(copy.called)
        self.assertFalse(list(self.exports.iterdir()))

    def test_failed_file_or_project_write_preserves_previous_version(self):
        ref = self.save()
        initial = Path(self.project.path).read_bytes()
        history = list(self.project.history)
        for owner, operation in [(reports.tifffile, 'imwrite'), (self.project, 'save')]:
            with self.subTest(operation=operation), patch.object(owner, operation, side_effect=OSError):
                with self.assertRaises(OSError):
                    self.save()
            self.assertEqual(self.project.history, history)
            self.assertEqual(Path(self.project.path).read_bytes(), initial)
            self.assertEqual(reports.versions(self.project, self.data), [ref])
            self.assertEqual(len(list(self.folder.iterdir())), 1)
            self.assertEqual(reports.load(self.project, self.data, ref)['id'], ref['id'])
