"""Exercise archive creation and independent reopening through the desktop."""
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import cv2
import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from tools.test_workspace import TemporaryWorkspace, copy_workspace
from src.app_settings import PipelineCancelled
from src.desktop import service
from src.desktop.main_window import MainWindow
from src.desktop.project import Project, atomic_json
from src.desktop.project_archive import INDEX, restore_project_archive, save_project_archive
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.widgets import image_pool
from src.tile_edits import tile_artifact_path
from tools.verify_project_restore import forbid_roots


class ProjectArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source_root = self.root / 'source'
        self.project = Project.create(self.source_root / 'project.json', 'Test fibers')
        self.archive = self.root / 'study.zip'
        self.destination = self.root / 'unpacked'

    def test_segmentation_draft_snapshot_and_deployment_restore_without_originals(self):
        from src.desktop import segmentation_runs as runs
        from src.desktop.project import atomic_json
        from src.desktop.project_archive import verify_segmentation_files
        from src.desktop.segmentation_snapshot import build_snapshot
        from src.desktop.training_annotations import AnnotationSession

        image = np.arange(90, dtype=np.uint16).reshape(9, 10)
        draft = AnnotationSession(image, context={})
        p0 = (image > 21) & (image < 45)
        draft.set_proposals([p0], {'test': 'archive'}, request_id='test')
        ident = draft.accept_proposal(0)
        saved = draft.save(self.project)
        model = self.source_root/'models'
        copied_baseline = model/'local.pth'
        model.mkdir(exist_ok=True)
        copied_baseline.write_bytes(b'project fixture')
        pref = dict(profile=['micro_sam','vit_b'], device='cpu', checkpoint=str(copied_baseline))
        atomic_json(model/'sam_settings.json', pref)
        external = self.root/'outside'
        external.mkdir()
        weights = external/'external-base.pth'
        weights.write_bytes(b'external fixture')
        decoder = external/'microscopy-decoder.pth'
        decoder.write_bytes(b'external microscopy decoder fixture')
        atomic_json(model/'microscopy_sam_settings.json', {'decoder': str(decoder)})
        snapshot = runs.model_root(self.source_root)/'Snapshots'/'Snapshot_001'
        build_snapshot(self.project, snapshot)
        with patch.object(runs, 'training_python'):
            run = runs.prepare_run(self.source_root, snapshot, 'vit_b', weights)
        spec = runs.read_json(run/'run.json')
        candidate = run/'candidate.pth'
        candidate.write_bytes(b'candidate fixture')
        atomic_json(run/'candidate.json', dict(profile='vit_b', checkpoint_sha256=runs.file_hash(candidate),
                    snapshot_sha256=spec['snapshot_sha256'], base_sha256=spec['base_sha256'], finished='fixture'))
        atomic_json(run/'state.json', dict(state='completed'))
        runs.activate(self.source_root, run.name, reviewed=True, experimental=True, previous=pref)
        with forbid_roots([external]) as attempts:
            save_project_archive(self.project.path, self.archive)
            self.assertEqual(attempts, [])
        with ZipFile(self.archive) as package:
            self.assertFalse(any(weights.name in name for name in package.namelist()))
            self.assertFalse(any(decoder.name in name for name in package.namelist()))
        with forbid_roots([external, self.source_root]) as attempts:
            unpacked = Project.load(restore_project_archive(self.archive, self.destination))
            draft_copy = AnnotationSession.load(self.destination/saved.relative_to(self.source_root))
            np.testing.assert_array_equal(draft_copy.feedback_for_object(ident)['p0'], p0)
            np.testing.assert_array_equal(draft_copy.image, image)
            checked = verify_segmentation_files(unpacked)
            self.assertEqual((checked['annotation_versions'], checked['snapshots'], checked['runs']), (1, 1, 1))
            self.assertEqual([d['locator'] for d in checked['external_dependencies']], [str(weights), str(decoder)])
            self.assertEqual(runs.selected_model(self.destination)['kind'], 'candidate')
            result = runs.rollback(self.destination)
            self.assertEqual(result['model_files']['checkpoint'], 'models/local.pth')
            self.assertEqual(runs.selected_model(self.destination)['kind'], 'previous')
            self.assertEqual(attempts, [])

    def test_standalone_draft_keeps_archived_proposals_when_hardlinks_are_unavailable(self):
        from src.desktop.training_annotations import AnnotationSession
        from src.desktop.segmentation_feedback import ContentStore

        pixels = np.arange(36, dtype=np.uint8).reshape(6, 6)
        draft = AnnotationSession(pixels, context={})
        before, after = pixels > 15, pixels > 20
        draft.set_proposals([before], {}, request_id='first')
        draft.update_proposal(0, after)
        ident = draft.accept_proposal(0)
        with patch.object(ContentStore, '_link_file', side_effect=shutil.copyfile):
            saved = draft.save(self.project)
        standalone = self.root/'standalone'
        copy_workspace(saved, standalone)
        with forbid_roots([self.source_root]) as attempts:
            imported = AnnotationSession.load(standalone)
            np.testing.assert_array_equal(imported.feedback_for_object(ident)['p0'], before)
            np.testing.assert_array_equal(imported.objects[ident]['mask'], after)
            another = Project.create(self.root/'destination'/'project.json')
            new_draft = AnnotationSession.load(imported.save(another))
            np.testing.assert_array_equal(new_draft.feedback_for_object(ident)['p0'], before)
            self.assertEqual(attempts, [])

    def test_archive_restores_microscopy_draft_and_checks_shared_feedback(self):
        from src.desktop.project_archive import verify_segmentation_files
        from src.desktop.segmentation_feedback import mask_key
        from src.desktop.training_annotations import AnnotationSession, MICROSCOPY_WORKFLOW, reopen_active
        from src.desktop.training_editor import read_annotation_region

        original = np.arange(90, dtype=np.uint16).reshape(9, 10)
        filename = self.root / 'field.tif'
        tifffile.imwrite(filename, original)
        source, = service.add_sources(self.project, [filename])
        target = {'kind': 'source', 'id': source['id']}
        pixels, valid, context = read_annotation_region(self.project, target, 0, 0, [0, 0, 10, 9],
                                                        microscopy=True)
        draft = AnnotationSession(pixels, valid, context)
        mask = (pixels > 21) & (pixels < 45)
        object_id, = draft.import_microscopy_objects([(mask, {'origin': 'microscopy_instance_map'})])
        draft.confirm_shape()
        saved = draft.save(self.project)
        self.assertEqual(saved.parent.name, 'Microscopy')
        save_project_archive(self.project.path, self.archive)

        with forbid_roots([self.source_root]) as attempts:
            restored = Project.load(restore_project_archive(self.archive, self.destination))
            self.assertEqual(verify_segmentation_files(restored)['annotation_versions'], 1)
            reopened = reopen_active(restored, self.destination / saved.relative_to(self.source_root))
            self.assertEqual(reopened.context['workflow'], MICROSCOPY_WORKFLOW)
            np.testing.assert_array_equal(reopened.image, original)
            np.testing.assert_array_equal(reopened.objects[object_id]['mask'], mask)
            self.assertTrue(reopened.objects[object_id]['shape_reviewed'])
            self.assertEqual(attempts, [])

        shared = self.source_root / 'segmentation_feedback' / 'blobs' / (mask_key(mask) + '.mask')
        invalid = self.root / 'invalid.mask'
        invalid.write_bytes(b'damaged shared blob')
        invalid.replace(shared)
        invalid_archive = self.root / 'invalid.zip'
        with self.assertRaises(ValueError):
            save_project_archive(self.project.path, invalid_archive)
        self.assertFalse(invalid_archive.exists())

    def test_legacy_feedback_draft_reads_its_copied_project_store(self):
        import hashlib
        from src.desktop.training_annotations import AnnotationSession

        pixels = np.arange(36, dtype=np.uint8).reshape(6, 6)
        original = AnnotationSession(pixels, context={})
        original.set_proposals([pixels > 13], {}, request_id='previous-format')
        ident = original.accept_proposal(0)
        current = original.save(self.project)
        old = self.root/'old-format-project'
        restored = old/current.relative_to(self.source_root)
        copy_workspace(current, restored, ignore=shutil.ignore_patterns('feedback_masks'))
        copy_workspace(self.source_root/'segmentation_feedback', old/'segmentation_feedback')
        feedback = json.loads((restored/'feedback.json').read_bytes())
        feedback['schema_version'] = 2
        data = json.dumps(feedback).encode('utf8')
        (restored/'feedback.json').write_bytes(data)
        manifest = json.loads((restored/'annotation.json').read_bytes())
        manifest['feedback_sha256'] = hashlib.sha256(data).hexdigest()
        (restored/'annotation.json').write_text(json.dumps(manifest), encoding='utf8')
        with forbid_roots([self.source_root]) as attempts:
            copy = AnnotationSession.load(restored)
            np.testing.assert_array_equal(copy.feedback_for_object(ident)['p0'], pixels > 13)
            self.assertEqual(attempts, [])

    def prepared_measurement(self, *, label=True):
        pixels = np.zeros((200, 240), np.uint8)
        cv2.rectangle(pixels, (20, 20), (110, 27), 180, -1)
        cv2.circle(pixels, (170, 160), 9, 220, -1)
        tiff = self.root / 'source.tif'
        tifffile.imwrite(tiff, pixels)
        self.project.settings.update(target_size=128, overview_size=200, tophat_radius=8, bilateral_d=3,
                                     bridge_kernel_size=3, buffer_kernel_size=3, save_raw_tiles=True)
        source = service.add_sources(self.project, [tiff])[0]
        prepared = service.prepare(self.project, [source['id']])
        self.assertEqual(prepared['status'], 'completed', prepared)
        dataset = self.project.get_dataset(prepared['datasets'][0])
        measured = service.extract(self.project, dataset['id'], labels_mode='auto')
        self.assertGreater(measured['objects'], 0, measured)
        _, rows = service.read_results(dataset)
        if label:
            row = rows[0]
            service.assign_object_class(self.project, dataset['id'], row['Tile_Name'], int(row['Object_ID']), 'fiber')
        return dataset, rows

    def test_archives_legacy_measurement_with_space_column_and_crops_only(self):
        dataset, rows = self.prepared_measurement(label=False)
        measurement = Path(dataset['results_dir'])
        run_path = measurement / 'measurement_run.json'
        run = json.loads(run_path.read_bytes())
        for key in ('object_locations_sha256', 'csv_sha256', 'tile_edit_signature'):
            del run[key]
        atomic_json(run_path, run)
        dataset['measurement_signature'] = service.fingerprint(run)
        self.project.save()
        verification = measurement / 'verification_masks'
        (verification / 'object_locations.json').unlink()
        (verification / 'object_locations').rename(self.root / 'exact_masks')
        self.assertEqual(rows[0]['Measurement_Space'], 'source_pixels')

        save_project_archive(self.project.path, self.archive)
        restored = Project.load(restore_project_archive(self.archive, self.destination))
        self.assertEqual(service.read_results(restored.get_dataset(dataset['id']))[1], rows)

    def test_archive_refuses_modified_or_missing_declared_object_locations(self):
        dataset, _ = self.prepared_measurement()
        index = Path(dataset['results_dir']) / 'verification_masks' / 'object_locations.json'
        index.write_bytes(index.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, 'object_locations.json'):
            save_project_archive(self.project.path, self.archive)
        self.assertFalse(self.archive.exists())

        index.unlink()
        with self.assertRaisesRegex(ValueError, 'object_locations.json'):
            save_project_archive(self.project.path, self.archive)
        self.assertFalse(self.archive.exists())

    def test_desktop_save_and_open_archived_tiles_results_and_label_sqlite(self):
        dataset, original_rows = self.prepared_measurement()
        prefs = QtCore.QSettings(str(self.root / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        window = MainWindow(self.project, preferences=prefs, language='en')
        self.addCleanup(window.close)
        self.addCleanup(image_pool().waitForDone, 10000)
        self.assertIn(window.archive_action, window.project_menu_button.menu().actions())
        self.assertEqual(window.archive_action.text(), 'Save project to archive…')
        original_tiles = service.tile_records(dataset)
        model = original_tiles[0]
        native = tile_artifact_path(dataset['path'], model, 'native_filename')
        (self.source_root / 'empty').mkdir()
        original = {path.relative_to(self.source_root): (path.read_bytes(), path.stat().st_mtime_ns)
                    for path in self.source_root.rglob('*') if path.is_file() and path.suffix != '.lock'}
        with (patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(self.archive), '')),
              patch.object(QtWidgets.QMessageBox, 'information') as info,
              patch.object(window, '_error') as report):
            window.archive_action.trigger()
            report.assert_not_called()
            info.assert_called_once()
        self.assertTrue(self.archive.is_file())
        # Open the archive from an unrelated project with every old path off limits.
        other = Project.create(self.root / 'another' / 'project.json')
        window._switch_project(other)
        with (forbid_roots([self.source_root]) as attempts,
              patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(self.archive), '')),
              patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)),
              patch.object(window, '_error') as report):
            window.open_project()
            report.assert_not_called()
            restored = window.selected_dataset()
            self.assertEqual(service.read_results(restored)[1], original_rows)
            labels = service.get_object_labels(restored)
            self.assertEqual(labels['class_counts']['fiber'], 1)
            self.assertEqual(labels['storage'], 'sqlite')
            self.assertEqual(len(window._tile_records), len(original_tiles))
        self.assertEqual(attempts, [])
        folder = self.root / self.archive.stem
        self.assertEqual(Path(window.project.path), folder / 'project.json')
        for name, (content, _) in original.items():
            self.assertEqual((folder / name).read_bytes(), content, name)
        self.assertEqual((folder / native.relative_to(self.source_root)).stat().st_mtime_ns,
                         original[native.relative_to(self.source_root)][1])
        self.assertTrue((folder / 'empty').is_dir())

    def test_missing_tile_cancellation_and_existing_archive_preserve_files(self):
        dataset, _ = self.prepared_measurement()
        tile = service.tile_records(dataset)[0]
        tile_artifact_path(dataset['path'], tile, 'valid_mask').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing PNG'):
            save_project_archive(self.project.path, self.archive)
        self.assertFalse(self.archive.exists())
        with self.assertRaises(PipelineCancelled):
            save_project_archive(self.project.path, self.archive, cancelled=lambda: True)
        self.assertFalse(self.archive.exists())
        self.archive.write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            save_project_archive(self.project.path, self.archive)
        self.assertEqual(self.archive.read_bytes(), b'existing')

    def test_changed_archive_bytes_and_unsafe_member_are_refused_before_publication(self):
        save_project_archive(self.project.path, self.archive)
        changed = self.root / 'changed.zip'
        for malicious in (False, True):
            with self.subTest(unsafe=malicious):
                with ZipFile(self.archive) as original, ZipFile(changed, 'w') as altered:
                    for name in original.namelist():
                        value = original.read(name)
                        if not malicious and name == 'project/project.json':
                            value = bytes([value[0] ^ 1]) + value[1:]
                        altered.writestr(name, value)
                    if malicious:
                        altered.writestr('project/../../not_part_of_project', b'extra')
                with self.assertRaises(ValueError):
                    restore_project_archive(changed, self.destination)
                self.assertFalse(self.destination.exists())
                self.assertFalse((self.root / 'not_part_of_project').exists())
        self.destination.mkdir()
        with self.assertRaises(FileExistsError):
            restore_project_archive(self.archive, self.destination)

    def test_open_archive_preserves_pending_relocation_and_refuses_external_source(self):
        dataset, _ = self.prepared_measurement()
        copied = self.root / 'copied'
        copy_workspace(self.source_root, copied)
        save_project_archive(copied / 'project.json', self.archive)
        with forbid_roots([self.source_root, copied]) as attempts:
            path = restore_project_archive(self.archive, self.destination)
            opened = Project.load(path)
            self.assertTrue(service.results_are_current(opened.get_dataset(dataset['id'])))
        self.assertEqual(attempts, [])
        with ZipFile(self.archive) as archive:
            self.assertIn(INDEX, archive.namelist())
            self.assertEqual(json.loads(archive.read(INDEX))['project'], 'project.json')
        self.project.sources[0]['path'] = str(self.root / 'source.tif')
        self.project.save()
        with self.assertRaisesRegex(ValueError, 'outside the project'):
            save_project_archive(self.project.path, self.root / 'external.zip')
