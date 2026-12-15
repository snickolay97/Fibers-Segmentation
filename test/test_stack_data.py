"""Synthetic, axis-encoded TIFF fixtures for the isolated SoLoImage stack reader."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled
from src.desktop.stack_data import Selection, StackError, inspect_stack, read_stack
from src.desktop.stack_export import export_stack
from src.imagej_roi import read_rois


class StackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / 'source.tif'
        self.data = np.arange(2*4*3*5*7, dtype=np.uint16).reshape(2, 4, 3, 5, 7)

    def series(self, values=None, axes='TZCYX', **kwargs):
        tifffile.imwrite(self.path, self.data if values is None else values, metadata=dict(axes=axes),
                         photometric='rgb' if 'S' in axes else 'minisblack', **kwargs)
        return inspect_stack(self.path)[0]

    def test_full_axis_grid_and_page_only_reading(self):
        for axes in ('TZCYX', 'TCZYX', 'CZTYX', 'ZTCYX'):
            order = ['TZCYX'.index(axis) for axis in axes]
            source = self.series(self.data.transpose(order), axes=axes, compression='deflate', ome=True)
            with self.subTest(axes=axes), patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=AssertionError):
                for t, z, c in np.ndindex(self.data.shape[:3]):
                    out = read_stack(source, Selection(c=c, z=z, t=t))
                    self.assertEqual(out.axes, 'YX')
                    np.testing.assert_array_equal(out.values, self.data[t, z, c])

    def test_series_selection_and_metadata(self):
        with tifffile.TiffWriter(self.path, ome=True) as writer:
            for index in (0, 1):
                writer.write(self.data + 1000 * index, photometric='minisblack',
                             metadata=dict(axes='TZCYX', PhysicalSizeX=.4, PhysicalSizeY=.5,
                                           PhysicalSizeZ=1.5 + index, TimeIncrement=2.0))
        first, second = inspect_stack(self.path)
        self.assertEqual(first.index, 0)
        self.assertEqual(second.metadata['PhysicalSizeX'], .4)
        self.assertEqual(second.metadata['PhysicalSizeZ'], 2.5)
        self.assertEqual(second.metadata['TimeIncrement'], 2.0)
        np.testing.assert_array_equal(read_stack(second).values, self.data[0, 0, 0] + 1000)

    def test_projections_preserve_values_and_dynamic_range(self):
        data = (self.data.astype('uint32') + 2**31)
        source = self.series(data, compression='deflate')
        for method in ('max', 'mean', 'median', 'sum'):
            for first in (0, 1, 3):
                selection = Selection(method, c=2, t=1, first=first, last=3)
                result = read_stack(source, selection)
                expected = getattr(np, method)(data[1, first:, 2], axis=0)
                np.testing.assert_array_equal(result.values, expected)
                self.assertEqual(result.values.dtype, expected.dtype)

    def test_float_median_and_signed_sums(self):
        values = np.full((2, 5, 6), np.finfo(np.float32).max, dtype='float32')
        source = self.series(values, axes='ZYX')
        for method in ('median', 'mean'):
            np.testing.assert_array_equal(read_stack(source, Selection(method)).values, values[0])
        source = self.series(np.full(values.shape, -2**31, dtype='int32'), axes='ZYX')
        result = read_stack(source, Selection('sum'))
        np.testing.assert_array_equal(result.values, -2**32)

    def test_sections_and_profiles(self):
        source = self.series(imagej=True)
        for method, expected in (
            ('xz', self.data[1, 1:4, 2, 3, :]),
            ('yz', self.data[1, 1:4, 2, :, 4]),
            ('profile_z', self.data[1, 1:4, 2, 3:5, 4:6].mean(axis=(1, 2))),
            ('profile_t', self.data[:, 3, 2, 3:5, 4:6].mean(axis=(1, 2))),
        ):
            with self.subTest(method=method):
                first, last = (0, 1) if method == 'profile_t' else (1, 3)
                result = read_stack(source, Selection(method, 2, 3, 1, first, last, 4, 3, 2, 2))
                np.testing.assert_array_equal(result.values, expected)

    def test_sample_channels_are_not_planes(self):
        for axes in ('TZYXS', 'TZSYX'):
            data = self.data if axes.endswith('SYX') else self.data.transpose(0, 1, 3, 4, 2)
            source = self.series(data, axes=axes, ome=True, compression='deflate')
            np.testing.assert_array_equal(read_stack(source, Selection(c=2, z=1, t=1)).values,
                                          self.data[1, 1, 2])

    def test_ambiguous_page_unsupported_dtype_and_nonfinite(self):
        source = self.series(self.data[0, :, 0], axes='QYX')
        with self.assertRaisesRegex(StackError, 'axes'):
            read_stack(source)
        source = self.series(self.data.astype('float64'))
        with self.assertRaisesRegex(StackError, 'dtype'):
            read_stack(source)
        values = self.data.astype('float32')
        values[1, 2, 0, 1, 0] = np.nan
        source = self.series(values)
        with self.assertRaisesRegex(StackError, 'nonfinite'):
            read_stack(source, Selection('sum', t=1))

    def test_invalid_ranges_and_size_fail_before_decode(self):
        source = self.series()
        with patch.object(tifffile.TiffPage, 'asarray', side_effect=AssertionError):
            for bad in (Selection('sum', first=2, last=1), Selection('median', last=4), Selection(t=2),
                        Selection(c=True), Selection('profile_z', width=0), Selection('bad')):
                with self.assertRaises(StackError):
                    read_stack(source, bad)
            with self.assertRaisesRegex(StackError, 'memory'):
                read_stack(source, Selection('median'), max_bytes=500)
        np.testing.assert_array_equal(read_stack(source, Selection('max'), max_bytes=500).values,
                                      self.data[0, :, 0].max(axis=0))

    def test_cancel_during_read_and_publication(self):
        source = self.series()
        progress = []
        with self.assertRaises(PipelineCancelled):
            read_stack(source, Selection('max'), progress=lambda i, n: progress.append((i, n)),
                       cancelled=lambda: len(progress) >= 2)
        self.assertEqual(progress, [(1, 4), (2, 4)])
        result = read_stack(source)
        with patch('src.desktop.stack_export.runtime_provenance', side_effect=PipelineCancelled):
            with self.assertRaises(PipelineCancelled):
                export_stack(result, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_result_bundle_and_numbering(self):
        result = read_stack(self.series(), Selection('mean', c=1, t=1, first=1, last=2))
        before = self.path.read_bytes()
        bundle = export_stack(result, self.folder)
        self.assertEqual(bundle.name, 'Stack_001')
        info = json.loads((bundle / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(info['selection']['z_range_inclusive'], [1, 2])
        self.assertEqual(info['selection']['method'], 'mean')
        self.assertEqual(info['source']['series'], 0)
        self.assertEqual(info['source']['sha256'], hashlib.sha256(before).hexdigest())
        self.assertFalse(info['result']['volumetric_measurement'])
        self.assertEqual(info['result']['dtype'], 'float64')
        second = export_stack(result, self.folder)
        self.assertEqual(second.name, 'Stack_002')
        np.testing.assert_array_equal(tifffile.imread(bundle / 'image.tif'), result.values)
        self.assertEqual(self.path.read_bytes(), before)

    def test_profile_position_fiji_exchange(self):
        source = self.series()
        result = read_stack(source, Selection('profile_t', c=1, z=3, x=2, y=3, width=3, height=2))
        bundle = export_stack(result, self.folder)
        rows, rejected = read_rois(bundle / 'profile.roi')
        self.assertEqual(rejected, [])
        self.assertEqual(rows[0]['points'], [[2, 3], [5, 5]])
        self.assertEqual(rows[0]['position'], dict(c=2, z=4, t=0, legacy=0))
        csv = np.loadtxt(bundle / 'profile.csv', delimiter=',', skiprows=1)
        np.testing.assert_array_equal(csv[:, -1], result.values)
        np.testing.assert_array_equal(csv[:, 3], [0, 1])

    def test_source_change_and_protected_output(self):
        source = self.series()
        result = read_stack(source)
        (self.folder / 'project.json').write_text('{}')
        protected = self.folder / 'sources'
        protected.mkdir()
        with self.assertRaises(ValueError):
            export_stack(result, protected)
        self.path.write_bytes(b'changed')
        with self.assertRaisesRegex(StackError, 'changed'):
            read_stack(source)
        with self.assertRaisesRegex(StackError, 'changed'):
            export_stack(result, self.folder)
