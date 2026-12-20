"""Reversible dataset membership on temporary, synthetic projects."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import unittest
from unittest.mock import patch

from tools.test_workspace import TemporaryWorkspace
from src.desktop import service
from src.desktop.dataset_trash import remove_dataset, removed_datasets, restore_dataset
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project, ProjectRevisionError
from src.desktop.project_archive import restore_project_archive, save_project_archive
from src.desktop.project_catalog import ProjectCatalog
from src.desktop.project_relocation import DATASET_PATHS
from src.desktop.storage_migration import migrate_storage_names


class DatasetTrashTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryWorkspace()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = Project.create(self.root/'p'/'project.json')
        self.file = Path(self.project.path)

    def populate(self):
        p = self.project
        p._extra_fields['custom'] = {'preserved': True}
        p.datasets = [dict(id=i, name='same', status='ready', source_id='one',
                           results_current=True, measurement_signature='signature-' + i,
                           annotations=[{'name': i}]) for i in 'abcd']
        p.active_dataset_id = 'b'
        p.save()
        return p

    def test_identical_names_multiple_removals_append_and_out_of_order_restores(self):
        p = self.populate()
        original = deepcopy(p.datasets)
        self.assertEqual(removed_datasets(p), [])
        self.assertNotIn('dataset_trash', p.to_dict())
        before = p.datasets
        second = p.datasets[1]
        self.assertIs(remove_dataset(p, 'b'), second)
        self.assertIs(before, p.datasets)
        self.assertEqual(p.active_dataset_id, 'c')
        self.assertIs(removed_datasets(p)[0], second)
        self.assertEqual(p.catalog().records('datasets'), p.datasets)
        self.assertEqual(p.catalog().records('history', dataset_id='b')[0]['action'], 'remove_dataset')
        with self.assertRaises(ValueError):
            p.get_dataset('b')
        remove_dataset(p, 'a')
        self.assertEqual(p.active_dataset_id, 'c')
        remove_dataset(p, 'c')
        self.assertEqual(p.active_dataset_id, 'd')
        p.datasets.append(dict(id='e', name='same'))
        p.save()
        p = Project.load(self.file)
        self.assertEqual([d['id'] for d in removed_datasets(p)], list('bac'))
        for ident in 'bca':
            self.assertEqual(restore_dataset(p, ident)['id'], ident)
            self.assertEqual(p.active_dataset_id, ident)
            p = Project.load(self.file)
        self.assertEqual(p.datasets, original + [dict(id='e', name='same')])
        self.assertEqual(p._extra_fields['custom'], {'preserved': True})
        self.assertEqual(p.catalog().records('datasets'), p.datasets)
        self.assertEqual(p.catalog().records('history'), p.history)
        self.assertNotIn('dataset_trash', p.to_dict())

    def test_last_dataset_previous_neighbor_and_idempotent_failures(self):
        p = self.populate()
        p.active_dataset_id = 'd'
        for ident, active in [('d', 'c'), ('c', 'b'), ('b', 'a'), ('a', None)]:
            remove_dataset(p, ident)
            self.assertEqual(p.active_dataset_id, active)
        self.assertEqual(p.catalog().records('datasets'), [])
        p = Project.load(self.file)
        saved = self.file.read_bytes()
        for action in (remove_dataset, restore_dataset):
            with self.assertRaises(ValueError):
                action(p, 'missing')
        with self.assertRaises(ValueError):
            remove_dataset(p, 'c')
        self.assertEqual(self.file.read_bytes(), saved)
        restore_dataset(p, 'd')
        self.assertEqual(p.active_dataset_id, 'd')
        with self.assertRaises(ValueError):
            restore_dataset(p, 'd')

    def test_failure_rolls_back_both_operations_and_history(self):
        p = self.populate()
        for action in (remove_dataset, restore_dataset):
            doc = deepcopy(p.to_dict())
            raw = self.file.read_bytes()
            before = p.datasets
            with patch('src.desktop.project.atomic_json', side_effect=OSError('write failed')):
                with self.assertRaises(OSError):
                    action(p, 'b')
            self.assertIs(p.datasets, before)
            self.assertEqual(p.to_dict(), doc)
            self.assertEqual(self.file.read_bytes(), raw)
            self.assertEqual(p.catalog().status()['state'], 'current')
            action(p, 'b')

    def test_stale_session_and_busy_project_are_blocked(self):
        p = self.populate()
        stale = Project.load(self.file)
        remove_dataset(p, 'a')
        with self.assertRaises(ProjectRevisionError):
            remove_dataset(stale, 'c')
        self.assertEqual(removed_datasets(stale), [])
        p.datasets[-1]['status'] = 'running'
        saved = self.file.read_bytes()
        self.addCleanup(set_language, get_language())
        messages = set()
        for language in ('en', 'ru', 'he'):
            set_language(language)
            for action, ident in [(restore_dataset, 'a'), (remove_dataset, 'c')]:
                with self.assertRaises(ValueError) as error:
                    action(p, ident)
                messages.add(str(error.exception))
        self.assertEqual(len(messages), 3)
        self.assertEqual(self.file.read_bytes(), saved)

    def test_invalid_trash_and_duplicate_ids_never_overwrite_a_dataset(self):
        p = self.populate()
        remove_dataset(p, 'c')
        saved = self.file.read_bytes()
        p.datasets.append({'id': 'c'})
        with self.assertRaises(ValueError):
            restore_dataset(p, 'c')
        self.assertEqual(saved, self.file.read_bytes())
        for change in ({'position': 5}, {'position': -1}, {'position': False},
                       {'dataset': {'id': 'a'}}, {'dataset': {}}, {'dataset': []}):
            doc = json.loads(saved)
            doc['dataset_trash']['items'][0].update(change)
            self.file.write_text(json.dumps(doc), encoding='utf-8')
            with self.assertRaises(ValueError):
                Project.load(self.file)

    def test_failed_catalog_sync_keeps_saved_json_and_rebuilds_from_visible_list(self):
        p = self.populate()
        with patch.object(ProjectCatalog, 'synchronize', side_effect=sqlite3.OperationalError('locked')):
            with self.assertLogs('src.desktop.project', level='WARNING'):
                remove_dataset(p, 'b')
        self.assertEqual(p.catalog().status()['state'], 'unavailable')
        reloaded = Project.load(self.file)
        self.assertEqual(removed_datasets(reloaded), removed_datasets(p))
        reloaded.catalog().synchronize()
        self.assertEqual(reloaded.catalog().records('datasets'), p.datasets)

    def test_relocation_resolves_all_owned_paths_without_rewriting_historical_signatures(self):
        p = self.populate()
        root = Path(p.workspace)
        selected = p.datasets[1]
        for key in DATASET_PATHS:
            selected[key] = str(root/'owned'/key)
        selected['source_signature'] = {'path': selected['source_path']}
        selected['imported_from'] = str(self.root/'external')
        remove_dataset(p, 'b')
        saved = self.file.read_bytes()
        destination = self.root/'copy'
        shutil.copytree(root, destination)
        moved = Project.load(destination/'project.json')
        moved.save()
        self.assertEqual(next((destination/'backups').glob('Project_relocation_*/project.json')).read_bytes(), saved)
        moved = Project.load(moved.path)
        restored = restore_dataset(moved, 'b')
        for key in DATASET_PATHS:
            self.assertEqual(restored[key], str(destination/'owned'/key))
        for key in ('source_signature', 'imported_from', 'measurement_signature', 'annotations'):
            self.assertEqual(restored[key], selected[key])
        self.assertEqual(self.file.read_bytes(), saved)

    def test_managed_legacy_layout_migration_keeps_hidden_dataset_references(self):
        p = self.project
        p._extra_fields['storage_layout_version'] = 1
        old = Path(p.workspace)/'datasets'/('a' * 32)/'example'
        old.mkdir(parents=True)
        (old/'tile.png').write_bytes(b'synthetic')
        p.datasets.append(dict(id='legacy', name='example', path=str(old)))
        remove_dataset(p, 'legacy')
        self.assertTrue(migrate_storage_names(p)['changed'])
        moved = restore_dataset(Project.load(self.file), 'legacy')
        self.assertNotEqual(old, Path(moved['path']))
        self.assertEqual((Path(moved['path'])/'tile.png').read_bytes(), b'synthetic')

    def test_archive_preserves_measurement_labels_draft_and_exact_tile_bytes(self):
        from src.desktop.training_annotations import AnnotationSession, reopen_active
        from src.desktop.training_editor import read_annotation_region
        from test.test_mask_measurement_flow import measured_project

        p, ds = measured_project(self.root/'science')
        record = service.tile_records(ds)[0]
        target = dict(kind='tile', id=ds['id'], tile_name=record['filename'])
        draft = AnnotationSession(*read_annotation_region(p, target, 0, 0, [0, 0, 20, 20]))
        draft.create_object(points=[[3, 3], [11, 3], [11, 10], [3, 10]])
        saved = draft.save(p)
        row = service.read_results(ds)[1][0]
        service.assign_object_class(p, ds['id'], row['Tile_Name'], int(row['Object_ID']), 'fiber')
        workspace = Path(p.workspace)

        def evidence(root):
            return {f.relative_to(root): hashlib.sha256(f.read_bytes()).hexdigest()
                    for folder in ('tiles', 'measurements', 'annotations')
                    for f in (root/folder).rglob('*') if f.is_file()}

        before = evidence(workspace)
        remove_dataset(p, 'one')
        self.assertEqual(evidence(workspace), before)
        with self.assertRaises(ValueError):
            reopen_active(p, saved)
        archive = self.root/'checked.zip'
        save_project_archive(p.path, archive)
        copy = self.root/'unpacked'
        restored = Project.load(restore_project_archive(archive, copy))
        self.assertEqual(restored.datasets, [])
        selected = restore_dataset(restored, 'one')
        self.assertEqual(selected['measurement_signature'], ds['measurement_signature'])
        self.assertTrue(service.results_are_current(selected))
        self.assertEqual(service.get_object_labels(selected)['assigned'], 1)
        self.assertEqual(reopen_active(restored, copy/saved.relative_to(workspace)).id, draft.id)
        self.assertEqual(evidence(copy), before)
        self.assertEqual(evidence(workspace), before)

    def test_archiver_checks_hidden_references_before_writing(self):
        p = self.project
        p.datasets.append(dict(id='missing', name='missing', path=str(self.root/'p'/'not-present')))
        remove_dataset(p, 'missing')
        archive = self.root/'missing.zip'
        with self.assertRaises(ValueError):
            save_project_archive(p.path, archive)
        self.assertFalse(archive.exists())
