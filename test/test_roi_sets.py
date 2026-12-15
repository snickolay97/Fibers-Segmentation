"""Portable and immutable ROI snapshots on a synthetic two-channel OME stack."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled
from src.default_settings import ROI_DEFAULTS_VERSION
from src.desktop import roi_sets, service
from src.desktop.project import Project
from src.desktop.roi_channels import measure_rois


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RoiSetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = Project.create(self.root/'p'/'project.json')
        self.external = self.root/'test.ome.tif'
        self.stack = np.arange(2*2*8*11, dtype=np.uint16).reshape(2, 2, 8, 11)
        tifffile.imwrite(self.external, self.stack, photometric='minisblack', ome=True,
                         metadata=dict(axes='ZCYX', PhysicalSizeX=0.4, PhysicalSizeY=0.5))
        self.source = service.add_sources(self.project, [self.external])[0]
        self.path = Path(self.source['path'])
        self.grid, self.meta, self.preview = roi_sets.open_image(self.project, self.path, 1, 1)
        self.line = roi_sets.region(self.grid, 1, dict(kind='line', points=[[0, 0], [3, 4]]), 'Длина')
        ref = dict(source_id=self.source['id'], source_sha256=digest(self.path), plane=1, channel=1,
                   tile_name='Tile_007', object_id=3, measurement_signature='abc')
        data = dict(kind='mask', points=[], origin=[2, 3], reference=ref, source_sha256=ref['source_sha256'],
                    mask=np.array([[1, 0, 1], [0, 1, 0], [0, 0, 1]], dtype=bool))
        self.mask = roi_sets.region(self.grid, 1, data, 'תא')
        self.mask.update(group='Группа 1', visible=False, color='#1040FA')
        self.rois = [self.line, self.mask]
        self.settings = dict(channels=[0, 1], width=1, interpolation='bilinear',
                             scale=roi_sets.scale_from_line(self.line, 2.5))

    def save(self, **kwargs):
        return roi_sets.save_set(self.project, self.path, self.grid, self.meta,
                                 'Области', self.rois, self.settings, **kwargs)

    def snapshot(self):
        return roi_sets.document(self.grid, self.meta, 'Области', self.rois, self.settings)

    def test_roi_export_cannot_publish_in_a_different_project(self):
        other = Project.create(self.root / 'other' / 'project.json')
        with self.assertRaises(ValueError):
            roi_sets.export_csv(Path(other.workspace), self.snapshot(), [], [])
        self.assertFalse(list(Path(other.workspace).glob('RegionMeasurements_*')))

    def test_two_versions_reopen_copy_and_move_project(self):
        first = self.save()
        self.line['name'] = 'Новая линия'
        second = self.save()
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['path'], second['path'])
        self.assertEqual(roi_sets.versions(self.project, self.path, 0), [])
        original = Path(self.project.workspace)
        copy = self.root/'copy'
        shutil.copytree(original, copy)
        moved = self.root/'moved'
        for folder in (original, copy, moved):
            if folder == moved:
                copy.rename(moved)
            project = Project.load(folder/'project.json')
            path = Path(project.sources[0]['path'])
            self.assertIn(folder, path.resolve().parents)
            grid, _, _ = roi_sets.open_image(project, path, 0, 1)
            self.assertEqual(roi_sets.versions(project, path, 1), [first, second])
            for ref, label in ((first, 'Длина'), (second, 'Новая линия')):
                self.assertFalse(Path(ref['path']).is_absolute())
                self.assertEqual(digest(folder/ref['path']), ref['sha256'])
                doc = roi_sets.load_set(project, path, grid, ref)
                self.assertEqual(doc['defaults_version'], ROI_DEFAULTS_VERSION)
                self.assertEqual(doc['settings'], self.settings)
                line, mask = doc['rois']
                self.assertEqual(line, dict(self.line, name=label))
                bits = mask.pop('mask')
                self.assertEqual(bits.dtype, np.bool_)
                np.testing.assert_array_equal(bits, self.mask['mask'])
                self.assertEqual(mask, {k: v for k, v in self.mask.items() if k != 'mask'})
            if folder == copy:
                project.save()

    def test_parametric_and_vertex_geometries_survive_reopening(self):
        shapes = dict(point=[[3.5, 2]], rectangle=[[1, 1], [7, 8]], oval=[[0.5, 1], [9, 6.5]],
                      polygon=[[0, 0], [0, 4], [3, 2]], polyline=[[0, 0], [2, 4], [3, 1]])
        self.rois = [roi_sets.region(self.grid, 0, dict(kind=k, points=p), k) for k, p in shapes.items()]
        self.settings['scale'] = None
        ref = self.save()
        doc = roi_sets.load_set(self.project, self.path, self.grid, ref)
        self.assertEqual(doc['rois'], self.rois)
        self.assertEqual(roi_sets.scales(doc['metadata'], doc['settings']['scale']), (.4, .5))

    def test_metadata_and_line_calibration(self):
        self.assertEqual(self.grid['source_sha256'], digest(self.external))
        self.assertEqual(self.preview.dtype, np.uint8)
        self.assertEqual(self.preview.shape, (8, 11))
        self.assertEqual(roi_sets.scales(self.meta, None), (.4, .5))
        self.assertIsNone(roi_sets.scales({}, None))
        scale = self.settings['scale']
        self.assertEqual(roi_sets.scales(self.meta, scale), (.5, .5))
        with self.assertRaises(ValueError):
            roi_sets.scales(self.meta, dict(scale, pixel_um=.8))
        for length in (0, -1, True, float('nan'), float('inf')):
            with self.subTest(length=length), self.assertRaises(ValueError):
                roi_sets.scale_from_line(self.line, length)
        with self.assertRaises(ValueError):
            roi_sets.scale_from_line(dict(self.line, points=[[2, 2], [2, 2]]), 1)

    def test_channel_depth_time_and_legacy_positions(self):
        point = dict(kind='point', points=[[2, 3]])
        free = dict(c=0, z=0, t=0, legacy=0)
        self.assertEqual(self.line['position'], dict(free, c=2, z=2))
        for axis, expected in [('T', dict(free, t=2, c=2)), ('I', dict(free, legacy=4))]:
            roi = roi_sets.region(dict(self.grid, plane_axis=axis), 1, point, 'Point')
            self.assertEqual(roi['position'], expected)
        for pos, channel in [(free, 1), (dict(free, legacy=3), 0), (dict(free, c=1, z=2), 0)]:
            roi = roi_sets.region(self.grid, 1, dict(point, position=pos), 'Point')
            self.assertEqual(roi['position'], pos)
            self.assertEqual(roi['creation_channel'], channel)
        for pos in (dict(c=3), dict(z=1), dict(t=2), dict(legacy=2), dict(c=1, legacy=3), dict(c=True)):
            with self.subTest(position=pos), self.assertRaises(ValueError):
                roi_sets.region(self.grid, 1, dict(point, position=dict(free, **pos)), 'Invalid')

    def test_mask_must_match_source_grid_and_origin(self):
        for invalid in (dict(source_sha256='0'*64), dict(origin=[9, 7]),
                        dict(mask=np.zeros_like(self.mask['mask']))):
            with self.subTest(data=invalid), self.assertRaises(ValueError):
                roi_sets.region(self.grid, 1, dict(self.mask, **invalid), 'Mask')
        for invalid in (dict(plane=0), dict(channel=0), dict(source_id='other'), dict(source_sha256='0'*64)):
            with self.subTest(ref=invalid), self.assertRaises(ValueError):
                roi_sets.region(self.grid, 1, dict(self.mask, reference=dict(self.mask['reference'], **invalid)), 'Mask')

    def test_invalid_settings_and_duplicate_identity(self):
        for opts in (dict(width=2), dict(channels=[]), dict(channels=[1, 1]), dict(channels=[2]),
                     dict(interpolation='invalid')):
            with self.subTest(options=opts), self.assertRaises(ValueError):
                roi_sets.document(self.grid, self.meta, 'Set', self.rois, dict(self.settings, **opts))
        self.rois.append(self.line)
        with self.assertRaises(ValueError):
            self.save()

    def test_reject_external_changed_or_different_source(self):
        ref = self.save()
        with self.assertRaises(ValueError):
            roi_sets.open_image(self.project, self.external, 1, 1)
        other = self.root/'other.tif'
        shutil.copyfile(self.external, other)
        registered = service.add_sources(self.project, [other])[0]
        with self.assertRaises(ValueError):
            roi_sets.load_set(self.project, registered['path'], self.grid, ref)
        with self.assertRaises(ValueError):
            roi_sets.load_set(self.project, self.path, dict(self.grid, plane=0), ref)
        self.path.write_bytes(self.path.read_bytes() + b'changed')
        with self.assertRaises(ValueError):
            self.save()
        with self.assertRaises(ValueError):
            roi_sets.load_set(self.project, self.path, self.grid, ref)
        self.assertEqual(roi_sets.versions(self.project, self.path, 1), [ref])

    def test_reject_unregistered_traversal_corruption_and_truncated_mask(self):
        ref = self.save()
        path = Path(self.project.workspace)/ref['path']
        unsafe = dict(ref, path='../test.ome.tif')
        self.source['roi_sets'].append(unsafe)
        for wrong in (unsafe, dict(ref, id='unregistered')):
            with self.assertRaises(ValueError):
                roi_sets.load_set(self.project, self.path, self.grid, wrong)
        data = json.loads(path.read_bytes())
        data['rois'][0]['name'] = 'Changed'
        path.write_text(json.dumps(data), encoding='utf8')
        with self.assertRaises(ValueError):
            roi_sets.load_set(self.project, self.path, self.grid, ref)
        data['rois'][1]['bits'] = 'AA=='
        path.write_text(json.dumps(data), encoding='utf8')
        ref['sha256'] = digest(path)
        with self.assertRaises(ValueError):
            roi_sets.load_set(self.project, self.path, self.grid, ref)

    def test_legacy_overlay_pixel_centers_and_frame_identity(self):
        path = self.root/'old.json'
        frame = self.root/'frame.tif'
        tifffile.imwrite(frame, self.stack[0, 0])
        src = Path(service.add_sources(self.project, [frame])[0]['path'])
        grid, _, _ = roi_sets.open_image(self.project, src, 0, 0)
        stat = src.stat()
        points = [[.5, .5], [3.5, 4.5]]
        data = dict(format='solodata_measurement_contour', version=1, coordinate_space='image_pixels',
                    image_size=[11, 8], closed=False, points=points,
                    image=dict(path=str(src.resolve()), size=stat.st_size, mtime_ns=stat.st_mtime_ns))
        path.write_text(json.dumps(data), encoding='utf8')
        self.assertEqual(roi_sets.legacy_contour(path, src, grid)['points'], self.line['points'])
        with self.assertRaises(ValueError):
            roi_sets.legacy_contour(path, frame, grid)
        closed = points + [[4., 4.]]
        checksum = digest(src)
        data.update(closed=True, points=closed, image=dict(frame_sha256=checksum))
        path.write_text(json.dumps(data), encoding='utf8')
        self.assertEqual(roi_sets.legacy_contour(path, src, grid, checksum)['points'], closed)
        with self.assertRaises(ValueError):
            roi_sets.legacy_contour(path, src, grid, '0'*64)

    def test_cancel_and_failed_project_save_leave_no_active_reference(self):
        initial = Path(self.project.path).read_bytes()
        history = list(self.project.history)
        with self.assertRaises(PipelineCancelled):
            roi_sets.open_image(self.project, self.path, 1, 1, cancelled=lambda: True)
        with self.assertRaises(PipelineCancelled):
            self.save(cancelled=lambda: True)
        self.assertFalse(list(Path(self.project.workspace).rglob('set.json')))
        with patch.object(self.project, 'save', side_effect=OSError), self.assertRaises(OSError):
            self.save()
        self.assertEqual(self.project.history, history)
        self.assertEqual(roi_sets.versions(self.project, self.path, 1), [])
        self.assertEqual(Path(self.project.path).read_bytes(), initial)

    def test_csv_profiles_and_manifest_snapshot(self):
        self.line['name'] = '  =1+1'
        self.mask['visible'] = True
        point = roi_sets.region(self.grid, 0, dict(kind='point', points=[[4, 5]]), 'Point')
        self.rois.append(point)
        rows, profiles = measure_rois(self.path, 1, self.rois, self.settings['channels'],
                                      source_sha256=self.grid['source_sha256'], alignment_confirmed=True,
                                      pixel_size_xy_um=roi_sets.scales(self.meta, self.settings['scale']))
        doc = self.snapshot()
        expected = json.loads(json.dumps(doc))
        self.settings['channels'].pop()
        self.mask['mask'][:] = False
        self.line['points'][1][0] = 8
        with self.assertRaises(PipelineCancelled):
            roi_sets.export_csv(self.root, doc, rows, profiles, cancelled=lambda: True)
        self.assertFalse(list(self.root.glob('RegionMeasurements*')))
        target = roi_sets.export_csv(self.root, doc, rows, profiles)
        manifest = json.loads((target/'manifest.json').read_bytes())
        self.assertEqual(manifest['snapshot'], expected)
        self.assertEqual(manifest['files'], {name: digest(target/name) for name in ('measurements.csv', 'profiles.csv')})
        for key in ('methods', 'profile', 'runtime'):
            self.assertTrue(manifest[key])
        for name, values in (('measurements.csv', rows), ('profiles.csv', profiles)):
            with (target/name).open(encoding='utf-8-sig', newline='') as stream:
                records = list(csv.DictReader(stream))
            self.assertEqual(len(records), len(values))
            self.assertEqual(records[0]['name'], "'  =1+1")
            self.assertEqual(values[0]['name'], '  =1+1')
            self.assertEqual(records[-1]['roi_id'], values[-1]['roi_id'])
            if name == 'measurements.csv':
                self.assertEqual([(r['roi_id'], int(r['channel'])) for r in records],
                                 [(roi['id'], c) for roi in self.rois for c in (0, 1)])
                self.assertEqual(float(records[-1]['intensity_mean']), self.stack[1, 1, 5, 4])
                self.assertEqual(float(records[2]['area_um2']), 1.)
            else:
                self.assertEqual(float(records[-1]['distance_um']), 2.5)
        another = roi_sets.export_csv(self.root, doc, rows, [])
        self.assertNotEqual(another, target)
        self.assertFalse((another/'profiles.csv').exists())
        self.assertEqual(digest(self.path), digest(self.external))


if __name__ == '__main__':
    unittest.main()
