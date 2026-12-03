import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, TiffImagePlugin
import tifffile

from src.image_io import inspect_tiff, load_tiff_channel, open_tiff_array, read_tiff_region


_MISSING_LZW_CODEC = "<COMPRESSION.LZW: 5> requires the 'imagecodecs' package"


class LzwTiffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'samples.tif'

    def test_uint8_native_values_and_imagej_calibration_survive_lzw_decode(self):
        pixels = np.array([[0, 11, 49, 127, 255], [169, 254, 91, 2, 240]], dtype=np.uint8)
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[270] = 'ImageJ=1.54\nimages=1\nunit=um\n'
        tags[282] = TiffImagePlugin.IFDRational(4, 1)
        tags[283] = TiffImagePlugin.IFDRational(4, 1)
        Image.fromarray(pixels).save(self.path, compression='tiff_lzw', tiffinfo=tags)

        info = inspect_tiff(self.path)
        self.assertEqual((info['axes'], info['shape'], info['dtype']), ('YX', [2, 5], 'uint8'))
        self.assertEqual(info['calibration']['pixel_size_um'], 0.25)

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=ValueError(_MISSING_LZW_CODEC)):
            native, processing = load_tiff_channel(self.path)

        self.assertEqual(native.dtype, np.uint8)
        np.testing.assert_array_equal(native, pixels)
        np.testing.assert_array_equal(processing, pixels)

    def test_uint16_lzw_keeps_low_bytes_and_source_region_coordinates(self):
        pixels = np.array([[0, 255, 256, 257, 4099], [65535, 50001, 4095, 3, 32769]], dtype=np.uint16)
        for byteorder in ('<', '>'):
            with self.subTest(byteorder=byteorder):
                Image.fromarray(pixels.astype(f'{byteorder}u2')).save(self.path, compression='tiff_lzw')

                with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=ValueError(_MISSING_LZW_CODEC)):
                    native, processing = load_tiff_channel(self.path)
                    region = read_tiff_region(self.path, 0, 0, (1, 0, 4, 2))

                self.assertEqual(native.dtype, np.uint16)
                self.assertEqual(region.dtype, np.uint16)
                np.testing.assert_array_equal(native, pixels)
                np.testing.assert_array_equal(processing, [[0, 0, 1, 1, 16], [255, 195, 15, 0, 128]])
                np.testing.assert_array_equal(region, [[255, 256, 257], [50001, 4095, 3]])

    def test_lzw_full_decode_respects_existing_memory_limit(self):
        Image.fromarray(np.full((4, 5), 1000, dtype=np.uint16)).save(self.path, compression='tiff_lzw')
        info = inspect_tiff(self.path)

        with self.assertRaises(BufferError):
            open_tiff_array(info, max_decode_bytes=39)

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=ValueError(_MISSING_LZW_CODEC)):
            np.testing.assert_array_equal(open_tiff_array(info, max_decode_bytes=40), 1000)

    def test_other_tifffile_decode_errors_are_preserved(self):
        Image.fromarray(np.zeros((3, 4), dtype=np.uint8)).save(self.path, compression='tiff_lzw')
        error = ValueError('TIFF segment is truncated')

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=error):
            with self.assertRaises(ValueError) as ctx:
                load_tiff_channel(self.path)
        self.assertIs(ctx.exception, error)

    def test_lzw_rgb_does_not_use_grayscale_fallback(self):
        Image.fromarray(np.zeros((3, 4, 3), dtype=np.uint8)).save(self.path, compression='tiff_lzw')
        error = ValueError(_MISSING_LZW_CODEC)

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=error):
            with self.assertRaises(ValueError) as ctx:
                load_tiff_channel(self.path)
        self.assertIs(ctx.exception, error)

    def test_lzw_stack_keeps_its_plane_selection_and_codec_error(self):
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[270] = 'ImageJ=1.54\nimages=2\nframes=2\nhyperstack=true\n'
        first = Image.fromarray(np.full((3, 4), 40, dtype=np.uint8))
        second = Image.fromarray(np.full((3, 4), 190, dtype=np.uint8))
        first.save(self.path, compression='tiff_lzw', tiffinfo=tags, save_all=True, append_images=[second])
        error = ValueError(_MISSING_LZW_CODEC)

        self.assertEqual(inspect_tiff(self.path)['plane_count'], 2)
        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=error):
            with self.assertRaises(ValueError) as ctx:
                load_tiff_channel(self.path, plane=1)
        self.assertIs(ctx.exception, error)

    def test_lzw_external_ome_plane_does_not_read_a_local_page_in_its_place(self):
        companion = self.path.with_name('plane.tif')
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[270] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06" '
            'UUID="urn:uuid:00000000-0000-0000-0000-000000000001">'
            '<Image ID="Image:0"><Pixels ID="Pixels:0" DimensionOrder="XYZCT" Type="uint8" '
            'SizeX="4" SizeY="3" SizeZ="1" SizeC="1" SizeT="1">'
            '<Channel ID="Channel:0:0" SamplesPerPixel="1"/>'
            '<TiffData IFD="0" PlaneCount="1"><UUID FileName="plane.tif">'
            'urn:uuid:00000000-0000-0000-0000-000000000002</UUID></TiffData></Pixels></Image></OME>'
        )
        Image.fromarray(np.full((3, 4), 17, dtype=np.uint8)).save(self.path, compression='tiff_lzw', tiffinfo=tags)
        Image.fromarray(np.full((3, 4), 99, dtype=np.uint8)).save(companion, compression='tiff_lzw')
        error = ValueError(_MISSING_LZW_CODEC)

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=error):
            with self.assertRaises(ValueError) as ctx:
                load_tiff_channel(self.path)
        self.assertIs(ctx.exception, error)

    def test_lzw_white_is_zero_does_not_invert_native_intensities(self):
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[262] = 0  # White-is-zero photometric interpretation.
        pixels = np.arange(12, dtype=np.uint8).reshape(3, 4)
        Image.fromarray(pixels).save(self.path, compression='tiff_lzw', tiffinfo=tags)
        error = ValueError(_MISSING_LZW_CODEC)

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=error):
            with self.assertRaises(ValueError) as ctx:
                load_tiff_channel(self.path)
        self.assertIs(ctx.exception, error)

    def test_lzw_orientation_that_would_reorder_native_pixels_is_preserved_as_error(self):
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[274] = 2  # Horizontal flip leaves the shape and bit depth unchanged.
        pixels = np.arange(12, dtype=np.uint8).reshape(3, 4)
        Image.fromarray(pixels).save(self.path, compression='tiff_lzw', tiffinfo=tags)
        error = ValueError(_MISSING_LZW_CODEC)

        with patch.object(tifffile.TiffPageSeries, 'asarray', side_effect=error):
            with self.assertRaises(ValueError) as ctx:
                load_tiff_channel(self.path)
        self.assertIs(ctx.exception, error)
