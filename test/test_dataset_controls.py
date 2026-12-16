"""Exercise prepared-version labels, folder navigation and reversible removal."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtGui, QtWidgets as Q


class DatasetControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name).resolve()
        p = self.project = Project.create(root / 'project.json')
        name = 'Sample_02_G5_RGB_Red'
        p.sources = [dict(id='src', name=name+'.tif', path=str(root/'source.tif'),
                          shape=[10, 20], channels=1, plane_count=1, axes='YX', dtype='uint8')]
        for i in (1, 2):
            folder = root / 'runs' / f'Preparation_{i:03d}' / 'tiles' / name
            folder.mkdir(parents=True)
            (folder/'keep.txt').write_text('original')
            p.datasets.append(dict(id=str(i), name=name, source_id='src', path=str(folder),
                                   status='awaiting_review', created_at=f'2026-12-1{i}T18:15:00+00:00',
                                   settings={} if i == 1 else dict(auto_protection=True)))
        p.active_dataset_id = '2'
        p.save()
        prefs = QtCore.QSettings(str(root/'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        self.w = MainWindow(p, language='ru', preferences=prefs)
        self.addCleanup(self.close_window)
        self.w.resize(1842, 1417)
        self.w.show()
        self.app.processEvents()

    def close_window(self):
        self.w.close()
        self.w.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.w, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_dataset_text_and_source_links_fit_and_translate(self):
        w = self.w
        for lang, protection, linked in [('ru', 'автозащит', 'Наборы'), ('en', 'protection', 'Datasets'),
                                         ('he', 'הגנה', 'מערכים')]:
            w.set_language(lang, persist=False)
            w.resize(1842, 1417)
            w._update_interface_scale()
            w.find_command()
            self.app.processEvents()
            combo = w.dataset_combo
            self.assertEqual(combo.currentData(), '2')
            self.assertIn(protection, combo.currentText().lower())
            self.assertNotEqual(combo.itemText(0).split(' · ')[1], combo.itemText(1).split(' · ')[1])
            self.assertIn(linked, w.source_table.item(0, 5).text())
            self.assertIn('1, 2', w.source_table.item(0, 5).text())
            self.assertGreater(combo.width(), combo.fontMetrics().horizontalAdvance(combo.currentText()) + 20)
            self.assertIn('Preparation_002', combo.toolTip())
            for action in w.dataset_actions.menu().actions():
                if not action.isSeparator():
                    self.assertTrue(action.text())
            w.resize(1050, 710)
            w._update_interface_scale()
            self.app.processEvents()
            self.assertEqual(w.width(), 1050)
            for widget in (combo, w.dataset_actions, w.open_tiles_in_header):
                self.assertTrue(w.rect().contains(QtCore.QRect(widget.mapTo(w, QtCore.QPoint()), widget.size())))
            w.sidebar.setCurrentRow(1)
            self.app.processEvents()
            self.assertGreater(combo.width(), combo.fontMetrics().horizontalAdvance(combo.currentText()) + 20)
            w.resize(1842, 1417)
            self.app.processEvents()
            w._update_interface_scale()
            self.assertTrue(w.open_tiles_in_header.text())

    def test_picker_and_open_folder_use_selected_version(self):
        w = self.w
        with patch.object(Q.QFileDialog, 'getExistingDirectory', return_value='') as dialog, \
                patch.object(QtGui.QDesktopServices, 'openUrl', return_value=True) as reveal, \
                patch.object(w, 'start_job') as start:
            for index in (1, 0):
                w.dataset_combo.setCurrentIndex(index)
                selected = Path(w.selected_dataset()['path'])
                for button in (w.open_tiles_button, w.open_tiles_in_header):
                    button.click()
                    self.assertEqual(Path(dialog.call_args.args[2]), selected)
                w.dataset_actions.open_folder.trigger()
                self.assertEqual(Path(reveal.call_args.args[0].toLocalFile()), selected)
            selected.rename(selected.with_name('missing'))
            w.connect_dataset()
            self.assertEqual(Path(dialog.call_args.args[2]), self.root)
            start.assert_not_called()

    def test_remove_and_restore_active_then_last_dataset_preserve_draft_and_files(self):
        from src.desktop import dataset_controls
        w = self.w
        w.source_table.item(0, 0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        w._settings_fields['gamma'].setValue(1.8)
        draft = w.collect_settings()
        paths = [Path(d['path']) for d in self.project.datasets]
        with patch.object(dataset_controls, 'confirm_removal', return_value=False):
            w.dataset_actions.remove.trigger()
            self.assertEqual(w.dataset_combo.count(), 2)
        with patch.object(dataset_controls, 'confirm_removal', return_value=True):
            with patch('src.desktop.dataset_controls.prepare_transition', return_value=None):
                w.dataset_actions.remove.trigger()
                self.assertEqual(w.dataset_combo.currentData(), '2')
            w.dataset_actions.remove.trigger()
            self.assertEqual(w.dataset_combo.currentData(), '1')
            self.assertEqual(Project.load(self.project.path).active_dataset_id, '1')
            w.dataset_actions.remove.trigger()
        self.assertEqual(w.dataset_combo.count(), 0)
        self.assertIsNone(w.selected_dataset())
        self.assertFalse(w.dataset_actions.remove.isEnabled())
        self.assertTrue(w.dataset_actions.restore.isEnabled())
        self.assertTrue(w.dataset_actions.isEnabled())
        self.assertFalse(w.dataset_combo.isEnabled())
        self.assertFalse(w.tile_list.count())
        self.assertIsNone(w.segmentation_review.dataset)
        with patch.object(dataset_controls, 'choose_removed', return_value='2'):
            w.dataset_actions.restore.trigger()
        self.assertEqual(w.dataset_combo.currentData(), '2')
        self.assertEqual(w.selected_source_ids(), [])
        self.assertEqual(w.collect_settings(), draft)
        self.assertEqual(Project.load(self.project.path).get_dataset('2')['path'], str(paths[1]))
        for path in paths:
            self.assertEqual((path/'keep.txt').read_text(), 'original')

    def test_dialog_defaults_to_cancel_and_restores_exact_version(self):
        from src.desktop import dataset_controls
        folder = self.root/'annotations'/'sample'/'Training'/'Annotation_001'
        folder.mkdir(parents=True)
        saved = folder/'annotation.json'
        saved.write_text(json.dumps(dict(context=dict(dataset_id='2'))))
        w = self.w
        show = Q.QMessageBox.exec

        def click_confirmation(box):
            self.assertIn('Preparation_002', box.informativeText())
            self.assertIn('разметки тайлов: 1', box.informativeText())
            self.assertEqual(box.defaultButton(), box.escapeButton())
            self.assertEqual(box.buttonRole(box.defaultButton()), Q.QMessageBox.ButtonRole.RejectRole)
            target = box.defaultButton() if cancel else next(
                b for b in box.buttons() if box.buttonRole(b) == Q.QMessageBox.ButtonRole.DestructiveRole)
            QtCore.QTimer.singleShot(0, target.click)
            return show(box)

        with patch.object(Q.QMessageBox, 'exec', click_confirmation):
            for cancel in (True, False):
                self.assertEqual(dataset_controls.confirm_removal(w, w.selected_dataset()), not cancel)
        dataset_controls.remove_dataset(self.project, '2')
        w.refresh_project()
        show = Q.QDialog.exec

        def click_restore(dialog):
            self.assertEqual(dialog.findChild(Q.QListWidget).count(), 1)
            buttons = dialog.findChild(Q.QDialogButtonBox)
            target = next(b for b in buttons.buttons()
                          if buttons.buttonRole(b) == Q.QDialogButtonBox.ButtonRole.AcceptRole)
            QtCore.QTimer.singleShot(0, target.click)
            return show(dialog)

        with patch.object(Q.QDialog, 'exec', click_restore):
            self.assertEqual(dataset_controls.choose_removed(w), '2')
        self.assertTrue(saved.exists())

    def test_trash_dialog_permanent_deletion_requires_separate_confirmation(self):
        from src.desktop import dataset_controls
        p, w = self.project, self.w
        folder = Path(p.datasets[1]['path'])
        dataset_controls.remove_dataset(p, '2')
        w.refresh_project()
        show = Q.QDialog.exec
        confirm = Q.QMessageBox.exec

        def visit(dialog):
            if isinstance(dialog, dataset_controls.ArchiveProgress):
                return show(dialog)
            buttons = dialog.findChild(Q.QDialogButtonBox)
            target = next(b for b in buttons.buttons()
                          if buttons.buttonRole(b) == Q.QDialogButtonBox.ButtonRole.DestructiveRole)
            target.click()
            return 0

        def pick(box):
            self.assertIn('Preparation_002', box.informativeText())
            self.assertEqual(box.defaultButton(), box.escapeButton())
            self.assertEqual(box.buttonRole(box.defaultButton()), Q.QMessageBox.ButtonRole.RejectRole)
            target = box.defaultButton() if cancel else next(
                b for b in box.buttons() if box.buttonRole(b) == Q.QMessageBox.ButtonRole.DestructiveRole)
            QtCore.QTimer.singleShot(0, target.click)
            return confirm(box)

        with patch.object(Q.QDialog, 'exec', visit), patch.object(Q.QMessageBox, 'exec', pick), \
                patch.object(w, '_error') as error:
            for cancel in (True, False):
                w.dataset_actions.restore.trigger()
                error.assert_not_called()
                self.assertEqual(folder.exists(), cancel)
                self.assertEqual(w.dataset_actions.restore.isEnabled(), cancel)
                self.assertEqual(w.dataset_combo.currentData(), '1')
                self.assertTrue(Path(p.datasets[0]['path']).is_dir())
                self.assertEqual(bool(dataset_controls.removed_datasets(Project.load(p.path))), cancel)

    def test_related_annotations_match_dataset_not_just_source(self):
        from src.desktop.dataset_controls import annotation_count
        for n, ident in enumerate(('1', '2', None, '2')):
            folder = self.root/'annotations'/'sample'/'Training'/f'Annotation_{n:03d}'
            folder.mkdir(parents=True)
            (folder/'annotation.json').write_text(json.dumps(dict(context=dict(dataset_id=ident, source_id='src'))))
        self.assertEqual(annotation_count(self.project, '2'), 2)
        self.assertEqual(annotation_count(self.project, '1'), 1)
        (folder/'annotation.json').write_text('{')
        self.assertIsNone(annotation_count(self.project, '2'))

    def test_busy_and_unselected_project_do_not_modify_datasets(self):
        w = self.w
        w._set_busy(True)
        self.assertFalse(w.dataset_actions.isEnabled())
        w._set_busy(False)
        self.assertTrue(w.dataset_actions.isEnabled())
        w._project_selected = False
        w._update_import_buttons()
        self.assertFalse(w.dataset_actions.isEnabled())
        self.assertEqual(len(self.project.datasets), 2)
