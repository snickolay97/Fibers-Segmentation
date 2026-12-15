"""Regression scenarios for the immutable inputs of a prepared measurement."""
from pathlib import Path
import os
import csv
import shutil
import tempfile
import unittest

import cv2
import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.desktop.project import Project
from src.desktop import service


class SourceIdentityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        settings = PipelineSettings(target_size=64, overview_size=90, enable_bilateral=False,
                                    enable_tophat=False, enable_gamma=False)
        self.p = Project.create(self.root / 'project.json', settings=settings.to_dict(), calibration_mode='auto')
        self.image = np.zeros((64, 64), np.uint8)
        self.image[14:24, 18:28] = 200
        self.original = self.root / 'disk.ome.tif'
        self.write(self.original, self.image)
        self.source = service.add_sources(self.p, [self.original])[0]
        self.owned = Path(self.source['path'])

    @staticmethod
    def write(file, image, scale=.5):
        tifffile.imwrite(file, image, ome=True, metadata=dict(axes='YX', PhysicalSizeX=scale, PhysicalSizeY=scale))

    def prepare(self):
        report = service.prepare(self.p)
        self.assertEqual(report['processed'], 1, report)
        d = self.p.get_dataset(report['datasets'][0])
        service.mark_reviewed(self.p, d['id'])
        return d

    def swap(self, path):
        stat = path.stat()
        a = tifffile.memmap(path, mode='r+')
        a[14:24, 18:28] = 0
        a[19:31, 30:42] = 210
        a.flush()
        del a
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual((stat.st_size, stat.st_mtime_ns), (path.stat().st_size, path.stat().st_mtime_ns))

    def test_same_size_and_time_is_not_the_same_source(self):
        old = self.prepare()
        self.swap(self.owned)
        fresh = self.prepare()
        self.assertNotEqual(fresh['id'], old['id'])
        self.assertNotEqual(old['source_signature'], fresh['source_signature'])

    def test_wall_review_requires_the_recorded_source_even_at_the_same_timestamp(self):
        from src.desktop.wall_review import review_context
        old = self.prepare()
        review_context(self.p, old)
        self.swap(self.owned)
        with self.assertRaises(ValueError):
            review_context(self.p, old)

    def test_pair_cannot_use_a_different_source_with_the_same_timestamp(self):
        from src.desktop.tile_pixels import read_original_tile_region
        old = self.prepare()
        tile = service.tile_records(old)[0]
        request = (self.p, old, tile, (18, 14, 28, 24), np.ones((10, 10), bool))
        self.assertTrue(np.all(read_original_tile_region(*request)[0] == 200))
        self.swap(self.owned)
        with self.assertRaises(ValueError):
            read_original_tile_region(*request)

    def test_raw_crop_must_still_belong_to_the_same_preparation(self):
        from src.desktop.tile_pixels import read_original_tile_region
        self.p.settings['save_raw_tiles'] = True
        old = self.prepare()
        tile = service.tile_records(old)[0]
        request = (self.p, old, tile, (18, 14, 28, 24), np.ones((10, 10), bool))
        self.assertEqual(read_original_tile_region(*request)[3], 'prepared_raw')
        path = Path(old['raw_path']) / tile['native_filename']
        raw = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), -1)
        raw[14, 18] = 1
        path.write_bytes(cv2.imencode('.png', raw)[1].tobytes())
        with self.assertRaises(ValueError):
            read_original_tile_region(*request)

    def test_changed_external_source_is_imported_separately_and_original_is_preserved(self):
        first = self.owned.read_bytes()
        self.swap(self.original)
        added = service.add_sources(self.p, [self.original])
        self.assertEqual(len(added), 1)
        self.assertEqual(self.owned.read_bytes(), first)
        self.assertEqual(Path(added[0]['path']).read_bytes(), self.original.read_bytes())
        self.assertEqual(service.add_sources(self.p, [self.original]), [])

    def test_reimport_repairs_missing_copy_without_retargeting_existing_source(self):
        self.owned.rename(self.root / 'lost.tif')
        added = service.add_sources(self.p, [self.original])
        self.assertEqual(len(added), 1)
        self.assertNotEqual(added[0]['path'], self.source['path'])
        self.assertFalse(self.owned.exists())

    def test_preview_not_reused_after_same_stamp_change(self):
        first = service.preview(self.p, source_id=self.source['id'])
        self.swap(self.owned)
        second = service.preview(self.p, source_id=self.source['id'])
        self.assertNotEqual(first['key'], second['key'])

    def test_different_dataset_at_import_path_does_not_replace_local_review(self):
        old = self.prepare()
        external = self.root / 'input'
        shutil.copytree(old['path'], external)
        other = Project.create(self.root / 'other' / 'project.json')
        a = service.connect_dataset(other, external)['dataset']
        before = service.dataset_manifest(a)
        self.swap(self.owned)
        fresh = self.prepare()
        external.rename(self.root / 'held')
        shutil.copytree(fresh['path'], external)
        b = service.connect_dataset(other, external)['dataset']
        self.assertNotEqual(a['id'], b['id'])
        self.assertEqual(service.dataset_manifest(a), before)
        self.assertEqual(service.dataset_manifest(b), service.dataset_manifest(fresh))

    def test_unchanged_input_does_not_resurrect_damaged_import_copy(self):
        old = self.prepare()
        other = Project.create(self.root / 'other' / 'project.json')
        first = service.connect_dataset(other, old['path'])['dataset']
        tile = service.tile_records(first)[0]
        (Path(first['path']) / tile['native_filename']).rename(self.root / 'held.png')
        next_copy = service.connect_dataset(other, old['path'])['dataset']
        self.assertNotEqual(first['id'], next_copy['id'])

    def test_native_and_valid_change_prevent_export_and_publication(self):
        d = self.prepare()
        service.extract(self.p, d['id'], 'auto')
        saved = d['last_csv']
        tile = service.tile_records(d)[0]
        for role in ('native_filename', 'valid_mask', 'filename'):
            with self.subTest(role=role):
                path = Path(d['path']) / tile[role]
                buf = path.read_bytes()
                stat = path.stat()
                image = cv2.imdecode(np.frombuffer(buf, np.uint8), -1)
                image[0, 0] ^= 255
                self.assertTrue(service.results_are_current(d))
                try:
                    path.write_bytes(cv2.imencode('.png', image)[1].tobytes())
                    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                    self.assertFalse(service.results_are_current(d))
                    with self.assertRaises(ValueError):
                        service.export_csv(d, self.root / (role+'.csv'))
                    with self.assertRaises(ValueError):
                        service.extract(self.p, d['id'], 'auto')
                    self.assertEqual(d['last_csv'], saved)
                finally:
                    path.write_bytes(buf)
        self.assertTrue(service.results_are_current(d))

    def test_measurement_rechecks_inputs_before_publication(self):
        d = self.prepare()
        service.extract(self.p, d['id'], 'auto')
        saved = d['last_csv']
        tile = Path(d['path']) / service.tile_records(d)[0]['native_filename']
        def change(event):
            if event.get('stage') == 'features' and event.get('completed') == 1:
                tile.rename(self.root / 'changed.png')
        with self.assertRaises(ValueError):
            service.extract(self.p, d['id'], 'auto', progress=change)
        self.assertEqual(d['last_csv'], saved)

    def test_no_automatic_fallback_from_lost_pointer_or_unsigned_legacy_folder(self):
        d = self.prepare()
        folder = self.root / 'labels'
        folder.mkdir()
        name = Path(service.tile_records(d)[0]['filename']).stem + '.txt'
        (folder / name).touch()
        service.import_labels(self.p, d['id'], folder)
        service.extract(self.p, d['id'], 'auto')
        self.assertEqual(d['objects'], 0)
        saved = d['last_csv']
        d['labels_dir'] = None
        with self.assertRaises(ValueError):
            service.extract(self.p, d['id'], 'auto')
        d.pop('labels_signature')
        d.pop('polygon_profile')
        d['labels_dir'] = str(folder)
        (folder / name).rename(self.root / 'missing.txt')
        with self.assertRaises(ValueError):
            service.extract(self.p, d['id'], 'auto')
        self.assertEqual(d['last_csv'], saved)

    def test_missing_labels_placeholder_cannot_supply_an_unimported_txt(self):
        d = self.prepare()
        folder = Path(self.p.workspace) / '.missing_labels'
        folder.mkdir()
        (folder / (Path(service.tile_records(d)[0]['filename']).stem+'.txt')).touch()
        with self.assertRaises(ValueError):
            service.extract(self.p, d['id'], 'auto')

    def test_previous_measurement_identifies_annotations_even_after_loss_of_all_links(self):
        d = self.prepare()
        folder = self.root / 'negatives'
        folder.mkdir()
        (folder / (Path(service.tile_records(d)[0]['filename']).stem+'.txt')).touch()
        service.import_labels(self.p, d['id'], folder)
        service.extract(self.p, d['id'], 'auto')
        saved = d['last_csv']
        for key in ('labels_dir', 'labels_signature', 'polygon_profile'):
            d.pop(key)
        self.p.save()
        project = Project.load(self.p.path)
        with self.assertRaises(ValueError):
            service.extract(project, d['id'], 'auto')
        self.assertEqual(Project.load(self.p.path).datasets[0]['last_csv'], saved)
        for key in ('last_csv', 'measurement_signature'):
            with self.subTest(surviving_field=key):
                reopened = Project.load(self.p.path)
                active = reopened.datasets[0]
                active.pop('results_dir')
                active.pop('measurement_signature' if key == 'last_csv' else 'last_csv')
                with self.assertRaises(ValueError):
                    service.extract(reopened, d['id'], 'auto')

    def test_standalone_preparation_keeps_explicit_or_automatic_calibration(self):
        from src.pipeline_manager import BiomedicalPipelineManager
        for name, step, expected in (('automatic', None, 25.), ('manual', .25, 6.25)):
            with self.subTest(choice=name):
                folder = self.root / name
                paths = dict(input_dir=self.root, input_files=[self.original],
                             output_dir=folder/'tiles', labels_dir=folder/'labels',
                             features_dir=folder/'features', raw_output_dir=folder/'raw')
                manager = BiomedicalPipelineManager(**paths, settings=self.p.settings | dict(pixel_size_um=step))
                self.assertEqual(manager.run()['processed'], 1)
                self.assertEqual(manager.run()['skipped'], 1)
                later = BiomedicalPipelineManager(**paths, settings=self.p.settings | dict(pixel_size_um=2.0))
                self.assertEqual(later.run('extract_features')['processed'], 1)
                table = next((folder/'features').rglob('*_features.csv'))
                with table.open(encoding='utf-8-sig', newline='') as handle:
                    row = next(csv.DictReader(handle))
                self.assertEqual(float(row['Area']), 100.)
                self.assertEqual(float(row.get('Area_um2') or 0), expected)

    def test_preparation_keeps_manual_calibration_during_reimport(self):
        self.p._extra_fields['calibration_mode'] = 'manual'
        self.p.settings['pixel_size_um'] = .375
        d = self.prepare()
        other = Project.create(self.root / 'other' / 'project.json', calibration_mode='auto')
        imported = service.connect_dataset(other, d['path'])['dataset']
        self.assertEqual(imported.get('calibration', {}).get('mode'), 'manual')
        service.extract(other, imported['id'], 'auto')
        self.assertEqual(float(service.read_results(imported)[1][0]['Area_um2']), 14.0625)

    def test_new_mode_with_same_step_is_a_new_preparation(self):
        first = self.prepare()
        self.p.settings['pixel_size_um'] = .5
        self.p._extra_fields['calibration_mode'] = 'manual'
        second = self.prepare()
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(second['calibration']['mode'], 'manual')
