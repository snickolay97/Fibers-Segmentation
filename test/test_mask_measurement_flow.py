"""Exercise a second measurement pass without touching the learned feature table."""
import csv
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from src.app_settings import PipelineCancelled, PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import mask_measurements as metrics, service
from src.desktop.mask_measurement_inputs import feret_preview_mask
from src.desktop.project import Project


def measured_project(root):
    settings = PipelineSettings(target_size=128, overview_size=200, min_sub_object_area=1)
    project = Project.create(root / 'project.json', settings=settings.to_dict())
    image = np.zeros((96, 205), np.uint8)
    for x in (10, 30, 130, 150):
        image[15:27, x:x + 8] = 205
    base = root / 'tiles'
    SmartSlicer(settings=settings).slice(image, image, image > 0, 'synthetic', base)
    dataset = dict(id='one', name='synthetic', path=str(base), labels_dir=None,
                   reviewed=True, results_current=False, settings=project.settings)
    project.datasets.append(dataset)
    project.active_dataset_id = 'one'
    project.save()
    service.extract(project, 'one', labels_mode='auto')
    return project, dataset


class MeasurementFlowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project, self.ds = measured_project(self.root)
        self.rows = service.read_results(self.ds)[1]
        self.assertEqual(len(self.rows), 4)
        self.keys = [[r['Tile_Name'], int(r['Object_ID'])] for r in self.rows]
        self.request = dict(action='measure_masks', dataset_id='one',
                            expected_signature=self.ds['measurement_signature'],
                            fields=['area_px2', 'feret_max_px', 'intensity_mean'])

    def test_mask_export_cannot_create_a_bundle_in_another_project(self):
        other = Project.create(self.root / 'other' / 'project.json')
        report = service.execute_action(self.project, self.request)
        export = dict(action='export_mask_measurements', dataset_id='one', report_id=report['report_id'],
                      object_keys=self.keys, filters={}, destination=str(other.workspace))
        with self.assertRaises(ValueError):
            service.execute_action(self.project, export)
        self.assertFalse(list(Path(other.workspace).glob('MaskMeasurements_*')))

    def test_calipers_and_extra_fields_survive_reload_and_missing_original(self):
        columns = ['feret_min_px', 'ellipse_major_px', 'roundness', 'intensity_mode', 'intensity_center_x']
        service.execute_action(self.project, dict(self.request, fields=columns))
        project = Project.load(self.project.path)
        dataset = project.get_dataset('one')
        report = metrics.read_report(project, dataset)
        self.assertEqual(report['method_version'], 'pixel-cells-v2')
        row = report['rows'][0]
        self.assertEqual(row['status'], 'geometry_only')
        self.assertAlmostEqual(row['roundness'], 8/12)
        self.assertIsNone(row['intensity_mode'])
        self.assertIsNone(row['intensity_center_x'])
        self.assertTrue(row['provenance']['feret_overlay']['tied'])
        mask = feret_preview_mask(project, dataset, row)
        self.assertEqual(mask.shape, (12, 8))
        self.assertTrue(mask.all())
        folder = Path(dataset['results_dir']) / 'verification_masks'
        entry = json.loads((folder/'object_locations.json').read_bytes())['objects'][0]
        (folder / entry['mask']).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            feret_preview_mask(project, dataset, row)

    def test_audit_tracks_each_hidden_identity_and_all_filter_reasons(self):
        report = service.execute_action(self.project, self.request)
        tile = self.keys[0][0]
        export = dict(action='export_mask_measurements', dataset_id='one', report_id=report['report_id'],
                      destination=str(self.root), object_keys=[k for k in self.keys if k[0] == tile],
                      filters={'search': tile})
        folder = Path(service.execute_action(self.project, export)['path'])
        saved = json.loads((folder/'manifest.json').read_bytes())
        self.assertEqual(saved['excluded'], [dict(Tile_Name=t, Object_ID=i, reasons=['search'])
                                              for t, i in self.keys if t != tile])
        self.assertEqual(len(saved['rows']), len(export['object_keys']))
        self.assertEqual(len(metrics.read_report(self.project, self.ds)['rows']), 4)
        rejected = list(metrics.filter_reasons(saved['rows'], dict(area_min=97, circularity_max=.1,
                                                                  touches_source_edge=True)))
        self.assertEqual(rejected[0][1], ['touches_source_edge', 'area_px2_below_min', 'circularity_above_max'])
        with self.assertRaises(ValueError):
            service.execute_action(self.project, dict(export, filters={'area_min': 97}))

    def test_selected_across_tiles_reload_filter_and_export(self):
        from openpyxl import load_workbook
        paths = [Path(self.ds['last_csv']), Path(self.ds['results_dir']) / 'measurement_run.json']
        before = [p.read_bytes() for p in paths]
        selected = [self.keys[0], self.keys[-1]]
        result = service.execute_action(self.project, dict(self.request, object_keys=selected))
        project = Project.load(self.project.path)
        ds = project.get_dataset('one')
        report = metrics.read_report(project, ds)
        self.assertTrue(metrics.current(project, ds, report))
        self.assertEqual(report['id'], result['report_id'])
        self.assertEqual([[r['Tile_Name'], r['Object_ID']] for r in report['rows']], selected)
        self.assertTrue(all(r['status'] == 'geometry_only' and r['reason'] and
                            r['area_px2'] > 0 and r.get('intensity_mean') is None for r in report['rows']))
        self.assertEqual(report['fields'], self.request['fields'])
        export = dict(action='export_mask_measurements', dataset_id='one', report_id=report['id'],
                      destination=str(self.root), object_keys=selected[:1], filters={'area_min': 2})
        out = Path(service.execute_action(project, export)['path'])
        self.assertEqual({f.name for f in out.iterdir()}, {'measurements.csv', 'measurements.xlsx', 'manifest.json'})
        manifest = json.loads((out / 'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(manifest['filters']['area_min'], 2)
        self.assertEqual(len(manifest['rows']), 1)
        with (out / 'measurements.csv').open(encoding='utf-8-sig', newline='') as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['Tile_Name'], selected[0][0])
        self.assertNotIn('circularity', rows[0])
        book = load_workbook(out / 'measurements.xlsx', read_only=True)
        try:
            header, data = list(book['Measurements'].values)
            self.assertIsInstance(data[header.index('area_px2')], int)
        finally:
            book.close()
        self.assertEqual([p.read_bytes() for p in paths], before)
        self.assertEqual(ds['measurement_signature'], self.request['expected_signature'])
        self.assertTrue(service.results_are_current(ds))
        old_id = report['id']
        service.execute_action(project, dict(self.request, fields=['area_px2']))
        self.assertNotEqual(metrics.read_report(project, ds)['id'], old_id)
        self.assertEqual(metrics.read_report(project, ds, old_id)['rows'], report['rows'])
        entry = json.loads((paths[1].parent / 'verification_masks/object_locations.json').read_text(encoding='utf8'))['objects'][0]
        (paths[1].parent / 'verification_masks' / entry['mask']).write_bytes(b'changed')
        self.assertFalse(metrics.current(project, ds, report))
        with self.assertRaises(ValueError):
            service.execute_action(project, export)

    def test_cancel_and_invalid_requests_do_not_publish(self):
        before = Path(self.project.path).read_bytes()
        for overrides in (dict(fields=[]), dict(fields=['Area']), dict(fields=['area_px2']*2),
                          dict(object_keys=[]), dict(object_keys=[['unknown', 1]]),
                          dict(object_keys=[self.keys[0]]*2), dict(expected_signature='old')):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                service.execute_action(self.project, dict(self.request, **overrides))
        events = []
        with self.assertRaises(PipelineCancelled):
            service.execute_action(self.project, self.request, progress=events.append,
                                   cancelled=lambda: any(e.get('current', 0) for e in events))
        self.assertEqual(Path(self.project.path).read_bytes(), before)
        self.assertIsNone(metrics.read_report(self.project, self.ds))
        self.assertFalse(list(self.root.rglob('MaskMetrics_*')))

    def test_project_save_failure_never_replaces_the_previous_report(self):
        service.execute_action(self.project, self.request)
        old = metrics.read_report(self.project, self.ds)
        with patch.object(self.project, 'save', side_effect=OSError('read only')), self.assertRaises(OSError):
            service.execute_action(self.project, self.request)
        self.assertEqual(metrics.read_report(self.project, self.ds), old)
        reopened = Project.load(self.project.path)
        self.assertEqual(metrics.read_report(reopened, reopened.get_dataset('one')), old)

    def test_manual_labels_survive_and_copied_project_uses_its_own_inputs(self):
        tile, ident = self.keys[0]
        service.assign_object_class(self.project, 'one', tile, ident, 'fiber')
        before = service.get_object_labels(self.ds)['labels']
        service.execute_action(self.project, self.request)
        self.assertEqual(service.get_object_labels(self.ds)['labels'], before)
        with tempfile.TemporaryDirectory() as remote:
            copy = Path(remote) / 'copy'
            shutil.copytree(self.root, copy)
            project = Project.load(copy / 'project.json')
            dataset = project.get_dataset('one')
            report = metrics.read_report(project, dataset)
            self.assertTrue(metrics.current(project, dataset, report))
            self.assertEqual(service.get_object_labels(dataset)['labels'], before)
            Path(self.ds['last_csv']).write_text('changed', encoding='utf8')
            self.assertFalse(metrics.current(self.project, self.ds, report))
            self.assertTrue(metrics.current(project, dataset, report))

    def test_cancel_export_no_partial_bundle_and_no_export_in_scientific_folder(self):
        report = service.execute_action(self.project, self.request)
        export = dict(action='export_mask_measurements', dataset_id='one', report_id=report['report_id'],
                      object_keys=self.keys, filters={}, destination=self.ds['results_dir'])
        with self.assertRaises(ValueError):
            service.execute_action(self.project, export)
        export['destination'] = str(self.root)
        events = []
        with self.assertRaises(PipelineCancelled):
            service.execute_action(self.project, export, progress=events.append,
                                   cancelled=lambda: any(e['current'] == 2 for e in events))
        self.assertFalse(list(self.root.rglob('MaskMeasurements_*')))
        self.assertFalse(list(self.root.glob('.export_*')))

    def test_invalid_reference_or_changed_report_cannot_be_used(self):
        service.execute_action(self.project, self.request)
        ref = self.ds['mask_measurements'][-1]
        rel = ref['path']
        ref['path'] = '../manifest.json'
        with self.assertRaises(ValueError):
            metrics.read_report(self.project, self.ds)
        ref['path'] = rel
        (self.root / rel).write_text('{}', encoding='utf8')
        with self.assertRaises(ValueError):
            metrics.read_report(self.project, self.ds)
