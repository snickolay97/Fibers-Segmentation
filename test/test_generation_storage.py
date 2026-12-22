"""Check project boundaries and portable recovery with artificial source images."""
from pathlib import Path
import shutil
import unittest

import numpy as np
import tifffile

from src.desktop import mask_library, synthetic_generation
from src.desktop.project import Project
from src.desktop.project_archive import restore_project_archive, save_project_archive
from src.desktop.service import add_sources
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region
from tools.test_workspace import TemporaryWorkspace
from tools.verify_project_restore import forbid_roots


class GenerationStorageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryWorkspace()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / 'project'
        self.project = Project.create(self.base / 'project.json')
        self.archive = self.root / 'study.zip'

    def _generate(self):
        image = np.full((65, 65), 25, np.uint8)
        image[29:34, 8:57] = 195
        source = self.root / 'sample.tif'
        tifffile.imwrite(source, image)
        record, = add_sources(self.project, [source])
        session = AnnotationSession(*read_annotation_region(
            self.project, dict(kind='source', id=record['id']), 0, 0, (0, 0, 65, 65)))
        session.create_object(image > 100)
        session.set_class(1)
        session.confirm()
        session.set_complete(True)
        ident, = mask_library.add_objects(self.project, session)
        scene = synthetic_generation.blank_scene(91, 91)
        item = mask_library.load_item(self.project, ident)
        scene['layers'].append(synthetic_generation.add_layer(scene, item))
        batch = synthetic_generation.generate_batch(self.project, scene)
        mask_library.archive_item(self.project, ident)
        return ident, batch

    def test_direct_and_copied_generated_tiffs_cannot_become_experimental_sources(self):
        _, batch = self._generate()
        other = Project.create(self.root / 'other' / 'project.json')
        copied = self.root / 'outside.tiff'
        generated = batch / 'Tile_001' / 'image.tif'
        shutil.copyfile(generated, copied)
        legacy = batch / 'inputs' / 'unmarked.tif'
        tifffile.imwrite(legacy, np.zeros((10, 10), np.uint8))
        for path in (generated, copied, legacy):
            with self.subTest(name=path.name), self.assertRaises(ValueError):
                add_sources(other, [path])
        self.assertFalse(other.sources)
        self.assertEqual(len(self.project.sources), 1)

    def test_archive_restores_archived_donors_and_scenes_without_old_project(self):
        ident, batch = self._generate()
        save_project_archive(self.project.path, self.archive)
        restored_root = self.root / 'restored'
        with forbid_roots([self.base]) as attempts:
            restored = Project.load(restore_project_archive(self.archive, restored_root))
            self.assertEqual(mask_library.list_items(restored), [])
            item = mask_library.load_item(restored, ident)
            scene = synthetic_generation.load_scene(restored_root / batch.relative_to(self.base) / 'Tile_001')
            np.testing.assert_array_equal(item['mask'], scene['layers'][0]['mask'])
            self.assertFalse(attempts)

    def test_archive_detects_changed_outputs_and_archived_donors_before_publication(self):
        ident, batch = self._generate()
        for path in (batch / 'Tile_001' / 'masks' / '0001.tif', batch / 'inputs' / 'background.tif',
                     self.base / 'mask_library' / 'objects' / (ident + '.npz')):
            with self.subTest(name=path.name):
                previous = path.read_bytes()
                path.write_bytes(b'damaged')
                with self.assertRaises(ValueError):
                    save_project_archive(self.project.path, self.archive)
                self.assertFalse(self.archive.exists())
                path.write_bytes(previous)

    def test_no_nested_project_restore_or_external_archive_in_generated_storage(self):
        save_project_archive(self.project.path, self.archive)
        other = Project.create(self.root / 'foreign' / 'project.json')
        for name in ('synthetic', 'mask_library'):
            parent = Path(other.workspace) / name
            parent.mkdir()
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    restore_project_archive(self.archive, parent / 'restore')
                with self.assertRaises(ValueError):
                    save_project_archive(self.project.path, parent / 'study.zip')
                self.assertFalse(list(parent.iterdir()))
