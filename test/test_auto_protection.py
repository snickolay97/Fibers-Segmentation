"""Synthetic weak structures and legacy preparation compatibility."""
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
import tifffile

from src.app_settings import PipelineCancelled, PipelineSettings
from src.block1_preprocessor import GlobalPreprocessor
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.project import Project


class AutoProtectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = np.zeros((92, 210), np.uint8)
        self.a[28:40, 60:155] = 220
        self.a[28:40, 91:127] = 21
        self.a[60:80, 145:175] = 100
        self.s = PipelineSettings(auto_protection=True, target_size=128, enable_bilateral=False,
                                  enable_gamma=False, enable_tophat=False, enable_dilation=False,
                                  enable_closing=False)

    def test_preview_export_and_native_ownership_match(self):
        project = Project.create(self.root / 'project.json')
        path = self.root / 'synthetic.tif'
        tifffile.imwrite(path, self.a)
        source, = service.add_sources(project, [path])
        manual = dict(self.s.to_dict(), auto_protection=False)
        previous = service.preview(project, source['id'], settings=manual)
        preview = service.preview(project, source['id'], settings=self.s.to_dict(), native_resolution=True)
        self.assertNotEqual(previous['key'], preview['key'])
        self.assertEqual(cv2.imread(previous['mask_path'], 0)[30, 110], 0)
        self.assertEqual(tifffile.imread(preview['native_mask_path'])[30, 110], 255)
        self.assertTrue(service.preview(project, source['id'], settings=self.s.to_dict())['reused'])
        filtered, initial = GlobalPreprocessor(self.s).process(self.a)
        folder = self.root / 'tiles'
        raw = self.a.astype(np.uint16) * 256
        self.s.save_raw_tiles = True
        manifest = SmartSlicer(settings=self.s).slice(filtered, raw, initial, 'sample', folder, self.root/'raw')
        report = manifest['checks']['auto_protection']
        self.assertEqual(report, preview['auto_protection'])
        self.assertEqual(report['regions'][0]['threshold'], 20)
        self.assertEqual(manifest['checks']['split_protected_components'], 0)
        self.assertEqual(initial[30, 110], 0)
        owners = np.zeros_like(self.a)
        for record in manifest['tiles']:
            box = np.s_[record['y1']:record['y2'], record['x1']:record['x2']]
            valid = cv2.imread(str(folder / record['valid_mask']), 0) > 0
            self.assertFalse(owners[box][valid].any())
            owners[box][valid] = record['id']
            for base, pixels in ((folder, self.a), (self.root/'raw', raw)):
                native = cv2.imread(str(base / record['native_filename']), -1)
                np.testing.assert_array_equal(native[valid], pixels[box][valid])
        self.assertTrue(owners.all())
        self.assertEqual(len(np.unique(owners[28:40, 60:155])), 1)

    def test_manual_cache_only_and_strict_settings(self):
        legacy = self.s.to_dict()
        del legacy['auto_protection']
        self.assertFalse(PipelineSettings.from_dict(legacy).auto_protection)
        with self.assertRaises(ValueError):
            PipelineSettings.from_dict(dict(legacy, auto_protection=1))
        for extra in ({}, {'preview_version': 2}):
            old = service.fingerprint(dict(source={}, settings=legacy, **extra))
            for active in (True, False):
                _, keys = service._settings_fingerprints({}, dict(legacy, auto_protection=active), **extra)
                self.assertEqual(old in keys, not active)

    def test_highest_strict_threshold_and_no_invented_bridge(self):
        self.s.otsu_safety_factor = .9
        for value, expected in ((24, [23]), (20, []), (0, [])):
            self.a[28:40, 91:127] = value
            filtered, initial = GlobalPreprocessor(self.s).process(self.a)
            refined, report = SmartSlicer(settings=self.s).preview_protection(filtered, initial, self.root)
            self.assertEqual([r['threshold'] for r in report['regions']], expected)
            self.assertTrue(np.all(refined >= initial))
            self.assertEqual(bool(refined[30, 110]), bool(expected))

    def test_skip_oversize_and_uniform_input(self):
        self.s.target_size = 80
        for image in (self.a, np.zeros_like(self.a)):
            filtered, mask = GlobalPreprocessor(self.s).process(image)
            refined, report = SmartSlicer(settings=self.s).preview_protection(filtered, mask, self.root)
            self.assertFalse(report['regions'])
            np.testing.assert_array_equal(refined, mask)

    def test_cancellation_releases_private_maps(self):
        events = []
        slicer = SmartSlicer(settings=self.s, progress=events.append,
                             cancelled=lambda: bool(events and events[-1]['message'].startswith('Checking faint')))
        filtered, mask = GlobalPreprocessor(self.s).process(self.a)
        with self.assertRaises(PipelineCancelled):
            slicer.preview_protection(filtered, mask, self.root)
        self.assertFalse(list(self.root.iterdir()))
