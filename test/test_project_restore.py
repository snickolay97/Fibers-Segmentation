"""Restore diagnostics distinguish preserved bytes from portable active paths."""
import copy
import json
from pathlib import Path
import shutil
import sqlite3
import unittest

import cv2
import numpy as np
import tifffile

from tools.verify_project_restore import (copy_tree, directories, external_active_locations,
                                          forbid_roots, manifest, mapped_document, verify_content)
from tools.test_workspace import TemporaryWorkspace, copy_workspace
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession


class ProjectRestoreTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryWorkspace(prefix='project_restore_')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def test_full_copy_preserves_nested_bytes_and_omits_only_transient_lock(self):
        source = self.root / 'source'
        (source / 'measurements').mkdir(parents=True)
        (source / 'empty').mkdir()
        (source / 'project.json').write_bytes(b'{"schema_version":1}')
        (source / 'project.json.lock').write_bytes(b'active test lock')
        (source / 'measurements' / 'labels.sqlite3').write_bytes(b'fixture database bytes')
        before = manifest(source)
        copy_tree(source, self.root / 'backup', before)
        copy_tree(self.root / 'backup', self.root / 'restored', before)
        self.assertEqual(manifest(source), before)
        self.assertEqual(manifest(self.root / 'restored'), before)
        self.assertEqual(len(before), 2)
        self.assertTrue((self.root / 'restored' / 'empty').is_dir())
        self.assertEqual(directories(source), directories(self.root / 'restored'))

    def test_mapping_changes_only_active_owned_locators(self):
        source = self.root / 'source'
        destination = self.root / 'restored'
        provenance = dict(path=str(source / 'historical.tif'), measurement_signature='stable')
        original = dict(path=str(source / 'project.json'), workspace=str(source),
            sources=[dict(path=str(source / 'sources' / 'image.tif'), original_path='historical acquisition')],
            datasets=[dict(path=str(source / 'tiles'), results_dir=str(source / 'measurement'),
                last_csv=str(source / 'measurement' / 'features.csv'),
                source_signature=provenance, measurement_signature='stable')],
            history=[dict(path=str(source / 'old'))])
        before = copy.deepcopy(original)
        mapped = mapped_document(original, [source], destination)
        self.assertEqual(original, before)
        self.assertEqual(mapped['datasets'][0]['last_csv'], str(destination / 'measurement' / 'features.csv'))
        self.assertEqual(mapped['datasets'][0]['source_signature'], provenance)
        self.assertEqual(mapped['history'], original['history'])

    def test_guard_blocks_original_file_and_sqlite_but_allows_restored(self):
        source = self.root / 'source'
        source.mkdir()
        (source / 'project.json').write_bytes(b'{}')
        restored = self.root / 'restored'
        restored.mkdir()
        (restored / 'project.json').write_bytes(b'{}')
        with forbid_roots([source]) as attempts:
            with self.assertRaises(PermissionError):
                (source / 'project.json').read_bytes()
            with self.assertRaises(PermissionError):
                sqlite3.connect((source / 'project.sqlite3').as_uri() + '?mode=ro', uri=True)
            self.assertEqual((restored / 'project.json').read_bytes(), b'{}')
        self.assertEqual(len(attempts), 2)

    def test_unopened_tiff_is_relocated_but_external_annotations_are_not(self):
        original, restored = self.root / 'original', self.root / 'restored'
        project = Project.create(original / 'project.json')
        tifffile.imwrite(original / 'image.tif', np.ones((12, 12), np.uint8))
        project.sources = [dict(path=str(original / 'image.tif'))]
        project.save()
        copy_workspace(original, restored)
        report = verify_content(restored, project.to_dict(), [original])
        self.assertTrue(report['portable_reopening_passed'])
        self.assertFalse(report['diagnostic_in_memory_remap'])
        self.assertTrue(report['ordinary_load']['returned'])
        self.assertEqual(report['ordinary_load']['current_datasets'], [])
        self.assertEqual(report['ordinary_load']['external_or_missing_active_locations'], [])
        self.assertEqual(len(report['ordinary_load']['stored_external_active_locations']), 1)
        (original / 'labels').mkdir()
        document = dict(sources=[dict(path=str(original / 'image.tif'))], datasets=[])
        self.assertEqual(len(external_active_locations(document, restored)), 1)
        document['datasets'] = [dict(labels_dir=str(original / 'labels'))]
        self.assertEqual(len(external_active_locations(document, restored)), 2)
        document = dict(sources=[dict(path=str(restored / '..' / 'original' / 'image.tif'))])
        self.assertEqual(len(external_active_locations(document, restored)), 1)

    def test_restored_unmeasured_dataset_needs_a_unique_manifest_and_its_images(self):
        original, restored = self.root / 'original', self.root / 'restored'
        project = Project.create(original / 'project.json')
        dataset = original / 'datasets' / 'sample'
        (dataset / 'overview').mkdir(parents=True)
        tile_name, mask_name = 'sample_tile_0001.png', 'valid.png'
        pixels = np.full((2, 2), 255, np.uint8)
        for name in (tile_name, mask_name):
            self.assertTrue(cv2.imwrite(str(dataset / name), pixels))
        record = dict(id=1, filename=tile_name, valid_mask=mask_name, valid_pixels=4,
                      x1=0, y1=0, x2=2, y2=2)
        coord_file = Path('overview') / 'sample_tiles_coords.json'
        (dataset / coord_file).write_text(json.dumps(
            dict(schema_version=2, image_shape=[2, 2], tiles=[record])), encoding='utf8')
        project.datasets = [dict(id='sample-id', name='sample', status='awaiting_review',
                                 path=str(dataset)),
                            dict(id='failed-run', stage='prepare', status='error',
                                 path=str(original / 'never_published'))]
        project.save()
        for problem in ('intact', 'missing manifest', 'ambiguous manifest', 'missing mask'):
            with self.subTest(problem=problem):
                copy_root = restored / problem
                copy_workspace(original, copy_root)
                restored_dataset = copy_root / dataset.relative_to(original)
                coords = restored_dataset / coord_file
                if problem == 'missing manifest':
                    coords.unlink()
                elif problem == 'ambiguous manifest':
                    shutil.copy2(coords, coords.with_name('copy_tiles_coords.json'))
                elif problem == 'missing mask':
                    (restored_dataset / mask_name).unlink()
                report = verify_content(copy_root, project.to_dict(), [original])
                self.assertEqual(report['catalog']['state'], 'current')
                self.assertEqual(report['portable_reopening_passed'], problem == 'intact')
                if problem != 'intact':
                    self.assertEqual(report['dataset_artifacts'][0]['id'], 'sample-id')
                    self.assertEqual(report['dataset_artifacts'][0]['path'], str(restored_dataset))
                    self.assertTrue(report['dataset_artifacts'][0]['error'])

    def test_training_draft_snapshot_survives_but_relocated_active_context_is_refused(self):
        project = Project.create(self.root / 'original' / 'project.json')
        image = np.arange(144, dtype=np.uint16).reshape(12, 12)
        context = dict(image_path=str(Path(project.workspace) / 'sources' / 'image.tif'),
                       image_revision=[1, 2, 3], region_xywh=[0, 0, 12, 12])
        session = AnnotationSession(image, context=context)
        mask = np.zeros((12, 12), bool)
        mask[2:6, 3:7] = True
        object_id = session.create_object(mask=mask)
        saved = session.save(project)
        restored = self.root / 'restored_draft'
        copy_workspace(saved, restored)
        reopened = AnnotationSession.load(restored)
        np.testing.assert_array_equal(reopened.image, image)
        np.testing.assert_array_equal(reopened.objects[object_id]['mask'], mask)
        relocated_context = dict(context, image_path=str(self.root / 'copy' / 'sources' / 'image.tif'),
                                 image_revision=[1, 9, 3])
        with self.assertRaises(ValueError):
            AnnotationSession.load(restored, image=image, context=relocated_context)
        self.assertEqual((restored / 'annotation.json').read_bytes(), (saved / 'annotation.json').read_bytes())


if __name__ == '__main__':
    unittest.main()
