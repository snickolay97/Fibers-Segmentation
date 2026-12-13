"""Cross-channel ROI measurements on small synthetic TIFF and OME-TIFF sources."""
import hashlib
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled
from src.desktop.roi_channels import AlignmentRequired, PROFILE_FIELDS, ROI_FIELDS, measure_rois


class RoiChannelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'source.tif'
        self.array = np.arange(2 * 2 * 8 * 10, dtype=np.uint16).reshape(2, 2, 8, 10)
        self.array[1, 1, 0, :4] = [0, 511, 512, 65535]
        self.point = dict(id='p', name='Point', kind='point', points=[[0, 0]], creation_channel=0)
        self.box = dict(id='b', name='Region', kind='rectangle',
                        points=[[0, 0], [4, 1]], creation_channel=1)
        self.line = dict(id='l', name='Line', kind='line', points=[[0, 0], [3, 0]], creation_channel=0)

    def _write(self, axes='ZCYX', *, positions=None, ome=True, data=None, photometric='minisblack', **kw):
        metadata = dict(axes=axes)
        if positions is not None:
            metadata['Plane'] = positions
        tifffile.imwrite(self.path, self.array if data is None else data, metadata=metadata,
                         ome=ome, photometric=photometric, **kw)
        self.sha = hashlib.sha256(self.path.read_bytes()).hexdigest()

    def _run(self, rois=None, channels=(0, 1), plane=1, **kwargs):
        return measure_rois(self.path, plane, [self.point] if rois is None else rois,
                            channels, source_sha256=self.sha, **kwargs)

    def test_three_regions_two_channels_and_native_samples(self):
        # The unused first depth differs. At the selected depth both channels agree.
        self._write(positions=dict(PositionX=[1, 2, .004, 4], PositionXUnit=['µm', 'µm', 'mm', 'µm'],
                                   PositionY=[0, 1, -5, -5], PositionZ=[1, 2, 3, 3]))
        rows, profiles = self._run([self.point, self.box, self.line], pixel_size_xy_um=(.5, .7))
        self.assertEqual([(r['roi_id'], r['channel']) for r in rows],
                         [('p', 0), ('p', 1), ('b', 0), ('b', 1), ('l', 0), ('l', 1)])
        self.assertTrue(all(set(r) == set(ROI_FIELDS) for r in rows))
        self.assertTrue(all(set(r) == set(PROFILE_FIELDS) for r in profiles))
        self.assertTrue(all(r['alignment'] == 'ome_positions' and r['plane'] == 1 for r in rows))
        self.assertEqual(rows[0]['intensity_mean'], 160)
        self.assertEqual(rows[1]['intensity_mean'], 0)
        self.assertEqual(rows[2]['creation_channel'], 1)
        self.assertEqual(rows[3]['intensity_sum'], 66558)
        self.assertEqual(rows[3]['area_px2'], 4)
        self.assertAlmostEqual(rows[3]['area_um2'], 1.4)
        self.assertEqual(rows[5]['length_px'], 3)
        self.assertEqual(rows[5]['length_um'], 1.5)
        self.assertEqual(rows[5]['intensity_mean'], 66558 / 4)
        self.assertEqual([p['intensity'] for p in profiles[4:]], [0, 511, 512, 65535])
        self.assertEqual([p['distance_um'] for p in profiles[4:]], [0., .5, 1., 1.5])
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.sha)

    def test_missing_positions_require_confirmation_including_creation_channel(self):
        for ome in (True, False):
            self._write(ome=ome)
            for channels in ((0, 1), (1,)):
                with self.assertRaises(AlignmentRequired):
                    self._run(channels=channels)
                rows, _ = self._run(channels=channels, alignment_confirmed=True)
                self.assertEqual(rows[0]['alignment'], 'user_confirmed')
            rows, _ = self._run(channels=(0,))
            self.assertEqual(rows[0]['alignment'], 'single_channel')
        self._write(positions=dict(PositionX=[0] * 4, PositionY=[0] * 4))
        with self.assertRaises(AlignmentRequired):
            self._run()

    def test_known_mismatch_cannot_be_overridden_even_if_other_axes_missing(self):
        for axis in 'XYZ':
            with self.subTest(axis=axis):
                self._write(axes='TCYX', positions={'Position' + axis: [0, 0, 1, 2]})
                for confirm in (True, False):
                    with self.assertRaises(ValueError) as error:
                        self._run(channels=[1], alignment_confirmed=confirm)
                    self.assertNotIsInstance(error.exception, AlignmentRequired)
                rows, _ = self._run(plane=0, alignment_confirmed=True)
                self.assertEqual(rows[0]['intensity_mean'], 0)

    def test_rgb_samples_and_cropped_exact_mask(self):
        rgb = np.arange(8 * 10 * 3, dtype=np.uint8).reshape(8, 10, 3)
        self._write(axes='YXS', ome=False, data=rgb, photometric='rgb')
        mask = np.array([[True, False], [False, True]])
        roi = dict(self.point, kind='mask', points=[], origin=[4, 3], mask=mask)
        rows, profiles = self._run([roi], channels=(2, 0), plane=0, alignment_confirmed=True)
        self.assertFalse(profiles)
        for row, channel in zip(rows, (2, 0)):
            self.assertEqual(row['channel'], channel)
            self.assertEqual(row['centroid_x'], 4.5)
            self.assertEqual(row['intensity_sum'], int(rgb[3, 4, channel]) + int(rgb[4, 5, channel]))
            self.assertIsNone(row['area_um2'])

    def test_polyline_and_nondefault_strip_width(self):
        self._write(ome=False, compression='deflate')
        roi = dict(self.line, kind='polyline', points=[[1, 1], [3, 1], [3, 3]])
        rows, samples = self._run([roi], channels=(0,), width=3, interpolation='nearest')
        self.assertEqual(rows[0]['length_px'], 4)
        self.assertTrue(all(s['distance_um'] is None for s in samples))
        self.assertIsNone(rows[0]['length_um'])
        self.assertEqual(samples[0]['count'], 3)
        self.assertEqual(samples[0]['intensity'], 171)
        self.assertAlmostEqual(rows[0]['intensity_mean'], np.mean([p['intensity'] for p in samples]))

    def test_invalid_bindings_channels_and_plane_fail_before_measuring(self):
        self._write()
        for args in (dict(plane=2), dict(plane=True), dict(channels=[]), dict(channels=[0, 0]),
                     dict(channels=[True]), dict(channels=[2]), dict(rois=[]),
                     dict(rois=[self.point, self.point]), dict(rois=[dict(self.point, creation_channel=-1)]),
                     dict(rois=[dict(self.point, source_sha256='a' * 64)]),
                     dict(rois=[dict(self.point, plane=0)]), dict(pixel_size_xy_um=(1., math.nan))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self._run(**args, alignment_confirmed=True)
        with self.assertRaises(ValueError):
            self._run(alignment_confirmed='yes')

    def test_inconsistent_ome_position_unit_and_invalid_axis_layout_are_rejected(self):
        self._write(positions=dict(PositionX=[1, 2, 0, 0],
                                   PositionXUnit=['µm', 'µm', 'µm', 'reference frame']))
        with self.assertRaises(ValueError):
            self._run(alignment_confirmed=True)
        self._write(axes='TZCYX', data=np.zeros((2, 2, 2, 8, 10), np.uint16))
        with self.assertRaises(ValueError):
            self._run(alignment_confirmed=True)

    def test_hash_checked_before_and_after_and_early_cancel(self):
        self._write()
        with self.assertRaises(PipelineCancelled):
            self._run(channels=[0], cancelled=lambda: True)
        with patch('src.desktop.roi_channels.file_sha256', side_effect=[self.sha, 'b' * 64]):
            with self.assertRaises(ValueError):
                self._run(channels=[0])
        self.sha = '0' * 64
        with self.assertRaises(ValueError):
            self._run(channels=[0])

    def test_cancellation_between_channels_discards_rows_and_releases_mapping(self):
        self._write()
        cancelled = False

        def after_first(*args, **kwargs):
            from src.mask_metrics import mask_metrics
            nonlocal cancelled
            cancelled = True
            return mask_metrics(*args, **kwargs)

        with patch('src.desktop.roi_channels.mask_metrics', side_effect=after_first) as measure:
            with self.assertRaises(PipelineCancelled):
                self._run(alignment_confirmed=True, cancelled=lambda: cancelled)
        self.assertEqual(measure.call_count, 1)
        self.path.rename(self.path.with_name('moved.tif'))

    def test_rotation_of_grid_and_out_of_bounds_region_are_rejected(self):
        self._write(ome=False, extratags=[(274, 'H', 1, 3, False)])
        with self.assertRaises(ValueError) as error:
            self._run(alignment_confirmed=True)
        self.assertNotIsInstance(error.exception, AlignmentRequired)
        self._write()
        with self.assertRaises(ValueError):
            self._run([dict(self.point, points=[[10, 0]])], channels=[0])

    def test_profile_and_row_limits_apply_across_channels(self):
        self._write()
        for key, value in [('MAX_ROI_ROWS', 1), ('MAX_PROFILE_ROWS', 7)]:
            with self.subTest(key=key), patch('src.desktop.roi_channels.' + key, value):
                with self.assertRaises(ValueError):
                    self._run([self.line], alignment_confirmed=True)
