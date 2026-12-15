"""Dataset-content and CLI reuse controls for synthetic TIFFs and private folders."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.partition_geometry import validate_dataset
from src.pipeline_manager import BiomedicalPipelineManager
from src.tile_scale import fixed_canvas


class DatasetIdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = np.zeros((48, 48), np.uint8)
        self.image[20:23, 8:38] = 200
        self.source = self.root / 'a.tif'
        tifffile.imwrite(self.source, self.image)
        self.folder = self.root / 'tiles/a'
        self.manifest = self.folder / 'overview/a_tiles_coords.json'
        self.marker = self.folder / 'overview/preparation_revision.json'

    def manager(self, **kwargs):
        settings = PipelineSettings(target_size=64, overview_size=96, bilateral_d=3,
                                    tophat_radius=3, bridge_kernel_size=3, buffer_kernel_size=1,
                                    min_corridor_width=3, save_raw_tiles=True, pixel_size_um=.5)
        return BiomedicalPipelineManager(
            input_files=[self.source], output_dir=self.folder.parent, raw_output_dir=self.root / 'raw',
            features_dir=self.root / 'features', labels_dir=self.root / 'labels', settings=settings, **kwargs)

    def prepare(self, **kwargs):
        result = self.manager(**kwargs).run()
        self.assertEqual(result['processed'], 1, result)
        return json.loads(self.manifest.read_text(encoding='utf8'))

    def replace_source(self):
        stamp = self.source.stat()
        tifffile.imwrite(self.source, np.flipud(self.image))
        os.utime(self.source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(self.source.stat().st_size, stamp.st_size)
        self.assertEqual(self.source.stat().st_mtime_ns, stamp.st_mtime_ns)

    def test_same_size_same_mtime_source_cannot_reuse_or_measure_previous_tiles(self):
        self.prepare()
        self.assertEqual(self.manager().run()['skipped'], 1)
        self.replace_source()
        result = self.manager().run('end_to_end')
        self.assertEqual((result['failed'], result['skipped']), (1, 0), result)
        self.assertFalse((self.root / 'features').exists())

    def test_change_during_slicing_stops_both_publications(self):
        def mutate(event):
            if event.get('message') == 'Writing tile coordinates':
                self.replace_source()

        result = self.manager(progress=mutate).run()
        self.assertEqual(result['failed'], 1, result)
        self.assertFalse(self.folder.exists())
        self.assertFalse((self.root / 'raw/a').exists())

    def test_same_path_legacy_dataset_is_readable_but_not_an_automatic_match(self):
        manifest = self.prepare()
        manifest['run_info'].pop('preparation_revision', None)
        manifest['run_info']['source'].pop('sha256', None)
        self.manifest.write_text(json.dumps(manifest), encoding='utf8')
        self.marker.unlink(missing_ok=True)
        self.assertEqual(self.manager().run('extract_features')['processed'], 1)
        self.assertEqual(self.manager().run()['failed'], 1)
        from src.desktop.dataset_identity import dataset_matches, published_revision_matches
        self.assertIsNone(published_revision_matches(self.folder))
        self.assertFalse(dataset_matches(dict(path=str(self.folder))))

    def test_calibration_is_pinned_in_filtered_and_raw_outputs(self):
        calibration = dict(mode='manual', pixel_size_um=.5)
        manager = self.manager(calibration=calibration)
        calibration['pixel_size_um'] = 2
        self.assertEqual(manager.run()['processed'], 1)
        for folder in (self.folder, self.root / 'raw/a'):
            info = validate_dataset(folder)['run_info']
            self.assertEqual(info['source']['sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
            self.assertEqual(info['calibration'], dict(mode='manual', pixel_size_um=.5))
        self.assertEqual(manager.run()['skipped'], 1)
        self.assertEqual(self.manager(calibration=dict(mode='auto', pixel_size_um=.5)).run()['failed'], 1)

    def test_cli_rejects_lost_marker_even_in_legacy_mode(self):
        self.prepare()
        self.assertTrue(self.marker.exists())
        self.marker.rename(self.root / 'aside')
        for legacy in (False, True):
            self.assertEqual(self.manager().run('extract_features', allow_legacy=legacy)['failed'], 1)
        self.assertEqual(self.manager().run()['failed'], 1)

    def test_reuse_detects_changed_raw_even_when_filtered_pixels_are_untouched(self):
        tile = self.prepare()['tiles'][0]
        valid = self.root / 'raw/a' / tile['valid_mask']
        valid.write_bytes(valid.read_bytes() + b'x')
        result = self.manager().run()
        self.assertEqual(result['failed'], 1, result)

    def test_concurrent_native_and_model_replacement_survives_geometry_but_not_revision(self):
        tile = self.prepare()['tiles'][0]
        native = self.folder / tile['native_filename']
        pixels = cv2.imread(str(native), cv2.IMREAD_UNCHANGED)
        self.assertTrue(np.any(pixels))
        pixels[pixels > 0] = 7
        self.assertTrue(cv2.imwrite(str(native), pixels))
        self.assertTrue(cv2.imwrite(str(self.folder / tile['filename']), fixed_canvas(pixels, tile['transform'])))
        validate_dataset(self.folder, check_pixels=True)
        self.assertEqual(self.manager().run()['failed'], 1)
        self.assertEqual(self.manager().run('extract_features')['failed'], 1)

    def test_moving_copy_and_excluding_tile_do_not_change_prepared_identity(self):
        tile = self.prepare()['tiles'][0]
        from src.desktop.dataset_identity import dataset_revision, dataset_matches, published_revision_matches
        saved = dataset_revision(self.folder)
        self.assertEqual(json.loads(self.marker.read_text(encoding='utf8')), saved)
        other = self.root / 'copy'
        shutil.copytree(self.folder, other)
        (other / 'active_tile_edits.json').write_text('{"schema_version":1,"tiles":{}}')
        self.assertTrue(dataset_matches(dict(path=str(other), content_revision=saved)))
        self.assertTrue(published_revision_matches(other, revision=saved))
        result = self.manager().run('manage_tiles', dataset_name='a', exclude_specs=[tile['id']])
        self.assertEqual(result['processed'], 1)
        self.assertEqual(dataset_revision(self.folder), saved)
        self.assertEqual(self.manager().run()['skipped'], 1)

    def test_each_original_artifact_and_manifest_invalidates_saved_revision(self):
        tile = self.prepare()['tiles'][0]
        from src.desktop.dataset_identity import dataset_revision, dataset_matches
        d = dict(path=str(self.folder), content_revision=dataset_revision(self.folder))
        for path in [self.manifest, *(self.folder / tile[k] for k in
                                    ('native_filename', 'valid_mask', 'filename', 'coverage_mask') if tile.get(k))]:
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                self.assertFalse(dataset_matches(d))
                path.write_bytes(original)
                self.assertTrue(dataset_matches(d))
        (self.folder / tile['native_filename']).rename(self.root / 'aside')
        self.assertFalse(dataset_matches(d))

    def test_cached_revision_cannot_rely_on_size_mtime_alone(self):
        tile = self.prepare()['tiles'][0]
        from src.desktop import dataset_identity as identity
        d = dict(path=str(self.folder), content_revision=identity.dataset_revision(self.folder))
        self.assertTrue(identity.dataset_matches(d, cached=True))
        path = self.folder / tile['valid_mask']
        stamp = path.stat()
        original = path.read_bytes()
        path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertFalse(identity.dataset_matches(d, cached=True))
        with patch.object(identity, 'file_revision', return_value=(0, None)):
            self.assertFalse(identity.dataset_matches(d, cached=True))
            path.write_bytes(original)
            self.assertTrue(identity.dataset_matches(d, cached=True))

    def test_rapid_rewrites_sharing_a_filesystem_tick_cannot_hit_the_cache(self):
        from src.desktop import dataset_identity as identity
        token = list(identity.file_revision(self.source))
        now = time.time_ns()
        token[-1] = now // 100 + 116444736000000000 if os.name == 'nt' else now
        with patch.object(identity, 'file_revision', return_value=tuple(token)):
            first = identity.file_sha256(self.source, cached=True)
            self.replace_source()
            self.assertNotEqual(identity.file_sha256(self.source, cached=True), first)

    def test_interactive_cache_saves_reads_but_a_full_check_never_uses_it(self):
        from src.desktop import dataset_identity as identity
        token = list(identity.file_revision(self.source))
        earlier = time.time_ns() - 60_000_000_000
        token[-1] = earlier // 100 + 116444736000000000 if os.name == 'nt' else earlier
        with patch.object(identity, 'file_revision', return_value=tuple(token)), \
                patch.object(identity, '_hash_file', wraps=identity._hash_file) as reader:
            first = identity.file_sha256(self.source, cached=True)
            self.assertEqual(first, identity.file_sha256(self.source, cached=True))
            self.assertEqual(reader.call_count, 1)
            self.replace_source()
            self.assertNotEqual(identity.file_sha256(self.source), first)
            self.assertEqual(reader.call_count, 2)

    def test_lost_marker_and_missing_pixels_cannot_downgrade_a_new_preparation(self):
        self.prepare()
        from src.desktop.dataset_identity import published_revision_matches
        self.marker.rename(self.root / 'marker')
        (self.folder / 'native').rename(self.root / 'aside')
        self.assertIs(published_revision_matches(self.folder), False)

    def test_per_tile_review_can_isolate_one_changed_mask_without_trusting_the_dataset(self):
        from src.desktop import dataset_identity as identity
        image = np.zeros((110, 128), np.uint8)
        image[14:16, 20:40] = 170
        image[85:87, 91:115] = 210
        tifffile.imwrite(self.source, image)
        a, b, *_ = self.prepare()['tiles']
        revision = identity.dataset_revision(self.folder)
        dataset = dict(path=str(self.folder), content_revision=revision)
        self.assertIn('tiles', revision)
        self.assertTrue(identity.tile_matches(dataset, a))
        self.assertFalse(identity.tile_matches(dataset, dict(a, x1=a['x1'] + 1)))
        self.assertFalse(identity.tile_matches(dict(path=dataset['path']), b))
        (self.folder / a['valid_mask']).rename(self.root / 'missing')
        self.assertFalse(identity.tile_matches(dataset, a))
        self.assertTrue(identity.tile_matches(dataset, b, cached=True))
        self.assertFalse(identity.dataset_matches(dataset))
