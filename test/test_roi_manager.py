"""Exercise both entry points and a complete two-channel ROI measurement session."""
import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from src.desktop import roi_manager as ui, roi_sets as sets, service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets, configure_font
from src.desktop.source_viewer import SourceViewer
from src.desktop.widgets import image_pool
from src.imagej_roi import read_rois, write_rois
from test.test_mask_measurement_flow import measured_project


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.addCleanup(self.app.setFont, self.app.font())
        configure_font()
        self.addCleanup(set_language, get_language())
        set_language('ru')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        data = np.arange(2*60*80, dtype=np.uint16).reshape(2, 60, 80)
        file = self.root/'two.ome.tif'
        tifffile.imwrite(file, data, photometric='minisblack', ome=True,
                         metadata=dict(axes='CYX', PhysicalSizeX=.2, PhysicalSizeY=.3))
        self.project = Project.create(self.root/'input'/'project.json')
        self.path = Path(service.add_sources(self.project, [file])[0]['path'])
        self.image = sets.open_image(self.project, self.path, 0, 0)
        self.errors = []
        catch = patch.object(ui, '_error', side_effect=lambda _, exc: self.errors.append(exc))
        catch.start()
        self.addCleanup(catch.stop)
        self.addCleanup(self.check_errors)

    def check_errors(self):
        if self.errors:
            raise self.errors[0]

    def manager(self):
        dialog = ui.RegionManager(None, self.project, self.path, 0, self.image)
        dialog.resize(1090, 700)
        dialog.show()
        self.app.processEvents()
        self.addCleanup(self._close, dialog)
        return dialog

    def _close(self, dialog):
        dialog.dirty = False
        dialog.close()
        dialog.deleteLater()
        image_pool().waitForDone(5000)
        self.app.processEvents()

    def test_measure_calibrate_save_reload_then_export_both_channels(self):
        d = self.manager()
        for kind, points in [('point', [[2, 1]]), ('rectangle', [[1, 1], [4, 3]]), ('line', [[0, 0], [6, 8]])]:
            d.canvas.created.emit(dict(kind=kind, points=points))
        self.assertTrue(d.calibrate.isEnabled())
        with patch.object(QtWidgets.QInputDialog, 'getDouble', return_value=(5.0, True)), \
                patch.object(ui, '_ask', return_value=True):
            d.calibrate.click()
        self.assertEqual(d.scale['pixel_um'], .5)
        d.width_box.setValue(3)
        d.select_all.click()
        d.channels.item(1).setCheckState(QtCore.Qt.CheckState.Checked)
        with patch.object(ui, '_ask', return_value=False) as confirm:
            d.measure_button.click()
            self.assertIsNone(d.report)
            confirm.assert_called_once()
        with patch.object(ui, '_ask', return_value=True):
            d.measure_button.click()
        self.check_errors()
        doc, rows, samples = d.report
        self.assertEqual((len(rows), len(samples)), (6, 22))
        self.assertEqual(d.results.table.model().rowCount(), 6)
        self.assertEqual([r['intensity_mean'] for r in rows[:2]], [82., 4882.])
        self.assertEqual(rows[3]['area_um2'], 1.5)
        self.assertEqual(rows[4]['length_um'], 5.)
        self.assertEqual(len({r['roi_id'] for r in rows}), 3)
        d.results.table.selectRow(4)
        self.app.processEvents()
        self.assertTrue(d.results.plot.isVisible())
        with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            d.results.export_button.click()
        self.check_errors()
        folder = self.root/'RegionMeasurements_001'
        for file, expected in [('profiles.csv', 22), ('measurements.csv', 6)]:
            with (folder/file).open(encoding='utf-8-sig') as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), expected)
        self.assertEqual(json.loads((folder/'manifest.json').read_text(encoding='utf8'))['snapshot'], doc)
        d.save_button.click()
        self.check_errors()
        self.assertFalse(d.dirty)
        d.reset_scale.click()
        d.remove_button.click()
        self.assertEqual(len(d.rois), 0)
        with patch.object(ui, '_ask', return_value=True), patch.object(
                QtWidgets.QInputDialog, 'getItem', side_effect=lambda *args: (args[3][0], True)):
            d.version_button.click()
        self.check_errors()
        self.assertEqual(len(d.rois), 3)
        self.assertEqual(d._settings(), doc['settings'])
        self.assertFalse(d.dirty)
        self.assertIsNone(d.report)
        d.preview.setCurrentIndex(1)
        self.assertEqual(d.channel, 1)
        self.assertEqual([r['creation_channel'] for r in d.rois], [0]*3)

    def test_confirm_import_geometry_boolean_and_imagej_export(self):
        d = self.manager()
        file = self.root/'test.zip'
        values = [dict(kind='rectangle', points=[[x, 1], [x+5, 6]], name='A'+str(x)) for x in (1, 4)]
        self.assertEqual(write_rois(file, values), [])
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(file), '')), \
                patch.object(ui, '_ask', side_effect=[False, True]):
            d._import()
            self.assertEqual(d.rois, [])
            d._import()
        self.check_errors()
        self.assertEqual(len(d._selection()), 2)
        dest = self.root/'out.zip'
        with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(dest), '')):
            d.exchange.click()
        self.assertEqual(read_rois(dest), read_rois(file))
        d.union.click()
        self.assertEqual(d.rois[-1]['mask'].sum(), 40)
        d._fill(d.rois[:2])
        d.intersection.click()
        self.assertEqual(d.rois[-1]['mask'].sum(), 10)
        d.save_button.click()
        self.check_errors()
        self.assertFalse(d.dirty)

    def test_localization_and_compact_width(self):
        for language, label in [('ru', 'Измерить'), ('en', 'Measure'), ('he', 'מדידה')]:
            set_language(language)
            d = self.manager()
            d.resize(992, 660)
            self.app.processEvents()
            self.assertEqual(d.measure_button.text(), label)
            self.assertLessEqual(d.minimumSizeHint().width(), 992)
            self.assertGreater(d.canvas.width(), 480)
            self.assertFalse(d.measure_button.isEnabled())
            self.assertFalse(d.tabs.isTabEnabled(1))
            d.hide()

    def test_source_viewer_passes_the_active_plane_only_for_an_original(self):
        host = QtWidgets.QWidget()
        host.project = self.project
        viewer = SourceViewer(host, self.path, 1, 0)
        viewer.show()
        image_pool().waitForDone(10000)
        self.app.processEvents()
        self.assertTrue(viewer.regions_button.isVisible())
        with patch.object(ui, 'open_regions') as call:
            viewer.regions_button.click()
            self.assertEqual(call.call_args.kwargs['channel'], 1)
            self.assertEqual(call.call_args.kwargs['plane'], 0)
            self.assertEqual(call.call_args.kwargs['path'], self.path)
            digest = call.call_args.kwargs['frame_sha256']
        self.assertTrue(digest)
        dialog = ui.RegionManager(None, self.project, self.path, 1,
                                  sets.open_image(self.project, self.path, 1, 0), frame_sha256=digest)
        self.addCleanup(self._close, dialog)
        dialog.preview.setCurrentIndex(0)
        self.assertIsNone(dialog.frame_sha256)
        dialog.preview.setCurrentIndex(1)
        self.assertEqual(dialog.frame_sha256, digest)
        viewer.close()
        other = SourceViewer(host, self.root/'two.ome.tif', 0, 0)
        self.assertTrue(other.regions_button.isHidden())
        other.close()
        image_pool().waitForDone(10000)
        self.app.processEvents()

    def test_object_button_uses_shared_selection(self):
        from src.desktop.main_window import MainWindow
        from src.desktop.object_workspace import FEATURES, OBJECTS
        root = self.root/'objects'
        project, _ = measured_project(root)
        prefs = QtCore.QSettings(str(root/'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        host = MainWindow(project, language='ru', preferences=prefs)
        try:
            host.show()
            host.objects_page.masks.select_mode('auto')
            host.sidebar.setCurrentRow(OBJECTS)
            for _ in range(5):
                image_pool().waitForDone(5000)
                self.app.processEvents()
            host.segmentation_review.select_ids([1, 2])
            host.object_modes.setCurrentIndex(FEATURES)
            with patch.object(ui, 'open_regions') as call:
                host.objects_page.features.regions_button.click()
                self.assertEqual([i for _, i in call.call_args.kwargs['keys']], [1, 2])
        finally:
            host.close()
            image_pool().waitForDone(5000)
            self.app.processEvents()
            host.deleteLater()

    def test_registered_masks_to_reopened_set_and_native_measurements(self):
        from test.test_roi_masks import SelectedMaskRoiTests
        from src.desktop.mask_measurement_inputs import selected_mask_rois
        fixture = SelectedMaskRoiTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        path, c, p, masks = selected_mask_rois(fixture.project, fixture.dataset, fixture.keys)
        image = sets.open_image(fixture.project, path, c, p, with_display=True)
        d = ui.RegionManager(None, fixture.project, path, c, image, masks)
        self.addCleanup(self._close, d)
        d.show()
        self.app.processEvents()
        d.save_button.click()
        self.check_errors()
        project = Project.load(fixture.project.path)
        ref = sets.versions(project, path, p)[0]
        snapshot = sets.load_set(project, path, image[0], ref)
        rendered = np.zeros_like(fixture.foreground)
        for roi in snapshot['rois']:
            x, y = roi['origin']
            h, w = roi['mask'].shape
            rendered[y:y+h, x:x+w] |= roi['mask']
        np.testing.assert_array_equal(rendered, fixture.foreground)
        d.measure_button.click()
        self.check_errors()
        self.assertEqual(sum(r['area_px2'] for r in d.report[1]), int(rendered.sum()))
        d.list.clearSelection()
        self.assertIsNone(d.report)
        self.assertFalse(d.results.export_button.isEnabled())
