"""An ROI made from a measurement keeps the exact source-grid foreground."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.mask_measurement_inputs import selected_mask_rois
from src.desktop.project import Project


class SelectedMaskRoiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        options = PipelineSettings(target_size=64, overview_size=100, save_raw_tiles=True,
                                   channel=1, plane=2, min_sub_object_area=1)
        self.project = Project.create(self.root/'project.json', settings=options.to_dict())
        stack = np.arange(3*2*48*80, dtype=np.uint16).reshape(3, 2, 48, 80)
        path = self.root/'test.tif'
        tifffile.imwrite(path, stack, metadata={'axes': 'ZCYX'})
        source = service.add_sources(self.project, [path])[0]
        self.path = Path(source['path'])
        stat = self.path.stat()
        settings = options.to_dict()
        # A copied dataset can include a stale path. Only the registered copy is authoritative.
        run = dict(settings=settings, source=dict(size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns,
                                                  path=str(self.root/'unrelated.tif')),
                   source_image=dict(dtype='uint16', axes='ZCYX'))
        image = np.zeros_like(stack[2, 1], dtype=np.uint8)
        image[:10, :12] = image[35:, 70:] = 205
        image[2:6, 3:8] = 0
        self.foreground = image.astype(bool)
        SmartSlicer(settings=options).slice(image, stack[2, 1], np.zeros_like(image), 'sample',
                                            self.root/'tiles', self.root/'raw', run_info=run)
        self.dataset = dict(id='ds', name='sample', path=str(self.root/'tiles'), source_id=source['id'],
                            source_path=str(self.path), raw_path=str(self.root/'raw'), settings=settings,
                            labels_dir=None, results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.save()
        service.extract(self.project, 'ds', labels_mode='auto')
        _, rows = service.read_results(self.dataset)
        self.keys = [(row['Tile_Name'], int(row['Object_ID'])) for row in rows]
        self.assertEqual(len(self.keys), 2)
        self.assertNotEqual(self.keys[0][0], self.keys[1][0])
        self.folder = Path(self.dataset['results_dir'])

    def test_tight_holey_masks_and_negative_padding_recover_full_source_grid(self):
        self.project.settings.update(channel=0, plane=0)
        keys = [list(key) for key in reversed(self.keys)]
        path, channel, plane, rois = selected_mask_rois(self.project, self.dataset, keys)
        self.assertEqual((path, channel, plane), (self.path.resolve(), 1, 2))
        self.assertEqual([r['origin'] for r in rois], [[70, 35], [0, 0]])
        self.assertEqual([r['mask'].shape for r in rois], [(13, 10), (10, 12)])
        raster = np.zeros_like(self.foreground)
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        for key, roi in zip(keys, rois):
            self.assertEqual((roi['kind'], roi['points']), ('mask', []))
            self.assertTrue(roi['name'])
            self.assertEqual(roi['source_sha256'], digest)
            ref = roi['reference']
            json.dumps(ref, allow_nan=False)
            self.assertEqual([ref['tile_name'], ref['object_id']], key)
            self.assertEqual(ref['measurement_signature'], self.dataset['measurement_signature'])
            self.assertEqual(ref['source_sha256'], digest)
            self.assertNotEqual(ref['native_sha256'], digest)
            self.assertEqual(roi['mask'].dtype, np.bool_)
            x, y = roi['origin']
            h, w = roi['mask'].shape
            raster[y:y+h, x:x+w] = roi['mask']
        np.testing.assert_array_equal(raster, self.foreground)
        rois[0]['mask'][:] = False
        _, _, _, again = selected_mask_rois(self.project, self.dataset, [keys[0]])
        self.assertTrue(again[0]['mask'].any())

    def test_no_partial_import_on_changed_mask_and_stale_version(self):
        folder = self.folder/'verification_masks'
        entries = json.loads((folder/'object_locations.json').read_bytes())['objects']
        (folder/entries[-1]['mask']).unlink()
        with self.assertRaises(ValueError):
            selected_mask_rois(self.project, self.dataset, self.keys)
        self.assertEqual(len(selected_mask_rois(self.project, self.dataset, self.keys[:1])[-1]), 1)
        old = dict(self.dataset, measurement_signature='outdated')
        with self.assertRaises(ValueError):
            selected_mask_rois(self.project, old, self.keys[:1])

    def test_missing_or_changed_tiff_cannot_fall_back_to_raw(self):
        self.path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            selected_mask_rois(self.project, self.dataset, self.keys)
        self.path.unlink()
        with self.assertRaises(ValueError):
            selected_mask_rois(self.project, self.dataset, self.keys)

    def test_import_without_project_source_cannot_follow_historical_path(self):
        self.project.sources.clear()
        with self.assertRaises(ValueError):
            selected_mask_rois(self.project, self.dataset, self.keys)

    def test_invalid_selection_is_atomic(self):
        for invalid in (None, [], self.keys*2, [self.keys[0], ('missing', 5)],
                        [(self.keys[0][0], True)], [(self.keys[0][0], '1')]):
            with self.subTest(keys=invalid), self.assertRaises(ValueError):
                selected_mask_rois(self.project, self.dataset, invalid)


if __name__ == '__main__':
    unittest.main()
