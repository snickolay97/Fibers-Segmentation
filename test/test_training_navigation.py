"""Exercise repeated Open, Back and version checks on disposable native regions."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
import tifffile
from PyQt6.QtTest import QTest

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.storage_names import filesystem_path
from src.desktop.training_annotations import AnnotationSession, list_sessions
from src.desktop.training_editor import TrainingEditor, read_annotation_region
from src.desktop.training_navigation import restored_region


class TrainingNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = Project.create(self.root / 'project.json')
        self.image = np.arange(48 * 80, dtype=np.uint16).reshape(48, 80)
        path = self.root / 'sample.tif'
        tifffile.imwrite(path, self.image)
        self.source = service.add_sources(self.project, [path])[0]
        self.target = dict(kind='source', id=self.source['id'])

    def make_editor(self, dataset=None, record=None):
        editor = TrainingEditor(self.project, dataset, record)
        def close():
            editor.close()
            editor.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.addCleanup(close)
        editor.show()
        return editor

    def wait_region(self, editor, **expected):
        until = time.monotonic() + 3
        while time.monotonic() < until:
            QTest.qWait(10)
            session = editor.session
            if session and all(session.context.get(k) == v for k, v in expected.items()):
                return session
        self.fail(f'Region {expected!r} did not open: {editor.status.text()}')

    def test_historical_tiff_identity_reopens_after_explicit_experiment_metadata(self):
        from src.desktop.training_annotations import reopen_active
        img, valid, context = read_annotation_region(self.project, self.target, 0, 0, [0,0,30,24])
        self.assertIsNone(context['experiment_id'])
        old = context.copy()
        del old['experiment_metadata_version']
        old['experiment_id'] = self.source['id']
        saved = AnnotationSession(img, valid, old)
        ident = saved.create_object(mask=img > 1000)
        version = saved.save(self.project)
        restored = reopen_active(self.project, version)
        self.assertEqual(restored.image_fingerprint, saved.image_fingerprint)
        self.assertEqual(restored_region(self.project, img, valid, context)[-1].id, saved.id)
        np.testing.assert_array_equal(restored.objects[ident]['mask'], saved.objects[ident]['mask'])

    def test_repeated_open_preserves_live_editing_and_back_restores_both_drafts(self):
        editor = self.make_editor()
        editor.load_button.click()
        full = [0, 0, 80, 48]
        region = self.wait_region(editor, local_bounds=full)
        first = editor.create_contour([(2, 2), (9, 2), (9, 9), (2, 9)])
        mask = region.objects[first]['mask'].copy()
        region.set_proposals([mask], {'profile': 'test'})
        editor._restore_proposals()
        editor.points = [(3, 3, 1)]
        editor.box = [1, 1, 10, 10]
        self.assertTrue(region.can_undo)
        editor.load_button.click()
        self.assertIs(editor.session, region)
        self.assertEqual(editor.session.selected_id, first)
        self.assertTrue(editor.session.can_undo)
        self.assertEqual(editor.points, [(3, 3, 1)])
        self.assertEqual(editor.box, [1, 1, 10, 10])
        np.testing.assert_array_equal(editor._proposal, mask)
        self.assertFalse(editor.back_button.isEnabled())
        self.assertIsNone(region.saved_path)

        editor.region_fields[2].setValue(22)
        editor.load_button.click()
        crop = [0, 0, 22, 48]
        second_region = self.wait_region(editor, local_bounds=crop)
        second = editor.create_contour([(1, 1), (6, 1), (6, 6), (1, 6)])
        self.assertTrue(editor.back_button.isEnabled())
        with patch.object(second_region, 'save', side_effect=OSError('Disk full')):
            editor.back_button.click()
        self.assertIs(editor.session, second_region)
        self.assertEqual(editor.session.selected_id, second)
        self.assertIn('Disk full', editor.status.text())
        editor.back_button.click()
        restored = self.wait_region(editor, local_bounds=full)
        self.assertTrue(Path(second_region.saved_path).is_dir())
        self.assertEqual(restored.id, region.id)
        np.testing.assert_array_equal(restored.objects[first]['mask'], mask)
        np.testing.assert_array_equal(editor._proposal, mask)
        editor.back_button.click()
        restored = self.wait_region(editor, local_bounds=crop)
        self.assertEqual(restored.selected_id, second)
        self.assertEqual([field.value() for field in editor.region_fields], [0, 0, 22, 48])

    def test_long_annotation_path_save_reopen_navigate_and_export(self):
        from src.desktop.training_dataset_export import export_training_dataset

        # The staged JSON and the final annotation file both exceed MAX_PATH.
        # Use a normal path in every application call, including the file-dialog path.
        with tempfile.TemporaryDirectory(dir=filesystem_path(self.root)) as temporary:
            base = self.root / Path(temporary).name
            experiment = base / ('Study_' + 'a' * max(0, 152 - len(str(base))))
            self.project = Project.create(experiment / 'project.json')
            source_path = base / 'synthetic_sample_01_tile_0001_fluorescence_acquisition_01.tif'
            tifffile.imwrite(source_path, self.image)
            source = service.add_sources(self.project, [source_path])[0]
            target = dict(kind='source', id=source['id'])
            region = read_annotation_region(self.project, target, 0, 0, [0, 0, 16, 16])
            session = AnnotationSession(*region)
            mask = np.zeros((16, 16), bool)
            mask[4:9, 5:11] = True
            ident = session.create_object(mask=mask)
            session.set_class(1)
            session.confirm()
            first = session.save(self.project)
            latest = session.save(self.project)
            manifest = latest / 'annotation.json'
            self.assertGreater(len(str(manifest)), 259)
            self.assertEqual((first.name, latest.name), ('Annotation_001', 'Annotation_002'))
            self.assertEqual(self.project.history[-1]['path'], str(latest))
            self.assertEqual({row['path'] for row in list_sessions(self.project)}, {str(first), str(latest)})
            editor = self.make_editor()
            editor.reopen_annotations(manifest)
            self.assertEqual(editor.session.saved_path, str(latest))
            np.testing.assert_array_equal(editor.session.objects[ident]['mask'], mask)
            restored = restored_region(self.project, *region)[3]
            self.assertEqual(restored.saved_path, str(latest))
            # "base" is inside the unrelated outer project created in setUp.
            with self.assertRaises(ValueError):
                export_training_dataset(self.project, base / 'export')
            self.assertFalse((base / 'export').exists())
            self.assertEqual(export_training_dataset(self.project, experiment / 'export')['objects'], 1)

    def test_returning_to_tile_and_pixel_variant_recovers_matching_latest_version(self):
        base = self.root / 'dataset'
        settings = PipelineSettings(target_size=64, channel=0, plane=0)
        stat = Path(self.source['path']).stat()
        run = dict(settings=settings.to_dict(), source=dict(path=self.source['path'],
                   size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns))
        SmartSlicer(settings=settings).slice(np.full(self.image.shape, 60, np.uint8), self.image,
            np.zeros(self.image.shape, np.uint8), 'sample', base, run_info=run)
        dataset = dict(id='dataset', name='sample', path=str(base), source_id=self.source['id'],
                       source_path=self.source['path'], settings=settings.to_dict())
        self.project.datasets.append(dataset)
        a, b = service.tile_records(dataset)
        editor = self.make_editor(dataset, a)
        first = self.wait_region(editor, tile_name=Path(a['filename']).stem)
        self.assertFalse(editor.reference_viewer.isVisible())
        self.assertFalse(editor.show_reference.isChecked())
        self.assertTrue(editor.show_reference.isVisible())
        self.assertFalse(editor.previous_tile_button.isEnabled())
        ident = editor.create_contour([(2, 2), (8, 2), (8, 8), (2, 8)])
        mask = first.objects[ident]['mask'].copy()
        editor.show_reference.click()
        self.assertTrue(editor.reference_viewer.isVisible())
        self.assertEqual(editor.reference_viewer._base_image, editor.viewer._base_image)
        editor.show_reference.click()
        self.assertFalse(editor.reference_viewer.isVisible())
        self.assertIs(editor.session, first)
        np.testing.assert_array_equal(first.objects[ident]['mask'], mask)
        self.assertTrue(first.can_undo)
        self.assertIsNone(first.saved_path)
        editor.show_reference.click()
        editor.save_annotations()
        second_ident = editor.create_contour([(10, 2), (15, 2), (15, 8), (10, 8)])
        self.assertEqual(editor.reference_viewer.scene.items(), [editor.reference_viewer._pixmap_item])
        self.assertTrue(editor.next_tile_button.isEnabled())
        with patch.object(first, 'save', side_effect=OSError('Disk full')):
            editor.next_tile_button.click()
        self.assertIs(editor.session, first)
        self.assertEqual(editor.targets.currentData()['tile_name'], a['filename'])
        self.assertIn('Disk full', editor.status.text())
        editor.next_tile_button.click()
        self.assertFalse(self.wait_region(editor, tile_name=Path(b['filename']).stem).objects)
        self.assertTrue(editor.reference_viewer.isVisible())
        self.assertEqual(editor.reference_viewer._base_image, editor.viewer._base_image)
        self.assertFalse(editor.next_tile_button.isEnabled())
        self.assertTrue(editor.previous_tile_button.isEnabled())
        editor.previous_tile_button.click()
        restored = self.wait_region(editor, tile_name=Path(a['filename']).stem)
        self.assertEqual(restored.id, first.id)
        self.assertEqual(set(restored.objects), {ident, second_ident})
        editor.tile_pixels.setCurrentIndex(editor.tile_pixels.findData('original'))
        self.assertFalse(self.wait_region(editor, pixel_source='original').objects)
        self.assertTrue(editor.reference_viewer.isVisible())
        self.assertEqual(editor.reference_viewer._base_image, editor.viewer._base_image)
        editor.back_button.click()
        restored = self.wait_region(editor, tile_name=Path(a['filename']).stem, pixel_source=None)
        self.assertEqual(set(restored.objects), {ident, second_ident})
        self.assertEqual(editor.tile_pixels.currentData(), 'active')
        editor.targets.setCurrentIndex(editor.targets.findData(self.target))
        editor.load_button.click()
        self.wait_region(editor, target=self.target)
        self.assertFalse(editor.reference_viewer.isVisible())
        self.assertFalse(editor.show_reference.isVisible() and editor.show_reference.isEnabled())

        reopened = self.make_editor(dataset, b)
        self.wait_region(reopened, tile_name=Path(b['filename']).stem)
        self.assertFalse(reopened.show_reference.isChecked())
        self.assertFalse(reopened.reference_viewer.isVisible())
        reopened.previous_tile_button.click()
        self.wait_region(reopened, tile_name=Path(a['filename']).stem)
        self.assertFalse(reopened.reference_viewer.isVisible())

    def test_strict_fingerprint_skips_changed_pixels_even_at_identical_coordinates(self):
        result = read_annotation_region(self.project, self.target, 0, 0, [1, 1, 15, 15])
        old = AnnotationSession(*result)
        ident = old.create_object(points=[(2, 2), (6, 2), (6, 6), (2, 6)])
        path = old.save(self.project)
        self.assertIn(ident, restored_region(self.project, *result)[3].objects)
        pixels, valid, context = result
        changed = pixels.copy()
        changed[0, 0] += 1
        self.assertIsNone(restored_region(self.project, changed, valid, context)[3])
        cut = valid.copy()
        cut[0, 0] = False
        self.assertIsNone(restored_region(self.project, pixels, cut, context)[3])
        self.assertTrue(path.is_dir())

    def test_known_project_relocation_recovers_only_a_verified_copy(self):
        # Place the copy alongside this project's root; never copy a tree into itself.
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as dest:
            result = read_annotation_region(self.project, self.target, 0, 0, [1, 1, 15, 15])
            old = AnnotationSession(*result)
            ident = old.create_object(points=[(2, 2), (6, 2), (6, 6), (2, 6)])
            old.save(self.project)
            copied = Path(dest) / 'restored'
            shutil.copytree(self.root, copied)
            moved = Project.load(copied / 'project.json')
            active = read_annotation_region(moved, self.target, 0, 0, [1, 1, 15, 15])
            imported = restored_region(moved, *active)[3]
            self.assertIsNotNone(imported)
            self.assertIn(ident, imported.objects)
            self.assertEqual(imported.context['image_path'], active[2]['image_path'])
            self.assertTrue(imported.relocation_history)

    def test_damaged_newer_version_can_recover_the_prior_intact_version(self):
        result = read_annotation_region(self.project, self.target, 0, 0, [1, 1, 15, 15])
        draft = AnnotationSession(*result)
        first_obj = draft.create_object(points=[(1, 1), (6, 1), (6, 6), (1, 6)])
        first = draft.save(self.project)
        draft.create_object(points=[(8, 8), (10, 8), (10, 10), (8, 10)])
        damaged = draft.save(self.project)
        (damaged / 'masks.npz').write_bytes(b'damaged test archive')
        recovered = restored_region(self.project, *result)[3]
        self.assertEqual(set(recovered.objects), {first_obj})
        self.assertEqual(Path(recovered.saved_path), first)
