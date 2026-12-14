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

    def wait_peer(self, editor):
        from PyQt6.QtTest import QTest
        deadline = time.monotonic() + 3
        while editor.pair.peer is None and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNotNone(editor.pair.peer, editor.reference_viewer.caption.text())
        return editor.pair.peer

    def test_pair_displays_two_real_drafts_and_filters_each_view_without_mutation(self):
        self.prepare()
        raw = AnnotationSession(*self.read())
        first = raw.create_object(points=[(1, 1), (5, 1), (5, 5), (1, 5)])
        raw.create_object(points=[(7, 7), (11, 7), (11, 11), (7, 11)])
        raw.save(self.project)
        editor = self.editor()
        editor.show()
        self.wait_for_tile(editor, self.record['filename'])
        ident = editor.create_contour([(1, 1), (5, 1), (5, 5), (1, 5)])
        editor.points = [(2, 2, 1)]
        session = editor.session
        editor.pair.compare.click()
        peer = self.wait_peer(editor)
        self.assertEqual(peer.id, raw.id)
        np.testing.assert_array_equal(peer.image, raw.image)
        self.assertNotEqual(editor.viewer._base_image, editor.reference_viewer._base_image)
        self.assertTrue(editor.reference_viewer.isVisible())
        self.assertEqual(editor.points, [(2, 2, 1)])
        self.assertIs(editor.session, session)
        editor.viewer.zoom(1.5)
        self.assertAlmostEqual(editor.reference_viewer.view.transform().m11(), editor.viewer.view.transform().m11())
        editor.reference_viewer.zoom(1.2)
        self.assertAlmostEqual(editor.reference_viewer.view.transform().m11(), editor.viewer.view.transform().m11())

        def alpha(item, x):
            return item.pixmap().toImage().pixelColor(x, x).alpha()

        menu = editor.pair.peer_masks
        menu._populate()
        self.assertEqual(menu.list.count(), 2)
        menu.list.item(0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertEqual(menu.hidden, {first})
        self.assertEqual(alpha(editor.pair.overlay, 2), 0)
        self.assertGreater(alpha(editor.pair.overlay, 9), 0)
        self.assertGreater(alpha(editor._items[0], 2), 0)
        editor.pair.edit_masks.set_all(False)
        self.assertEqual(alpha(editor._items[0], 2), 0)
        menu.set_all(False)
        self.assertEqual(alpha(editor.pair.overlay, 9), 0)
        menu.set_all(True)
        self.assertGreater(alpha(editor.pair.overlay, 2), 0)
        self.assertTrue(session.objects[ident]['mask'][2, 2])
        self.assertIsNone(session.saved_path)
        editor.pair.swap.click()
        self.wait_for_tile(editor, self.record['filename'], 'original')
        self.assertEqual(editor.session.id, raw.id)
        self.assertIn(ident, self.wait_peer(editor).objects)
        self.assertFalse(editor.points)
        editor.show_reference.click()
        self.assertFalse(editor.pair.compare.isChecked())
        self.assertEqual(editor.viewer._base_image, editor.reference_viewer._base_image)
        self.assertEqual(editor.reference_viewer.scene.items(), [editor.reference_viewer._pixmap_item])

    def test_confirm_from_original_saves_only_selected_exact_sam_object_and_exports_both(self):
        from src.desktop.training_dataset_export import export_training_dataset
        from src.desktop.training_pair import read_tile_peer
        self.prepare(raw=True)
        bounds = [2, 3, 18, 21]
        editor = self.editor()
        editor.open_region(*self.read(bounds=bounds))
        session = editor.session
        other = session.create_object(points=[(1, 1), (3, 1), (3, 3), (1, 3)])
        mask = np.zeros_like(session.valid)
        mask[5:13, 6:14] = True
        mask[8:10, 9:11] = False
        session.set_proposals([mask, mask], {'profile':'synthetic'})
        ident = session.accept_proposal(0)
        session.rename_object('ring')
        session.set_class(0)
        editor._changed()
        self.assertFalse(editor.pair.auto_save.isChecked())
        editor.pair.auto_save.click()
        editor.confirm_button.click()
        self.assertIn('saved on both', editor.status.text())
        peer = read_tile_peer(self.project, session)
        self.assertNotEqual(peer.id, session.id)
        self.assertNotIn(other, peer.objects)
        self.assertEqual(set(peer.objects), {ident})
        self.assertEqual(len(session.pending_proposals), 1)
        self.assertFalse(peer.pending_proposals)
        self.assertFalse(peer.complete or peer.shape_complete)
        self.assertIsNone(peer.objects[ident]['proposal_id'])
        self.assertEqual(peer.objects[ident]['tile_pair']['pixel_source'], 'original')
        self.assertEqual(peer.object_display_name(ident), 'ring')
        self.assertEqual(peer.objects[ident]['number'], session.objects[ident]['number'])
        self.assertEqual(peer.objects[ident]['class_id'], 0)
        self.assertTrue(peer.objects[ident]['reviewed'])
        np.testing.assert_array_equal(peer.objects[ident]['mask'], mask)
        self.assertEqual(peer.context['local_bounds'], bounds)
        result = export_training_dataset(self.project, self.root/'export')
        self.assertEqual((result['regions'], result['objects']), (2, 2))
        manifest = json.loads((self.root/'export'/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(len(manifest['split_groups']), 1)
        self.assertEqual(len(manifest['repeated_masks']), 1)
        self.assertFalse(manifest['repeated_masks'][0]['class_disagreement'])
        for region in manifest['regions']:
            np.testing.assert_array_equal(tifffile.imread(self.root/'export'/region['instances']) > 0, mask)

    def test_manual_transfer_retains_existing_objects_and_handles_repeated_and_reverse_edits(self):
        from src.desktop.training_pair import read_tile_peer
        self.prepare()
        raw = AnnotationSession(*self.read())
        existing = raw.create_object(points=[(13, 3), (19, 3), (19, 9), (13, 9)])
        raw.set_class(4)
        raw.confirm()
        raw.set_complete(True)
        previous = raw.save(self.project)
        editor = self.editor()
        editor.open_region(*self.read(False))
        ident = editor.create_contour([(2, 2), (8, 2), (8, 8), (2, 8)])
        editor.pair.save_button.click()
        peer = read_tile_peer(self.project, editor.session)
        self.assertEqual(set(peer.objects), {existing, ident})
        self.assertFalse(peer.complete)
        self.assertFalse(peer.objects[ident]['reviewed'])
        self.assertTrue(peer.objects[existing]['reviewed'])
        self.assertTrue(AnnotationSession.load(previous).complete)
        editor.session.set_class(1)
        editor.confirm_object()
        self.assertFalse(read_tile_peer(self.project, editor.session).objects[ident]['reviewed'])
        editor.pair.save_button.click()
        peer = read_tile_peer(self.project, editor.session)
        self.assertTrue(peer.objects[ident]['reviewed'])
        editor.pair.save_button.click()
        self.assertEqual(read_tile_peer(self.project, editor.session).saved_path, peer.saved_path)
        editor.reopen_annotations(peer.saved_path)
        editor.session.paint([(8, 5)], 1)
        editor.session.set_class(2)
        editor.confirm_object()
        editor.pair.save_button.click()
        back = read_tile_peer(self.project, editor.session)
        self.assertEqual(set(back.objects), {ident})
        self.assertEqual(back.objects[ident]['class_id'], 2)
        self.assertTrue(back.objects[ident]['mask'][5, 8])
        back.rename_object('separate edit')
        back.save(self.project)
        editor.session.set_class(3)
        editor.pair.save_button.click()
        self.assertIn('edited separately', editor.status.text())
        self.assertEqual(read_tile_peer(self.project, editor.session).object_display_name(ident), 'separate edit')

    def test_pair_rejects_overlaps_ignored_pixels_changed_inputs_and_unreadable_latest(self):
        from src.desktop.training_pair import prepare_tile_transfer
        self.prepare()
        source = AnnotationSession(*self.read(False))
        source.create_object(points=[(2, 2), (8, 2), (8, 8), (2, 8)])
        peer = AnnotationSession(*self.read())
        peer.create_object(points=[(3, 3), (7, 3), (7, 7), (3, 7)])
        peer.save(self.project)
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            prepare_tile_transfer(self.project, source)
        peer.delete_object()
        peer.paint([(5, 5)], 1, target='ignore')
        latest = peer.save(self.project)
        with self.assertRaisesRegex(ValueError, 'valid pixels'):
            prepare_tile_transfer(self.project, source)
        (latest/'masks.npz').write_bytes(b'broken synthetic draft')
        with self.assertRaisesRegex(ValueError, 'Invalid training'):
            prepare_tile_transfer(self.project, source)
        context = TileEditContext(str(self.root), 'dataset', self.dataset['path'], self.record, 'native')
        edit = TileEdit(tile_artifact_path(self.dataset['path'], self.record, 'native_filename'), context)
        edit.cut_side((10, 0), (10, 47), 1)
        edit.save()
        with self.assertRaisesRegex(ValueError, 'changed'):
            prepare_tile_transfer(self.project, source)
        self.assertIsNone(source.saved_path)

    def test_peer_load_cannot_replace_a_newer_save_or_clear_the_editable_view(self):
        self.prepare()
        editor = self.editor()
        editor.open_region(*self.read(False))
        ident = editor.create_contour([(2, 2), (8, 2), (8, 8), (2, 8)])
        with patch('src.desktop.training_pair_view.image_pool') as pool:
            editor.pair.compare.click()
            delayed = pool.return_value.start.call_args.args[0]
            stale = delayed.function()
            editor.pair.save_button.click()
            delayed.signals.done.emit(delayed.token, stale, '')
            self.assertIn(ident, editor.pair.peer.objects)
            editor.pair.compare.click()
            Path(self.source['path']).unlink()
            editor.pair.compare.click()
            pool.return_value.start.call_args.args[0].run()
        self.assertIsNone(editor.pair.peer)
        self.assertIsNone(editor.reference_viewer._pixmap_item)
        self.assertIn('unavailable', editor.reference_viewer.caption.text())
        self.assertIsNotNone(editor.viewer._pixmap_item)
        editor.pair.save_button.click()
        self.assertIn('unavailable', editor.status.text())
        self.assertIn(ident, editor.session.objects)

    def test_failure_saving_peer_is_reported_and_recoverable_without_duplicates(self):
        from src.desktop.training_pair import read_tile_peer
        self.prepare()
        editor = self.editor()
        editor.open_region(*self.read(False))
        ident = editor.create_contour([(2, 2), (8, 2), (8, 8), (2, 8)])
        save = AnnotationSession.save

        def failed(session, project):
            if session is editor.session:
                return save(session, project)
            raise OSError('Disk full')

        with patch.object(AnnotationSession, 'save', failed):
            editor.pair.save_button.click()
        self.assertIn('Disk full', editor.status.text())
        self.assertIn(ident, reopen_active(self.project, editor.session.saved_path).objects)
        self.assertFalse(read_tile_peer(self.project, editor.session).objects)
        editor.pair.save_button.click()
        self.assertEqual(set(read_tile_peer(self.project, editor.session).objects), {ident})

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
