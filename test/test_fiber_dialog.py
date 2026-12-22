"""An explicit researcher decision is the boundary between preview and publication."""
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from src.desktop import fiber_dialog as ui, roi_manager, roi_sets
from src.desktop.i18n import get_language, set_language
from src.desktop.mask_measurement_inputs import selected_mask_rois
from src.desktop.object_workspace import FeaturePanel, ObjectWorkspace
from src.desktop.qt import QtCore, QtWidgets as Q, configure_font
from test.test_fiber_measurements import FiberFixture


class FiberDialogTests(FiberFixture):
    def setUp(self):
        super().setUp()
        self.app = Q.QApplication.instance() or Q.QApplication([])
        self.addCleanup(self.app.setFont, self.app.font())
        configure_font()
        self.addCleanup(set_language, get_language())
        set_language('ru')
        errors = patch.object(ui, '_error')
        self.error = errors.start()
        self.addCleanup(errors.stop)
        self.dialog = ui.FiberDialog(None, self.project, self.data)
        self.addCleanup(self.dialog.deleteLater)

    def test_manual_sections_do_not_hide_length(self):
        d = self.dialog
        d.data.manual = d.data.mask.copy()
        d.calculate.click()
        self.assertEqual(d.result['summary']['accepted'], 0)
        self.assertIn('Длина рассчитана по оси', d.rejected.text())
        self.assertIn('µm', d.length.text())
        d.step.setValue(3)
        self.assertNotIn('µm', d.length.text())

    def test_object_dimensions_and_fiber_steps(self):
        from src.desktop import help_tour
        d = self.dialog
        d.show()
        self.app.processEvents()
        d.steps.click()
        tour = d.findChild(help_tour._Tour)
        self.assertIsNotNone(tour)
        for i in range(len(tour.keys)):
            tour.step(i)
            self.assertTrue(tour.highlight.isVisible())
        tour.reject()
        self.assertIsNone(d.result)
        panel = FeaturePanel()
        self.addCleanup(panel.deleteLater)
        def refresh():
            panel.request_dimensions(self.project, 'ds', self.key)
            panel.delay.stop()
            panel.start_dimensions()
            self.assertTrue(QtCore.QThreadPool.globalInstance().waitForDone(10000))
            self.app.processEvents()
            return panel.length.text()
        self.assertIn('µm', refresh())
        self.assertIn('3.5 µm', panel.width_label.text())
        self.assertIn('7 px', panel.width_label.text())
        self.assertIn('AR волокна', panel.width_label.text())
        self.assertIn('Средняя ширина', panel.width_label.text())
        d.calculate.click()
        self.assertIn('µm', d.length.text())
        self.assertIn('px', d.length.text())
        with patch.object(ui, '_ask', return_value=True):
            d.save_button.click()
        d.graph_button.click()
        self.assertIn('Подтверждённая ось', refresh())
        self.assertIn('3.5 µm', panel.width_label.text())
        panel.request_dimensions(self.project, 'ds', self.key)
        panel.delay.stop()
        panel.start_dimensions()
        panel.set_row(None)
        self.assertTrue(QtCore.QThreadPool.globalInstance().waitForDone(10000))
        self.app.processEvents()
        self.assertFalse(panel.length.text())
        self.assertFalse(panel.width_label.text())
        d.hide()

    def test_preview_decision_reference_and_export(self):
        d = self.dialog
        self.assertFalse(d.save_button.isEnabled() or d.export_button.isEnabled())
        d.whole.setChecked(True)
        d.calculate.click()
        self.error.assert_not_called()
        self.assertIn('26 / 26', d.summary.text())
        self.assertIn('AR волокна', d.summary.text())
        self.assertEqual(d.angles.table.rowCount(), 36)
        self.assertTrue(any(x['gradient_plane'] for x in d.result['orientation']))
        self.assertEqual(d.graph.table.rowCount(), 1)
        d.profile._choose(4, d.radius.value()+1)
        self.assertEqual(d.canvas._marker[0], 4)
        d.profile.microns.click()
        self.assertIn('3.5', d.summary.text())
        d.compare.units.setCurrentIndex(1)
        d.compare.width.setValue(4)
        self.assertIn('Δ -0.5', d.compare.diff.text())
        with patch.object(ui, '_ask', return_value=False):
            d.save_button.click()
        self.assertNotIn('fiber_measurements', self.dataset)
        with patch.object(ui, '_ask', return_value=True):
            d.save_button.click()
        self.error.assert_not_called()
        self.assertTrue(d.export_button.isEnabled())
        version = d.version
        self.assertTrue(version['axis_confirmed'])
        d.compare.units.setCurrentIndex(0)
        self.assertEqual(d.compare.width.value(), 0)
        self.assertFalse(d.export_button.isEnabled())
        d.step.setValue(4)
        self.assertFalse(d.save_button.isEnabled())
        self.assertIsNone(d.result)
        self.assertFalse(d.profile.sections)
        self._restore(d)
        self.assertEqual(d.version, version)
        self.assertEqual(d.step.value(), 2)
        self.assertTrue(d.whole.isChecked())
        self.assertEqual(d.compare.width.value(), 4)
        self.assertEqual(d.compare.units.currentData(), 'um')
        with patch.object(Q.QFileDialog, 'getExistingDirectory', return_value=str(self.root)):
            d.export_button.click()
        self.error.assert_not_called()
        doc = json.loads((self.root/'FiberExport_001'/'manifest.json').read_bytes())
        self.assertEqual(doc['report']['summary']['delta_median_um'], -.5)

    def _restore(self, d):
        with patch.object(ui, '_ask', return_value=True), patch.object(
                Q.QInputDialog, 'getItem', side_effect=lambda *a: (a[3][0], True)):
            d.restore_button.click()
        self.error.assert_not_called()

    def test_edit_draft_undo_and_discard(self):
        d = self.dialog
        d.calculate.click()
        d.canvas.set_mode('new')
        d.canvas._press(QtCore.QPointF(*self.points[0]))
        self.assertFalse(d.save_button.isEnabled() or d.calculate.isEnabled())
        d.canvas.cancel()
        self.assertTrue(d.save_button.isEnabled())
        d.canvas.set_mode('new')
        x, y = self.points[0]
        d.canvas._press(QtCore.QPointF(x+2, y))
        d.canvas._press(QtCore.QPointF(*self.points[1]))
        d.canvas.finish()
        self.assertFalse(d.save_button.isEnabled())
        self.assertEqual(d.method, 'manual')
        d.calculate.click()
        self.assertEqual(d.result['summary']['delta_suggested_length_px'], -2)
        with patch.object(ui, '_ask', return_value=False):
            d.reset.click()
        self.assertTrue(d.dirty)
        self.assertEqual(d.canvas.points()[0][0], x+2)
        d.canvas.undo()
        self.assertIsNone(d.result)
        self.assertEqual(d.canvas.points(), self.data.candidate)

    def test_graph_only_or_manually_selected_axis(self):
        from test.test_roi_masks import SelectedMaskRoiTests
        ring = SelectedMaskRoiTests()
        ring.setUp()
        self.addCleanup(ring.doCleanups)
        data = ui.measurements.prepare_fiber(ring.project, 'ds', ring.keys[0])
        self.assertEqual(data.reason, 'cycle')
        d = ui.FiberDialog(None, ring.project, data)
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.canvas.points())
        self.assertFalse(d.calculate.isEnabled() or d.save_button.isEnabled())
        self.assertIs(d.tabs.currentWidget(), d.graph)
        d.graph_button.click()
        self.error.assert_not_called()
        self.assertFalse(d.version['axis_confirmed'])
        self._restore(d)
        self.assertFalse(d.canvas.points())
        self.assertTrue(d.export_button.isEnabled())
        self.assertFalse(d.save_button.isEnabled())
        self.assertIsNone(d.result)

    def test_exact_mask_and_one_same_channel_line_in_regions(self):
        path, c, p, shapes = selected_mask_rois(self.project, self.dataset, [self.key])
        image = roi_sets.open_image(self.project, path, c, p)
        manager = roi_manager.RegionManager(None, self.project, path, c, image, shapes)
        self.addCleanup(manager.deleteLater)
        self.assertTrue(manager.fiber_button.isEnabled())
        manager._create(dict(kind='line', points=[[64, 57], [114, 57]]))
        self.assertFalse(manager.fiber_button.isEnabled())
        manager.list.selectAll()
        self.assertTrue(manager.fiber_button.isEnabled())
        opened = []
        with patch.object(ui.FiberDialog, 'exec', lambda dialog: opened.append(dialog)):
            manager.fiber_button.click()
        self.error.assert_not_called()
        d, = opened
        self.assertEqual(d.method, 'roi')
        self.assertEqual(d.canvas.points(), self.points)
        manager._create(dict(kind='point', points=[[64, 57]]))
        manager.list.selectAll()
        self.assertFalse(manager.fiber_button.isEnabled())

    def test_features_single_object_and_locales(self):
        tile, ident = self.key
        host = SimpleNamespace(selected_dataset=lambda: self.dataset, results_table=SimpleNamespace(
            source_path=self.path), _busy=False, project=self.project)
        item = SimpleNamespace(queue=[], host=host, current_row=lambda: dict(Tile_Name=tile, Object_ID=ident))
        with patch.object(ui, 'open_fiber') as opened:
            ObjectWorkspace._fiber(item)
            opened.assert_called_once_with(host, self.project, 'ds', self.key)
            item.queue = [1, 2]
            ObjectWorkspace._fiber(item)
            opened.assert_called_once()
        for language, caption in [('ru', 'Волокно…'), ('he', 'סיב…'), ('en', 'Fiber…')]:
            set_language(language)
            panel = FeaturePanel()
            self.addCleanup(panel.deleteLater)
            self.assertEqual(panel.fiber_button.text(), caption)
            d = ui.FiberDialog(None, self.project, self.data)
            self.addCleanup(d.deleteLater)
            d.resize(1100, 700)
            self.assertTrue(all(d.tabs.tabToolTip(i) for i in range(4)))
            d.show()
            self.app.processEvents()
            self.assertLessEqual(d.minimumSizeHint().width(), 1080)
            self.assertLessEqual(d.minimumSizeHint().height(), 690)
            d.hide()
