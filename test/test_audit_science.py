"""Integrity regressions for imported v3 geometry and standalone runs."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.partition_geometry import find_dataset_manifest, validate_dataset
from src.pipeline_manager import BiomedicalPipelineManager


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}


class ScienceAuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'input'
        self.source.mkdir()
        self.options = PipelineSettings(target_size=64, overview_size=160, min_corridor_width=2,
                                        enable_bilateral=False, enable_tophat=False,
                                        enable_gamma=False, enable_closing=False, enable_dilation=False)
        self.run_manager = BiomedicalPipelineManager(
            input_dir=self.source, output_dir=self.root / 'tiles', raw_output_dir=self.root / 'raw',
            labels_dir=self.root / 'labels', features_dir=self.root / 'features', settings=self.options)

    def external(self, *, overlap):
        base = self.root / 'tiles' / 'sim'
        image = np.zeros((30, 100), np.uint8)
        image[4:16, 8:20] = image[4:16, 62:74] = 200
        manifest = SmartSlicer(settings=self.options).slice(image, image, np.zeros_like(image), 'sim', base)
        self.assertEqual(len(validate_dataset(base, check_pixels=True)['tiles']), 2)
        if overlap:
            second = manifest['tiles'][1]
            self.assertEqual((second['x1'], second['x2']), (54, 100))
            second.update(x1=0, x2=46)
            find_dataset_manifest(base).write_text(json.dumps(manifest), encoding='utf8')
        return base

    def test_overlapping_unsealed_import_rejected_before_copy(self):
        base = self.external(overlap=True)
        before = files(base)
        project = Project.create(self.root / 'pr' / 'project.json', 'Synthetic')
        self.addCleanup(set_language, get_language())
        for language, fragment in [('en', '(?i)overlap'), ('ru', 'пересекаются'), ('he', 'חפיפה')]:
            with self.subTest(language=language):
                set_language(language)
                with self.assertRaisesRegex(ValueError, fragment):
                    service.connect_dataset(project, base)
        self.assertEqual(project.datasets, [])
        self.assertEqual(files(base), before)

    def test_unsealed_overlap_rejected_in_both_standalone_modes(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        self.external(overlap=True)
        for legacy in (False, True):
            result = self.run_manager.run('extract_features', allow_legacy=legacy)
            self.assertEqual((result['processed'], result['failed']), (0, 1))
            self.assertIn('overlap', result['datasets'][0]['error'].lower())
            self.assertFalse((self.root / 'features').exists())

    def test_valid_unsealed_import_has_two_independent_objects(self):
        base = self.external(overlap=False)
        before = files(base)
        project = Project.create(self.root / 'pr' / 'project.json', 'Synthetic')
        dataset = service.connect_dataset(project, base)['dataset']
        report = service.extract(project, dataset['id'], labels_mode='auto')
        self.assertEqual(report['objects'], 2)
        self.assertEqual(files(base), before)

    def test_explicit_empty_selection_never_uses_previous_outputs(self):
        for name in ('sim1', 'sim2'):
            tifffile.imwrite(self.source / (name + '.tif'), np.full((32, 32), 180, np.uint8))
        self.assertEqual(self.run_manager.run('end_to_end')['processed'], 2)
        before = files(self.root)
        self.run_manager.settings.min_sub_object_area = 9999
        for names in ([], (), set()):
            report = self.run_manager.run('extract_features', dataset_names=names)
            self.assertEqual(report['datasets'], [])
            self.assertEqual(files(self.root), before)

    def test_explicit_reruns_keep_the_first_csv_and_masks(self):
        self.external(overlap=False)
        first = self.run_manager.run('extract_features', dataset_names=None)
        old = Path(first['datasets'][0]['features']['csv_path'])
        self.assertEqual(old, self.root / 'features' / 'sim' / 'sim_features.csv')
        before = files(old.parent)
        self.run_manager.settings.min_sub_object_area = 9999
        for number in (2, 3):
            report = self.run_manager.run('extract_features', dataset_name='sim')
            self.assertEqual((report['processed'], report['failed']), (1, 0))
            new = Path(report['datasets'][0]['features']['csv_path'])
            self.assertEqual(new, old.parent / f'Measurement_{number:03d}' / old.name)
            with new.open(encoding='utf8') as stream:
                self.assertEqual(list(csv.DictReader(stream)), [])
            self.assertTrue((new.parent / 'verification_masks' / 'object_locations.json').is_file())
            self.assertEqual({key: (old.parent / key).read_bytes() for key in before}, before)
            before = files(old.parent)
