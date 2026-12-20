"""Synthetic OME metadata, file ownership and TIFF byte-order regression tests."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, PropertyMock

import numpy as np
import tifffile

from src import ome_metadata
from src.desktop.i18n import get_language, set_language
from src.desktop.microscopy_import import MicroscopyImportError, _read_instance_map
from src.desktop.roi_channels import _alignment
from src.desktop.stack_data import inspect_stack, read_stack, StackError
from src.image_io import _close_mapping, inspect_tiff, load_tiff_channel, open_tiff_array
from src.tiff_calibration import read_calibration


def xml(*, filename=None, uuid='this', global_id=True):
    identity = ' UUID="this"' if global_id else ''
    link = f'<UUID FileName="{filename}">{uuid}</UUID>' if filename else ''
    return (f'<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06"{identity}>'
            '<Image ID="Image:0" Name="A &amp; B"><Pixels ID="Pixels:0" Type="uint8" '
            'SizeX="4" SizeY="3" SizeT="1" SizeZ="1" SizeC="1" DimensionOrder="XYZCT" '
            'PhysicalSizeX="0.5" PhysicalSizeY="0.5">'
            '<Channel ID="Channel:0:0" SamplesPerPixel="1"/>'
            f'<TiffData IFD="0" PlaneCount="1">{link}</TiffData></Pixels></Image></OME>')


class MetadataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'main.tif'
        self.pixels = np.full((3, 4), 17, np.uint8)

    def write(self, description):
        tifffile.imwrite(self.path, self.pixels, metadata=None, description=description)

    def test_doctype_rejected_before_series_in_all_readers(self):
        self.write(xml())
        info = inspect_tiff(self.path)
        for declaration in ('<!DOCTYPE OME>', '<!DOCTYPE OME SYSTEM "absent.dtd">',
                            '<!DOCTYPE OME [<!ENTITY scale "42">]>'):
            with self.subTest(declaration=declaration):
                self.write(declaration + xml())
                with patch.object(tifffile.TiffFile, 'series', new_callable=PropertyMock,
                                  side_effect=AssertionError('Unchecked XML reached the TIFF reader')):
                    with self.assertRaises(ValueError):
                        inspect_tiff(self.path)
                    with self.assertRaises(ValueError):
                        open_tiff_array(info)
                    with self.assertRaisesRegex(StackError, 'metadata'):
                        inspect_stack(self.path)
                    with self.assertRaises(ValueError):
                        _alignment(self.path, info, 0, [0], True)
                    with self.assertRaises(MicroscopyImportError):
                        _read_instance_map(self.path, self.pixels.shape)

    def test_rejected_metadata_never_supplies_calibration(self):
        xml_with_entity = '<!DOCTYPE OME [<!ENTITY scale "42">]>' + xml().replace('0.5', '&scale;')
        for content in (xml_with_entity, xml_with_entity.encode('utf-16'), '<OME>', '<OME>&unknown;</OME>'):
            with self.subTest(kind=type(content).__name__):
                tif = SimpleNamespace(ome_metadata=content)
                result = read_calibration(tif)
                self.assertEqual(result['status'], 'invalid')
                self.assertIsNone(result['pixel_size_um'])

    def test_escaped_text_prefixed_names_and_safe_comments(self):
        text = ('<o:OME xmlns:o="urn:ome"><!-- <!DOCTYPE OME> -->'
                '<o:Image o:Name="A &amp; B">&#181;m</o:Image></o:OME>')
        root = ome_metadata.read_ome(SimpleNamespace(ome_metadata=text))
        self.assertEqual(root.tag, '{urn:ome}OME')
        image, = root.findall('./{*}Image')
        self.assertEqual((image.get('{urn:ome}Name'), image.text), ('A & B', 'µm'))

    def test_resource_limits_are_applied_while_parsing(self):
        cases = [
            ('MAX_XML_BYTES', 10, '<o>אא</o>'),
            ('MAX_DEPTH', 2, '<a><b><c/></b></a>'),
            ('MAX_ELEMENTS', 2, '<a><b/><c/></a>'),
            ('MAX_ATTRIBUTES', 1, '<a x="1" y="2"/>'),
            ('MAX_NAMESPACE_BYTES', 2, '<a xmlns="abc"/>'),
            ('MAX_NAME_BYTES', 16, '<a xmlns="abcdef"><b/><c/></a>'),
        ]
        for name, maximum, document in cases:
            with self.subTest(limit=name), patch.object(ome_metadata, name, maximum):
                with self.assertRaises(ValueError):
                    ome_metadata.read_ome(SimpleNamespace(ome_metadata=document))

    def test_plain_ome_and_self_references_preserve_grid_and_scale(self):
        for metadata in (xml(), xml(filename='old-name.tif'), xml(filename='main.tif', global_id=False)):
            with self.subTest(metadata=metadata):
                self.write(metadata)
                info = inspect_tiff(self.path)
                self.assertEqual(info['calibration']['pixel_size_um'], 0.5)
                self.assertEqual(_alignment(self.path, info, 0, [0], False), 'single_channel')
                np.testing.assert_array_equal(load_tiff_channel(self.path)[0], self.pixels)
                stack, = inspect_stack(self.path)
                np.testing.assert_array_equal(read_stack(stack).values, self.pixels)

    def test_relative_companion_planes_use_the_owning_file(self):
        for link in ('plane.tif', 'subfolder/plane.tif'):
            with self.subTest(link=link):
                companion = self.root / link
                companion.parent.mkdir(exist_ok=True)
                target = np.full((3, 4), 99, np.uint8)
                tifffile.imwrite(companion, target)
                self.write(xml(filename=link, uuid='other'))
                np.testing.assert_array_equal(load_tiff_channel(self.path)[0], target)
                with self.assertRaisesRegex(StackError, 'metadata'):
                    inspect_stack(self.path)
                with self.assertRaises(ValueError):
                    _alignment(self.path, inspect_tiff(self.path), 0, [0], True)

    def test_missing_or_escaping_link_never_falls_back_to_local_pixels(self):
        folder = self.root / 'owned'
        folder.mkdir()
        self.path = folder / 'main.tif'
        other = self.root / 'outside.tif'
        tifffile.imwrite(other, self.pixels)
        for filename in ('../outside.tif', 'missing.tif', '/absolute.tif'):
            self.write(xml(filename=filename, uuid='other'))
            with self.subTest(link=filename), self.assertRaises(ValueError):
                inspect_tiff(self.path)

    def test_memmap_respects_byte_order_and_decode_budget(self):
        native = np.arange(12, dtype=np.uint16).reshape((3, 4)) * 1025
        for endian in ('<', '>'):
            with self.subTest(byteorder=endian):
                tifffile.imwrite(self.path, native, byteorder=endian)
                image = open_tiff_array(inspect_tiff(self.path), max_decode_bytes=0)
                try:
                    self.assertIsInstance(image, np.memmap)
                    np.testing.assert_array_equal(image, native)
                finally:
                    _close_mapping(image)

    def test_rejection_is_localized(self):
        self.addCleanup(set_language, get_language())
        self.write('<!DOCTYPE OME>' + xml())
        for language, fragment in (('en', 'unsupported'), ('ru', 'неподдерживаемый'), ('he', 'לא נתמכים')):
            set_language(language)
            with self.subTest(language=language), self.assertRaisesRegex(ValueError, fragment):
                inspect_tiff(self.path)
