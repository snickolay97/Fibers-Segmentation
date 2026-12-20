"""Regression checks for project-owned measurements, exports and imports."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
import tifffile

from src.channel_composite import composite
from src.desktop import service
from src.desktop.object_corrections import delete_objects
from src.desktop.object_merging import exact_objects, undo_merge
from src.desktop.project import Project
from src.desktop.tile_edit import TileEdit, TileEditContext
from src.tile_edits import tile_artifact_path


class ImportIdentityTests(unittest.TestCase):
    def setUp(self):
        fixture = importlib.import_module('test_annotation_identity').AnnotationIdentityTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.origin, self.dataset = fixture.project, fixture.ds
        self.project = Project.create(fixture.root / 'receiver.json')
        self.request = dict(action='connect', dataset_path=self.dataset['path'], check_selection=True)

    def test_changed_external_selection_requires_a_confirmed_new_version(self):
        initial = service.execute_action(self.project, self.request)['dataset']
        revision = self.project.revision
        service.exclusion(self.origin, self.dataset['id'], [1])
        decision = service.execute_action(self.project, self.request)
        self.assertTrue(decision['confirm_changed_selection'])
        self.assertEqual((decision['previous_active_count'], decision['active_count']), (2, 1))
        self.assertEqual((decision['added_ids'], decision['removed_ids']), ([], [1]))
        self.assertEqual(self.project.revision, revision)
        service.exclusion(self.origin, self.dataset['id'], [1], excluded=False)
        service.exclusion(self.origin, self.dataset['id'], [2])
        second = service.execute_action(self.project, dict(self.request, selection_token=decision['selection_token']))
        self.assertTrue(second['confirm_changed_selection'])
        self.assertEqual((second['added_ids'], second['removed_ids']), ([], [2]))
        self.assertNotEqual(decision['selection_token'], second['selection_token'])
        self.assertEqual(self.project.revision, revision)
        copied = service.execute_action(self.project, dict(self.request, selection_token=second['selection_token']))['dataset']
        self.assertNotEqual(copied['id'], initial['id'])
        self.assertEqual([r['id'] for r in service.tile_records(copied) if not r['excluded']], [1])
        self.assertEqual([r['id'] for r in service.tile_records(initial) if not r['excluded']], [1, 2])
        service.exclusion(self.project, copied['id'], [2], excluded=False)
        reused = service.execute_action(self.project, self.request)
        self.assertTrue(reused['reused'])
        self.assertEqual(reused['dataset']['id'], copied['id'])

    def test_only_the_exact_imported_local_edit_can_be_reactivated(self):
        d = self.dataset
        record = service.tile_records(d)[0]
        context = TileEditContext(self.origin.workspace, d['id'], d['path'], record, 'native')
        edit = TileEdit(tile_artifact_path(d['path'], record, 'native_filename'), context)
        edit.erase([(15, 12), (18, 20)], 2, 'line')
        original = edit.save()
        copy = service.execute_action(self.project, self.request)['dataset']
        version = service.tile_records(copy)[0]['edit_reference']
        local = Path(copy['path']) / version
        service.use_saved_tile_edit(self.project, copy['id'], record['id'], restore=True)
        def apply(folder):
            return service.use_saved_tile_edit(self.project, copy['id'], record['id'], folder / 'edit.json')
        with self.assertRaises(ValueError):
            apply(original)
        native = local / 'native.png'
        saved = native.read_bytes()
        native.write_bytes(saved + b'changed')
        with self.assertRaises(ValueError):
            apply(local)
        native.write_bytes(saved)
        self.project = Project.load(self.project.path)
        applied = apply(local)
        self.assertEqual((Path(applied['path']) / 'native.png').read_bytes(), saved)
        self.assertEqual((original / 'native.png').read_bytes(), saved)


class MeasurementOwnershipTests(unittest.TestCase):
    def setUp(self):
        fixture = importlib.import_module('test_annotation_identity').AnnotationIdentityTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.project, self.dataset, self.root = fixture.project, fixture.ds, fixture.root
        self.ident = self.dataset['id']
        service.extract(self.project, self.ident, 'auto')
        self.csv = Path(self.dataset['last_csv'])
        self.locations = self.csv.parent / 'verification_masks' / 'object_locations.json'
        self.rows = service.read_results(self.dataset)[1]
        self.tile = self.rows[0]['Tile_Name']

    def test_changed_csv_before_first_label_is_rejected_even_with_preserved_mtime(self):
        service.get_object_labels(self.dataset)
        before = self.csv.stat()
        old = self.rows[0]['Area'].encode()
        self.csv.write_bytes(self.csv.read_bytes().replace(old, b'9' * len(old), 1))
        os.utime(self.csv, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertFalse(service.results_are_current(self.dataset))
        self.assertEqual(service.read_results(self.dataset), ([], []))
        with self.assertRaises(ValueError):
            service.assign_object_class(self.project, self.ident, self.tile, 1, 'fiber')
        with self.assertRaises(ValueError):
            service.get_object_labels(self.dataset, current=False)
        self.assertFalse((self.csv.parent / 'manual_object_labels.sqlite3').exists())
        for export in (service.export_csv, service.export_training_csv):
            destination = self.root / 'export.csv'
            with self.assertRaises(ValueError):
                export(self.dataset, destination, project=self.project)
            self.assertFalse(destination.exists())

    def test_staged_export_bytes_are_verified_even_if_source_is_restored(self):
        target = self.root / 'export.csv'
        def bad_copy(source, destination):
            destination.write_bytes(Path(source).read_bytes() + b'corrupt')
        with patch.object(service.shutil, 'copy2', bad_copy), self.assertRaises(ValueError):
            service.export_csv(self.dataset, target, project=self.project)
        self.assertFalse(target.exists())

    def test_equal_area_mask_shift_and_changed_index_fail_exact_read(self):
        original = self.locations.read_bytes()
        doc = json.loads(original)
        entry = doc['objects'][0]
        entry['origin_xy'][0] += 1
        self.locations.write_text(json.dumps(doc), encoding='utf8')
        with self.assertRaises(ValueError):
            exact_objects(self.dataset, entry['tile_name'], self.rows)
        self.locations.write_bytes(original)
        mask = self.locations.parent / entry['mask']
        pixels = cv2.imdecode(np.frombuffer(mask.read_bytes(), np.uint8), 0)
        shifted = cv2.imencode('.png', np.roll(pixels, 1, axis=0))[1].tobytes()
        self.assertNotEqual(hashlib.sha256(shifted).hexdigest(), entry['mask_sha256'])
        mask.write_bytes(shifted)
        with self.assertRaises(ValueError):
            exact_objects(self.dataset, entry['tile_name'], self.rows)

    def test_undo_preserves_child_if_any_parent_artifact_is_missing(self):
        service.assign_object_class(self.project, self.ident, self.tile, 1, 'fiber')
        delete_objects(self.project, self.ident, self.tile, [1], self.dataset['measurement_signature'])
        child = self.dataset['measurement_signature']
        files = [self.csv, self.locations, self.csv.parent / 'manual_object_labels.sqlite3',
                 self.locations.parent / json.loads(self.locations.read_bytes())['objects'][-1]['mask']]
        for parent in files:
            with self.subTest(name=parent.name):
                hidden = parent.with_suffix('.unavailable')
                parent.rename(hidden)
                try:
                    with self.assertRaises(ValueError):
                        undo_merge(self.project, self.ident, child)
                    saved = Project.load(self.project.path).get_dataset(self.ident)
                    self.assertEqual(saved['measurement_signature'], child)
                    self.assertTrue(service.results_are_current(saved))
                finally:
                    hidden.rename(parent)
        marker = self.csv.parent / 'manual_object_labels_storage.json'
        db = self.csv.parent / 'manual_object_labels.sqlite3'
        for path in (marker, db):
            path.rename(path.with_suffix('.hidden'))
        try:
            with self.assertRaises(ValueError):
                undo_merge(self.project, self.ident, child)
            self.assertEqual(self.dataset['measurement_signature'], child)
        finally:
            for path in (marker, db):
                path.with_suffix('.hidden').rename(path)
        undo_merge(self.project, self.ident, child)
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 1)


class ExportOwnershipTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root / 'sample' / 'project.json')

    def test_composite_protects_second_source_external_file_and_managed_folders(self):
        paths = [self.root / name for name in ('a.tif', 'b.tif')]
        for i, path in enumerate(paths):
            tifffile.imwrite(path, np.full((16, 20, 3), 170 * i, np.uint8), photometric='rgb')
        first, second = service.add_sources(self.project, paths)
        b = Path(second['path'])
        for target in (paths[1], b, b.with_name('new.tif')):
            before = target.read_bytes() if target.exists() else None
            with self.assertRaises(ValueError):
                composite(first['path'], 0, [(0, (255, 0, 0), 1, 1)], destination=target)
            self.assertEqual(target.read_bytes() if target.exists() else None, before)

    def test_contour_protects_manifest_and_existing_external_file(self):
        fixture = importlib.import_module('test_image_polygon').ImagePolygonTests()
        fixture.setUpClass()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.viewer.polygon_button.actions_by_key['Draw a rectangle'].trigger()
        fixture.drag((10, 10), (60, 50))
        external = self.root / 'existing.json'
        external.write_bytes(b'original')
        for target in (Path(self.project.path), external):
            before = target.read_bytes()
            with self.assertRaises(ValueError):
                fixture.viewer.polygon.save_to_file(target)
            self.assertEqual(target.read_bytes(), before)
        self.project.require_current()
