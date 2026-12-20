"""Exercise real workflow panels and secondary viewers through window lifecycles."""

from copy import deepcopy
from importlib import import_module
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets, show_centered_window
from src.desktop.widgets import ImageViewer, image_pool

QTest = import_module(f'{BINDING}.QtTest').QTest
STAGES = {'sources': 0, 'preparation': 1, 'tiles': 2, 'segmentation': 3, 'results': 3}


class WindowLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.preferences = QtCore.QSettings(str(self.root / 'windows.ini'), QtCore.QSettings.Format.IniFormat)
        self.project = Project.create(self.root / 'project.json', 'Synthetic window verification')
        self.window = MainWindow(self.project, language='en', preferences=self.preferences)
        self.window.resize(1280, 900)
        self.window.show_log.setChecked(False)
        self.window.show()
        self.callback_errors = []
        self.old_hook = sys.excepthook
        sys.excepthook = lambda kind, value, tb: self.callback_errors.append(
            ''.join(traceback.format_exception(kind, value, tb)))
        self.extra_windows = []
        self.ticks = 0
        self.pulse = QtCore.QTimer(self.window)
        self.pulse.setInterval(5)
        self.pulse.timeout.connect(self._tick)
        self.pulse.start()
        self.frame = QtGui.QImage(1500, 900, QtGui.QImage.Format.Format_RGB32)
        self.frame.fill(QtGui.QColor('#345678'))
        self.filename = self.root / 'window_fixture.png'
        self.assertTrue(self.frame.save(str(self.filename)))
        self.fill_images()
        QTest.qWait(120)

    def _tick(self):
        self.ticks += 1

    def show_workspace(self, name):
        if name == 'segmentation':
            self.window.objects_page.masks.select_mode('auto')
        self.window.sidebar.setCurrentRow(STAGES[name])
        # The gallery keeps the original 'results' layout key for saved panels.
        if name in ('segmentation', 'results'):
            self.window.object_modes.setCurrentIndex(3 if name == 'results' else 0)

    def show_search_settings(self):
        dock = self.window._workspaces['segmentation'].panels['settings']
        if dock.isHidden():
            dock.toggleViewAction().trigger()
        self.assertTrue(dock.isVisible())

    def fill_images(self):
        for viewer in self.window.findChildren(ImageViewer):
            viewer.set_image_frame(self.frame, 'Synthetic window fixture')

    def drain(self):
        QTest.qWait(40)
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def tearDown(self):
        try:
            for dialog in reversed(self.extra_windows):
                try:
                    dialog.close()
                except RuntimeError:
                    pass  # A DeleteOnClose dialog may already have been deleted.
            image_pool().waitForDone(5000)
            self.drain()
            self.window.close()
            self.window.deleteLater()
            self.drain()
            self.assertFalse(self.callback_errors, '\n'.join(self.callback_errors))
        finally:
            sys.excepthook = self.old_hook
            self.temporary.cleanup()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(predicate(), 'Window/decoder did not become ready')

    def exercise_geometry(self, window):
        before_ticks = self.ticks
        window.showNormal()
        QTest.qWait(40)
        old_position = window.pos()
        window.move(old_position + QtCore.QPoint(17, 13))
        QTest.qWait(40)
        self.assertLessEqual((window.pos() - old_position - QtCore.QPoint(17, 13)).manhattanLength(), 4)
        available = window.screen().availableGeometry().size() - QtCore.QSize(80, 80)
        requested = (window.size() + QtCore.QSize(47, 29)).boundedTo(available)
        requested = requested.expandedTo(window.minimumSize()).boundedTo(window.maximumSize())
        window.resize(requested)
        QTest.qWait(40)
        self.assertLessEqual(abs(window.width() - requested.width()), 4)
        self.assertLessEqual(abs(window.height() - requested.height()), 4)
        normal = window.geometry()
        window.showMaximized()
        QTest.qWait(50)
        self.assertTrue(window.isMaximized())
        window.showNormal()
        QTest.qWait(50)
        self.assertFalse(window.isMaximized())
        restored = window.geometry()
        # Qt's offscreen plugin loses QDialog's restored size even for an empty
        # standalone dialog. Verify those dimensions with the native platform;
        # continue checking state, lifetime and responsiveness in both modes.
        if self.app.platformName() != 'offscreen' or not isinstance(window, QtWidgets.QDialog):
            self.assertLessEqual(abs(restored.width() - normal.width()), 4, 'Restore lost the normal width')
            self.assertLessEqual(abs(restored.height() - normal.height()), 4, 'Restore lost the normal height')
        self.assertGreater(self.ticks, before_ticks, 'The Qt event loop stopped responding')
        self.assertFalse(self.callback_errors, '\n'.join(self.callback_errors))
        self.assertTrue(window.isVisible())

    def test_all_ten_workflow_panels_move_resize_restore_close_and_reopen(self):
        self.assertEqual(sum(len(stage.panels) for stage in self.window._workspaces.values()), 10)
        settings = deepcopy(self.project.settings)
        for name, stage in self.window._workspaces.items():
            self.show_workspace(name)
            QTest.qWait(40)
            if name == 'segmentation':
                self.show_search_settings()
            for key, dock in stage.panels.items():
                with self.subTest(stage=name, panel=key):
                    content = dock.widget()
                    try:
                        for cycle in range(3):
                            dock.titleBarWidget().dock_button.click()
                            QTest.qWait(60)
                            self.assertTrue(dock.isFloating())
                            self.exercise_geometry(dock)
                            if cycle == 1:
                                dock.showMaximized()
                            dock.close()
                            QTest.qWait(30)
                            self.assertTrue(dock.isHidden())
                            menu = QtWidgets.QMenu()
                            stage.populate_menu(menu)
                            self.assertIn(dock.toggleViewAction(), menu.actions())
                            dock.toggleViewAction().trigger()
                            QTest.qWait(40)
                            self.assertTrue(dock.isVisible())
                            self.assertIs(dock.widget(), content)
                            dock.titleBarWidget().dock_button.click()
                            QTest.qWait(40)
                            self.assertFalse(dock.isFloating())
                            self.assertFalse(dock.isMaximized())
                            self.assertTrue(content.isVisible())
                    finally:
                        dock.showNormal()
                        dock.setFloating(False)
                        dock.show()
        self.assertEqual(self.project.settings, settings)
        self.assertIsNone(self.window.process)

    def test_all_floating_panels_survive_stage_switch_and_application_reopen(self):
        for name, stage in self.window._workspaces.items():
            self.show_workspace(name)
            if name == 'segmentation':
                self.show_search_settings()
            for dock in stage.panels.values():
                dock.setFloating(True)
            QTest.qWait(60)
        self.window.sidebar.setCurrentRow(5)
        self.assertTrue(all(dock.isHidden() for stage in self.window._workspaces.values()
                            for dock in stage.panels.values()))
        path = self.project.path
        self.window.close()
        self.window.deleteLater()
        self.drain()
        self.window = MainWindow(Project.load(path), language='en', preferences=self.preferences)
        self.window.show()
        self.pulse = QtCore.QTimer(self.window)
        self.pulse.setInterval(5)
        self.pulse.timeout.connect(self._tick)
        self.pulse.start()
        self.fill_images()
        for name, stage in self.window._workspaces.items():
            self.show_workspace(name)
            QTest.qWait(60)
            for key, dock in stage.panels.items():
                with self.subTest(stage=name, panel=key):
                    self.assertTrue(dock.isFloating())
                    self.assertTrue(dock.isVisible())
                    self.exercise_geometry(dock)

    def test_expanded_and_original_image_windows_close_and_reopen(self):
        self.window.sidebar.setCurrentRow(2)
        viewer = self.window.model_view
        for _ in range(3):
            popup = viewer.open_enlarged()
            self.extra_windows.append(popup)
            self.exercise_geometry(popup)
            self.assertIs(popup.view.scene(), viewer.scene)
            popup.close()
            self.drain()
            self.assertIsNone(viewer._fullscreen_dialog)
            self.assertIsNotNone(viewer._pixmap_item)
            for original in (False, True):
                popup = ImageViewer.open_image_window(self.filename, self.window, original=original)
                self.extra_windows.append(popup)
                self.wait_for(lambda dialog=popup: not dialog.viewer._loading)
                self.exercise_geometry(popup)
                self.assertEqual(popup.viewer.original_size, (1500, 900))
                popup.close()
                self.drain()

    def test_both_tab_comparisons_and_file_overlay_return_their_views(self):
        from src.desktop.image_comparison import ImageComparisonWindow
        for stage, tabs in (('preparation', self.window.preview_tabs), ('segmentation', self.window.segmentation_review.tabs)):
            self.show_workspace(stage)
            for _ in range(3):
                tabs.setCurrentIndex(tabs.count() - 1)
                tabs.cornerWidget().click()
                popup = next(dialog for dialog in tabs.findChildren(ImageComparisonWindow) if dialog.isVisible())
                self.extra_windows.append(popup)
                viewers = tuple(popup.viewers)
                self.exercise_geometry(popup)
                popup.overlay_button.click()
                self.assertTrue(popup.overlay_button.isChecked())
                popup.close()
                self.drain()
                for viewer in viewers:
                    self.assertTrue(tabs.isAncestorOf(viewer))
                    self.assertIsNone(viewer._host_window)
        viewer = self.window.segmentation_review.objects_view
        for _ in range(3):
            with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(self.filename), 'PNG')):
                popup = viewer.open_file_comparison(self.window)
            self.extra_windows.append(popup)
            self.wait_for(lambda dialog=popup: not dialog.viewers[1]._loading)
            self.exercise_geometry(popup)
            popup.overlay_button.click()
            self.assertTrue(popup.overlay_button.isChecked())
            popup.close()
            self.drain()
            self.assertIsNone(viewer._comparison_window)

    def test_source_region_viewer_can_close_during_loading_and_reopen(self):
        from PIL import Image
        from src.desktop.source_viewer import SourceViewer

        source = self.root / 'window_fixture.tif'
        Image.new('L', (1600, 1200), 80).save(source)
        for _ in range(3):
            popup = SourceViewer(self.window, source, 0, 0)
            self.extra_windows.append(popup)
            show_centered_window(popup)
            self.wait_for(lambda dialog=popup: dialog.detail._pixmap_item is not None)
            self.exercise_geometry(popup)
            popup.close()
            self.drain()

            popup = SourceViewer(self.window, source, 0, 0)
            self.extra_windows.append(popup)
            show_centered_window(popup)
            popup.close()
            image_pool().waitForDone(5000)
            self.drain()

    def test_display_levels_window_can_close_with_an_adjustment_pending_and_reopen(self):
        self.window.sidebar.setCurrentRow(2)
        viewer = self.window.model_view
        for _ in range(3):
            viewer.open_levels(self.window)
            popup = viewer._levels_dialog
            self.assertIsNotNone(popup)
            self.extra_windows.append(popup)
            self.exercise_geometry(popup)
            popup.brightness.setValue(25)
            popup.close()
            self.drain()
            self.assertIsNone(viewer._levels_dialog)
            self.assertIsNotNone(viewer._pixmap_item)

    def test_results_training_charts_and_all_five_training_tables_reopen(self):
        self.window.sidebar.setCurrentRow(4)
        fields = ['Area', 'Aspect_Ratio']
        rows = [dict(Area=20 + i * 4, Aspect_Ratio=1 + i / 4, Tile_Name='fixture', Object_ID=i + 1)
                for i in range(8)]
        self.window.analytics.set_data(None, fields, rows, {'labels': {}, 'assigned': 0})
        for _ in range(3):
            popup = self.window.analytics.show_charts_window()
            self.extra_windows.append(popup)
            self.exercise_geometry(popup)
            popup.close()
            self.drain()
            self.assertIsNone(self.window.analytics._chart_window)
        self.window.sidebar.setCurrentRow(5)
        page = self.window.model_evaluation
        page.payload = dict(snapshot=dict(features=fields,
            rows=[dict(target=i % 2, group='fixture', values=[row[f] for f in fields])
                  for i, row in enumerate(rows)]), plan=None)
        page.group_names = {'fixture': 'Synthetic window fixture'}
        page.report_group_names = {}
        page.current_result = dict(report=dict(classes=[0, 1], predictions=[], tree='', models={
            key: dict(parameters={}, tuning=[], macro_f1=.5, confusion=[[2, 1], [1, 2]])
            for key in ('dummy', 'tree', 'forest')}))
        page.show_comparison()
        for _ in range(2):
            for open_window in (page.show_data_charts, page.show_performance_charts):
                popup = open_window()
                self.extra_windows.append(popup)
                self.exercise_geometry(popup)
                popup.close()
                self.drain()
            for key in page._comparison_tables:
                with self.subTest(table=key):
                    popup = page.show_comparison_table(key)
                    self.extra_windows.append(popup)
                    self.exercise_geometry(popup)
                    popup.close()
                    self.drain()
                    self.assertNotIn(key, page._table_windows)


if __name__ == '__main__':
    unittest.main()
