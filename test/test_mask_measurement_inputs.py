"""Synthetic v3 masks from the real slicer and extraction path."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import tifffile

from src.app_settings import PipelineCancelled, PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import mask_measurement_inputs as inputs, service
from src.desktop.i18n import tr
from src.desktop.object_corrections import add_object
from src.desktop.project import Project
from src.desktop.tile_edit import TileEdit, TileEditContext
from src.tile_edits import tile_artifact_path


class MaskMeasurementInputTests(unittest.TestCase):
    def setUp(self):
        # Keep nested measurement PNGs below the Windows path-length limit.
        temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def prepare(self, raw=False, edit=False):
        stack = np.arange(3*2*48*80, dtype=np.uint16).reshape(3, 2, 48, 80)
        self.original = stack[2, 1]
        self.original[0, :4] = (0, 256, 511, 65535)
        path = self.root/'input.tif'
        tifffile.imwrite(path, stack, metadata={'axes': 'ZCYX'})
        options = PipelineSettings(target_size=64, overview_size=100, channel=1, plane=2,
                                   save_raw_tiles=raw, min_sub_object_area=1, pixel_size_um=0.4)
        self.project = Project.create(self.root/'project.json', settings=options.to_dict())
        source = service.add_sources(self.project, [path])[0]
        self.path = Path(source['path'])
        stat = self.path.stat()
        run = dict(settings=options.to_dict(), source=dict(size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns),
                   source_image=dict(dtype='uint16'))
        processed = np.zeros_like(self.original, dtype=np.uint8)
        processed[:7, :8] = processed[12:18, 23:30] = processed[39:48, 71:80] = 200
        base, raw_path = self.root/'tiles', self.root/'raw' if raw else None
        SmartSlicer(settings=options).slice(processed, self.original, np.zeros_like(processed), 'sample',
                                           base, raw_path, run_info=run)
        self.dataset = dict(id='ds', name='sample', path=str(base), source_id=source['id'],
                            source_path=str(self.path), raw_path=str(raw_path) if raw else None,
                            settings=options.to_dict(), labels_dir=None, results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.save()
        if edit:
            record = service.tile_records(self.dataset)[0]
            context = TileEditContext(str(self.root), 'ds', str(base), record, 'native')
            editor = TileEdit(tile_artifact_path(base, record, 'native_filename'), context)
            editor.paint([(1, 1), (4, 2)], 1, 248)
            editor.save()
        service.extract(self.project, 'ds', labels_mode='auto')
        self.refresh()
        self.assertEqual(len(self.rows), 3)

    def refresh(self):
        self.rows = service.read_results(self.dataset)[1]
        self.folder = Path(self.dataset['results_dir'])
        self.index = self.folder/'verification_masks'/'object_locations.json'
        self.entries = json.loads(self.index.read_bytes())['objects']

    def measure(self, **kwargs):
        return list(inputs.iter_measurements(self.project, self.dataset, self.rows, **kwargs))

    def test_prepared_ome_stack_uses_metadata_and_source_values_after_filtering(self):
        settings = PipelineSettings(target_size=128, overview_size=256, min_sub_object_area=4,
                                    channel=1, plane=1, save_raw_tiles=True)
        self.project = Project.create(self.root/'project.json', settings=settings.to_dict())
        stack = np.zeros((2, 2, 80, 205), dtype=np.uint16)
        stack[1, 1, 28:41, 20:40] = 55051
        stack[1, 1, 41:54, 140:150] = 40077
        path = self.root/'s.ome.tif'
        tifffile.imwrite(path, stack, ome=True,
                         metadata={'axes': 'ZCYX', 'PhysicalSizeX': 0.44, 'PhysicalSizeY': 0.44})
        service.add_sources(self.project, [path])
        preparation = service.prepare(self.project)
        self.assertEqual(preparation['processed'], 1)
        self.dataset = self.project.get_dataset(preparation['datasets'][0])
        service.extract(self.project, self.dataset['id'], labels_mode='auto')
        self.refresh()
        rows = sorted(self.measure(), key=lambda r: r['bbox_x'])
        self.assertEqual([r['area_px2'] for r in rows], [260, 130])
        self.assertEqual([r['intensity_mean'] for r in rows], [55051, 40077])
        self.assertAlmostEqual(rows[0]['area_um2'], 50.336)
        self.assertAlmostEqual(rows[1]['area_um2'], 25.168)
        self.assertEqual(rows[0]['provenance']['plane_axis'], 'Z')

    def test_padded_edges_uint16_and_coordinates_survive_display_or_settings_changes(self):
        self.prepare()
        self.project.settings.update(pixel_size_um=9, channel=0, plane=0)
        before = Path(self.dataset['last_csv']).read_bytes()
        records = self.measure()
        self.assertEqual([r['status'] for r in records], ['ok']*3)
        self.assertEqual(self.measure(), records)
        by_position = {(r['bbox_x'], r['bbox_y']): r for r in records}
        for x, y, w, h in [(0, 0, 8, 7), (23, 12, 7, 6), (71, 39, 9, 9)]:
            row = by_position[x, y]
            info = row['provenance']
            values = self.original[y:y+h, x:x+w]
            self.assertEqual(info['source_origin_xy'], [x-2, y-2])
            self.assertEqual((info['channel'], info['plane'], info['series']), (1, 2, 0))
            self.assertEqual(info['storage'], 'source_tiff')
            self.assertFalse(info['intensity_uses_synthetic_signal'])
            self.assertEqual(row['manual_added_px'], 0)
            self.assertEqual(row['area_px2'], w*h)
            self.assertAlmostEqual(row['area_um2'], w*h*0.16)
            self.assertEqual(row['intensity_count'], w*h)
            self.assertEqual(row['intensity_sum'], int(values.sum()))
            self.assertEqual(row['touches_source_edge'], x != 23)
        self.assertEqual(by_position[0, 0]['intensity_min'], 0)
        self.assertEqual(by_position[0, 0]['intensity_max'], 65535)
        self.assertGreater(by_position[71, 39]['provenance']['tile_origin_xy'][0], 0)
        self.assertEqual(Path(self.dataset['last_csv']).read_bytes(), before)
        json.dumps(records, allow_nan=False)

    def test_optional_selection_and_cancellation(self):
        self.prepare()
        key = self.rows[-1]['Tile_Name'], int(self.rows[-1]['Object_ID'])
        with patch.object(inputs, 'read_original_tile_region', side_effect=AssertionError):
            record, = self.measure(keys={key}, include_intensity=False)
        self.assertEqual((record['Tile_Name'], record['Object_ID']), key)
        self.assertIsNone(record['intensity_sum'])
        self.assertEqual(record['status'], 'ok')
        self.assertEqual(self.measure(keys=set()), [])
        absent, = self.measure(keys={(key[0], 1000)})
        self.assertEqual(absent['status'], 'rejected')
        with self.assertRaises(PipelineCancelled):
            self.measure(cancelled=lambda: True)

    def test_raw_export_retains_original_signal_when_tile_edited_and_tiff_missing(self):
        self.prepare(raw=True, edit=True)
        self.path.unlink()
        records = self.measure()
        self.assertEqual([r['status'] for r in records], ['ok']*3)
        edge = next(r for r in records if r['bbox_x'] == 0)
        self.assertEqual(edge['provenance']['storage'], 'prepared_raw')
        self.assertTrue(edge['provenance']['contains_synthetic_signal'])
        self.assertEqual(edge['intensity_sum'], int(self.original[:7, :8].sum()))

    def test_unavailable_or_inconsistent_tiff_preserves_geometry_without_fallback(self):
        self.prepare()
        self.path.write_bytes(b'changed')
        for missing in (False, True):
            if missing:
                self.path.unlink()
            records = self.measure()
            for row in records:
                self.assertEqual(row['status'], 'geometry_only')
                self.assertGreater(row['area_px2'], 0)
                self.assertIsNone(row['intensity_mean'])
                self.assertTrue(row['reason'])

    def test_missing_object_isolated_and_changed_validity_rejects_only_affected_tile(self):
        self.prepare()
        first = self.entries[0]
        (self.index.parent/first['mask']).unlink()
        records = self.measure()
        self.assertEqual(sum(r['status'] == 'rejected' for r in records), 1)
        tile = service.tile_records(self.dataset)[0]
        path = tile_artifact_path(self.dataset['path'], tile, 'valid_mask')
        path.write_bytes(b'bad')
        records = self.measure()
        self.assertEqual([r['status'] for r in records], ['rejected', 'rejected', 'ok'])

    def test_changed_locations_or_csv_cannot_be_used_with_old_signature(self):
        self.prepare()
        before = self.index.read_bytes()
        self.index.write_bytes(before+b' ')
        self.assertTrue(all(r['status'] == 'rejected' for r in self.measure()))
        self.index.write_bytes(before)
        csv = Path(self.dataset['last_csv'])
        csv.write_bytes(csv.read_bytes()+b' ')
        self.assertTrue(all(r['status'] == 'rejected' for r in self.measure()))

    def test_snapshot_integrity_and_relative_paths(self):
        self.prepare()
        snapshots = {}
        result = self.measure(snapshots=snapshots)
        self.assertTrue(inputs.inputs_are_current(self.project, json.loads(json.dumps(snapshots))))
        source = self.path.relative_to(self.root).as_posix()
        self.assertEqual(snapshots[source]['sha256'], result[0]['provenance']['image_sha256'])
        self.assertFalse(inputs.inputs_are_current(self.project, {'../test': snapshots[source]}))
        self.assertTrue(all(not Path(p).is_absolute() for p in snapshots))
        self.path.write_bytes(b'changed')
        self.assertFalse(inputs.inputs_are_current(self.project, snapshots))

    def test_missing_mask_restored_after_geometry_run_requires_fresh_results(self):
        self.prepare()
        path = self.index.parent/self.entries[0]['mask']
        original = path.read_bytes()
        path.unlink()
        snapshots = {}
        results = self.measure(snapshots=snapshots, include_intensity=False)
        self.assertEqual(results[0]['status'], 'rejected')
        self.assertTrue(inputs.inputs_are_current(self.project, snapshots))
        path.write_bytes(original)
        self.assertFalse(inputs.inputs_are_current(self.project, snapshots))

    def test_same_area_substitution_is_rejected_by_digest(self):
        self.prepare()
        path = self.index.parent/self.entries[0]['mask']
        mask = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
        changed = np.roll(mask, 1, axis=1)
        self.assertEqual(np.count_nonzero(mask), np.count_nonzero(changed))
        path.write_bytes(cv2.imencode('.png', changed)[1].tobytes())
        self.assertEqual([r['status'] for r in self.measure()], ['rejected', 'ok', 'ok'])

    def test_mask_geometry_cannot_escape_tile_even_with_updated_manifest_digest(self):
        self.prepare()
        document = json.loads(self.index.read_bytes())
        document['objects'][0]['origin_xy'] = [-3, -2]
        document['objects'][1]['mask'] = '../unexpected.png'
        self.index.write_text(json.dumps(document), encoding='utf-8')
        run_path = self.folder/'measurement_run.json'
        run = json.loads(run_path.read_bytes())
        run['object_locations_sha256'] = inputs.file_sha256(self.index)
        run_path.write_text(json.dumps(run), encoding='utf-8')
        self.dataset['measurement_signature'] = service.fingerprint(run)
        self.assertEqual([r['status'] for r in self.measure()], ['rejected', 'rejected', 'ok'])

    def test_manual_contour_preserved_without_mutating_original_signal(self):
        self.prepare()
        name = self.rows[0]['Tile_Name']
        add_object(self.project, 'ds', name, self.dataset['measurement_signature'],
                   [[12, 25], [19, 25], [19, 30], [12, 30]])
        self.refresh()
        records = self.measure()
        self.assertEqual(len(records), 4)
        self.assertTrue(all(row['status'] == 'ok' for row in records))
        added, = [row for row in records if row['manual_added_px']]
        self.assertEqual(added['manual_added_px'], added['area_px2'])
        self.assertIn('manual_added_sha256', added['provenance'])
        self.assertEqual(added['intensity_sum'], int(self.original[25:30, 12:19].sum()))

    def test_failure_reasons_are_localized(self):
        for key in inputs._TEXT:
            self.assertEqual(tr(key, 'en'), key)
            for language in ('ru', 'he'):
                self.assertNotEqual(tr(key, language), key)


if __name__ == '__main__':
    unittest.main()
