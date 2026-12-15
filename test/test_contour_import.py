"""Compare external contours in source pixels, and require explicit approval."""

import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.widgets import image_pool

SQUARE = '0 0.25 0.25 0.5 0.25 0.5 0.5 0.25 0.5\n'


class ContourImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        settings = PipelineSettings(target_size=64, overview_size=128)
        self.project = Project.create(self.root / 'project.json', settings=settings.to_dict())
        pixels = np.full((64, 64), 180, np.uint8)
        base = self.root / 'tiles'
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'sample', base)
        self.dataset = dict(id='one', name='sample', path=str(base), labels_dir=None,
                            reviewed=True, results_current=False, settings=self.project.settings)
        self.project.datasets.append(self.dataset)
        self.project.active_dataset_id = 'one'
        self.project.save()
        self.record, = service.tile_records(self.dataset)
        self.source = self.root / 'labels'
        self.source.mkdir()
        self.txt = self.source / Path(self.record['filename']).with_suffix('.txt').name
        self.txt.write_text(SQUARE, encoding='utf-8')
        self.addCleanup(self.drain)

    def drain(self):
        image_pool().waitForDone(10000)
        self.app.processEvents()

    def open_window(self, language='en'):
        prefs = QtCore.QSettings(str(self.root / 'private.ini'), QtCore.QSettings.Format.IniFormat)
        window = MainWindow(self.project, language=language, preferences=prefs)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        window.resize(1050, 710)
        window.show()
        window.objects_page.masks.select_mode('auto')
        window.sidebar.setCurrentRow(3)
        self.app.processEvents()
        return window

    def wait_until(self, condition):
        end = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), end)
            self.app.processEvents()
            time.sleep(0.01)

    def dialog(self):
        from src.desktop.contour_import import ContourImportDialog
        dialog = ContourImportDialog(self.dataset, self.source)
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.reject)
        dialog.show()
        self.wait_until(lambda: dialog.ready)
        return dialog

    def test_pending_import_never_enters_an_automatic_run_without_confirmation(self):
        window = self.open_window()
        box = QtWidgets.QMessageBox
        with patch.object(window, 'start_job') as start, patch.object(
                box, 'question', return_value=box.StandardButton.No) as question:
            window.detect_objects_button.click()
            self.assertEqual(start.call_args.kwargs['labels_mode'], 'auto')
            start.reset_mock()
            window.selected_dataset()['pending_labels'] = dict(
                folder=str(self.source), signature=service.content_signature(self.source),
                polygon_profile='pixel_edges', report={})
            window.refresh_results(quiet=True)
            window.detect_objects_button.click()
            start.assert_not_called()
            self.assertEqual(question.call_args.args[-1], box.StandardButton.No)
            self.assertIn('TXT', question.call_args.args[2])
            question.return_value = box.StandardButton.Yes
            window.measure_txt_button.click()
            self.assertEqual(start.call_args.args, ('extract',))
            self.assertEqual(start.call_args.kwargs['labels_mode'], 'annotations_only')
            window.discard_txt_button.click()
            start.assert_called_with('discard_pending_labels', dataset_id='one')

    def test_search_settings_import_cancel_busy_and_explicit_job(self):
        window = self.open_window()
        self.assertFalse(window.import_txt_button.isVisible())
        self.assertFalse(window.measure_txt_button.isVisible())
        self.assertTrue(window.detect_objects_button.isVisible())
        window.search_settings_button.click()
        self.app.processEvents()
        self.assertTrue(window.objects_page.search_dock.isAncestorOf(window.import_txt_button))
        self.assertTrue(window.import_txt_button.isVisible())
        window._set_busy(True)
        self.assertFalse(window.import_txt_button.isEnabled())
        window._set_busy(False)
        from src.desktop.contour_import import ContourImportDialog
        box = QtWidgets.QDialog.DialogCode

        def choose(dialog):
            self.wait_until(lambda: dialog.ready)
            dialog.choices['pixel_indices'].click()
            dialog.apply_button.click()
            return dialog.result()

        with patch.object(window, 'start_job') as start, patch.object(
                QtWidgets.QFileDialog, 'getExistingDirectory', return_value=str(self.source)):
            with patch.object(ContourImportDialog, 'exec', return_value=box.Rejected):
                window.import_txt_button.click()
            start.assert_not_called()
            with patch.object(ContourImportDialog, 'exec', choose):
                window.import_txt_button.click()
            start.assert_called_once_with(
                'import_labels', dataset_id='one', labels_source=str(self.source),
                polygon_profile='pixel_indices', expected_signature=service.content_signature(self.source))

    def test_preview_matches_both_grids_and_requires_explicit_choice(self):
        dialog = self.dialog()
        self.assertEqual(dialog.counts, {'pixel_edges': 256, 'pixel_indices': 289})
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertFalse(any(button.isChecked() for button in dialog.choices.values()))
        self.assertTrue(all(not pane.pixmap().isNull() for pane in dialog.images.values()))
        for key, expected in [('pixel_edges', 0), ('pixel_indices', 33)]:
            image = dialog.images[key].image
            colors = [image.pixelColor(x, y) for y in range(image.height()) for x in range(image.width())]
            self.assertEqual(sum(pixel.red() > pixel.blue() for pixel in colors), expected)
        dialog.choices['pixel_edges'].click()
        self.assertTrue(dialog.apply_button.isEnabled())
        dialog.reject()
        self.assertFalse(self.dataset.get('pending_labels'))

    def test_incompatible_second_contour_blocks_indices_across_the_folder(self):
        self.txt.write_text(SQUARE + '\n0 0.625 0.125 0.8125 0.125 0.8125 0.50001\n', encoding='utf-8')
        dialog = self.dialog()
        self.assertEqual(dialog.rows.count(), 2)
        self.assertFalse(dialog.choices['pixel_indices'].isEnabled())
        self.assertIn(self.txt.name, dialog.notice.text())
        self.assertIn('3', dialog.notice.text())
        dialog.rows.setCurrentIndex(1)
        self.wait_until(lambda: dialog.ready)
        self.assertTrue(dialog.choices['pixel_edges'].isEnabled())
        self.assertFalse(dialog.apply_button.isEnabled())

    def test_invalid_and_missing_annotations_cannot_be_imported(self):
        self.txt.write_text(SQUARE * 2, encoding='utf-8')
        dialog = self.dialog()
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertIn(self.txt.name, dialog.notice.text())
        dialog.reject()
        self.txt.rename(self.source / 'unknown.txt')
        dialog = self.dialog()
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertTrue(dialog.notice.text())

    def test_folder_scan_rejects_wrong_case_even_beside_an_exact_match(self):
        from src.desktop.contour_import import _scan
        records = [dict(self.record, filename=f'Q_tile_{tile}.png') for tile in (1, 2)]
        folder = self.root / 'mixed'
        folder.mkdir()
        (folder / 'Q_tile_1.txt').write_text('', encoding='utf-8')
        (folder / 'Q_tile_2.TXT').write_text(SQUARE, encoding='utf-8')
        with patch.object(service, 'tile_records', return_value=records):
            with self.assertRaisesRegex(ValueError, r'Q_tile_2\.TXT'):
                _scan(self.dataset, folder, lambda: False)

    def test_explicitly_empty_annotations_show_zero_for_both_schemes(self):
        self.txt.write_text('', encoding='utf-8')
        dialog = self.dialog()
        self.assertEqual(dialog.counts, {'pixel_edges': 0, 'pixel_indices': 0})
        self.assertFalse(dialog.apply_button.isEnabled())
        dialog.choices['pixel_edges'].click()
        self.assertTrue(dialog.apply_button.isEnabled())

    def test_labels_and_counts_localize(self):
        window = self.open_window()
        for language, title, action in [('en', 'Pixel edges', 'Import YOLO…'),
                                        ('ru', 'Границы пикселей', 'Импорт YOLO…'),
                                        ('he', 'גבולות פיקסלים', 'ייבוא YOLO…')]:
            with self.subTest(language=language):
                window.set_language(language, persist=False)
                window.search_settings_button.click()
                self.app.processEvents()
                button = window.import_txt_button
                self.assertEqual(button.text(), action)
                self.assertTrue(button.visibleRegion().contains(button.rect()))
                window.search_settings_button.click()
                self.app.processEvents()
                self.assertFalse(button.isVisible())
                dialog = self.dialog()
                self.assertIn(title, dialog.choices['pixel_edges'].text())
                self.assertEqual(dialog.counts['pixel_edges'], 256)
                dialog.reject()

    def test_saved_profile_restricts_the_choice_without_auto_acceptance(self):
        from src.label_profiles import write_profile
        write_profile(self.source, 'pixel_indices', [self.record])
        dialog = self.dialog()
        self.assertEqual(dialog.counts, {'pixel_edges': 256, 'pixel_indices': 289})
        self.assertFalse(dialog.choices['pixel_edges'].isEnabled())
        self.assertTrue(dialog.choices['pixel_indices'].isEnabled())
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertIn('Pixel indices', dialog.notice.text())

    def test_real_worker_preserves_the_previous_version_on_conflict_and_discard(self):
        window = self.open_window('ru')
        dialog = QtWidgets.QMessageBox

        def run(action, **options):
            self.assertTrue(window.start_job(action, dataset_id='one', **options))
            self.wait_until(lambda: window.process is None)
            self.assertIsNone(window._job_error, window.log.toPlainText())

        def draft():
            window.search_settings_button.click()
            self.app.processEvents()
            self.assertTrue(window.import_txt_button.isVisible())
            run('import_labels', labels_source=str(self.source), polygon_profile='pixel_edges',
                expected_signature=service.content_signature(self.source))
            self.assertTrue(window.txt_bar.isVisible())
            window.search_settings_button.click()
            self.app.processEvents()
            self.assertIn('Черновик', window.txt_status.text())
            self.assertIn('Границы пикселей', window.txt_status.text())
            self.assertFalse(window.import_txt_button.isVisible())
            for control in (window.txt_status, window.measure_txt_button, window.discard_txt_button):
                self.assertTrue(control.isVisible())
                self.assertEqual(control.visibleRegion().boundingRect(), control.rect())

        with patch.object(dialog, 'question', return_value=dialog.StandardButton.Yes):
            draft()
            self.assertIsNone(window.selected_dataset().get('last_csv'))
            window.measure_txt_button.click()
            self.wait_until(lambda: window.process is None)
            self.assertIsNone(window._job_error, window.log.toPlainText())
            original = window.selected_dataset()
            csv = Path(original['last_csv'])
            before = csv.read_bytes()
            self.assertEqual(float(service.read_results(original)[1][0]['Area']), 256)
            self.assertNotIn('pending_labels', original)
            self.assertFalse(window.discard_txt_button.isVisible())
            self.txt.write_text(SQUARE + SQUARE.replace('0.25', '0.251'), encoding='utf-8')
            draft()
            window.measure_txt_button.click()
            self.wait_until(lambda: window.process is None)
            self.assertIn(self.txt.name, window._job_error)
            self.assertIn(self.txt.name, window.job_status.toolTip())
            self.assertEqual(window.selected_dataset()['last_csv'], str(csv))
            self.assertEqual(window.selected_dataset()['labels_dir'], original['labels_dir'])
            self.assertIn('pending_labels', window.selected_dataset())
            window.discard_txt_button.click()
            self.wait_until(lambda: window.process is None)
            self.assertIsNone(window._job_error, window.log.toPlainText())
            self.assertNotIn('pending_labels', window.selected_dataset())
            self.assertEqual(csv.read_bytes(), before)
            self.assertTrue(service.results_are_current(window.selected_dataset()))
