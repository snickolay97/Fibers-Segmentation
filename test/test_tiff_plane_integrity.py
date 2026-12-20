"""A missing OME plane is not a measured black image."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.image_io import inspect_tiff, load_tiff_channel, open_tiff_array


class OmePlaneIntegrityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / 'sample.tif'

    def test_absent_third_plane_is_rejected_before_import_or_pixel_access(self):
        data = np.full((2, 32, 64), 55001, np.uint16)
        tifffile.imwrite(self.path, data, ome=True, photometric='minisblack',
                         metadata=dict(axes='ZYX', PhysicalSizeX=.5, PhysicalSizeY=.5))
        valid_info = inspect_tiff(self.path)
        original = self.path.read_bytes()
        self.assertEqual(original.count(b'SizeZ="2"'), 1)
        self.path.write_bytes(original.replace(b'SizeZ="2"', b'SizeZ="3"'))
        project = Project.create(self.root / 'project' / 'project.json')
        with self.subTest('inspection'), self.assertRaises(ValueError):
            inspect_tiff(self.path)
        with self.subTest('direct read'), self.assertRaises(ValueError):
            load_tiff_channel(self.path, plane=2)
        with self.subTest('reopen'), self.assertRaises(ValueError):
            open_tiff_array(valid_info)
        with self.subTest('project'), self.assertRaises(ValueError):
            service.add_sources(project, [self.path])
        self.assertEqual(project.sources, [])

    def write_stack(self, size_z, mappings):
        xml = ('<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06" UUID="here">'
               '<Image ID="Image:0"><Pixels ID="Pixels:0" Type="uint16" DimensionOrder="XYZCT" '
               f'SizeX="8" SizeY="6" SizeZ="{size_z}" SizeC="1" SizeT="1">'
               '<Channel ID="Channel:0:0" SamplesPerPixel="1"/>'
               f'{mappings}</Pixels></Image></OME>')
        data = np.zeros((2, 6, 8), np.uint16)
        data[0] = 31001
        tifffile.imwrite(self.path, data, photometric='minisblack', metadata=None, description=xml)

    def test_sparse_middle_plane_is_rejected_with_a_localized_message(self):
        self.write_stack(3, '<TiffData IFD="0" FirstZ="0"/><TiffData IFD="1" FirstZ="2"/>')
        self.addCleanup(set_language, get_language())
        for language, text in [('en', 'incomplete'), ('ru', 'неполна'), ('he', 'אינה מלאה')]:
            set_language(language)
            with self.subTest(language=language), self.assertRaisesRegex(ValueError, text):
                inspect_tiff(self.path)

    def test_unresolvable_local_mapping_cannot_fall_back_to_unrelated_pixels(self):
        self.write_stack(1, '<TiffData IFD="9" FirstZ="0"/>')
        with self.assertRaises(ValueError):
            inspect_tiff(self.path)

    def test_entire_missing_series_cannot_be_dropped_during_inspection(self):
        def series(index):
            return (f'<Image ID="Image:{index}"><Pixels ID="Pixels:{index}" Type="uint16" '
                    'DimensionOrder="XYZCT" SizeX="8" SizeY="6" SizeZ="1" SizeC="1" SizeT="1">'
                    f'<Channel ID="Channel:{index}:0" SamplesPerPixel="1"/>'
                    f'<TiffData IFD="{index}"/></Pixels></Image>')

        xml = ('<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
               f'{series(0)}{series(1)}</OME>')
        tifffile.imwrite(self.path, np.ones((6, 8), np.uint16), metadata=None, description=xml)
        with self.assertRaises(ValueError):
            inspect_tiff(self.path)

    def test_valid_remapping_and_a_real_zero_plane_remain_readable(self):
        self.write_stack(2, '<TiffData IFD="0" FirstZ="1"/><TiffData IFD="1" FirstZ="0"/>')
        self.assertEqual(inspect_tiff(self.path)['plane_count'], 2)
        np.testing.assert_array_equal(load_tiff_channel(self.path, plane=0)[0], np.zeros((6, 8), np.uint16))
        np.testing.assert_array_equal(load_tiff_channel(self.path, plane=1)[0], np.full((6, 8), 31001, np.uint16))

    def test_single_page_vendor_rgb_without_tiffdata_must_match_the_declared_grid(self):
        # Some instruments describe three samples as SizeC=3 but supply no
        # TiffData mappings and only one nominal Channel with SamplesPerPixel=1.
        xml = ('<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
               '<Image ID="Image:0"><Pixels ID="Pixels:0" Type="uint8" DimensionOrder="XYZCT" '
               'SizeX="8" SizeY="6" SizeZ="1" SizeC="3" SizeT="1" PhysicalSizeX="0.4" PhysicalSizeY="0.4">'
               '<Channel ID="Channel:0:0" SamplesPerPixel="1"/></Pixels></Image></OME>')
        rgb = np.arange(6 * 8 * 3, dtype=np.uint8).reshape(6, 8, 3)
        tifffile.imwrite(self.path, rgb, photometric='rgb', metadata=None, description=xml)
        info = inspect_tiff(self.path)
        self.assertEqual((info['axes'], info['channels'], info['plane_count']), ('YXS', 3, 1))
        self.assertEqual(info['calibration']['pixel_size_um'], .4)
        for channel in range(3):
            np.testing.assert_array_equal(load_tiff_channel(self.path, channel)[0], rgb[:, :, channel])
        for name, old, new in [('SizeX', 8, 9), ('SizeY', 6, 7), ('SizeZ', 1, 2),
                               ('SizeC', 3, 4), ('SizeT', 1, 2), ('Type', 'uint8', 'uint16')]:
            bad = xml.replace(f'{name}="{old}"', f'{name}="{new}"')
            tifffile.imwrite(self.path, rgb, photometric='rgb', metadata=None, description=bad)
            with self.subTest(field=name), self.assertRaises(ValueError):
                inspect_tiff(self.path)

    def test_complete_and_sparse_multifile_series(self):
        other = np.full((6, 8), 12345, np.uint16)
        tifffile.imwrite(self.root / 'plane.tif', other)
        links = ('<TiffData IFD="0" FirstZ="0"><UUID FileName="sample.tif">here</UUID></TiffData>'
                 '<TiffData IFD="0" FirstZ="1"><UUID FileName="plane.tif">other</UUID></TiffData>')
        self.write_stack(2, links)
        np.testing.assert_array_equal(load_tiff_channel(self.path, plane=0)[0], np.full((6, 8), 31001, np.uint16))
        np.testing.assert_array_equal(load_tiff_channel(self.path, plane=1)[0], other)
        self.write_stack(3, links)
        with self.assertRaises(ValueError):
            inspect_tiff(self.path)
