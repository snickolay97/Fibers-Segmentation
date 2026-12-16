"""Exercise irreversible operations only on private temporary projects."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
        publish = p.save
        def fail_last():
            if p.history[-1]['action'] == 'purge_dataset':
                raise OSError('final save failed')
            publish()

        with patch.object(p, 'save', side_effect=fail_last), self.assertRaises(OSError):
            purge_dataset(p, plan_purge(p, 'b'))
        self.assertFalse(self.file.exists())
        self.assertTrue(purge_pending(p, 'b'))
        p = Project.load(p.path)
        self.assertTrue(purge_pending(p, 'b'))
        self.assertEqual(purge_dataset(p, plan_purge(p, 'b')), 0)
        self.assertEqual([d['id'] for d in removed_datasets(p)], ['a', 'c'])
