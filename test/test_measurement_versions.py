"""A recovered project's missing measurement folders must not be reused."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.dataset_trash import remove_dataset
from src.desktop.project import Project
from src.desktop.storage_names import next_measurement_path


class MeasurementVersionTests(unittest.TestCase):
    def test_preparations_sharing_a_folder_reserve_their_recorded_versions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            project = Project.create(root / 'project.json')
            parent = root / 'measurements' / 'sample'
            dataset = dict(id='new', name='sample')
            project.datasets = [
                dataset,
                dict(id='old', name='sample', results_dir=str(parent / 'Measurement_999')),
                dict(id='unrelated', name='other', results_dir=str(parent.parent / 'other' / 'Measurement_2050')),
            ]
            (parent / 'Measurement_3000_notes').mkdir(parents=True)
            self.assertEqual(next_measurement_path(project, dataset), parent / 'Measurement_1000')
            remove_dataset(project, 'old')
            self.assertEqual(next_measurement_path(project, dataset), parent / 'Measurement_1000')
            (parent / 'Measurement_1005').mkdir()
            self.assertEqual(next_measurement_path(project, dataset), parent / 'Measurement_1006')

    def test_extraction_with_missing_prior_measurements_continues_after_highest_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            settings = PipelineSettings(target_size=64, overview_size=128)
            project = Project.create(root / 'project.json', settings=settings.to_dict())
            base = root / 'datasets' / 'sample'
            image = np.ones((32, 32), dtype=np.uint8)
            SmartSlicer(settings=settings).slice(image, image, image, 'sample', base)
            versions = root / 'measurements' / 'sample'
            dataset = dict(id='one', name='sample', path=str(base),
                           results_dir=str(versions / 'Measurement_228'))
            project.datasets.append(dataset)
            project.save()
            service.extract(project, 'one', labels_mode='auto')
            self.assertEqual(Path(dataset['results_dir']), versions / 'Measurement_229')
            self.assertTrue(Path(dataset['last_csv']).is_file())
            self.assertFalse((versions / 'Measurement_001').exists())

            later = versions / 'Measurement_235'
            later.mkdir()
            marker = later / 'retained'
            marker.write_bytes(b'preserved measurement')
            service.extract(project, 'one', labels_mode='auto')
            self.assertEqual(Path(dataset['results_dir']), versions / 'Measurement_236')
            self.assertEqual(marker.read_bytes(), b'preserved measurement')
