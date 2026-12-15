"""Cross-project writes must fail before the first move or assignment."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.desktop import service
from src.desktop.project import Project
from src.desktop.qt import QtCore


class ProjectOwnershipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        settings = PipelineSettings(target_size=64, overview_size=80, save_raw_tiles=True,
                                    enable_bilateral=False, enable_gamma=False, enable_tophat=False)
        self.a, self.b = [Project.create(self.root / name / 'project.json', settings=settings.to_dict())
                          for name in ('A', 'B')]
        for project in (self.a, self.b):
            lock = QtCore.QLockFile(project.path + '.lock')
            self.assertTrue(lock.tryLock(0))
            self.addCleanup(lock.unlock)
        self.tiffs = []
        for index in range(2):
            image = np.zeros((48, 48), np.uint8)
            image[8:23 + index, 7:21] = 180
            source = self.root / f'z{index}.tif'
            tifffile.imwrite(source, image)
            self.tiffs.append(source)

    def prepare(self, project):
        service.add_sources(project, self.tiffs[:1])
        self.assertEqual(service.prepare(project)['processed'], 1)
        dataset = project.datasets[0]
        service.mark_reviewed(project, dataset['id'])
        self.assertEqual(service.extract(project, dataset['id'], 'auto')['objects'], 1)
        return dataset

    def assign(self, project, dataset, key):
        row, = service.read_results(dataset)[1]
        service.assign_object_class(project, dataset['id'], row['Tile_Name'], int(row['Object_ID']), key)
        project.save()

    def state(self, project):
        root = Path(project.workspace)
        return {p.relative_to(root): sha256(p.read_bytes()).hexdigest()
                for p in root.rglob('*') if p.is_file() and p.suffix != '.lock'}

    def test_foreign_results_are_read_only_even_with_local_tiles(self):
        dataset = self.prepare(self.a)
        self.assign(self.a, dataset, 'fiber')
        before = self.state(self.a)
        copy = service.connect_dataset(self.b, dataset['path'])['dataset']
        hybrid = deepcopy(dataset)
        hybrid.update(path=copy['path'], raw_path=None, source_path=None)
        self.b.datasets = [hybrid]
        self.b.active_dataset_id = hybrid['id']
        self.b.save()
        reopened = Project.load(self.b.path)
        self.assertTrue(service.results_are_current(reopened.datasets[0]))
        with self.assertRaises(ValueError):
            self.assign(reopened, reopened.datasets[0], 'particle')
        self.assertEqual(self.state(self.a), before)

    def test_foreign_raw_cannot_move_either_project_model(self):
        a, b = self.prepare(self.a), self.prepare(self.b)
        b['raw_path'] = a['raw_path']
        self.b.save()
        states = [self.state(p) for p in (self.a, self.b)]
        with self.assertRaises(ValueError):
            service.exclusion(self.b, b['id'], [1])
        self.assertEqual([self.state(p) for p in (self.a, self.b)], states)

    def test_legacy_reference_must_be_imported_before_editing(self):
        a = self.prepare(self.a)
        self.assign(self.a, a, 'particle')
        before = self.state(self.a)
        self.b.datasets = [deepcopy(a)]
        self.b.active_dataset_id = a['id']
        self.b.save()
        with self.assertRaises(ValueError):
            service.exclusion(self.b, a['id'], [1])
        with self.assertRaises(ValueError):
            self.assign(self.b, self.b.datasets[0], 'fiber')
        self.assertEqual(self.state(self.a), before)

    def test_nested_project_at_move_destination_is_untouched(self):
        dataset = self.prepare(self.a)
        nested = Path(dataset['raw_path']) / 'excluded_tiles'
        Project.create(nested / 'project.json')
        before = self.state(self.a)
        with self.assertRaises(ValueError):
            service.exclusion(self.a, dataset['id'], [1])
        self.assertEqual(before, self.state(self.a))

    def test_renamed_nested_project_at_move_destination_is_untouched(self):
        dataset = self.prepare(self.a)
        nested = Path(dataset['raw_path']) / 'excluded_tiles'
        Project.create(nested / 'project.json')
        for ext in ('.json', '.sqlite3'):
            (nested / ('project' + ext)).rename(nested / ('legacy' + ext))
        before = self.state(self.a)
        error = None
        try:
            service.exclusion(self.a, dataset['id'], [1])
        except ValueError as exc:
            error = exc
        after = self.state(self.a)
        self.maxDiff = None
        self.assertEqual({str(p): (before.get(p), after.get(p))
                          for p in before.keys() | after.keys() if before.get(p) != after.get(p)}, {})
        self.assertIsNotNone(error)

    def test_nested_working_tree_is_checked_by_name_without_opening_records(self):
        from src.desktop.project_ownership import require_owned_path

        root = Path(self.a.workspace) / 'datasets'
        nested = root / 'legacy'
        nested.mkdir(parents=True)
        target = nested / 'runs' / 'tiles' / 'tile.png'
        (nested / 'project_v1.json').write_bytes(b'fixture manifest')
        for marker in ('project_v1.sqlite3', 'project_v1.json.lock'):
            with self.subTest(marker=marker):
                (nested / marker).touch()
                with patch.object(Path, 'open', side_effect=AssertionError('unexpected content read')):
                    with self.assertRaises(ValueError):
                        require_owned_path(self.a, target)
                (nested / marker).unlink()
        own = root / 'ordinary'
        own.mkdir()
        # Legacy label storage has same-stem JSON/SQLite but is not another project.
        for extension in ('.json', '.sqlite3'):
            (own / ('manual_object_labels' + extension)).touch()
        with patch.object(Path, 'open', side_effect=AssertionError('unexpected content read')):
            self.assertEqual(require_owned_path(self.a, own / 'tile.png'), own / 'tile.png')

    def test_missing_raw_path_does_not_imply_a_fallback_dataset(self):
        dataset = self.prepare(self.a)
        dataset['raw_path'] = None
        base = Path(dataset['path'])
        unrelated = base.parent / '.no_raw' / base.name / service.tile_records(dataset)[0]['filename']
        unrelated.parent.mkdir(parents=True)
        unrelated.write_bytes(b'not a project tile')
        self.assertEqual(service.exclusion(self.a, dataset['id'], [1])['count'], 1)
        self.assertTrue(unrelated.is_file())
        self.assertEqual(unrelated.read_bytes(), b'not a project tile')

    def test_reconnecting_external_record_creates_private_copy(self):
        a = self.prepare(self.a)
        self.assign(self.a, a, 'particle')
        before = self.state(self.a)
        self.b.datasets = [deepcopy(a)]
        self.b.active_dataset_id = a['id']
        self.b.save()
        result = service.connect_dataset(self.b, a['path'])
        self.assertFalse(result.get('reused', False))
        private = result['dataset']
        self.assertTrue(Path(private['path']).resolve().is_relative_to(self.b.workspace))
        self.assertNotEqual(private['id'], a['id'])
        self.assertEqual(self.b.active_dataset_id, private['id'])
        service.extract(self.b, private['id'], 'auto')
        self.assign(self.b, private, 'fiber')
        again = service.connect_dataset(self.b, a['path'])
        self.assertTrue(again['reused'])
        self.assertEqual(again['dataset']['id'], private['id'])
        self.assertEqual(self.state(self.a), before)

    def test_failed_manifest_commit_does_not_duplicate_import(self):
        before = Path(self.b.path).read_bytes()
        with patch('src.desktop.project.atomic_json', side_effect=PermissionError('manifest refused')):
            with self.assertRaises(PermissionError):
                service.add_sources(self.b, self.tiffs)
        self.assertEqual(Path(self.b.path).read_bytes(), before)
        fresh = Project.load(self.b.path)
        service.add_sources(fresh, self.tiffs)
        saved = Project.load(self.b.path)
        self.assertEqual(len(saved.sources), 2)
        self.assertEqual(len(list((Path(saved.workspace) / 'sources').glob('*.tif'))), 2)
        self.assertEqual(sum(e['action'] == 'add_sources' for e in saved.history), 1)
        for source in saved.sources:
            self.assertEqual(Path(source['path']).read_bytes(), Path(source['original_path']).read_bytes())
