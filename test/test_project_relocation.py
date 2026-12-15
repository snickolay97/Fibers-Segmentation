"""Copied projects read owned data locally while preserving scientific identity."""
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from src.desktop import service
from src.desktop.object_merging import undo_merge
from src.desktop.project import Project, atomic_json
from src.desktop.project_relocation import resolve_project_path
from tools.verify_project_restore import forbid_roots


class ProjectRelocationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='relocation_')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.original = self.root / 'original'
        self.project = Project.create(self.original / 'project.json')
        source = self.original / 'sources' / 'image.tif'
        source.parent.mkdir()
        source.write_bytes(b'unchanged source fixture')
        self.project.sources = [dict(id='source', path=str(source), original_path='original acquisition')]
        dataset_path = self.original / 'datasets' / 'sample'
        (dataset_path / 'overview').mkdir(parents=True)
        manifest = dict(schema_version=3, source_name='sample', image_shape=[4, 4],
                        tiles=[dict(id=1, filename='sample_tile_0001.png')])
        atomic_json(dataset_path / 'overview' / 'sample_tiles_coords.json', manifest)
        (dataset_path / 'sample_tile_0001.png').write_bytes(b'unchanged tile fixture')
        output = self.original / 'measurements' / 'sample' / 'Measurement_001'
        output.mkdir(parents=True)
        features = output / 'features.csv'
        with features.open('w', encoding='utf8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=['Tile_Name', 'Object_ID', 'Area', 'Aspect_Ratio',
                'Solidity', 'Euler_Number', 'Endpoints', 'Branch_Points'])
            writer.writeheader()
            writer.writerow(dict(Tile_Name='sample_tile_0001', Object_ID=1, Area=100, Aspect_Ratio=2,
                                 Solidity=1, Euler_Number=1, Endpoints=2, Branch_Points=0))
        run = dict(dataset_id='dataset', local_otsu_method='native-valid-v2', manifest_signature=service.fingerprint(manifest),
                   annotation_signature=service.content_signature(None), active_tile_ids=[1])
        atomic_json(output / 'measurement_run.json', run)
        self.dataset = dict(id='dataset', name='sample', source_id='source', path=str(dataset_path),
            source_path=str(source), labels_dir=None, results_dir=str(output), last_csv=str(features),
            results_current=True, measurement_signature=service.fingerprint(run),
            source_signature=dict(path=str(source), historical=True))
        self.project.datasets = [self.dataset]
        service.assign_object_class(self.project, 'dataset', 'sample_tile_0001', 1, 'fiber', compact=True)
        self.project.save()
        self.original_json = Path(self.project.path).read_bytes()
        self.copy = self.root / 'copy'
        shutil.copytree(self.original, self.copy)

    def test_load_reads_only_copy_preserves_json_database_and_history(self):
        raw = (self.copy / 'project.json').read_bytes()
        store = self.copy / 'measurements' / 'sample' / 'Measurement_001' / 'manual_object_labels.sqlite3'
        database = store.read_bytes()
        with forbid_roots([self.original]) as attempts:
            project = Project.load(self.copy / 'project.json')
            self.assertTrue(service.results_are_current(project.datasets[0]))
            self.assertEqual(len(service.read_results(project.datasets[0])[1]), 1)
            self.assertEqual(service.get_object_labels(project.datasets[0])['labels']['sample_tile_0001/1']['Manual_Class'], 'fiber')
        self.assertEqual(attempts, [])
        self.assertEqual(project.history, self.project.history)
        self.assertEqual(project.datasets[0]['measurement_signature'], self.dataset['measurement_signature'])
        self.assertEqual(project.datasets[0]['source_signature'], self.dataset['source_signature'])
        self.assertEqual((self.copy / 'project.json').read_bytes(), raw)
        self.assertEqual(store.read_bytes(), database)
        self.assertEqual(project.catalog().status()['state'], 'current')
        self.assertEqual(Path(self.project.path).read_bytes(), self.original_json)

    def test_save_backs_up_exact_json_and_persists_relocation_once(self):
        project = Project.load(self.copy / 'project.json')
        with patch('src.desktop.project.atomic_json', side_effect=OSError('test publication failure')):
            with self.assertRaises(OSError):
                project.save()
        self.assertEqual((self.copy / 'project.json').read_bytes(), self.original_json)
        backup = next((self.copy / 'backups').glob('Project_relocation_*/project.json'))
        self.assertEqual(backup.read_bytes(), self.original_json)
        self.assertNotIn('storage_relocations', project._extra_fields)
        project.save()
        project.save()
        saved = json.loads((self.copy / 'project.json').read_bytes())
        self.assertEqual(len(saved['storage_relocations']), 1)
        self.assertEqual(saved['history'], self.project.history)
        self.assertEqual(saved['storage_relocations'][0]['original_json_sha256'], hashlib.sha256(self.original_json).hexdigest())
        self.assertEqual(len(list((self.copy / 'backups').glob('Project_relocation_*'))), 1)
        reopened = Project.load(self.copy / 'project.json')
        self.assertIn(str(self.original), reopened._relocation_roots)
        self.assertEqual(Path(self.project.path).read_bytes(), self.original_json)

    def test_failed_backup_or_external_json_change_prevents_publication(self):
        project = Project.load(self.copy / 'project.json')
        with patch('src.desktop.project_relocation.new_version', side_effect=OSError('test backup failure')):
            with self.assertRaises(OSError):
                project.save()
        self.assertEqual((self.copy / 'project.json').read_bytes(), self.original_json)
        external = self.original_json + b'\n'
        (self.copy / 'project.json').write_bytes(external)
        with self.assertRaises(ValueError):
            project.save()
        self.assertEqual((self.copy / 'project.json').read_bytes(), external)

    def test_external_change_during_backup_is_not_overwritten(self):
        from src.desktop.storage_names import new_version
        project = Project.load(self.copy / 'project.json')
        external = self.original_json + b'\n'

        def changing_backup(*args):
            folder = new_version(*args)
            (self.copy / 'project.json').write_bytes(external)
            return folder

        with patch('src.desktop.project_relocation.new_version', side_effect=changing_backup):
            with self.assertRaises(ValueError):
                project.save()
        self.assertEqual((self.copy / 'project.json').read_bytes(), external)

    def test_backup_destination_cannot_resolve_outside_copied_project(self):
        project = Project.load(self.copy / 'project.json')
        resolve = Path.resolve
        outside = self.root / 'outside'

        def redirected(path, *args, **kwargs):
            if path == self.copy / 'backups':
                return outside
            return resolve(path, *args, **kwargs)

        with patch.object(Path, 'resolve', redirected), patch('src.desktop.project_relocation.new_version') as create:
            with self.assertRaises(ValueError):
                project.save()
            create.assert_not_called()
        self.assertEqual((self.copy / 'project.json').read_bytes(), self.original_json)
        self.assertFalse(outside.exists())

    def test_missing_copy_never_falls_back_to_existing_original(self):
        copied_csv = self.copy / 'measurements' / 'sample' / 'Measurement_001' / 'features.csv'
        copied_csv.unlink()
        with forbid_roots([self.original]) as attempts:
            project = Project.load(self.copy / 'project.json')
            self.assertEqual(service.read_results(project.datasets[0]), ([], []))
            with self.assertRaises(ValueError):
                service.get_object_labels(project.datasets[0])
        self.assertEqual(attempts, [])
        self.assertTrue(Path(self.dataset['last_csv']).is_file())

    def test_external_paths_and_historical_fields_are_not_guessed(self):
        document = json.loads(self.original_json)
        external = str(self.root / 'external' / 'image.tif')
        document['sources'].append(dict(id='external', path=external, original_path=external))
        atomic_json(self.copy / 'project.json', document)
        project = Project.load(self.copy / 'project.json')
        self.assertEqual(project.sources[-1]['path'], external)
        self.assertEqual(project.sources[0]['original_path'], 'original acquisition')
        self.assertEqual(resolve_project_path(project, external), external)

    def test_repeated_moves_keep_old_metadata_resolvable_to_latest_copy(self):
        Project.load(self.copy / 'project.json').save()
        second = self.root / 'second'
        shutil.copytree(self.copy, second)
        with forbid_roots([self.original, self.copy]) as attempts:
            project = Project.load(second / 'project.json')
            self.assertEqual(resolve_project_path(project, self.dataset['last_csv']),
                             str(second / 'measurements' / 'sample' / 'Measurement_001' / 'features.csv'))
            self.assertTrue(service.results_are_current(project.datasets[0]))
            self.assertEqual(service.get_object_labels(project.datasets[0])['assigned'], 1)
            project.save()
        self.assertEqual(attempts, [])
        self.assertEqual(len(project._extra_fields['storage_relocations']), 2)

    def test_traversal_is_rejected_before_any_original_access(self):
        document = json.loads(self.original_json)
        document['sources'][0]['path'] = str(self.original / '..' / 'outside.tif')
        atomic_json(self.copy / 'project.json', document)
        with forbid_roots([self.original]) as attempts:
            with self.assertRaises(ValueError):
                Project.load(self.copy / 'project.json')
        self.assertEqual(attempts, [])

    def test_relocated_path_cannot_escape_through_new_directory_junction(self):
        link = self.copy / 'sources'
        (link / 'image.tif').unlink()
        link.rmdir()
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'image.tif').write_bytes(b'outside project fixture')
        if os.name == 'nt':
            result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)],
                                    capture_output=True, check=False)
            if result.returncode:
                self.skipTest('Directory junction creation is unavailable')
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(outside, target_is_directory=True)
            self.addCleanup(link.unlink)
        with forbid_roots([self.original]) as attempts:
            with self.assertRaises(ValueError):
                Project.load(self.copy / 'project.json')
        self.assertEqual(attempts, [])

    def test_traversal_cannot_enter_old_root_from_sibling_path(self):
        document = json.loads(self.original_json)
        document['sources'][0]['path'] = str(self.original.parent / 'sibling' / '..'
                                             / self.original.name / 'sources' / 'image.tif')
        atomic_json(self.copy / 'project.json', document)
        with forbid_roots([self.original]) as attempts:
            with self.assertRaises(ValueError):
                Project.load(self.copy / 'project.json')
        self.assertEqual(attempts, [])

    def test_undo_resolves_immutable_parent_paths_in_restored_project(self):
        parent = {key: self.dataset[key] for key in ('results_dir', 'last_csv', 'measurement_signature')}
        parent_dir = Path(parent['results_dir'])
        child = self.original / 'measurements' / 'sample' / 'Measurement_002'
        child.mkdir()
        shutil.copy2(parent['last_csv'], child / 'features.csv')
        run = json.loads((parent_dir / 'measurement_run.json').read_bytes())
        run.update(operation='merge_objects', parent_measurement=parent, merge=dict(tile_name='sample_tile_0001'))
        atomic_json(child / 'measurement_run.json', run)
        self.dataset.update(results_dir=str(child), last_csv=str(child / 'features.csv'),
                            measurement_signature=service.fingerprint(run))
        self.project.save()
        restored = self.root / 'undo_copy'
        shutil.copytree(self.original, restored)
        run_path = restored / 'measurements' / 'sample' / 'Measurement_002' / 'measurement_run.json'
        immutable = run_path.read_bytes()
        with forbid_roots([self.original]) as attempts:
            project = Project.load(restored / 'project.json')
            undo_merge(project, 'dataset', project.datasets[0]['measurement_signature'])
            self.assertEqual(project.datasets[0]['results_dir'], str(restored / 'measurements' / 'sample' / 'Measurement_001'))
            self.assertEqual(service.get_object_labels(project.datasets[0])['assigned'], 1)
        self.assertEqual(attempts, [])
        self.assertEqual(run_path.read_bytes(), immutable)


if __name__ == '__main__':
    unittest.main()
