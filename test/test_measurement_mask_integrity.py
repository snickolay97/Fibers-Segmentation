"""Integrity of manual additions and copied masks in synthetic measurement versions."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import mask_measurement_inputs as inputs, service
from src.desktop.object_corrections import add_object, delete_objects
from src.desktop.object_merging import exact_objects, undo_merge
from src.desktop.project import Project, atomic_json
from src.desktop.result_tile import resolve_object_highlight
from src.desktop.storage_names import filesystem_path
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_publication import measurement_ready, publish_annotations, validate_publication
from src.tile_edits import tile_artifact_path


class MeasurementMaskIntegrityTests(unittest.TestCase):
    points = [[2, 2], [8, 2], [8, 8], [2, 8]]

    @classmethod
    def setUpClass(cls):
        from src.desktop.qt import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name).resolve()
        settings = PipelineSettings(target_size=64, overview_size=128, min_sub_object_area=1)
        self.project = Project.create(root / 'project.json', settings=settings.to_dict())
        image = np.zeros((64, 128), np.uint8)
        image[10:30, 12:36] = 191
        image[17:33, 80:96] = 211
        tifffile.imwrite(root/'pair.tif', image)
        source, = service.add_sources(self.project, [root/'pair.tif'])
        base = root / 'tiles'
        SmartSlicer(settings=settings).slice(image, image, (image > 0).astype(np.uint8), 'pair', base)
        self.ds = dict(id='pair', name='pair', path=str(base), labels_dir=None, source_id=source['id'],
                       source_path=source['path'], source_signature=service.source_signature(source['path']),
                       settings=settings.to_dict(), reviewed=True, results_current=False)
        self.project.datasets.append(self.ds)
        self.project.save()
        service.extract(self.project, 'pair', 'auto')
        a, b = service.read_results(self.ds)[1]
        self.tile, self.other = a['Tile_Name'], b['Tile_Name']
        self.assertNotEqual(self.tile, self.other)

    @property
    def signature(self):
        return self.ds['measurement_signature']

    @property
    def index(self):
        return filesystem_path(Path(self.ds['results_dir']) / 'verification_masks' / 'object_locations.json')

    def session(self):
        record = next(r for r in service.tile_records(self.ds) if Path(r['filename']).stem == self.tile)
        native = tile_artifact_path(self.ds['path'], record, 'native_filename')
        valid = tile_artifact_path(self.ds['path'], record, 'valid_mask')
        image = cv2.imdecode(np.frombuffer(filesystem_path(native).read_bytes(), np.uint8), -1)
        mask = cv2.imdecode(np.frombuffer(filesystem_path(valid).read_bytes(), np.uint8), 0) > 0
        context = dict(dataset_id='pair', tile_name=self.tile, image_path=str(native))
        s = AnnotationSession(image, mask, context)
        s.create_object(points=self.points)
        s.set_class(1)
        s.confirm()
        return s

    def manual(self):
        entry, = [e for e in json.loads(self.index.read_bytes())['objects'] if e.get('manual_added_mask')]
        return entry, self.index.parent / entry['manual_added_mask']

    def add(self):
        return add_object(self.project, 'pair', self.tile, self.signature, self.points)['object_id']

    def delete(self, tile):
        delete_objects(self.project, 'pair', tile, [1], self.signature)

    def unchanged(self, before):
        self.assertEqual(self.signature, before)
        self.assertEqual(Project.load(self.project.path).get_dataset('pair')['measurement_signature'], before)
        self.assertFalse((Path(self.ds['results_dir']).parent/'Measurement_003').exists())

    def zero(self, path):
        mask = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), -1)
        self.assertEqual(np.count_nonzero(mask), 36)
        path.write_bytes(cv2.imencode('.png', np.zeros_like(mask))[1].tobytes())

    def test_new_manual_layer_is_signed_and_retained(self):
        self.add()
        entry, path = self.manual()
        self.assertEqual(entry.get('manual_added_sha256'), hashlib.sha256(path.read_bytes()).hexdigest())
        self.delete(self.other)
        retained, child_path = self.manual()
        self.assertEqual(retained['manual_added_sha256'], entry['manual_added_sha256'])
        self.assertEqual(child_path.read_bytes(), path.read_bytes())

    def test_manual_pixels_are_checked_before_viewing_or_generating_rois(self):
        key = (self.tile, self.add())
        _, path = self.manual()
        rows = service.read_results(self.ds)[1]
        self.assertEqual(inputs.selected_mask_rois(self.project, self.ds, [key])[3][0]['manual_added'].sum(), 36)
        self.zero(path)
        with self.subTest('view'), self.assertRaises(ValueError):
            exact_objects(self.ds, self.tile, rows)
        with self.subTest('roi'), self.assertRaises(ValueError):
            inputs.selected_mask_rois(self.project, self.ds, [key])
        with self.subTest('metrics'):
            statuses = {(r['Tile_Name'], r['Object_ID']): r['status'] for r in
                        inputs.iter_measurements(self.project, self.ds, rows, include_intensity=False)}
            self.assertEqual(statuses[key], 'rejected')
            self.assertEqual(statuses[self.other, 1], 'ok')

    def test_highlight_checks_the_signed_index_and_both_layers(self):
        key = self.add()
        row = next(r for r in service.read_results(self.ds)[1]
                   if r['Tile_Name'] == self.tile and int(r['Object_ID']) == key)
        record = next(r for r in service.tile_records(self.ds) if Path(r['filename']).stem == self.tile)

        def highlight():
            return resolve_object_highlight(self.ds, row, record, 'native')

        self.assertEqual(highlight()['mask'].sum(), 36)
        entry, manual = self.manual()
        for path in (self.index, self.index.parent / entry['mask'], manual):
            with self.subTest(artifact=path.name):
                data = path.read_bytes()
                path.write_bytes(data + b' ')
                self.assertIsNone(highlight())
                path.write_bytes(data)

    def test_undo_does_not_reactivate_changed_manual_pixels(self):
        self.add()
        _, path = self.manual()
        self.delete(self.other)
        before = self.signature
        self.zero(path)
        with self.assertRaises(ValueError):
            undo_merge(self.project, 'pair', before)
        self.assertEqual(self.signature, before)
        _, child_path = self.manual()
        self.assertNotEqual(path.read_bytes(), child_path.read_bytes())

    def test_deletion_rejects_unreadable_sibling_before_publication(self):
        before = self.signature
        entry = next(e for e in json.loads(self.index.read_bytes())['objects'] if e['tile_name'] == self.other)
        path = self.index.parent / entry['mask']
        path.write_bytes(path.read_bytes()[:24])
        with self.assertRaises(ValueError):
            self.delete(self.tile)
        self.unchanged(before)
        self.assertFalse((Path(self.ds['results_dir']).parent/'Measurement_002').exists())

    def test_publication_validates_the_actual_staged_copy(self):
        session = self.session()
        before = self.signature
        entry = next(e for e in json.loads(self.index.read_bytes())['objects'] if e['tile_name'] == self.other)
        original = shutil.copy2
        changed = []

        def corrupt_copy(src, dst):
            result = original(src, dst)
            if Path(dst).as_posix().endswith('/' + entry['mask']):
                raw = Path(dst).read_bytes()
                changed.append(True)
                Path(dst).write_bytes(raw[:24])
            return result

        with patch('src.desktop.training_publication.shutil.copy2', side_effect=corrupt_copy):
            with self.assertRaises(ValueError):
                publish_annotations(self.project, 'pair', self.tile, session)
        self.assertTrue(changed)
        self.unchanged(before)

    def test_publication_records_manual_layer_and_rejects_damaged_carryover(self):
        publish_annotations(self.project, 'pair', self.tile, self.session())
        entry, path = self.manual()
        with self.subTest('digest'):
            self.assertEqual(entry.get('manual_added_sha256'), hashlib.sha256(path.read_bytes()).hexdigest())
        before = self.signature
        self.zero(path)
        with self.assertRaises(ValueError):
            self.delete(self.other)
        self.unchanged(before)

    def test_ambiguous_object_cannot_be_published_with_stale_review_flags(self):
        session = self.session()
        obj, = session.objects.values()
        obj['ambiguous_crossing'] = True
        self.assertFalse(measurement_ready(obj))
        for action in (validate_publication, publish_annotations):
            with self.subTest(action=action.__name__), self.assertRaises(ValueError):
                action(self.project, 'pair', self.tile, session)
        self.assertNotIn('parent_measurement', json.loads((self.index.parent.parent/'measurement_run.json').read_bytes()))

    def test_crossing_in_a_different_mask_cannot_enter_reviewed_pixels(self):
        session = self.session()
        before = self.signature
        disputed = np.zeros_like(session.valid)
        disputed[4:9, 4:9] = True
        session.create_object(mask=disputed)
        session.set_ambiguous_crossing(True)
        for action in (validate_publication, publish_annotations):
            with self.subTest(action=action.__name__), self.assertRaises(ValueError):
                action(self.project, 'pair', self.tile, session)
        self.unchanged(before)

    def unsigned_map(self, legacy=True):
        ident = self.add()
        rows = service.read_results(self.ds)[1]
        manifest = json.loads(self.index.read_bytes())
        for entry in manifest['objects']:
            entry.pop('manual_added_sha256', None)
        atomic_json(self.index, manifest)
        path = self.index.parent.parent / 'measurement_run.json'
        run = json.loads(path.read_bytes())
        if legacy:
            run.pop('manual_added_hashes', None)
        run['object_locations_sha256'] = hashlib.sha256(self.index.read_bytes()).hexdigest()
        atomic_json(path, run)
        self.ds['measurement_signature'] = service.fingerprint(run)
        return ident, rows

    def test_missing_required_manual_hash_is_not_accepted_even_for_archive(self):
        _, rows = self.unsigned_map(legacy=False)
        with self.assertRaises(ValueError):
            exact_objects(self.ds, None, rows, allow_unverified_manual=True)

    def test_legacy_manual_map_cannot_be_promoted_by_reading_it_back(self):
        ident, rows = self.unsigned_map()
        original = self.index.read_bytes()
        with self.assertRaises(ValueError):
            exact_objects(self.ds, self.tile, rows)
        record, = list(inputs.iter_measurements(self.project, self.ds, rows, [(self.tile, ident)]))
        self.assertEqual(record['status'], 'rejected')
        self.assertNotIn('manual_added_sha256', record['provenance'])
        objects = exact_objects(self.ds, self.tile, rows, allow_unverified_manual=True)
        item = next(o for o in objects if int(o['row']['Object_ID']) == ident)
        self.assertFalse(item['manual_verified'])
        self.assertEqual(item['manual_added'].sum(), 36)
        self.assertEqual(self.index.read_bytes(), original)

    def test_legacy_preview_warns_and_disables_edits(self):
        from src.desktop.i18n import tr
        from src.desktop.object_merging import UNVERIFIED_MANUAL
        from src.desktop.segmentation_review import SegmentationReview
        from src.desktop.widgets import image_pool
        ident, rows = self.unsigned_map()
        viewer = SegmentationReview()
        self.addCleanup(viewer.deleteLater)
        self.addCleanup(viewer.close)
        viewer.set_context(self.ds, service.tile_records(self.ds), rows, True, self.tile)
        self.assertTrue(image_pool().waitForDone(5000))
        self.app.processEvents()
        viewer.select_ids([ident])
        self.assertEqual(viewer.selected_ids(), [ident])
        self.assertEqual(viewer.status.text(), tr(UNVERIFIED_MANUAL))
        self.assertFalse(viewer.delete_button.isEnabled())
        self.assertFalse(viewer.draw_button.isEnabled())
        self.assertFalse(viewer.correct_button.isEnabled())
