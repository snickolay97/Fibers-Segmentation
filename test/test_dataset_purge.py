"""Exercise irreversible operations only on private temporary projects."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.dataset_purge import plan_purge, purge_dataset
from src.desktop.dataset_trash import remove_dataset, removed_datasets, restore_dataset, purge_pending
from src.desktop.project import Project, ProjectRevisionError


class DatasetPurgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name).resolve()
        p = self.project = Project.create(root/'project.json')
        self.run = root/'runs'/'Preparation_001'
        for key in 'abcd':
            source = root/'sources'/(key+'.tif')
            source.parent.mkdir(exist_ok=True)
            source.write_bytes(b'original')
            p.sources.append(dict(id=key, path=str(source)))
            for group in ('tiles', 'raw'):
                folder = self.run/group/key
                (folder/'native').mkdir(parents=True)
                (folder/'native'/'image.png').write_bytes(b'pixels')
            p.datasets.append(dict(id=key, path=str(self.run/'tiles'/key), raw_path=str(self.run/'raw'/key),
                                   name=key, source_path=str(source)))
        p.active_dataset_id = 'd'
        p.save()
        self.file = self.run/'tiles'/'b'/'native'/'image.png'
        for key in 'acb':
            remove_dataset(p, key)

    def test_purge_only_confirmed_tree_and_restore_neighbor_order(self):
        p = self.project
        keep = self.root/'annotations'/'b'/'Training'/'Annotation_001'/'annotation.json'
        keep.parent.mkdir(parents=True)
        keep.write_bytes(b'{}')
        plan = plan_purge(p, 'b')
        self.assertEqual(plan.size, 12)
        self.assertEqual(purge_dataset(p, plan), 12)
        p = Project.load(p.path)
        self.assertEqual(p.active_dataset_id, 'd')
        self.assertEqual([d['id'] for d in removed_datasets(p)], ['a', 'c'])
        for group in ('tiles', 'raw'):
            self.assertFalse((self.run/group/'b').exists())
            for key in 'acd':
                self.assertTrue((self.run/group/key/'native'/'image.png').exists())
        self.assertEqual(keep.read_bytes(), b'{}')
        self.assertEqual((self.root/'sources'/'b.tif').read_bytes(), b'original')
        with self.assertRaises(ValueError):
            restore_dataset(p, 'b')
        for key in 'ca':
            restore_dataset(p, key)
        self.assertEqual([d['id'] for d in p.datasets], ['a','c','d'])
        self.assertNotIn('dataset_trash', p.to_dict())

    def test_import_only_removes_local_copy(self):
        p = self.project
        copied = self.root/'datasets'/'Imported_test_001'
        copied.mkdir(parents=True)
        (copied/'tile.png').write_bytes(b'local')
        p.datasets.append(dict(id='import', path=str(copied), imported=True, imported_from=str(self.file.parent)))
        remove_dataset(p, 'import')
        purge_dataset(p, plan_purge(p, 'import'))
        self.assertFalse(copied.exists())
        self.assertEqual(self.file.read_bytes(), b'pixels')

    def _sample_tiles(self):
        base = self.root/'sample'
        image = np.zeros((64, 64), dtype=np.uint8)
        image[10:20, 20:30] = 255
        settings = PipelineSettings(target_size=64, overview_size=128)
        SmartSlicer(settings=settings).slice(image, image, image > 0, 'sample', base)
        return base

    def _interrupt_final_purge(self, ident):
        p = self.project
        publish = p.save

        def fail_last():
            if p.history[-1]['action'] == 'purge_dataset':
                raise OSError('final save failed')
            publish()

        with patch.object(p, 'save', side_effect=fail_last), self.assertRaises(OSError):
            purge_dataset(p, plan_purge(p, ident))

    def test_reimport_does_not_claim_path_awaiting_final_purge_checkpoint(self):
        p = self.project
        base = self._sample_tiles()
        original = service.connect_dataset(p, base)['dataset']
        ident = original['id']
        remove_dataset(p, ident)
        self._interrupt_final_purge(ident)
        p = Project.load(p.path)
        self.assertTrue(purge_pending(p, ident))
        self.assertFalse(Path(original['path']).exists())
        replacement = service.connect_dataset(p, base)['dataset']
        self.assertNotEqual(replacement['path'], original['path'])
        self.assertEqual(purge_dataset(p, plan_purge(p, ident)), 0)
        p = Project.load(p.path)
        self.assertFalse(purge_pending(p, ident))
        self.assertTrue(service.tile_records(p.get_dataset(replacement['id'])))

    def test_reimport_reserves_missing_paths_of_visible_and_restorable_datasets(self):
        p = self.project
        base = self._sample_tiles()
        parent = self.root/'datasets'
        for i in (1, 2):
            p.datasets.append(dict(id=f'old{i}', path=str(parent/f'Imported_sample_{i:03d}')))
        remove_dataset(p, 'old2')
        replacement = service.connect_dataset(p, base)['dataset']
        restore_dataset(p, 'old2')
        self.assertEqual(Path(replacement['path']), parent/'Imported_sample_003')
        for ident in ('old1', 'old2'):
            self.assertFalse(Path(p.get_dataset(ident)['path']).exists())

    def test_preparation_reserves_missing_runs_of_restorable_and_visible_datasets(self):
        root = self.root/'study'
        settings = PipelineSettings(target_size=64, overview_size=128, save_raw_tiles=True,
                                    enable_bilateral=False, enable_tophat=False, enable_gamma=False)
        p = Project.create(root/'project.json', settings=settings.to_dict())
        source = self.root/'sample.tif'
        image = np.zeros((32, 32), dtype=np.uint8)
        image[8:16, 8:16] = 200
        tifffile.imwrite(source, image)
        service.add_sources(p, [source])
        for i in (1, 2):
            run = root/'runs'/f'Preparation_{i:03d}'
            p.datasets.append(dict(id=f'old{i}', path=str(run/'tiles'/'sample'),
                                   raw_path=str(run/'raw'/'sample')))
        remove_dataset(p, 'old1')
        result = service.prepare(p)
        self.assertEqual(result['processed'], 1, result)
        replacement = p.get_dataset(result['datasets'][0])
        restore_dataset(p, 'old1')
        expected = root/'runs'/'Preparation_003'
        self.assertEqual(Path(replacement['path']), expected/'tiles'/'sample')
        self.assertEqual(Path(replacement['raw_path']), expected/'raw'/'sample')
        for ident in ('old1', 'old2'):
            for key in ('path', 'raw_path'):
                self.assertFalse(Path(p.get_dataset(ident)[key]).exists())

    def test_shared_linked_and_unmanaged_paths_are_refused(self):
        p = self.project
        target = removed_datasets(p)[-1]
        for path in (self.root, self.root.parent, self.root/'sources', self.run, self.run/'tiles'):
            with patch.dict(target, path=str(path), raw_path=None), self.assertRaises(ValueError):
                plan_purge(p, 'b')
        for neighbor in (p.datasets[0], removed_datasets(p)[0]):
            with patch.dict(neighbor, path=target['path']), self.assertRaises(ValueError):
                plan_purge(p, 'b')
        with patch.dict(p.sources[0], path=str(self.file)), self.assertRaises(ValueError):
            plan_purge(p, 'b')
        with self.assertRaises(ValueError):
            plan_purge(p, 'd')
        marker = self.file.parent/'project.json'
        marker.write_bytes(b'{}')
        with self.assertRaises(ValueError):
            plan_purge(p, 'b')

    def test_real_hardlink_is_refused(self):
        p = self.project
        link = self.file.with_name('second.png')
        try:
            link.hardlink_to(self.file)
        except PermissionError:
            self.skipTest('Hard link creation is unavailable in this environment')
        with self.assertRaises(ValueError):
            plan_purge(p, 'b')
        self.assertEqual(self.file.read_bytes(), b'pixels')

    def test_changed_files_and_stale_project_block_purge(self):
        p = self.project
        plan = plan_purge(p, 'b')
        self.file.write_bytes(b'different')
        with self.assertRaises(ValueError):
            purge_dataset(p, plan)
        stale = Project.load(p.path)
        plan = plan_purge(stale, 'b')
        restore_dataset(p, 'c')
        with self.assertRaises(ProjectRevisionError):
            purge_dataset(stale, plan)
        self.assertTrue(self.file.exists())

    def test_save_failure_preserves_files_and_interrupted_unlink_can_resume(self):
        p = self.project
        plan = plan_purge(p, 'b')
        with patch.object(p, 'save', side_effect=OSError), self.assertRaises(OSError):
            purge_dataset(p, plan)
        self.assertFalse(purge_pending(p, 'b'))
        self.assertTrue(self.file.exists())
        with patch.object(Path, 'unlink', side_effect=PermissionError), self.assertRaises(PermissionError):
            purge_dataset(p, plan)
        p = Project.load(p.path)
        self.assertTrue(purge_pending(p, 'b'))
        with self.assertRaises(ValueError):
            restore_dataset(p, 'b')
        purge_dataset(p, plan_purge(p, 'b'))
        self.assertFalse(self.file.exists())
        self.assertFalse(purge_pending(p, 'b'))

    def test_retry_after_files_are_gone_and_final_checkpoint_failed(self):
        p = self.project
        self._interrupt_final_purge('b')
        self.assertFalse(self.file.exists())
        self.assertTrue(purge_pending(p, 'b'))
        p = Project.load(p.path)
        self.assertTrue(purge_pending(p, 'b'))
        self.assertEqual(purge_dataset(p, plan_purge(p, 'b')), 0)
        self.assertEqual([d['id'] for d in removed_datasets(p)], ['a', 'c'])
