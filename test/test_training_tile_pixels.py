"""Original SAM input must retain prepared geometry, bit depth and provenance."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.tile_edit import TileEdit, TileEditContext
from src.desktop.tile_pixels import tile_origin
from src.desktop.training_annotations import AnnotationSession, reopen_active
from src.desktop.training_editor import TrainingEditor, read_annotation_region
from src.desktop.training_publication import publish_annotations
from src.tile_edits import tile_artifact_path


class TrainingTilePixelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.language = get_language()
        set_language('en')
        self.temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.root = Path(self.temporary.name)
        self.project = Project.create(self.root/'project.json')
        self.editors = []

    def tearDown(self):
        for editor in self.editors:
            editor._dirty = False
            editor.close()
            editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.temporary.cleanup()
        set_language(self.language)

    def prepare(self, *, raw=False):
        stack = np.arange(3*2*48*80, dtype=np.uint16).reshape(3, 2, 48, 80)
        path = self.root/'microscope.tif'
        tifffile.imwrite(path, stack, metadata={'axes': 'ZCYX'})
        source = service.add_sources(self.project, [path])[0]
        self.source = source
        self.pixels = stack[2, 1]
        settings = PipelineSettings(target_size=64, overview_size=100, channel=1, plane=2,
                                    save_raw_tiles=raw, min_sub_object_area=1)
        stat = Path(source['path']).stat()
        run = dict(settings=settings.to_dict(), source=dict(path=source['path'],
                       size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns))
        base = self.root/'dataset'
        raw_base = self.root/'raw' if raw else None
        SmartSlicer(settings=settings).slice(np.full(self.pixels.shape, 41, np.uint8),
            self.pixels, np.zeros(self.pixels.shape, np.uint8), 'sample', base, raw_base, run_info=run)
        self.dataset = dict(id='dataset', name='sample', path=str(base), source_id=source['id'],
                            source_path=source['path'], raw_path=str(raw_base) if raw else None,
                            settings=settings.to_dict(), labels_dir=None, results_current=False)
        self.project.settings = settings.to_dict()
        self.project.datasets.append(self.dataset)
        self.record = service.tile_records(self.dataset)[-1]
        self.target = dict(kind='tile', id='dataset', tile_name=self.record['filename'])
        self.project.save()

    def read(self, original=True, bounds=None):
        record = service.tile_records(self.dataset)[-1]
        shape = record['transform']['native_crop_shape']
        target = dict(self.target, pixel_source='original') if original else self.target
        return read_annotation_region(self.project, target, 1, 2,
                                      bounds or [0, 0, shape[1], shape[0]])

    def editor(self):
        editor = TrainingEditor(self.project, self.dataset, self.record)
        self.editors.append(editor)
        return editor

    def wait_for_tile(self, editor, name, variant='active'):
        from PyQt6.QtTest import QTest
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            QTest.qWait(10)
            session = editor.session
            if (session and session.context.get('target', {}).get('tile_name') == name
                    and session.context.get('pixel_source', 'active') == variant):
                break
        self.assertIsNotNone(editor.session, editor.status.text())
        self.assertEqual(editor.session.context['target']['tile_name'], name)
        self.assertEqual(editor.session.context.get('pixel_source', 'active'), variant)
        item = editor.viewer._pixmap_item
        self.assertIsNotNone(item, 'The selected tile must appear on the canvas')
        h, w = editor.session.image.shape
        self.assertEqual((item.pixmap().width(), item.pixmap().height()), (w, h))

    def test_initial_and_subsequent_tile_selection_display_the_native_pixels(self):
        self.prepare()
        editor = self.editor()
        editor.show()
        self.wait_for_tile(editor, self.record['filename'])
        item = editor.viewer._pixmap_item.pixmap().toImage()
        y, x = np.argwhere(editor.session.valid)[0]
        self.assertEqual(item.pixelColor(int(x), int(y)).red(), 41)
        other = next(r for r in service.tile_records(self.dataset) if r['filename'] != self.record['filename'])
        index = next(i for i in range(editor.targets.count())
                     if editor.targets.itemData(i).get('tile_name') == other['filename'])
        obj = editor.create_contour([(2, 2), (8, 2), (8, 8), (2, 8)])
        draft = editor.session
        with patch.object(draft, 'save', side_effect=OSError('Disk full')):
            editor.targets.setCurrentIndex(index)
        self.assertIs(editor.session, draft)
        self.assertEqual(editor.targets.currentData()['tile_name'], self.record['filename'])
        self.assertIn('Disk full', editor.status.text())
        editor.targets.setCurrentIndex(index)
        self.wait_for_tile(editor, other['filename'])
        np.testing.assert_array_equal(editor.session.image[editor.session.valid], 41)
        self.assertIn(obj, AnnotationSession.load(draft.saved_path).objects)

    def test_missing_original_clears_previous_frame_and_reports_the_problem(self):
        from PyQt6.QtTest import QTest
        self.prepare()
        editor = self.editor()
        self.wait_for_tile(editor, self.record['filename'])
        Path(self.source['path']).unlink()
        editor.tile_pixels.setCurrentIndex(editor.tile_pixels.findData('original'))
        deadline = time.monotonic() + 3
        while 'Original pixels are unavailable' not in editor.viewer.caption.text() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(editor.viewer._pixmap_item)
        self.assertIsNone(editor.session)
        self.assertIn('Original pixels are unavailable', editor.viewer.caption.text())
        editor.tile_pixels.setCurrentIndex(editor.tile_pixels.findData('active'))
        self.wait_for_tile(editor, self.record['filename'])

    def test_superseded_region_read_cannot_replace_the_latest_tile(self):
        self.prepare()
        editor = self.editor()
        other = next(r for r in service.tile_records(self.dataset) if r['filename'] != self.record['filename'])
        with patch('src.desktop.training_editor.image_pool') as pool:
            editor.load_button.click()
            first = pool.return_value.start.call_args.args[0]
            index = next(i for i in range(editor.targets.count())
                         if editor.targets.itemData(i).get('tile_name') == other['filename'])
            editor.targets.setCurrentIndex(index)
            editor.load_button.click()
            second = pool.return_value.start.call_args.args[0]
            editor.device.setCurrentText('cuda')
            second.run()
            first.run()
        self.wait_for_tile(editor, other['filename'])

    def test_original_tiff_uses_same_region_channel_plane_and_full_bit_depth(self):
        self.prepare()
        active, active_valid, active_context = self.read(False, [2, 3, 18, 21])
        original, valid, context = self.read(bounds=[2, 3, 18, 21])
        ox, oy = tile_origin(self.record)
        self.assertGreater(ox, 0, 'Exercise a tile offset from the TIFF origin')
        np.testing.assert_array_equal(original, self.pixels[oy+3:oy+21, ox+2:ox+18])
        self.assertEqual(original.dtype, np.uint16)
        self.assertEqual(active.dtype, np.uint8)
        self.assertTrue(np.all(active[active_valid] == 41))
        np.testing.assert_array_equal(valid, active_valid)
        for key in ('source_offset', 'bounds', 'local_bounds', 'channel', 'plane', 'transform'):
            self.assertEqual(context[key], active_context[key])
        self.assertEqual(context['original_storage'], 'source_tiff')

    def test_original_bypasses_tone_edits_but_keeps_active_validity_cuts(self):
        self.prepare()
        context = TileEditContext(str(self.root), 'dataset', self.dataset['path'], self.record, 'native')
        edit = TileEdit(tile_artifact_path(self.dataset['path'], self.record, 'native_filename'), context)
        edit.cut_side((10, 0), (10, 47), 1)
        edit.apply_gamma(.5)
        edit.save()
        image, valid, context = self.read()
        ox, oy = tile_origin(self.record)
        expected = self.pixels[oy:oy+image.shape[0], ox:ox+image.shape[1]].copy()
        expected[~valid] = 0
        self.assertTrue(valid.any())
        self.assertTrue((~valid).any())
        np.testing.assert_array_equal(image, expected)
        self.assertFalse(context['contains_synthetic_signal'])
        self.assertIsNotNone(context['active_edit'])

    def test_associated_raw_export_works_without_source_tiff(self):
        self.prepare(raw=True)
        Path(self.source['path']).unlink()
        image, valid, context = self.read()
        self.assertEqual(context['original_storage'], 'prepared_raw')
        ox, oy = tile_origin(self.record)
        expected = self.pixels[oy:oy+image.shape[0], ox:ox+image.shape[1]].copy()
        expected[~valid] = 0
        np.testing.assert_array_equal(image, expected)

    def test_legacy_dataset_uses_channel_and_plane_from_preparation_manifest(self):
        self.prepare()
        del self.dataset['settings']
        image, valid, context = self.read()
        self.assertEqual((context['channel'], context['plane']), (1, 2))
        editor = self.editor()
        self.assertEqual((editor.channel.value(), editor.plane.value()), (1, 2))
        ox, oy = tile_origin(self.record)
        expected = self.pixels[oy:oy+image.shape[0], ox:ox+image.shape[1]]
        np.testing.assert_array_equal(image[valid], expected[valid])

    def test_import_does_not_guess_a_source_from_historical_manifest_path(self):
        self.prepare()
        self.dataset.pop('source_id')
        self.dataset.pop('source_path')
        with self.assertRaisesRegex(ValueError, 'Original pixels are unavailable'):
            self.read()
        self.assertEqual(self.read(False)[0].dtype, np.uint8)

    def test_missing_or_changed_original_is_reported_and_active_still_opens(self):
        self.prepare()
        path = Path(self.source['path'])
        path.write_bytes(path.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError, 'changed since preparation'):
            self.read()
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'Original pixels are unavailable'):
            self.read()
        self.assertEqual(self.read(False)[0].dtype, np.uint8)

    def test_unrelated_raw_partition_is_rejected(self):
        self.prepare(raw=True)
        coordinates = next((self.root/'raw'/'overview').glob('*_coords.json'))
        doc = json.loads(coordinates.read_text())
        doc['tiles'][0]['x1'] += 1
        coordinates.write_text(json.dumps(doc), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'do not match'):
            self.read()

    def test_draft_reopens_original_variant_and_rejects_changed_validity(self):
        self.prepare()
        editor = self.editor()
        editor.open_region(*self.read())
        self.assertEqual(editor.tile_pixels.currentData(), 'original')
        editor.create_contour([(2, 2), (8, 2), (8, 8), (2, 8)])
        saved = editor.save_annotations()
        editor.open_region(*self.read(False))
        self.assertEqual(editor.tile_pixels.currentData(), 'active')
        editor.reopen_annotations(saved)
        self.assertEqual(editor.tile_pixels.currentData(), 'original')
        self.assertEqual(editor.session.image.dtype, np.uint16)
        edit_context = TileEditContext(str(self.root), 'dataset', self.dataset['path'], self.record, 'native')
        edit = TileEdit(tile_artifact_path(self.dataset['path'], self.record, 'native_filename'), edit_context)
        edit.cut_side((10, 0), (10, 47), 1)
        edit.save()
        with self.assertRaisesRegex(ValueError, 'changed'):
            reopen_active(self.project, saved)

    def test_sam_gets_original_pixels_and_switch_loads_the_active_variant(self):
        self.prepare()
        editor = self.editor()
        editor.open_region(*self.read())
        # The mocked worker checks the request pixels and never loads weights.
        # Keep model identity independent of checkpoints installed on this PC.
        checkpoint = self.root / 'fixture.pt'
        checkpoint.write_bytes(b'synthetic-sam-identity')
        editor.sam_profile.setCurrentIndex(next(i for i in range(editor.sam_profile.count())
                                                if editor.sam_profile.itemData(i)[1] == 'vit_b'))
        editor.sam_checkpoint.setText(str(checkpoint))
        y, x = np.argwhere(editor.session.valid)[0]
        editor.points = [(int(x), int(y), 1)]
        worker = Mock()
        with patch('src.desktop.sam_backend.SamWorkerSession', return_value=worker):
            editor.run_sam()
        editor.timer.stop()
        self.assertEqual(worker.start.call_count, 1)
        request = worker.start.call_args.args[1]
        np.testing.assert_array_equal(request.image, editor.session.image)
        self.assertEqual(request.image.dtype, np.uint16)
        self.assertEqual(request.context['pixel_source'], 'original')
        editor.tile_pixels.setCurrentIndex(editor.tile_pixels.findData('active'))
        worker.start.return_value.cancel.assert_called()
        editor.run_sam()
        self.assertEqual(worker.start.call_count, 1)
        self.wait_for_tile(editor, self.record['filename'])
        self.assertEqual(editor.session.image.dtype, np.uint8)

    def test_reviewed_original_masks_publish_exactly_and_preserve_intensities(self):
        self.prepare()
        image, valid, context = self.read()
        session = AnnotationSession(image, valid, context)
        ident = session.create_object(points=[(2, 2), (8, 2), (8, 8), (2, 8)])
        session.set_class(1)
        session.confirm()
        native_path = tile_artifact_path(self.dataset['path'], self.record, 'native_filename')
        before = native_path.read_bytes()
        summary = publish_annotations(self.project, 'dataset', context['tile_name'], session)
        from src.desktop.object_merging import exact_objects
        _, rows = service.read_results(self.dataset)
        obj = exact_objects(self.dataset, context['tile_name'], rows)[0]
        restored = np.zeros(image.shape, bool)
        x, y = obj['origin']
        h, w = obj['mask'].shape
        restored[y:y+h, x:x+w] = obj['mask']
        np.testing.assert_array_equal(restored, session.objects[ident]['mask'])
        self.assertEqual(float(rows[0]['Area']), int(restored.sum()))
        self.assertEqual(summary['objects'], 1)
        self.assertEqual(native_path.read_bytes(), before)
        run = json.loads((Path(self.dataset['results_dir'])/'measurement_run.json').read_text())
        self.assertEqual(run['training_annotation']['context']['pixel_source'], 'original')


if __name__ == '__main__':
    unittest.main()
