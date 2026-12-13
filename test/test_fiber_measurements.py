"""Reproducible end-to-end fiber measurements on original uint16 acquisition planes."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled, PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import fiber_measurements as fibers, roi_sets, service
from src.desktop.mask_measurement_inputs import selected_mask_rois
from src.desktop.project import Project
from src.fiber_orientation import gradient_distribution


class FiberFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        options = PipelineSettings(target_size=192, overview_size=100, min_sub_object_area=1,
                                   channel=1, plane=2, pixel_size_um=.5)
        self.project = Project.create(self.root/'project.json', settings=options.to_dict())
        stack = np.zeros((3, 2, 112, 176), np.uint16)
        self.original = stack[2, 1]
        self.original[:] = 137
        self.original[:, 1:5] = 65535  # An orthogonal structure outside the fiber crop.
        self.original[54:61, 64:115] = 60611
        path = self.root/'stack.ome.tif'
        tifffile.imwrite(path, stack, ome=True, photometric='minisblack',
                         metadata=dict(axes='ZCYX', PhysicalSizeX=.5, PhysicalSizeY=.5))
        source = service.add_sources(self.project, [path])[0]
        self.path = Path(source['path'])
        stat = self.path.stat()
        run = dict(settings=options.to_dict(), source=dict(size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns),
                   source_image=dict(dtype='uint16', axes='ZCYX'))
        processed = np.zeros_like(self.original, np.uint8)
        processed[54:61, 64:115] = 201
        base = self.root/'tiles'
        SmartSlicer(settings=options).slice(processed, self.original, np.zeros_like(processed),
                                            'sample', base, run_info=run)
        self.dataset = dict(id='ds', name='sample', path=str(base), source_id=source['id'],
                            source_path=str(self.path), settings=options.to_dict(),
                            labels_dir=None, results_current=False)
        self.project.datasets.append(self.dataset)
        self.project.save()
        service.extract(self.project, 'ds', labels_mode='auto')
        row, = service.read_results(self.dataset)[1]
        self.key = row['Tile_Name'], int(row['Object_ID'])
        self.data = fibers.prepare_fiber(self.project, 'ds', self.key)
        x, y = self.data.origin
        self.points = [[64-x, 57-y], [114-x, 57-y]]


class FiberMeasurementTests(FiberFixture):
    def test_native_crop_graph_and_preview(self):
        data = self.data
        self.assertEqual((data.info['channel'], data.info['plane']), (1, 2))
        self.assertEqual((data.method, data.reason), ('suggested', ''))
        self.assertEqual(data.graph['endpoints'], 2)
        self.assertEqual(data.info['calibration'], 'measurement')
        self.assertEqual(data.scales, [.5, .5])
        self.assertTrue(data.info['manual_map_known'])
        self.assertFalse(data.manual.any() or data.clipped.any())
        self.assertEqual(data.mask.sum(), 7*51)
        x, y = data.origin
        h, w = data.mask.shape
        self.assertGreater(min(x, y), 0)
        np.testing.assert_array_equal(data.image, self.original[y:y+h, x:x+w])
        result = fibers.evaluate(data, data.candidate, data.method, 2, 8)
        self.assertAlmostEqual(result['summary']['median_px'], 7.)
        self.assertAlmostEqual(result['summary']['delta_suggested_length_px'], 0.)
        self.assertGreater(result['summary']['accepted'], 0)
        self.assertTrue(all(r['gradient_plane'] is None for r in result['orientation']))
        fibers.require_current(self.project, data)

    def test_manual_axis_native_strip_and_whole_plane_comparison(self):
        before = self.path.read_bytes()
        hist = fibers.whole_plane(self.data)
        np.testing.assert_allclose(hist, gradient_distribution(self.original))
        self.assertNotEqual(hist, gradient_distribution(self.data.image))
        result = fibers.evaluate(self.data, self.points, 'manual', step=2, radius=8, whole=hist)
        summary = result['summary']
        self.assertEqual((summary['accepted'], summary['total']), (26, 26))
        self.assertEqual((summary['length_px'], summary['chord_px'], summary['length_um']), (50, 50, 25))
        self.assertEqual((summary['median_px'], summary['median_um'], summary['iqr_px']), (7, 3.5, 0))
        self.assertEqual(summary['tortuosity_px'], 1.)
        self.assertAlmostEqual(summary['delta_suggested_length_um'], 25 - summary['suggested_length_um'])
        self.assertEqual(result['sections'][0]['edt_px'], 2.)
        self.assertEqual(result['sections'][12]['edt_px'], 8.)
        self.assertEqual(result['strip'].shape, (17, 26))
        np.testing.assert_array_equal(result['strip'][8], np.full(26, 60611))
        np.testing.assert_array_equal(result['strip'][0], np.full(26, 137))
        rows = result['orientation']
        self.assertEqual(rows[0]['axis_px'], 1.)
        np.testing.assert_allclose([r['gradient_plane'] for r in rows], hist)
        np.testing.assert_allclose([r['gradient_crop'] for r in rows], gradient_distribution(self.data.image))
        self.assertEqual(self.path.read_bytes(), before)

    def test_external_references_do_not_change_measurement(self):
        result = fibers.evaluate(self.data, self.points, 'manual', 2, 8)
        summary = result['summary']
        before = dict(summary)
        self.assertEqual(fibers.comparison(summary, 'um', 24, 4),
                         dict(reference_length_um=24, delta_length_um=1.,
                              reference_median_um=4, delta_median_um=-.5))
        self.assertEqual(fibers.comparison(summary, 'px', 0, 0), {})
        self.assertIsNone(fibers.comparison({}, 'px', 12, 0)['delta_length_px'])
        for args in (('px', -1, 0), ('um', 0, float('nan')), ('mm', 1, 2)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                fibers.comparison(summary, *args)
        self.assertEqual(summary, before)

    def stored(self, *, legacy=False):
        path, channel, plane, rois = selected_mask_rois(self.project, self.dataset, [self.key])
        grid, meta, _ = roi_sets.open_image(self.project, path, channel, plane)
        roi, = rois
        if legacy:
            # A v1 ROI can predate the addition of clipping and correction rasters.
            roi.pop('clipped')
            roi.pop('manual_added')
            for key in ('clipping_reasons', 'manual_class', 'manual_class_id', 'manually_corrected'):
                roi['reference'].pop(key, None)
        mask = roi_sets.region(grid, channel, roi, 'Fiber')
        line = roi_sets.region(grid, channel, dict(kind='line', points=[[64, 57], [114, 57]]), 'Axis')
        settings = dict(width=1, channels=[channel], interpolation='bilinear',
                        scale=roi_sets.scale_from_line(line, 20))
        ref = roi_sets.save_set(self.project, path, grid, meta, 'Test', [mask, line], settings)
        return roi_sets.load_set(Project.load(self.project.path), path, grid, ref)

    def test_saved_roi_local_coordinates_and_scale_including_old_sets(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                doc = self.stored(legacy=legacy)
                mask, line = doc['rois']
                data = fibers.prepare_fiber(self.project, 'ds', self.key, stored=mask,
                                             line=line, scale=doc['settings']['scale'])
                self.assertEqual(data.method, 'roi')
                self.assertEqual(data.candidate, self.points)
                self.assertEqual(data.info['line_id'], line['id'])
                self.assertEqual(data.info['roi_id'], mask['id'])
                self.assertEqual(data.info['calibration'], 'line')
                self.assertEqual(data.scales, [.4, .4])
                # Re-read the current evidence for legacy sets, without changing the saved snapshot.
                self.assertTrue(data.info['manual_map_known'] and data.info['clipped_map_known'])
                self.assertEqual('clipped' in mask, not legacy)
                preview = fibers.evaluate(data, data.candidate, data.method, 2, 8)
                self.assertEqual(preview['summary']['length_um'], 20.)
                self.assertAlmostEqual(preview['summary']['median_um'], 2.8)
                self.assertEqual(self.data.scales, [.5, .5])

    def test_older_measurement_and_wrong_line_channel_cannot_be_reused(self):
        mask, line = self.stored()['rois']
        with self.assertRaises(ValueError):
            fibers.prepare_fiber(self.project, 'ds', self.key, stored=mask, line=dict(line, creation_channel=0))
        with self.assertRaises(ValueError):
            fibers.prepare_fiber(self.project, 'ds', self.key, line=line)
        for bad in (dict(mask, origin=[1, 1]), dict(mask, mask=~mask['mask']),
                    dict(mask, reference=dict(mask['reference'], measurement_signature='old'))):
            with self.assertRaises(ValueError):
                fibers.prepare_fiber(self.project, 'ds', self.key, stored=bad)
        from src.desktop.object_corrections import correct_objects
        correct_objects(self.project, 'ds', self.key[0], [self.key[1]], self.dataset['measurement_signature'],
                        [dict(tool='paint', points=[[114, 57], [119, 57]], width=1)])
        with self.assertRaises(ValueError):
            fibers.require_current(self.project, self.data)
        with self.assertRaises(ValueError):
            fibers.prepare_fiber(self.project, 'ds', self.key, stored=mask)

    def test_changed_class_prevents_automatic_single_axis_measurement(self):
        service.assign_object_class(self.project, 'ds', *self.key, 'self_crossed_tube')
        with self.assertRaises(ValueError):
            fibers.require_current(self.project, self.data)
        data = fibers.prepare_fiber(self.project, 'ds', self.key)
        self.assertEqual((data.method, data.reason), ('manual', 'review_class'))
        self.assertFalse(data.candidate or data.comparison)
        self.assertEqual(data.graph['endpoints'], 2)
        with self.assertRaises(ValueError):
            fibers.evaluate(data, self.data.candidate, 'suggested', 2, 8)

    def test_invalid_axis_provenance_and_outside_path(self):
        modified = [list(point) for point in self.data.candidate]
        modified[0][0] += .1
        for method, points in (('suggested', modified), ('trace', self.points), ('roi', self.points),
                               ('manual', [[0, 0], self.points[-1]])):
            with self.subTest(method=method), self.assertRaises(ValueError):
                fibers.evaluate(self.data, points, method, 2, 8)

    def test_cancellation_and_changed_tiff_abort_each_operation(self):
        actions = (lambda cancel: fibers.prepare_fiber(self.project, 'ds', self.key, cancelled=cancel),
                   lambda cancel: fibers.evaluate(self.data, self.points, 'manual', 2, 8, cancelled=cancel),
                   lambda cancel: fibers.whole_plane(self.data, cancelled=cancel))
        for action in actions:
            with self.assertRaises(PipelineCancelled):
                action(lambda: True)
        self.path.write_bytes(self.path.read_bytes() + b'new revision')
        for action in actions:
            with self.assertRaises(ValueError):
                action(None)


if __name__ == '__main__':
    unittest.main()
