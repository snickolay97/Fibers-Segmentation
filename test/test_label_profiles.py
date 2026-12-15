"""D3 import and measurement boundaries on disposable native tiles."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.app_settings import PipelineSettings, PipelineCancelled
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.project import Project


SQUARE = '0 0.25 0.25 0.5 0.25 0.5 0.5 0.25 0.5\n'
OUTER = '0 0.125 0.125 0.625 0.125 0.625 0.625 0.125 0.625\n'


class ImportProfileTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.settings = PipelineSettings(target_size=64, overview_size=128)
        self.project = Project.create(self.root / 'p' / 'project.json', settings=self.settings.to_dict())
        self.prepare(np.full((64, 64), 176, np.uint8))

    def prepare(self, image):
        folder = self.root / ('sample' + str(len(self.project.datasets)))
        SmartSlicer(settings=self.settings).slice(image, image, np.ones_like(image), folder.name, folder)
        ds = service.connect_dataset(self.project, folder)['dataset']
        self.dataset_id = ds['id']
        service.mark_reviewed(self.project, self.dataset_id)
        record, = service.tile_records(ds)
        self.txt = self.source / Path(record['filename']).with_suffix('.txt').name
        self.txt.write_text(SQUARE, encoding='ascii')

    @property
    def ds(self):
        return self.project.get_dataset(self.dataset_id)

    def stage(self, scheme='pixel_edges'):
        return service.execute_action(self.project, dict(action='import_labels', dataset_id=self.dataset_id,
                                      labels_source=str(self.source), polygon_profile=scheme,
                                      expected_signature=service.content_signature(self.source)))

    def active(self):
        return tuple(self.ds.get(key) for key in ('last_csv', 'labels_dir', 'measurement_signature',
                                                   'results_dir', 'results_current', 'labels_signature'))

    def area(self):
        row, = service.read_results(self.ds)[1]
        return float(row['Area'])

    def test_unspecified_profile_requires_choice(self):
        with self.assertRaises(ValueError):
            service.import_labels(self.project, self.dataset_id, self.source)
        self.assertIsNone(self.ds.get('labels_dir'))

    def test_identity_and_profile_survive_reopen(self):
        service.extract(self.project, self.dataset_id, 'auto')
        active = self.active()
        first = self.stage()
        self.assertEqual(active, self.active())
        self.assertTrue(service.results_are_current(self.ds))
        self.project = Project.load(self.project.path)
        self.assertEqual(self.ds['pending_labels']['polygon_profile'], 'pixel_edges')
        service.extract(self.project, self.dataset_id)
        self.assertEqual(self.area(), 256)
        self.assertEqual(first['labels_dir'], self.ds['labels_dir'])
        self.assertNotIn('pending_labels', self.ds)
        original = self.active()
        self.stage('pixel_indices')
        service.extract(self.project, self.dataset_id)
        self.assertEqual(self.area(), 289)
        self.assertNotEqual(self.ds['labels_signature'], original[-1])
        run = json.loads((Path(self.ds['results_dir']) / 'measurement_run.json').read_bytes())
        self.assertEqual(run['polygon_profile'], 'pixel_indices')
        self.assertEqual(run['annotation_signature'], self.ds['labels_signature'])
        self.assertTrue(Path(original[0]).is_file())
        info = Path(self.ds['labels_dir']) / 'polygon_profile.json'
        info.write_bytes(info.read_bytes().replace(b'pixel_indices', b'pixel_edges'))
        self.assertFalse(service.results_are_current(self.ds))
        with self.assertRaises(ValueError):
            service.extract(self.project, self.dataset_id)

    def test_pending_conflict_preserves_current_measurement(self):
        image = np.zeros((64, 64), np.uint8)
        image[18:28, 18:28] = 180
        self.prepare(image)
        self.stage()
        service.extract(self.project, self.dataset_id)
        before = self.active()
        self.txt.write_text(OUTER + SQUARE, encoding='ascii')
        self.stage()
        with self.assertRaisesRegex(ValueError, self.txt.name):
            service.extract(self.project, self.dataset_id)
        self.project = Project.load(self.project.path)
        self.assertEqual(self.active(), before)
        self.assertEqual(self.area(), 100)
        service.execute_action(self.project, dict(action='discard_pending_labels', dataset_id=self.dataset_id))
        self.assertNotIn('pending_labels', self.ds)
        self.assertEqual(self.active(), before)

    def test_changed_preview_and_malformed_inputs(self):
        old = service.content_signature(self.source)
        self.txt.write_text(OUTER, encoding='ascii')
        with self.assertRaises(ValueError):
            service.execute_action(self.project, dict(action='import_labels', dataset_id=self.dataset_id,
                                  labels_source=str(self.source), polygon_profile='pixel_edges', expected_signature=old))
        self.assertNotIn('pending_labels', self.ds)
        self.stage()
        before = self.ds['pending_labels'].copy()
        for annotation in (SQUARE + SQUARE, '0 0 0 1 1 0 1 1 0\n', '1 0 0 0.5 0.5 1 1\n'):
            self.txt.write_text(annotation, encoding='ascii')
            with self.assertRaisesRegex(ValueError, self.txt.name):
                self.stage()
            self.assertEqual(before, self.ds['pending_labels'])

    def test_failed_save_or_cancel_never_activates_draft(self):
        service.extract(self.project, self.dataset_id, 'auto')
        initial = self.active()
        with patch.object(self.project, 'save', side_effect=OSError('test failure')):
            with self.assertRaises(OSError):
                self.stage()
        self.assertNotIn('pending_labels', self.ds)
        self.assertEqual(initial, self.active())
        self.stage()
        with self.assertRaises(PipelineCancelled):
            service.extract(self.project, self.dataset_id, cancelled=lambda: True)
        self.assertEqual(initial, self.active())
        real = self.project.add_history
        def interrupt(action, **kwargs):
            if action == 'extract_finished':
                raise OSError('simulated publication failure')
            real(action, **kwargs)
        with patch.object(self.project, 'add_history', side_effect=interrupt):
            with self.assertRaises(OSError):
                service.extract(self.project, self.dataset_id)
        self.assertEqual(initial, self.active())
        self.project = Project.load(self.project.path)
        self.assertEqual(initial, self.active())
        self.assertIn('pending_labels', self.ds)
        self.assertTrue(service.results_are_current(self.ds))

    def test_mixed_case_txt_cannot_be_mistaken_for_an_unlabelled_tile(self):
        image = np.zeros((64, 128), dtype=np.uint8)
        image[10:30, 12:36] = image[10:30, 78:102] = 191
        folder = self.root / 'pair'
        SmartSlicer(settings=self.settings).slice(image, image, (image > 0).astype(np.uint8), 'pair', folder)
        ds = service.connect_dataset(self.project, folder)['dataset']
        self.dataset_id = ds['id']
        service.mark_reviewed(self.project, self.dataset_id)
        records = service.tile_records(ds)
        self.assertGreaterEqual(len(records), 2)
        names = [Path(record['filename']).stem for record in records]
        first, second = names[:2]
        (self.source / (first + '.txt')).write_text('', encoding='ascii')
        (self.source / (second + '.TXT')).write_text('', encoding='ascii')
        service.extract(self.project, self.dataset_id, 'auto')
        prior = self.active()
        with self.assertRaisesRegex(ValueError, second):
            self.stage()
        self.assertNotIn('pending_labels', self.ds)
        self.assertEqual(self.active(), prior)
        self.assertTrue(service.results_are_current(self.ds))

    def test_legacy_readable_but_crossing_cannot_be_published_anew(self):
        folder = Path(self.project.workspace) / 'old'
        folder.mkdir()
        (folder / self.txt.name).write_text('0 0 0 1 1 0 1 1 0\n', encoding='ascii')
        self.ds.update(labels_dir=str(folder), labels_signature=service.content_signature(folder))
        with self.assertRaisesRegex(ValueError, self.txt.name):
            service.extract(self.project, self.dataset_id)

    def test_sidecar_requires_geometry_and_rejects_changed_input(self):
        from src.label_profiles import write_profile, verify_profile
        record, = service.tile_records(self.ds)
        write_profile(self.source, 'pixel_edges', [record])
        self.assertEqual(verify_profile(self.source, [record]), 'pixel_edges')
        missing = dict(record)
        missing.pop('x1')
        with self.assertRaises(ValueError):
            verify_profile(self.source, [missing])
        self.txt.write_text(OUTER, encoding='ascii')
        with self.assertRaises(ValueError):
            self.stage()
        self.assertNotIn('pending_labels', self.ds)

    def test_historical_folder_replays_without_rewriting_txt(self):
        folder = Path(self.project.workspace) / 'old'
        folder.mkdir()
        (folder / self.txt.name).write_bytes(self.txt.read_bytes())
        self.ds.update(labels_dir=str(folder), labels_signature=service.content_signature(folder))
        service.extract(self.project, self.dataset_id)
        self.assertEqual(self.area(), 289)
        self.assertEqual([self.txt.name], [path.name for path in folder.iterdir()])
        run = json.loads((Path(self.ds['results_dir']) / 'measurement_run.json').read_bytes())
        self.assertEqual(run['polygon_profile'], 'legacy')
