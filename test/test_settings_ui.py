"""Invalid user edits must remain recoverable without damaging a project."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.default_settings import APPEARANCE_DEFAULTS, FACTORY_DEFAULTS
from src.desktop.qt import QtCore, QtWidgets, BINDING
from src.desktop.project import Project, atomic_json
from src.desktop.main_window import MainWindow
from src.desktop.widgets import image_pool

if BINDING == 'PySide6':
    from PySide6 import QtTest
else:
    from PyQt6 import QtTest


class SettingsUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        from src.desktop.i18n import get_language, set_language
        self.addCleanup(set_language, get_language())
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.project = Project.create(self.root/'project.json')
        self.preferences = QtCore.QSettings(str(self.root/'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        self.windows = []

    def window(self, project=None, language='en'):
        window = MainWindow(project or self.project, preferences=self.preferences, language=language)
        self.windows.append(window)
        window.show()
        self.app.processEvents()
        return window

    def tearDown(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        image_pool().waitForDone(5000)
        self.app.processEvents()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.temporary.cleanup()

    def test_auto_protection_retains_manual_factor_across_languages(self):
        window = self.window()
        window._settings_fields['otsu_safety_factor'].setValue(.32)
        window._settings_fields['auto_protection'].setChecked(True)
        for language in ('en', 'ru', 'he'):
            window.set_language(language)
            self.assertTrue(window.collect_settings()['auto_protection'])
            self.assertFalse(window._settings_fields['otsu_safety_factor'].isEnabled())
            self.assertTrue(window._settings_fields['auto_protection'].toolTip())
        window._settings_fields['auto_protection'].setChecked(False)
        self.assertTrue(window._settings_fields['otsu_safety_factor'].isEnabled())
        self.assertAlmostEqual(window.collect_settings()['otsu_safety_factor'], .32)

    def test_button_colors_are_searchable_and_fit_all_languages_at_large_scale(self):
        from src.desktop.editor_preferences import read_profile
        from src.desktop.settings_dialog import SettingsDialog

        window = self.window()
        for language, title in (('en', 'Colored buttons'), ('ru', 'Цветные кнопки'), ('he', 'כפתורים צבעוניים')):
            window.set_language(language)
            for scale in (100, 200):
                with self.subTest(language=language, scale=scale):
                    self.preferences.setValue('appearance/scale', str(scale))
                    window.resize(1140 * scale // 100, 760 * scale // 100)
                    window._update_interface_scale()
                    self.assertEqual(window._ui_scale, scale / 100)
                    dialog = SettingsDialog(window, window.collect_settings(), window._calibration_mode,
                                            read_profile(self.preferences), window._factory_profile)
                    dialog.show()
                    dialog._filter(title)
                    self.app.processEvents()
                    self.assertIs(dialog.tabs.currentWidget(), dialog.appearance)
                    button = dialog.button_colors
                    self.assertTrue(button.isVisible())
                    self.assertEqual(button.isChecked(), APPEARANCE_DEFAULTS['button_colors'])
                    self.assertTrue(button.isChecked())
                    self.assertEqual(button.text(), title)
                    self.assertEqual(button.property('helpKey'), 'button_colors')
                    self.assertIn('+', button.accessibleDescription())
                    self.assertIn('−', button.accessibleDescription())
                    note = dialog.appearance.findChild(QtWidgets.QLabel, 'muted')
                    self.assertEqual(note.text(), button.accessibleDescription())
                    self.assertFalse(button.geometry().intersects(note.geometry()))
                    self.assertGreaterEqual(note.height(), note.heightForWidth(note.width()))
                    self.assertTrue(dialog.appearance.rect().contains(note.geometry()))
                    self.assertTrue(dialog.appearance.rect().contains(button.geometry()))
                    dialog.reject()
                    dialog.deleteLater()

    def test_button_color_reset_is_limited_to_appearance_draft(self):
        from src.desktop.editor_preferences import read_profile
        from src.desktop.settings_dialog import SettingsDialog

        self.preferences.setValue('appearance/button_colors', False)
        self.preferences.setValue('appearance/scale', '125')
        window = self.window()
        dialog = SettingsDialog(window, window.collect_settings(), window._calibration_mode,
                                read_profile(self.preferences), window._factory_profile)
        before = dialog.result_values.copy()
        dialog.show()
        dialog.activateWindow()
        dialog._filter('button_colors')
        self.app.processEvents()
        self.assertIs(dialog.tabs.currentWidget(), dialog.appearance)
        self.assertFalse(dialog.button_colors.isChecked())
        dialog.button_colors.setFocus()
        self.app.processEvents()
        dialog._reset(True)
        self.assertTrue(dialog.button_colors.isChecked())
        self.assertEqual(dialog.ui_scale.currentData(), '125')
        dialog.button_colors.click()
        dialog.tabs.setCurrentWidget(dialog._tabs['processing'])
        dialog._reset(False)
        self.assertFalse(dialog.button_colors.isChecked())
        dialog.tabs.setCurrentWidget(dialog.appearance)
        dialog._reset(False)
        self.assertTrue(dialog.button_colors.isChecked())
        self.assertEqual(dialog.ui_scale.currentData(), 'auto')
        self.assertEqual(dialog.result_values, before)
        dialog.reject()
        self.assertFalse(self.preferences.value('appearance/button_colors', True, type=bool))
        self.assertEqual(self.preferences.value('appearance/scale'), '125')
        dialog.deleteLater()

    def test_button_colors_persist_only_when_settings_are_accepted(self):
        key = 'appearance/button_colors'
        states = []

        def toggle(window, *, accept):
            def edit():
                dialog = self.app.activeModalWidget()
                dialog.tabs.setCurrentWidget(dialog.appearance)
                states.append(dialog.button_colors.isChecked())
                dialog.button_colors.click()
                if accept:
                    dialog.ok.click()
                else:
                    dialog.reject()

            QtCore.QTimer.singleShot(0, edit)
            window.open_settings()

        window = self.window()
        before = window.collect_settings()
        toggle(window, accept=False)
        self.assertTrue(self.preferences.value(key, True, type=bool))
        self.assertIs(window.property('buttonColors'), True)
        toggle(window, accept=True)
        self.assertFalse(self.preferences.value(key, True, type=bool))
        self.assertIs(window.property('buttonColors'), False)
        self.assertEqual(window.collect_settings(), before)
        window.close()
        self.preferences = QtCore.QSettings(str(self.root/'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        reopened = self.window(Project.load(self.project.path))
        toggle(reopened, accept=False)
        self.assertFalse(self.preferences.value(key, True, type=bool))
        self.assertIs(reopened.property('buttonColors'), False)
        toggle(reopened, accept=True)
        self.assertTrue(self.preferences.value(key, False, type=bool))
        self.assertIs(reopened.property('buttonColors'), True)
        self.assertEqual(states, [True, True, False, False])
        self.assertEqual(reopened.collect_settings(), before)

    def test_actual_even_kernel_reopens_with_exact_backup_and_other_values_preserved(self):
        original = self.project.to_dict()
        original['settings'].update(buffer_kernel_size=6, gamma=1.6)
        atomic_json(self.project.path, original)
        before = Path(self.project.path).read_bytes()
        window = self.window(Project.load(self.project.path))
        self.assertTrue(window._recovery_report['changed'])
        self.assertEqual(Path(window._recovery_report['backup_path']).read_bytes(), before)
        self.assertEqual(window._settings_fields['buffer_kernel_size'].value(), 5)
        self.assertEqual(window._settings_fields['gamma'].value(), 1.6)
        self.assertFalse(window.settings_feedback.isHidden())
        recovered = Project.load(self.project.path)
        self.assertEqual(recovered.settings['gamma'], 1.6)
        self.assertEqual(recovered.sources, original['sources'])
        self.assertEqual(recovered.datasets, original['datasets'])

    def test_invalid_draft_is_explained_and_cannot_be_saved_or_started(self):
        window = self.window()
        before = Path(self.project.path).read_bytes()
        field = window._settings_fields['buffer_kernel_size']
        field.stepUp()
        self.assertEqual(field.value(), 7)
        field.setValue(6)
        self.assertTrue(field.property('invalidSetting'))
        self.assertFalse(window.save_button.isEnabled())
        self.assertIn('odd', window.settings_feedback_text.text())
        with patch.object(QtWidgets.QMessageBox, 'warning') as warning:
            window.save_project()
            self.assertFalse(window.start_job('preview', settings=window.collect_settings()))
        warning.assert_not_called()
        self.assertIsNone(window.process)
        self.assertFalse((self.root/'jobs').exists())
        self.assertEqual(Path(self.project.path).read_bytes(), before)
        window.close()
        self.assertEqual(Path(self.project.path).read_bytes(), before)
        reopened = self.window(Project.load(self.project.path))
        self.assertEqual(reopened._settings_fields['buffer_kernel_size'].value(), 5)

    def test_restore_saved_and_factory_settings_are_separate_from_the_reference(self):
        self.project.settings['gamma'] = 1.6
        self.project.settings.update(oversized_policy='error', seam_repulsion_power=2.5, animation_max_trial_frames=40)
        self.project.save()
        window = self.window()
        window._settings_fields['gamma'].setValue(2.0)
        window.show_help('gamma')
        guide = window._help_center
        self.assertEqual(guide.current_settings['gamma'], 2.0)
        self.assertEqual(FACTORY_DEFAULTS['gamma'], 1.2)
        window.restore_factory_settings()
        self.assertEqual(window.collect_settings()['gamma'], 1.2)
        self.assertEqual(window.collect_settings()['oversized_policy'], 'preserve')
        self.assertEqual(window.collect_settings()['seam_repulsion_power'], 1.5)
        self.assertEqual(window.collect_settings()['animation_max_trial_frames'], 24)
        self.assertEqual(Project.load(self.project.path).settings['gamma'], 1.6)
        window.restore_saved_settings()
        self.assertEqual(window.collect_settings()['gamma'], 1.6)
        self.assertEqual(window.collect_settings()['oversized_policy'], 'error')
        self.assertEqual(FACTORY_DEFAULTS['gamma'], 1.2)

    def test_settings_recall_personal_defaults_after_reopening(self):
        window = self.window()

        def save_default():
            dialog = self.app.activeModalWidget()
            dialog._rows['processing']['gamma'][-1].setText('1.7')
            dialog._rows['processing']['calibration_mode'][-1].setCurrentIndex(1)
            dialog._rows['processing']['pixel_size_um'][-1].setText('0.42')
            dialog.personal.click()
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, save_default)
        window.open_settings()
        window._settings_fields['gamma'].setValue(2.3)
        window.save_project()
        window.close()
        self.preferences = QtCore.QSettings(str(self.root/'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        reopened = self.window(Project.load(self.project.path))
        self.assertEqual(reopened.collect_settings()['gamma'], 2.3)

        def use_default():
            dialog = self.app.activeModalWidget()
            button = dialog.findChild(QtWidgets.QPushButton, 'loadPersonalDefaults')
            if button is None:
                dialog.reject()
                return
            button.click()
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, use_default)
        reopened.open_settings()
        self.assertEqual(reopened.collect_settings()['gamma'], 1.7)
        self.assertEqual(reopened.collect_settings()['pixel_size_um'], 0.42)
        self.assertEqual(reopened._calibration_mode, 'manual')
        reopened.restore_factory_settings()
        self.assertEqual(reopened.collect_settings()['gamma'], FACTORY_DEFAULTS['gamma'])
        self.assertEqual(reopened._calibration_mode, 'auto')
        self.assertEqual(reopened.calibration_mode_combo.currentData(), 'auto')
        reopened.restore_saved_settings()
        self.assertEqual(reopened.collect_settings()['pixel_size_um'], 0.42)
        self.assertEqual(reopened._calibration_mode, 'manual')

    def test_pair_defaults_apply_to_new_editors_and_reset_without_changing_pipeline(self):
        from src.default_settings import TILE_PAIR_DEFAULTS
        from src.desktop.training_editor import TrainingEditor
        from src.desktop.editor_preferences import read_profile
        window = self.window()
        before = window.collect_settings()
        self.assertEqual({key: read_profile(self.preferences)['mask'][key] for key in TILE_PAIR_DEFAULTS},
                         dict(compare_tile_pixels=False, confirm_on_both_tiles=False))

        def set_options(reset=False):
            dialog = self.app.activeModalWidget()
            dialog.tabs.setCurrentWidget(dialog._tabs['mask'])
            if reset:
                dialog._reset(False)
            else:
                for key in (*TILE_PAIR_DEFAULTS, 'annotate_native_tiles', 'export_native_dataset'):
                    dialog._rows['mask'][key][-1].click()
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, set_options)
        window.open_settings()
        first = TrainingEditor(self.project, parent=window)
        self.assertFalse(first.sam_grid.prefer_model)
        self.assertTrue(read_profile(self.preferences)['mask']['export_native_dataset'])
        self.assertTrue(first.pair.compare.isChecked())
        self.assertTrue(first.pair.auto_save.isChecked())
        self.assertTrue(first.pair.isHidden())
        first.close()
        QtCore.QTimer.singleShot(0, lambda: set_options(True))
        window.open_settings()
        second = TrainingEditor(self.project, parent=window)
        self.assertTrue(second.sam_grid.prefer_model)
        self.assertFalse(read_profile(self.preferences)['mask']['export_native_dataset'])
        self.assertFalse(second.pair.compare.isChecked())
        self.assertFalse(second.pair.auto_save.isChecked())
        second.close()
        self.assertEqual(window.collect_settings(), before)

    def test_valid_saved_values_are_not_silently_clamped_or_rounded(self):
        self.project.settings.update(gamma=12.123456789, target_size=16, buffer_kernel_size=151)
        self.project.save()
        window = self.window()
        self.assertEqual(window.collect_settings()['gamma'], 12.123456789)
        self.assertEqual(window._settings_fields['target_size'].value(), 16)
        self.assertEqual(window._settings_fields['buffer_kernel_size'].value(), 151)
        window.close()
        saved = Project.load(self.project.path).settings
        self.assertEqual(saved['gamma'], 12.123456789)
        self.assertEqual(saved['target_size'], 16)
        self.assertEqual(saved['buffer_kernel_size'], 151)

    def test_local_factory_settings_persist_and_reset_only_when_different(self):
        window = self.window()

        def save_factory():
            dialog = self.app.activeModalWidget()
            checkbox = dialog.findChild(QtWidgets.QCheckBox, 'saveFactorySettings')
            if checkbox is None:
                dialog.reject()
                return
            dialog._rows['processing']['gamma'][-1].setText('1.8')
            dialog._rows['processing']['calibration_mode'][-1].setCurrentIndex(1)
            dialog._rows['processing']['pixel_size_um'][-1].setText('0.40')
            checkbox.setChecked(True)
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, save_factory)
        window.open_settings()
        self.assertEqual(window.collect_settings()['gamma'], 1.8)
        self.assertFalse(window.restore_defaults_action.isEnabled())
        window._settings_fields['gamma'].setValue(2.3)
        self.assertTrue(window.restore_defaults_action.isEnabled())
        window.save_project()
        window.close()

        self.preferences = QtCore.QSettings(str(self.root/'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        reopened = self.window(Project.load(self.project.path))
        reopened.restore_defaults_action.trigger()
        self.assertEqual(reopened.collect_settings()['gamma'], 1.8)
        self.assertEqual(reopened.collect_settings()['pixel_size_um'], 0.40)
        self.assertEqual(reopened.calibration_mode_combo.currentData(), 'manual')
        self.assertFalse(reopened.restore_defaults_action.isEnabled())
        self.assertEqual(FACTORY_DEFAULTS['gamma'], 1.2)

    def test_straight_search_sliders_roundtrip_and_validate_against_tile_size(self):
        window = self.window(language='he')
        fields = window._settings_fields
        left = window._straight_shift_sliders['straight_shift_left']
        right = window._straight_shift_sliders['straight_shift_right']
        self.assertEqual((left.maximum(), right.maximum()), (750, 38))
        self.assertEqual(left.layoutDirection(), QtCore.Qt.LayoutDirection.LeftToRight)
        self.assertEqual(left.value(), 750)
        self.assertIsNone(window.collect_settings()['straight_shift_left'])
        left.setValue(21)
        fields['straight_shift_right'].setValue(12)
        self.assertEqual(right.value(), 12)
        self.assertEqual(fields['straight_shift_left'].value(), 21)
        self.assertEqual(left.property('helpKey'), 'straight_shift_left')
        self.assertEqual(right.property('helpKey'), 'straight_shift_right')
        fields['target_size'].setValue(200)
        self.assertEqual((left.maximum(), right.maximum()), (100, 5))
        self.assertEqual(window.collect_settings()['straight_shift_right'], 12)
        self.assertFalse(window.save_button.isEnabled())
        right.setValue(4)
        self.assertTrue(window.save_button.isEnabled())
        window.save_project()
        saved = Project.load(self.project.path).settings
        self.assertEqual((saved['straight_shift_left'], saved['straight_shift_right']), (21, 4))
        window.restore_factory_settings()
        self.assertIsNone(window.collect_settings()['straight_shift_left'])
        self.assertEqual((left.value(), right.value()), (750, 0))

    def test_window_end_refreshes_slider_and_keeps_invalid_draft_visible(self):
        window = self.window(language='ru')
        end = window._settings_fields['search_window_end']
        right = window._straight_shift_sliders['straight_shift_right']
        self.assertEqual(end.property('helpKey'), 'search_window_end')
        self.assertIsNone(window.collect_settings()['search_window_end'])
        end.setValue(1400)
        self.assertEqual(right.maximum(), 100)
        right.setValue(100)
        window.save_project()
        saved = Project.load(self.project.path).settings
        self.assertEqual((saved['search_window_end'], saved['straight_shift_right']), (1400, 100))
        end.setValue(1462)
        self.assertEqual(right.maximum(), 38)
        self.assertEqual(window.collect_settings()['straight_shift_right'], 100)
        self.assertFalse(window.save_button.isEnabled())
        window.restore_factory_settings()
        self.assertIsNone(window.collect_settings()['search_window_end'])
        self.assertEqual((right.maximum(), right.value()), (38, 0))

    def test_adding_a_source_keeps_unsaved_draft_but_saves_only_valid_settings(self):
        import numpy as np
        import tifffile
        source = self.root/'source.tif'
        tifffile.imwrite(source, np.zeros((32, 40), dtype=np.uint8), metadata={'axes':'YX'})
        window = self.window()
        window._settings_fields['gamma'].setValue(1.8)
        window._settings_fields['buffer_kernel_size'].setValue(6)
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=([str(source)], 'TIFF')):
            window.add_sources()
        self.assertIsNotNone(window.process)
        timer = QtCore.QElapsedTimer()
        timer.start()
        while window.process is not None and timer.elapsed() < 20000:
            self.app.processEvents()
            QtTest.QTest.qWait(10)
        self.assertIsNone(window.process, 'TIFF import worker did not finish')
        self.assertIsNone(window._job_error)
        self.assertEqual(window.collect_settings()['gamma'], 1.8)
        self.assertEqual(window.collect_settings()['buffer_kernel_size'], 6)
        saved = Project.load(self.project.path)
        self.assertEqual(saved.settings['gamma'], 1.2)
        self.assertEqual(saved.settings['buffer_kernel_size'], 5)
        self.assertEqual(len(saved.sources), 1)

    def test_badge_and_f1_open_the_relevant_parameter_without_hover(self):
        window = self.window()
        window.sidebar.setCurrentRow(1)
        dock = window._workspaces['preparation'].panels['settings']
        dock.widget().ensureWidgetVisible(window._settings_fields['gamma'])
        badge = next(label for label in window.findChildren(QtWidgets.QLabel, 'helpBadge')
                     if label.property('helpKey') == 'gamma')
        QtTest.QTest.mouseClick(badge, QtCore.Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(window._help_center._current_parameter, 'gamma')
        window._help_center.close()
        window.activateWindow()
        self.app.processEvents()
        window._settings_fields['gamma'].setFocus()
        QtTest.QTest.keyClick(window._settings_fields['gamma'], QtCore.Qt.Key.Key_F1)
        self.app.processEvents()
        self.assertTrue(window._help_center.isVisible())
        self.assertEqual(window._help_center._current_parameter, 'gamma')
        window._help_center.close()
        dock.setFloating(True)
        dock.activateWindow()
        dock.widget().ensureWidgetVisible(window._settings_fields['gamma'])
        QtTest.QTest.qWait(40)
        window._settings_fields['gamma'].setFocus()
        self.app.processEvents()
        QtTest.QTest.keyClick(window._settings_fields['gamma'], QtCore.Qt.Key.Key_F1)
        self.app.processEvents()
        self.assertTrue(window._help_center.isVisible())
        self.assertEqual(window._help_center._current_parameter, 'gamma')

    def test_hebrew_keeps_bad_draft_safe_and_numbers_and_images_left_to_right(self):
        window = self.window()
        window._settings_fields['buffer_kernel_size'].setValue(6)
        window.set_language('he')
        self.app.processEvents()
        self.assertEqual(window.language, 'he')
        self.assertEqual(window.layoutDirection(), QtCore.Qt.LayoutDirection.RightToLeft)
        self.assertEqual(window._settings_fields['gamma'].layoutDirection(), QtCore.Qt.LayoutDirection.LeftToRight)
        self.assertEqual(window.object_view.view.layoutDirection(), QtCore.Qt.LayoutDirection.LeftToRight)
        self.assertEqual(window._settings_fields['gamma'].locale().name(), 'he_IL')
        self.assertEqual(window._settings_fields['buffer_kernel_size'].value(), 6)
        self.assertFalse(window.save_button.isEnabled())
        window.show_help('buffer_kernel_size')
        self.assertEqual(window._help_center.language, 'he')
        self.assertEqual(window._help_center.layoutDirection(), QtCore.Qt.LayoutDirection.RightToLeft)
        window.close()
        self.assertEqual(Project.load(self.project.path).settings['buffer_kernel_size'], 5)
        reopened = self.window(Project.load(self.project.path), language=None)
        self.assertEqual(reopened.language, 'he')


if __name__ == '__main__':
    unittest.main()
