"""Synthetic byte fixtures for the ImageJ 1.x single-ROI and ZIP formats."""
from pathlib import Path
import struct
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np

from src.imagej_roi import read_rois, write_rois
from src.roi_geometry import raster


def roi(kind, points, name='ROI', **position):
    return dict(kind=kind, points=points, name=name, position=dict(
        dict(c=0, z=0, t=0, legacy=0), **position))


def rectangle_bytes():
    # Independent 64-byte header, rectangle [4,7) x [2,6), linear slice 9.
    header = bytearray(64)
    header[:18] = bytes.fromhex('496f7574 00e3 01 00 0002 0004 0006 0007 0000')
    header[59] = 9
    return header


class ImageJRoiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.file = self.folder / 'control.roi'
        self.zip = self.folder / 'control.zip'

    def test_minimal_rectangle_header_has_exclusive_edges_and_legacy_position(self):
        self.file.write_bytes(rectangle_bytes())
        records, errors = read_rois(self.file)
        self.assertFalse(errors)
        self.assertEqual(records, [roi('rectangle', [[4, 2], [7, 6]], 'control', legacy=9)])
        x, y, mask = raster(records[0], (10, 12))
        self.assertEqual((x, y, mask.shape, mask.sum()), (4, 2, (4, 3), 12))

    def test_external_polygon_layout_uses_relative_arrays_and_preserves_mask(self):
        header = bytearray(64)
        header[:18] = bytes.fromhex('496f7574 00e5 00 00 0001 0004 0004 0007 0003')
        # X offsets [0,3,0], then Y offsets [0,0,3]. Right edge includes ties.
        header.extend(bytes.fromhex('0000 0003 0000 0000 0000 0003'))
        self.file.write_bytes(header)
        records, errors = read_rois(self.file)
        self.assertFalse(errors)
        self.assertEqual(records, [roi('polygon', [[4, 1], [7, 1], [4, 4]], 'control')])
        x, y, mask = raster(records[0], (10, 12))
        self.assertEqual((x, y), (4, 1))
        np.testing.assert_array_equal(mask, [[1, 1, 1], [1, 1, 0], [1, 0, 0]])
        self.assertFalse(write_rois(self.zip, records))
        self.assertEqual(read_rois(self.zip), (records, []))
        with ZipFile(self.zip) as archive:
            self.assertEqual(archive.read('control.roi')[64:76], header[64:])

    def test_line_bytes_names_and_positions_are_imagej_big_endian(self):
        record = roi('line', [[4.25, 3], [0, 7.5]], 'א Я 🧫', c=2, z=3, t=4)
        self.assertFalse(write_rois(self.file, [dict(record, id='ignored')]))
        raw = self.file.read_bytes()
        self.assertEqual(raw[:7], b'Iout\x00\xe5\x03')
        self.assertEqual(struct.unpack_from('>4f', raw, 18), (4.25, 3., 0., 7.5))
        self.assertEqual(struct.unpack_from('>2i', raw, 56), (0, 64))
        self.assertEqual(struct.unpack_from('>5i', raw, 68), (2, 3, 4, 128, 6))
        self.assertEqual(raw[128:], record['name'].encode('utf-16-be'))
        self.assertEqual(read_rois(self.file), ([record], []))

    def test_subpixel_point_reads_absolute_coordinates_and_checks_its_counter(self):
        raw = bytearray(144)
        raw[:18] = bytes.fromhex('496f7574 00e5 0a 00 0002 0004 0003 0005 0001')
        struct.pack_into('>H', raw, 50, 128)
        struct.pack_into('>ii', raw, 56, 6, 76)
        struct.pack_into('>ff', raw, 68, 4.25, 2.75)
        struct.pack_into('>i', raw, 76 + 48, 140)
        struct.pack_into('>i', raw, 140, 6 << 8)
        self.file.write_bytes(raw)
        record = roi('point', [[4.25, 2.75]], 'control', legacy=6)
        self.assertEqual(read_rois(self.file), ([record], []))
        raw[-2] = 7
        self.file.write_bytes(raw)
        self.assert_rejected()

    def test_zip_round_trip_large_coordinates_and_duplicate_names(self):
        records = [roi('point', [[0, 0]], 'a', c=2),
                   roi('point', [[70000.5, 2.25]], 'a', legacy=4),
                   roi('line', [[0, 1], [2, 3]], '../bad/path'),
                   roi('rectangle', [[60000, 80000], [60007, 80004]], 'שלום', t=5),
                   roi('polygon', [[0, 0], [4, 0], [4, 2], [2, 1], [0, 2]], 'A', z=7),
                   roi('polygon', [[65000, 81000], [65020, 81001], [65032, 81022]], 'µ')]
        self.assertEqual(write_rois(self.zip, records), [])
        self.assertEqual(read_rois(self.zip), (records, []))
        with ZipFile(self.zip) as archive:
            names = archive.namelist()
        self.assertEqual(len(set(n.casefold() for n in names)), len(records))
        self.assertTrue(all(n.endswith('.roi') and '/' not in n for n in names))

    def test_mixed_zip_keeps_valid_entries_and_never_extracts(self):
        with ZipFile(self.zip, 'w', ZIP_DEFLATED) as archive:
            archive.writestr('nested/ok.roi', rectangle_bytes())
            archive.writestr('../outside.roi', rectangle_bytes())
            archive.writestr('short.roi', b'Iout')
            archive.writestr('note.txt', 'data')
            archive.writestr('large.roi', b' ' * 530000)
        records, errors = read_rois(self.zip)
        self.assertEqual(records, [roi('rectangle', [[4, 2], [7, 6]], 'ok', legacy=9)])
        self.assertEqual(len(errors), 4)
        self.assertEqual(list(self.folder.iterdir()), [self.zip])

    def test_unsupported_inputs_do_not_become_other_shapes(self):
        bad = [roi('oval', [[1, 2], [5, 6]]), roi('polyline', [[0, 0], [1, 1]]),
               roi('polygon', [[0, 0], [4, 4], [0, 4], [4, 0]]),
               roi('polygon', [[0, 0], [2.25, 5], [1, 3]]),
               roi('rectangle', [[0, 1], [0, 3]]), roi('point', [[1, 1], [1, 2]]),
               roi('line', [[0, 0], [0, 0]]), roi('line', [[0, 0], [1, float('nan')]]),
               roi('point', [[-1, 0]]), roi('point', [[0.1, 0]]), roi('point', [[True, 2]]),
               roi('point', [[1, 2]], legacy=1, c=2), roi('point', [[1, 2]], z=-1)]
        self.assertEqual(len(write_rois(self.zip, bad)), len(bad))
        self.assertFalse(self.zip.exists())
        accepted = roi('point', [[1, 2]])
        self.assertEqual(len(write_rois(self.zip, [accepted] + bad)), len(bad))
        self.assertEqual(read_rois(self.zip), ([accepted], []))

    def assert_rejected(self):
        records, reasons = read_rois(self.file)
        self.assertEqual(records, [])
        self.assertEqual(len(reasons), 1)

    def test_malformed_files_and_special_shapes_are_rejected(self):
        for offset, change in [(0, b'bad!'), (6, b'\x02'), (6, b'\x0a'), (6, b'\x00'),
                               (36, b'\x01'), (49, b'\x01'), (51, b'\x01'),
                               (55, b'\x04'), (56, b'\xff'), (63, b'\x20'), (63, b'\x40')]:
            with self.subTest(offset=offset, change=change):
                raw = rectangle_bytes()
                raw[offset:offset+len(change)] = change
                self.file.write_bytes(raw)
                self.assert_rejected()
        raw = rectangle_bytes() + bytearray(64)
        struct.pack_into('>i', raw, 60, 64)
        struct.pack_into('>ii', raw, 80, 128, 10000)
        self.file.write_bytes(raw)
        self.assert_rejected()
        self.zip.write_bytes(b'not a ZIP')
        with self.assertRaises(ValueError):
            read_rois(self.zip)

    def test_exclusive_output_and_single_roi_contract(self):
        record = roi('point', [[2, 1]])
        with self.assertRaises(ValueError):
            write_rois(self.file, [record, record])
        self.assertFalse(self.file.exists())
        for target in (self.zip, self.file):
            target.write_bytes(b'kept')
            with self.assertRaises(FileExistsError):
                write_rois(target, [record])
            self.assertEqual(target.read_bytes(), b'kept')
