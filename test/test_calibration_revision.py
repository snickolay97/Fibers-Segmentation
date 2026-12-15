"""A prepared dataset owns the scale and source plane used by its measurements."""
import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.block3_feature_extractor import TopologicalFeatureExtractor
from src.desktop import service, source_options
from src.desktop.dataset_identity import dataset_revision
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_publication import publish_annotations
from src.pipeline_manager import BiomedicalPipelineManager


class CalibrationRevisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.options = PipelineSettings(target_size=64, overview_size=100, enable_bilateral=False,
                                        enable_tophat=False, enable_gamma=False).to_dict()
        self.project = Project.create(self.root/'p/project.json', settings=self.options, calibration_mode='auto')
        self.image = np.zeros((64, 64), np.uint8)
        self.image[12:22, 8:18] = 200

    def prepare(self):
        source = self.root/'s.tif'
        tifffile.imwrite(source, self.image, ome=True,
                         metadata=dict(axes='YX', PhysicalSizeX=.5, PhysicalSizeY=.5))
        self.owned = Path(service.add_sources(self.project, [source])[0]['path'])
        result = service.prepare(self.project)
        self.assertEqual(result['processed'], 1, result)
        self.dataset, = self.project.datasets
        service.mark_reviewed(self.project, self.dataset['id'])

    def replace_metadata(self):
        stat = self.owned.stat()
        data = self.owned.read_bytes()
        for axis in (b'X', b'Y'):
            prefix = b'PhysicalSize' + axis
            data = data.replace(prefix+b'="0.5"', prefix+b'="2.0"')
        self.owned.write_bytes(data)
        os.utime(self.owned, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        actual = self.owned.stat()
        self.assertEqual((stat.st_size, stat.st_mtime_ns), (actual.st_size, actual.st_mtime_ns))
        self.assertEqual(source_options.inspect_tiff(self.owned)['calibration']['pixel_size_um'], 2.)
        np.testing.assert_array_equal(tifffile.imread(self.owned), self.image)

    def check_scale(self, expected=.5):
        run = json.loads((Path(self.dataset['results_dir'])/'measurement_run.json').read_text('utf8'))
        self.assertEqual(run['calibration']['pixel_size_um'], expected)
        self.assertEqual([run['settings'][k] for k in ('channel', 'plane', 'pixel_size_um')], [0, 0, expected])
        _, rows = service.read_results(self.dataset)
        row, = rows
        self.assertEqual(float(row['Area']), 100)
        self.assertEqual(float(row['Area_um2']), 100 * expected ** 2)
        self.assertTrue(service.results_are_current(self.dataset))
        return run

    def test_same_size_and_time_metadata_replacement_does_not_recalibrate_old_tiles(self):
        self.prepare()
        service.extract(self.project, self.dataset['id'], 'auto')
        self.check_scale()
        csv = Path(self.dataset['last_csv'])
        original = csv.read_bytes()
        self.replace_metadata()
        self.project = Project.load(self.project.path)
        self.dataset = self.project.get_dataset(self.dataset['id'])
        service.extract(self.project, self.dataset['id'], 'auto')
        self.check_scale()
        self.assertEqual(csv.read_bytes(), original)
        self.assertNotEqual(csv, Path(self.dataset['last_csv']))

    def standalone(self, folder, scale=2., **kwargs):
        settings = PipelineSettings(**dict(self.options, pixel_size_um=scale))
        return TopologicalFeatureExtractor(str(folder), str(self.root/'labels'), str(self.root/'features'),
                                           settings=settings, allow_legacy=False, **kwargs).execute()

    def assert_csv_scale(self, summary, expected):
        with Path(summary['csv_path']).open('r', encoding='utf8', newline='') as stream:
            row, = list(csv.DictReader(stream))
        self.assertEqual(float(row['Area']), 100)
        if expected is None:
            self.assertNotIn('Area_um2', row)
        else:
            self.assertEqual(float(row['Area_um2']), 100 * expected ** 2)

    def test_standalone_manager_reuses_the_preparation_scale(self):
        self.prepare()
        self.replace_metadata()
        folder = Path(self.dataset['path'])
        manager = BiomedicalPipelineManager(output_dir=folder.parent, labels_dir=self.root/'labels',
            features_dir=self.root/'features', settings=dict(self.options, pixel_size_um=2.))
        result = manager.run('extract_features', dataset_names=[folder.name])
        self.assertEqual((result['processed'], result['failed']), (1, 0), result)
        self.assert_csv_scale(result['datasets'][0]['features'], .5)

    def test_direct_extraction_keeps_saved_plane_and_scale(self):
        self.prepare()
        result = self.standalone(self.dataset['path'])
        self.assert_csv_scale(result, .5)
        path = self.root/'features/verification_masks/object_locations.json'
        for evidence in (result, json.loads(path.read_text('utf8'))):
            self.assertEqual((evidence['channel'], evidence['plane']), (0, 0))
            self.assertEqual(evidence['calibration']['pixel_size_um'], .5)

    def test_standalone_cannot_restore_conflicting_physical_units(self):
        folder = self.root/'sample'
        metadata = dict(status='valid', pixel_size_um=.5, x_um=.5, y_um=.7)
        run = dict(settings=dict(self.options, pixel_size_um=.5), source_image=dict(calibration=metadata))
        SmartSlicer(settings=PipelineSettings.from_dict(self.options)).slice(
            self.image, self.image, np.ones_like(self.image), 'sample', folder, run_info=run)
        self.assert_csv_scale(self.standalone(folder), None)

    def test_historical_direct_call_without_run_info_keeps_manual_calibration(self):
        folder = self.root/'sample'
        SmartSlicer(settings=PipelineSettings.from_dict(self.options)).slice(
            self.image, self.image, np.ones_like(self.image), 'sample', folder)
        self.assert_csv_scale(self.standalone(folder), 2.)

    def test_service_verified_inputs_keep_more_restrictive_project_scale(self):
        self.prepare()
        inputs = {}
        dataset_revision(self.dataset['path'], measurement_inputs=inputs)
        result = self.standalone(self.dataset['path'], scale=None, measurement_inputs=inputs)
        self.assert_csv_scale(result, None)

    def test_direct_extraction_aborts_if_manifest_changes_during_work(self):
        self.prepare()
        folder = Path(self.dataset['path'])
        path, = (folder/'overview').glob('*_tiles_coords.json')

        def change_scale(event):
            if event.get('completed') == 1:
                manifest = json.loads(path.read_text('utf8'))
                manifest['run_info']['settings']['pixel_size_um'] = 2.
                path.write_text(json.dumps(manifest), encoding='utf8')

        with self.assertRaises(ValueError):
            self.standalone(folder, progress=change_scale)
        self.assertFalse((self.root/'features/dataset_features.csv').exists())

    def test_first_publication_pins_the_prepared_scale(self):
        self.prepare()
        self.replace_metadata()
        tile, = [r for r in service.tile_records(self.dataset) if not r['excluded']]
        name = Path(tile['filename']).stem
        h, w = tile['transform']['native_crop_shape']
        session = AnnotationSession(self.image[:h, :w], np.ones((h, w), bool),
            dict(dataset_id=self.dataset['id'], tile_name=name, source_id=self.dataset['source_id']))
        session.create_object(mask=session.image > 0)
        session.set_class(0)
        session.confirm()
        publish_annotations(self.project, self.dataset['id'], name, session)
        self.check_scale()

    def test_new_manual_settings_only_apply_to_future_preparation(self):
        self.prepare()
        self.project.settings.update(channel=3, plane=7, pixel_size_um=2.)
        self.project._extra_fields['calibration_mode'] = 'manual'
        self.project.save()
        service.extract(self.project, self.dataset['id'], 'auto')
        run = self.check_scale()
        self.assertEqual(run['calibration']['mode'], 'auto')
        self.assertEqual(self.project.settings['pixel_size_um'], 2.)

    def test_manual_preparation_survives_switch_to_auto(self):
        self.project._extra_fields['calibration_mode'] = 'manual'
        self.project.settings['pixel_size_um'] = .25
        self.prepare()
        self.project._extra_fields['calibration_mode'] = 'auto'
        self.project.settings['pixel_size_um'] = None
        self.project.save()
        service.extract(self.project, self.dataset['id'], 'auto')
        self.assertEqual(self.check_scale(.25)['calibration']['mode'], 'manual')

    def test_imported_plane_is_not_the_current_project_plane(self):
        self.prepare()
        other = Project.create(self.root/'q/project.json', settings=dict(self.options, channel=2, plane=1,
                               pixel_size_um=2.), calibration_mode='manual')
        imported = service.connect_dataset(other, self.dataset['path'])['dataset']
        options, cal = source_options.source_options(other, other.settings, dataset=imported)
        self.assertEqual((options.channel, options.plane, options.pixel_size_um), (0, 0, .5))
        self.assertEqual(cal['source'], 'OME PhysicalSizeX/Y')

    def resolve_legacy(self, run, **data):
        with patch.object(service, 'dataset_manifest', return_value={'run_info': run}):
            return source_options.source_options(self.project, dict(self.options, channel=4, plane=5),
                                                 dataset=dict(id='d', path='unused', **data))

    def test_saved_manual_override_in_manifest_has_priority_over_ome(self):
        auto = dict(status='valid', pixel_size_um=.5, x_um=.5, y_um=.5)
        manual = dict(mode='manual', pixel_size_um=.25)
        run = dict(settings=dict(channel=1, plane=2, pixel_size_um=.25), calibration=manual,
                   source_image=dict(calibration=auto))
        opts, cal = self.resolve_legacy(run, imported=True)
        self.assertEqual((opts.channel, opts.plane, opts.pixel_size_um, cal['mode']), (1, 2, .25, 'manual'))

    def test_saved_metadata_conflicts_cannot_yield_an_automatic_scalar(self):
        auto = dict(status='valid', pixel_size_um=.5, x_um=.5, y_um=.5)
        for metadata in [dict(auto, y_um=.75), dict(auto, status='unsupported_unit'),
                         dict(auto, status='anisotropic'), dict(auto, pixel_size_um=.75),
                         dict(auto, pixel_size_um=True), dict(auto, pixel_size_um=float('nan'))]:
            with self.subTest(metadata=metadata):
                run = dict(settings=dict(pixel_size_um=.5), source_image=dict(calibration=metadata))
                opts, cal = self.resolve_legacy(run, imported=True)
                self.assertIsNone(opts.pixel_size_um)
                self.assertIsNone(cal['pixel_size_um'])

    def test_unverified_import_does_not_borrow_manual_project_defaults(self):
        defaults = dict(channel=2, plane=4, pixel_size_um=3.)
        opts, _ = self.resolve_legacy({}, imported=True, settings=defaults)
        self.assertIsNone(opts.pixel_size_um)
        self.assertEqual((opts.channel, opts.plane), (0, 0))

    def test_invalid_import_metadata_cannot_restore_a_scalar(self):
        run = dict(settings=dict(channel=2, plane=1, pixel_size_um=.5),
                   source_image=dict(calibration=['invalid']))
        settings, cal = source_options.imported_options({'run_info': run})
        self.assertEqual((settings['channel'], settings['plane']), (2, 1))
        self.assertIsNone(settings['pixel_size_um'])
        self.assertEqual(cal['status'], 'conflict')

    def test_measurement_settings_reject_invalid_numbers_even_if_equal(self):
        settings = dict(channel=0, plane=1, pixel_size_um=1.)
        d = dict(settings=settings)
        for key, value in (('channel', False), ('plane', True), ('pixel_size_um', True)):
            run = dict(settings=dict(settings, **{key: value}))
            with self.subTest(key=key):
                self.assertFalse(source_options.measurement_matches_preparation(d, run, {}))

    def test_legacy_unlinked_preparation_keeps_its_recorded_settings(self):
        opts, _ = self.resolve_legacy({}, settings=dict(channel=3, plane=2, pixel_size_um=.25))
        self.assertEqual((opts.channel, opts.plane, opts.pixel_size_um), (3, 2, .25))

    def test_disagreement_between_dataset_and_run_is_not_a_new_scale(self):
        auto = dict(mode='auto', status='valid', pixel_size_um=.5, x_um=.5, y_um=.5)
        run = dict(settings=dict(pixel_size_um=.5), source_image=dict(calibration=auto))
        opts, cal = self.resolve_legacy(run, settings=dict(pixel_size_um=3.), calibration=auto)
        self.assertIsNone(opts.pixel_size_um)
        self.assertIsNone(cal['pixel_size_um'])

    def test_publication_rejects_prior_measurement_with_wrong_scale(self):
        self.prepare()
        service.extract(self.project, self.dataset['id'], 'auto')
        path = Path(self.dataset['results_dir'])/'measurement_run.json'
        run = json.loads(path.read_text('utf8'))
        run['settings']['pixel_size_um'] = 2.
        run['calibration'].update(pixel_size_um=2., x_um=2., y_um=2.)
        path.write_text(json.dumps(run), encoding='utf8')
        self.dataset['measurement_signature'] = service.fingerprint(run)
        self.project.save()
        old = self.dataset['last_csv']
        tile, = [r for r in service.tile_records(self.dataset) if not r['excluded']]
        name = Path(tile['filename']).stem
        h, w = tile['transform']['native_crop_shape']
        session = AnnotationSession(self.image[:h, :w], np.ones((h, w), bool),
            dict(dataset_id=self.dataset['id'], tile_name=name, source_id=self.dataset['source_id']))
        session.create_object(points=[[25, 30], [35, 30], [35, 40], [25, 40]])
        session.set_class(0)
        session.confirm()
        with self.assertRaises(ValueError):
            publish_annotations(self.project, self.dataset['id'], name, session)
        self.assertEqual(self.dataset['last_csv'], old)
