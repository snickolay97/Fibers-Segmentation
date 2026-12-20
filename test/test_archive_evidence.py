"""Archiving must preserve the evidence needed to read measurements and undo edits."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.database_dialog import _project_file_report
from src.desktop.i18n import get_language, set_language
from src.desktop.label_database import LabelDatabase
from src.desktop.object_corrections import add_object
from src.desktop.object_labels import export_label_snapshot
from src.desktop.object_merging import UnverifiedManualMask, exact_objects, merge_objects, undo_merge
from src.desktop.project import Project, atomic_json
from src.desktop.project_archive import restore_project_archive, save_project_archive
from src.desktop.storage_names import filesystem_path
from tools.test_workspace import TemporaryWorkspace
from tools.verify_project_restore import forbid_roots


class ArchiveEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root / 'study' / 'project.json')
        self.zip = self.root / 'study.zip'

    def measured(self):
        settings = PipelineSettings(target_size=64, overview_size=100, min_sub_object_area=1)
        pixels = np.zeros((80, 120), np.uint8)
        pixels[10:20, 10:30] = 200
        pixels[10:20, 45:65] = 180
        pixels[45:55, 80:100] = 160
        base = Path(self.project.workspace) / 'tiles'
        SmartSlicer(settings=settings).slice(pixels, pixels, np.ones_like(pixels), 'sim', base)
        dataset = dict(id='sim', name='sim', path=str(base), labels_dir=None, reviewed=True,
                       results_current=False, settings=settings.to_dict())
        self.project.settings = settings.to_dict()
        self.project.datasets.append(dataset)
        self.project.save()
        service.extract(self.project, 'sim', labels_mode='auto')
        rows = service.read_results(dataset)[1]
        self.assertEqual(len(rows), 3)
        return dataset, rows[0]['Tile_Name']

    def test_changed_readable_source_is_not_archived_as_verified(self):
        original = self.root / 'source.tif'
        tifffile.imwrite(original, np.zeros((16, 16), np.uint8))
        source, = service.add_sources(self.project, [original])
        tifffile.imwrite(source['path'], np.ones((16, 16), np.uint8))
        with self.assertRaises(ValueError):
            save_project_archive(self.project.path, self.zip)
        self.assertFalse(self.zip.exists())

    def test_archive_rejects_external_source_before_resolving_the_old_path(self):
        stale = self.root / 'offline' / 'source.tif'
        self.project.sources.append(dict(id='old', path=str(stale)))
        self.project.save()
        original = Path.resolve

        def guard(path, *args, **kwargs):
            self.assertNotEqual(path, stale)
            return original(path, *args, **kwargs)

        with patch.object(Path, 'resolve', guard), self.assertRaises(ValueError):
            save_project_archive(self.project.path, self.zip)
        self.assertFalse(self.zip.exists())

    def test_read_only_file_check_validates_legacy_labels_and_their_csv_identity(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        dataset, _ = self.measured()
        snapshot = self.root / 'labels.json'
        export_label_snapshot(dataset, snapshot, project=self.project)
        store = LabelDatabase(dataset['results_dir'])
        legacy = store.output / 'manual_object_labels.json'
        original = snapshot.read_bytes()
        mismatch = json.dumps(dict(json.loads(original), dataset_id='other')).encode('utf-8')
        for payload, issues in ((b'{', 1), (mismatch, 1), (original, 0)):
            with self.subTest(length=len(payload)):
                legacy.write_bytes(payload)
                report = _project_file_report(self.project)
                self.assertIn(str(legacy), report)
                self.assertIn(f'Issues: {issues}', report)
                self.assertFalse(store.path.exists())
                self.assertFalse(store.marker.exists())
                self.assertEqual(legacy.read_bytes(), payload)

    def test_archive_rejects_truncated_mask_with_valid_png_header(self):
        dataset, _ = self.measured()
        folder = Path(dataset['results_dir']) / 'verification_masks'
        entry = json.loads(filesystem_path(folder / 'object_locations.json').read_bytes())['objects'][0]
        crop = next(filesystem_path(folder / entry['tile_name']).glob('obj_*.png'))
        for mask in (filesystem_path(folder / entry['mask']), crop):
            with self.subTest(file=mask.name):
                original = mask.read_bytes()
                mask.write_bytes(original[:24])
                try:
                    with self.assertRaises(ValueError):
                        save_project_archive(self.project.path, self.zip)
                    self.assertFalse(self.zip.exists())
                finally:
                    mask.write_bytes(original)

    def test_archive_refuses_unmapped_parent_without_reading_the_old_project(self):
        dataset, _ = self.measured()
        old = self.root / 'unrelated' / 'measurements' / 'prior'
        path = Path(dataset['results_dir']) / 'measurement_run.json'
        run = json.loads(path.read_bytes())
        run['parent_measurement'] = dict(results_dir=str(old), last_csv=str(old / 'data.csv'),
                                         measurement_signature='prior')
        atomic_json(path, run)
        dataset['measurement_signature'] = service.fingerprint(run)
        self.project.save()
        self.assertTrue(service.results_are_current(dataset))
        with forbid_roots([old, filesystem_path(old)]) as attempts:
            with self.assertRaises(ValueError):
                save_project_archive(self.project.path, self.zip)
            self.assertFalse(attempts)
        self.assertFalse(self.zip.exists())

    def test_old_manual_layer_roundtrips_without_acquiring_a_trusted_digest(self):
        dataset, _ = self.measured()
        folder = Path(dataset['results_dir'])
        index = folder / 'verification_masks' / 'object_locations.json'
        manifest = json.loads(filesystem_path(index).read_bytes())
        entry = manifest['objects'][0]
        entry['manual_added_mask'] = 'old_manual.png'
        filesystem_path(index.parent / 'old_manual.png').write_bytes(filesystem_path(index.parent / entry['mask']).read_bytes())
        atomic_json(index, manifest)
        original = filesystem_path(index).read_bytes()
        run_file = folder / 'measurement_run.json'
        run = json.loads(run_file.read_bytes())
        run.pop('manual_added_hashes', None)
        run['object_locations_sha256'] = hashlib.sha256(original).hexdigest()
        atomic_json(run_file, run)
        dataset['measurement_signature'] = service.fingerprint(run)
        self.project.save()
        save_project_archive(self.project.path, self.zip)
        restored = Project.load(restore_project_archive(self.zip, self.root / 'restored'))
        active = restored.get_dataset('sim')
        copied = Path(active['results_dir']) / 'verification_masks' / 'object_locations.json'
        self.assertEqual(filesystem_path(copied).read_bytes(), original)
        with self.assertRaises(UnverifiedManualMask):
            exact_objects(active, None, service.read_results(active)[1])

    def test_tampered_manual_layer_still_blocks_archive(self):
        dataset, tile = self.measured()
        add_object(self.project, 'sim', tile, dataset['measurement_signature'],
                   [[2, 2], [8, 2], [8, 8], [2, 8]])
        folder = Path(dataset['results_dir']) / 'verification_masks'
        manifest = json.loads(filesystem_path(folder / 'object_locations.json').read_bytes())
        entry = next(obj for obj in manifest['objects'] if obj.get('manual_added_mask'))
        path = filesystem_path(folder / entry['manual_added_mask'])
        path.write_bytes(path.read_bytes() + b'changed')
        with self.assertRaises(ValueError):
            save_project_archive(self.project.path, self.zip)
        self.assertFalse(self.zip.exists())

    def test_archive_requires_complete_parent_chain_for_two_undos_after_relocation(self):
        dataset, tile = self.measured()
        csv = Path(dataset['last_csv'])
        store = LabelDatabase(csv.parent)
        service.assign_object_class(self.project, 'sim', tile, 3, 'fiber')
        merge_objects(self.project, 'sim', tile, [1, 2], dataset['measurement_signature'])
        merge_objects(self.project, 'sim', tile, [3, 4], dataset['measurement_signature'])
        for required in ((csv,), (store.path, store.marker)):
            with self.subTest(file=required[0].name):
                for path in required:
                    path.rename(self.root / path.name)
                try:
                    with self.assertRaises(ValueError):
                        save_project_archive(self.project.path, self.zip)
                    self.assertFalse(self.zip.exists())
                finally:
                    for path in required:
                        (self.root / path.name).rename(path)
                    self.zip.unlink(missing_ok=True)
        save_project_archive(self.project.path, self.zip)
        with forbid_roots([Path(self.project.workspace), filesystem_path(self.project.workspace)]) as attempts:
            restored = Project.load(restore_project_archive(self.zip, self.root / 'moved'))
            current = restored.get_dataset('sim')
            for _ in range(2):
                undo_merge(restored, 'sim', current['measurement_signature'])
            self.assertEqual(service.get_object_labels(current, project=restored)['assigned'], 1)
            self.assertFalse(attempts)
