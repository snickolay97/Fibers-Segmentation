"""Regression checks for the desktop measurement, tile and settings workflows."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import service
from src.desktop.help import help_text
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets as Q
from src.desktop.settings_dialog import SettingsDialog
from src.desktop.widgets import image_pool


class DesktopWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = Project.create(self.root / 'project.json')
        self.project.settings.update(target_size=128, overview_size=300, tophat_radius=8,
                                     bilateral_d=3, bridge_kernel_size=3, buffer_kernel_size=3)
        yy, xx = np.indices((220, 240))
        pixels = (((xx % 60 - 30)**2 + (yy % 60 - 30)**2 < 49) * 230).astype(np.uint8)
        self.images = []
        for index, scale in enumerate((.42, .75)):
            path = self.root / f'image_{index}.tif'
            tifffile.imwrite(path, pixels, ome=True, metadata=dict(
                axes='YX', PhysicalSizeX=scale, PhysicalSizeY=scale))
            self.images.extend(service.add_sources(self.project, [path]))

    def window(self):
        prefs = QtCore.QSettings(str(self.root / 'ui.ini'), QtCore.QSettings.Format.IniFormat)
        win = MainWindow(self.project, language='en', preferences=prefs)
        self.addCleanup(self.dispose, win)
        return win

    def dispose(self, win):
        if win.process is not None:
            win.process.kill()
            win.process.waitForFinished(5000)
        win.close()
        image_pool().waitForDone(5000)
        self.app.processEvents()
        win.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(win, QtCore.QEvent.Type.DeferredDelete)

    def prepare(self, count=1):
        result = service.prepare(self.project, [s['id'] for s in self.images[:count]])
        self.assertEqual(result['processed'], count, result)
        return [self.project.get_dataset(key) for key in result['datasets']]

    def test_delete_and_restore_highlighted_image_keep_files_and_links(self):
        from src.desktop.training_editor import annotation_targets
        from src.desktop.wall_review import review_context

        dataset, = self.prepare()
        first, second = self.images
        original = Path(first['path']).read_bytes()
        win = self.window()
        win.source_table.selectRow(0)
        win.source_table.item(0, 0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        with patch.object(Q.QMessageBox, 'question', return_value=Q.QMessageBox.StandardButton.No):
            win.delete_image_button.click()
        self.assertEqual(win.source_table.rowCount(), 2)
        with patch.object(Q.QMessageBox, 'question', return_value=Q.QMessageBox.StandardButton.Yes):
            win.delete_image_button.click()
        self.assertEqual(win.source_table.rowCount(), 1)
        self.assertEqual(win.selected_source_ids(), [second['id']])
        self.assertEqual(win.preview_source_combo.currentData(), second['id'])
        self.assertEqual(win._selected_source_id(), second['id'])
        reopened = Project.load(self.project.path)
        self.assertEqual([s['id'] for s in reopened.active_sources], [second['id']])
        self.assertEqual([t['id'] for _, t in annotation_targets(reopened, microscopy=True)], [second['id']])
        self.assertEqual(review_context(reopened, dataset)[2]['source_id'], first['id'])
        self.assertEqual(Path(first['path']).read_bytes(), original)
        with patch.object(Q.QInputDialog, 'getItem', side_effect=lambda *args: (args[3][0], True)):
            win.restore_image_button.click()
        self.assertEqual(win.source_table.rowCount(), 2)
        self.assertEqual(win.preview_source_combo.currentData(), first['id'])
        self.assertEqual(Project.load(self.project.path).active_sources, self.images)

    def test_image_trash_rolls_back_on_save_error(self):
        with patch.object(self.project, 'save', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.project.set_source_trashed(self.images[0]['id'], True)
        self.assertEqual(self.project.active_sources, self.images)
        self.assertEqual(self.project.history, Project.load(self.project.path).history)

    def test_last_image_can_be_removed_and_restored_in_each_language(self):
        self.project.set_source_trashed(self.images[0]['id'], True)
        win = self.window()
        for language in ('ru', 'he', 'en'):
            with self.subTest(language=language):
                win.set_language(language)
                win.source_table.selectRow(0)
                with patch.object(Q.QMessageBox, 'question', return_value=Q.QMessageBox.StandardButton.Yes):
                    win.delete_image_button.click()
                self.assertEqual(win.source_table.rowCount(), 0)
                self.assertIsNone(win._selected_source_id())
                self.assertIsNone(win._preview_source_id)
                self.assertFalse(win.delete_image_button.isEnabled())
                self.assertFalse(win.preview_source_combo.isEnabled())
                with patch.object(Q.QInputDialog, 'getItem', side_effect=lambda *args: (args[3][-1], True)):
                    win.restore_image_button.click()
                self.assertEqual(win.selected_source_ids(), [self.images[1]['id']])
                self.assertEqual(win._preview_source_id, self.images[1]['id'])

    def test_csv_replaced_after_initial_status_is_never_shown(self):
        dataset, = self.prepare()
        service.extract(self.project, dataset['id'], 'auto')
        win = self.window()
        self.assertTrue(win.results_table.rows)
        csv = Path(dataset['last_csv'])
        status = service.measurement_status

        def change_after_check(record):
            result = status(record)
            if result == 'current':
                csv.write_bytes(csv.read_bytes() + b'\n')
            return result

        with patch.object(service, 'measurement_status', side_effect=change_after_check):
            win.refresh_results(quiet=True)
        self.assertFalse(win.results_table.rows)
        self.assertFalse(win.analytics.table.rows)
        self.assertFalse(win.analytics.open_charts.isEnabled())

    def test_tile_selection_and_typed_ids_are_exclusive_and_scoped(self):
        first, second = self.prepare(2)
        win = self.window()
        win.dataset_combo.setCurrentIndex(win.dataset_combo.findData(first['id']))
        win.exclude_specs.setText('4')
        win.dataset_combo.setCurrentIndex(win.dataset_combo.findData(second['id']))
        self.assertEqual(win.exclude_specs.text(), '')
        win._select_tile_id(1)
        win.exclude_specs.setText('4')
        win._filter_tiles()
        self.assertFalse(win.tile_list.selectedItems())
        self.assertEqual(win.exclude_specs.text(), '4')
        win._select_tile_id(2)
        self.assertEqual(win.exclude_specs.text(), '')
        before = service.tile_records(first)
        win.change_exclusion(True)
        self.assertEqual(service.tile_records(first), before)
        excluded = {r['id'] for r in service.tile_records(second) if r['excluded']}
        self.assertIn(2, excluded)
        self.assertNotIn(4, excluded)

    def test_invalid_ids_never_change_any_tiles(self):
        dataset, = self.prepare()
        before = service.tile_records(dataset)
        revision = self.project.revision
        for bad in ('4,12–18', '4,12-', '4,999', '4,1-9999', '4,,1', '4,0', '4,', ['4', False], [4, 1.2]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    service.exclusion(self.project, dataset['id'], bad)
                self.assertEqual(service.tile_records(dataset), before)
                self.assertEqual(self.project.revision, revision)
        self.assertEqual(service.exclusion(self.project, dataset['id'], '4, 2-1')['count'], 3)
        with self.assertRaises(ValueError):
            service.exclusion(self.project, dataset['id'], '4,1-', excluded=False)
        self.assertEqual(service.exclusion(self.project, dataset['id'], '1 - 2,4', excluded=False)['count'], 3)

    def test_worker_crash_recovers_running_status_without_reopening(self):
        from src.desktop.dataset_trash import remove_dataset, restore_dataset
        from src.desktop.project_archive import save_project_archive
        win = self.window()
        worker = Project.load(win.project.path)
        batch = [worker.sources[0]['id']]

        def broken_progress(event):
            raise BrokenPipeError('progress pipe closed')

        with self.assertRaises(BrokenPipeError):
            service.prepare(worker, batch, progress=broken_progress)
        dataset, = Project.load(worker.path).datasets
        self.assertEqual(dataset['status'], 'running')
        win._job_action = 'prepare'
        win.process = QtCore.QProcess(win)
        win._process_finished(1, QtCore.QProcess.ExitStatus.CrashExit)
        saved = Project.load(win.project.path)
        for project in (win.project, saved):
            self.assertEqual(project.get_dataset(dataset['id'])['status'], 'interrupted')
            self.assertEqual(project.history[-1]['action'], 'recover_interrupted')
        self.assertFalse(win._reload_required)
        self.assertFalse(win.project.recover_interrupted())
        self.assertEqual(service.prepare(win.project, batch)['processed'], 1)
        remove_dataset(win.project, dataset['id'])
        restore_dataset(win.project, dataset['id'])
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'recovered.zip'
            save_project_archive(win.project.path, archive)
            self.assertTrue(archive.is_file())

    def test_changed_import_requires_explicit_confirmation(self):
        win = self.window()
        dataset_path = str(self.root / 'external')
        self.assertTrue(win.build_request('connect', dataset_path=dataset_path)['check_selection'])
        selection = service.fingerprint([dataset_path, [1, 3], [2, 3]])
        summary = dict(confirm_changed_selection=True, active_count=2, previous_active_count=2,
                       added_ids=[2], removed_ids=[1], added_count=1, removed_count=1,
                       dataset_path=dataset_path, selection_token=selection)
        for choice in (Q.QMessageBox.StandardButton.No, Q.QMessageBox.StandardButton.Yes):
            win._job_action = 'connect'
            win._job_result = {'summary': summary, 'revision': win.project.revision}
            win.process = QtCore.QProcess(win)
            with patch.object(Q.QMessageBox, 'exec', return_value=choice) as ask, patch.object(win, 'start_job') as start:
                win._process_finished(0, QtCore.QProcess.ExitStatus.NormalExit)
            ask.assert_called_once()
            if choice == Q.QMessageBox.StandardButton.Yes:
                start.assert_called_once_with('connect', dataset_path=dataset_path,
                                               check_selection=True, selection_token=selection)
            else:
                start.assert_not_called()

    def test_calibration_help_tracks_sources_without_overriding_batch(self):
        win = self.window()
        win.show_help('pixel_size_um')
        for language in ('en', 'ru', 'he'):
            win.set_language(language)
            for source, scale in zip(self.images, (.42, .75)):
                win.preview_source_combo.setCurrentIndex(win.preview_source_combo.findData(source['id']))
                win._settings_fields['gamma'].stepUp()
                guide = win._help_center.current_settings
                self.assertEqual(guide['pixel_size_um'], scale)
                self.assertEqual(guide['calibration_mode'], 'auto')
                self.assertEqual(win._help_center._current_value('pixel_size_um'),
                                 f'{scale} · ' + tr('From TIFF metadata', language))
                self.assertIsNone(win.collect_settings()['pixel_size_um'])
            win.calibration_mode_combo.setCurrentIndex(win.calibration_mode_combo.findData('manual'))
            win._settings_fields['pixel_size_um'].setValue(.25)
            self.assertEqual(win._help_center.current_settings['pixel_size_um'], .25)
            self.assertEqual(win._help_center.current_settings['calibration_mode'], 'manual')
            self.assertEqual(win._help_center._current_value('pixel_size_um'),
                             '0.25 · ' + tr('Manual / source pixels', language))
            win.calibration_mode_combo.setCurrentIndex(win.calibration_mode_combo.findData('auto'))

    def test_settings_draft_zero_and_blank_both_use_source_pixels(self):
        win = self.window()
        dialog = SettingsDialog(win, win.collect_settings(), 'manual', win._editor_profile,
                                automatic_pixel_size=win._source_pixel_size)
        self.addCleanup(dialog.close)
        field = dialog._rows['processing']['pixel_size_um'][-1]
        for text, expected in (('0', None), ('', None), ('0,25', .25)):
            field.setText(text)
            self.assertTrue(dialog.ok.isEnabled(), dialog.issue.text())
            self.assertEqual(dialog.result_values['processing']['pixel_size_um'], expected)
        dialog._show_help('pixel_size_um')
        self.assertEqual(dialog._help_center.current_settings['pixel_size_um'], .25)
        field.setText('-0.1')
        self.assertFalse(dialog.ok.isEnabled())
        mode = dialog._rows['processing']['calibration_mode'][-1]
        mode.setCurrentIndex(mode.findData('auto'))
        self.assertEqual(dialog._help_center.current_settings['calibration_mode'], 'auto')
        self.assertEqual(dialog._help_center.current_settings['pixel_size_um'], .42)
        self.assertIsNone(dialog.result_values['processing']['pixel_size_um'])

    def test_help_badges_explain_their_own_actions(self):
        for key in ('model_evaluation', 'training_charts', 'source_viewer'):
            descriptions = set()
            for language in ('en', 'ru', 'he'):
                value = help_text(key, language)
                self.assertNotEqual(value, help_text('unknown_key', language))
                descriptions.add(value)
            self.assertEqual(len(descriptions), 3)


class IconRefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def test_style_events_do_not_reenter_painting_during_language_rebuild(self):
        from src.desktop import image_controls, image_polygon
        from src.desktop.widgets import ImageViewer

        app = self.app
        viewer = ImageViewer()
        try:
            viewer.show()
            app.processEvents()
            strip = viewer.findChild(image_controls.ImageActionStrip)
            button = viewer.polygon_button
            with (patch.object(image_polygon, '_contour_icons', wraps=image_polygon._contour_icons) as menu_icons,
                  patch.object(image_controls, 'tool_icon', wraps=image_controls.tool_icon) as toolbar_icons):
                for kind in (QtCore.QEvent.Type.PaletteChange, QtCore.QEvent.Type.StyleChange):
                    app.sendEvent(button, QtCore.QEvent(kind))
                    app.sendEvent(strip, QtCore.QEvent(kind))
                menu_icons.assert_not_called()
                toolbar_icons.assert_not_called()
                app.processEvents()
                self.assertTrue(toolbar_icons.called)
                menu_icons.assert_not_called()
                button.menu().aboutToShow.emit()
                menu_icons.assert_called_once()
                self.assertTrue(all(not a.icon().isNull() for a in button.actions_by_key.values()))
                toolbar_icons.reset_mock()
                app.sendEvent(strip, QtCore.QEvent(QtCore.QEvent.Type.StyleChange))
                viewer.hide()
                app.processEvents()
                toolbar_icons.assert_not_called()
        finally:
            viewer.close()
            viewer.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(viewer, QtCore.QEvent.Type.DeferredDelete)


class VerificationScriptTests(unittest.TestCase):
    def test_verification_script_runs_with_an_isolated_synthetic_project(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as output:
            result = subprocess.run(  # noqa: S603 - Run the repository UI check with a new test output folder.
                [sys.executable, '-B', 'tools/verify_ui_usability.py', '--output-parent', output],
                cwd=root, env=dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1'),
                capture_output=True, timeout=180)
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace')[-2500:])
            directory, = Path(output).glob('Interface_check_*')
            stats = json.loads((directory / 'verification.json').read_text(encoding='utf-8'))
            self.assertTrue(stats['source'].startswith('Synthetic TIFF'))
            self.assertGreater(stats['objects'], 0)
            self.assertTrue(stats['source_unchanged'])
            self.assertTrue(stats['scientific_csv_unchanged'])
            self.assertTrue(stats['detached_panel_stage_restore'])
            for filename in ('filters_en.png', 'gallery_en.png', 'gallery_ru.png', 'gallery_small_ru.png',
                             'object_fullscreen.png', 'object_detached.png'):
                self.assertGreater((directory / filename).stat().st_size, 0, filename)
