"""Keep the annotation choice tied to each tile throughout measurement."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.block3_feature_extractor import TopologicalFeatureExtractor
from src.desktop import service
from src.desktop.i18n import tr
from src.desktop.project import Project
from src.desktop.tile_edit import TileEditContext, publish_active_tile
from src.label_profiles import CHANGED
from src.tile_edits import tile_artifact_path


MODES = ('auto', 'annotations_only', 'require_annotations')
BOX = b'0 0 0 1 0 1 1 0 1\r\n'


class AnnotationIdentityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        settings = PipelineSettings(target_size=64, overview_size=128)
        self.project = Project.create(self.root / 'p' / 'project.json', settings=settings.to_dict())
        image = np.zeros((64, 128), dtype=np.uint8)
        image[10:30, 12:36] = 191
        image[17:33, 80:96] = 211
        tiles = self.root / 'pair'
        SmartSlicer(settings=settings).slice(image, image, (image > 0).astype(np.uint8), 'pair', tiles)
        self.ds = service.connect_dataset(self.project, tiles)['dataset']
        self.key = self.ds['id']
        service.mark_reviewed(self.project, self.key)
        self.first, self.second = sorted(Path(r['filename']).stem + '.txt'
                                         for r in service.tile_records(self.ds) if not r['excluded'])

    def activate(self, second=b'', legacy=False):
        folder = self.root / 'p' / 'old' if legacy else self.root / 'import'
        folder.mkdir()
        (folder / self.first).write_bytes(b'')
        if second is not None:
            (folder / self.second).write_bytes(second)
        if legacy:
            self.ds.update(labels_dir=str(folder), labels_signature=service.content_signature(folder))
            self.project.save()
        else:
            service.import_labels(self.project, self.key, folder, polygon_profile='pixel_edges')
        result = service.extract(self.project, self.key, 'auto')
        self.label = Path(self.ds['labels_dir']) / self.second
        return result

    def check_interruption(self, mode, temporary_bytes=None):
        """Change only tile two after tile one, then restore before final signature checks."""
        original = self.label.read_bytes() if self.label.exists() else None
        before = self.ds['last_csv'], self.ds['results_dir'], self.ds['measurement_signature']
        old_bytes = Path(before[0]).read_bytes()
        visited = []

        def write(data):
            if data is None:
                self.label.unlink(missing_ok=True)
            else:
                self.label.write_bytes(data)

        def interrupt(event):
            if event['stage'] == 'features':
                visited.append(event['completed'])
                write(temporary_bytes if event['completed'] == 1 else original)

        try:
            with self.assertRaises(ValueError) as failure:
                service.extract(self.project, self.key, mode, progress=interrupt)
            self.assertEqual(str(failure.exception), tr(CHANGED))
        finally:
            write(original)
        self.assertIn(1, visited)
        saved = Project.load(self.project.path).get_dataset(self.key)
        self.assertEqual(before, (saved['last_csv'], saved['results_dir'], saved['measurement_signature']))
        self.assertEqual(Path(before[0]).read_bytes(), old_bytes)
        self.assertTrue(service.results_are_current(saved))

    def test_transient_loss_of_confirmed_empty_annotation_cannot_publish(self):
        self.assertEqual(self.activate()['objects'], 0)
        for mode in MODES:
            with self.subTest(mode=mode):
                self.check_interruption(mode)

    def test_transient_change_of_complete_bytes_cannot_publish(self):
        self.assertEqual(self.activate(second=BOX)['objects'], 1)
        self.check_interruption('auto', BOX.replace(b'0 ', b'1 ', 1))

    def test_historical_signature_also_binds_each_file(self):
        self.assertEqual(self.activate(legacy=True)['objects'], 0)
        self.check_interruption('auto')

    def test_missing_from_start_is_not_a_license_to_attach_a_new_file_mid_run(self):
        self.assertEqual(self.activate(second=None)['objects'], 1)
        self.check_interruption('auto', b'')

    def test_persistent_loss_of_one_or_both_files_blocks_remeasurement(self):
        self.assertEqual(self.activate()['objects'], 0)
        old = self.ds['last_csv']
        for file in (self.label, self.label.with_name(self.first)):
            file.unlink()
            for mode in MODES:
                with self.subTest(file=file.name, mode=mode):
                    with self.assertRaises(ValueError):
                        service.extract(self.project, self.key, mode)
            self.assertFalse(service.results_are_current(self.ds))
            self.assertEqual(Project.load(self.project.path).get_dataset(self.key)['last_csv'], old)

    def test_mixed_coverage_records_auto_and_skip_separately(self):
        result = self.activate(second=None)
        self.assertEqual(result['objects'], 1)
        self.assertEqual(result['annotation_tiles'][self.first], dict(
            state='empty', txt_sha256=hashlib.sha256(b'').hexdigest(), polygons=0, use='yolo'))
        self.assertEqual(result['annotation_tiles'][self.second], dict(
            state='missing', txt_sha256=None, polygons=0, use='automatic'))
        skipped = service.extract(self.project, self.key, 'annotations_only')
        self.assertEqual((skipped['objects'], skipped['skipped_unlabeled']), (0, 1))
        self.assertEqual(skipped['annotation_tiles'][self.second]['use'], 'skipped')
        with self.assertRaises(ValueError):
            service.extract(self.project, self.key, 'require_annotations')

    def test_evidence_records_parsed_polygons_and_exact_source_bytes(self):
        data = b'\xef\xbb\xbf\r\n' + BOX
        result = self.activate(second=data)
        self.assertEqual(result['objects'], 1)
        evidence = result['annotation_tiles']
        self.assertEqual(set(evidence), {self.first, self.second})
        self.assertEqual(evidence[self.second], dict(
            state='annotated', txt_sha256=hashlib.sha256(data).hexdigest(), polygons=1, use='yolo'))
        output = Path(self.ds['results_dir'])
        run = json.loads((output / 'measurement_run.json').read_bytes())
        masks = json.loads((output / 'verification_masks' / 'object_locations.json').read_bytes())
        self.assertEqual(run['summary']['annotation_tiles'], evidence)
        self.assertEqual(masks['annotation_tiles'], evidence)
        self.assertEqual(masks['objects'][0]['label_line'], 2)

    def second_tile(self):
        return next(r for r in service.tile_records(self.ds) if Path(r['filename']).stem == Path(self.second).stem)

    def check_pixel_change(self, artifact, *, mode='auto', prepared=False, direct=False):
        """Restore the temporary replacement before the normal end-of-run checks."""
        base = Path(self.ds['path'])
        record = self.second_tile()
        path = base / record[artifact] if prepared else tile_artifact_path(base, record, artifact)
        original = path.read_bytes()
        image = cv2.imdecode(np.frombuffer(original, np.uint8), cv2.IMREAD_UNCHANGED)
        if artifact == 'native_filename':
            image.fill(0)
        elif not prepared and (image == 0).any():
            # Preserve valid_pixels while moving a valid pixel to an invalid position.
            yes = tuple(np.argwhere(image > 0)[0])
            no = tuple(np.argwhere(image == 0)[0])
            image[yes], image[no] = image[no], image[yes]
        # A fully valid raster can also change bytes without changing its pixel count.
        replacement = cv2.imencode('.png', image, [cv2.IMWRITE_PNG_COMPRESSION, 0])[1].tobytes()
        self.assertNotEqual(original, replacement)
        before = self.ds['last_csv'], self.ds['results_dir'], self.ds['measurement_signature']
        csv = Path(before[0]).read_bytes()
        visited = []

        def interrupt(event):
            if event['stage'] != 'features':
                return
            visited.append(event['completed'])
            path.write_bytes(replacement if event['completed'] == 1 else original)

        try:
            with self.assertRaises(ValueError):
                if direct:
                    TopologicalFeatureExtractor(str(base), str(self.root / 'no-labels'),
                                                str(self.root / 'out'), progress=interrupt).execute()
                else:
                    service.extract(self.project, self.key, mode, progress=interrupt)
        finally:
            path.write_bytes(original)
        self.assertEqual(visited, [1])
        saved = Project.load(self.project.path).get_dataset(self.key)
        self.assertEqual(before, (saved['last_csv'], saved['results_dir'], saved['measurement_signature']))
        self.assertEqual(Path(before[0]).read_bytes(), csv)
        self.assertTrue(service.results_are_current(saved))

    def test_transient_second_native_is_rejected_even_if_it_has_no_objects(self):
        self.assertEqual(service.extract(self.project, self.key, 'auto')['objects'], 2)
        self.check_pixel_change('native_filename')

    def test_yolo_rejects_transient_native_and_same_count_ownership(self):
        self.assertEqual(self.activate(second=BOX)['objects'], 1)
        for key in ('native_filename', 'valid_mask'):
            with self.subTest(key=key):
                self.check_pixel_change(key, mode='annotations_only')

    def test_edited_measurement_verifies_selected_pixels_and_prepared_validity(self):
        record = self.second_tile()
        base = Path(self.ds['path'])
        context = TileEditContext(self.project.workspace, self.key, self.ds['path'], record, 'native')
        pixels = cv2.imdecode(np.frombuffer((base / record['native_filename']).read_bytes(), np.uint8), -1)
        valid = cv2.imdecode(np.frombuffer((base / record['valid_mask']).read_bytes(), np.uint8), -1) > 0
        valid[tuple(np.argwhere(valid & (pixels == 0))[0])] = False
        pixels[pixels > 0] = 201
        publish_active_tile(context, pixels, valid, {})
        self.assertTrue(self.second_tile().get('edit_reference'))
        self.assertEqual(service.extract(self.project, self.key, 'auto')['objects'], 2)
        for key, prepared in (('native_filename', False), ('valid_mask', False), ('valid_mask', True)):
            with self.subTest(key=key, prepared=prepared):
                self.check_pixel_change(key, prepared=prepared)

    def test_direct_v3_extractor_verifies_native_input_without_service(self):
        self.assertEqual(service.extract(self.project, self.key, 'auto')['objects'], 2)
        self.check_pixel_change('native_filename', direct=True)
