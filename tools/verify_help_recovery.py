"""Reproduce safe settings recovery and the trilingual in-app manual.

Uses a temporary project with the same invalid even-kernel edit reported by
the owner. It does not process or modify source TIFFs or prepared datasets.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.default_settings import DEFAULTS_VERSION, FACTORY_DEFAULTS
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.project import Project, atomic_json
from src.desktop.main_window import MainWindow
from src.desktop.help_center import TOPICS
from src.desktop.widgets import image_pool
from src.desktop.storage_names import new_version


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    output = new_version(ROOT/'data/validation', 'Help_recovery')
    app = QtWidgets.QApplication([])
    stats = dict(defaults_version=DEFAULTS_VERSION, parameter_count=len(FACTORY_DEFAULTS),
                 application_topics=len(TOPICS), languages=['en', 'ru', 'he'])
    with tempfile.TemporaryDirectory(prefix='verification_', dir=output) as directory:
        base = Path(directory)
        project = Project.create(base/'project.json', 'Help and recovery verification')
        damaged = project.to_dict()
        damaged['settings'].update(buffer_kernel_size=6, gamma=1.6)
        atomic_json(project.path, damaged)
        # Compare exact bytes, so the check covers the original invalid value
        # and verifies that the backup was not generated from repaired state.
        broken_bytes = Path(project.path).read_bytes()
        preferences = QtCore.QSettings(str(base/'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        window = MainWindow(Project.load(project.path), preferences=preferences)
        window.show()
        window.show_log.setChecked(False)
        try:
            app.processEvents()
            recovery = window._recovery_report or {}
            stats['invalid_startup_recovered'] = recovery.get('changed', False)
            if not stats['invalid_startup_recovered']:
                raise AssertionError('Startup did not repair the invalid buffer kernel size.')
            if not recovery.get('backup_path'):
                raise AssertionError('Startup repaired settings without reporting the backup path.')
            stats['exact_original_backup'] = Path(recovery['backup_path']).read_bytes() == broken_bytes
            if not stats['exact_original_backup']:
                raise AssertionError('The recovery backup differs from the original project bytes.')
            settings = window.collect_settings()
            if settings['gamma'] != 1.6:
                raise AssertionError(f"Recovery changed gamma from 1.6 to {settings['gamma']!r}.")
            if settings['buffer_kernel_size'] != 5:
                raise AssertionError(f"Recovery returned kernel size {settings['buffer_kernel_size']!r}, expected 5.")
            window.grab().save(str(output/'recovery_en.png'))
            window.sidebar.setCurrentRow(1)
            window._settings_fields['buffer_kernel_size'].setValue(6)
            if window.save_button.isEnabled():
                raise AssertionError('Save remained enabled for an invalid even kernel size.')
            window.set_language('ru')
            panel = window._workspaces['preparation'].panels['settings'].widget()
            panel.ensureWidgetVisible(window._settings_fields['buffer_kernel_size'])
            app.processEvents()
            window.grab().save(str(output/'invalid_edit_ru.png'))
            window.show_help('buffer_kernel_size')
            app.processEvents()
            guide = window._help_center
            guide.grab().save(str(output/'parameter_reference_ru.png'))
            guide.open_topic('getting_started')
            app.processEvents()
            guide.grab().save(str(output/'application_help_ru.png'))
            guide.close()
            window.set_language('he')
            app.processEvents()
            stats['hebrew_rtl'] = window.layoutDirection() == QtCore.Qt.LayoutDirection.RightToLeft
            stats['numeric_inputs_ltr'] = all(field.layoutDirection() == QtCore.Qt.LayoutDirection.LeftToRight
                for field in window._settings_fields.values() if isinstance(field, QtWidgets.QAbstractSpinBox))
            window.grab().save(str(output/'invalid_edit_he.png'))
            window.show_help('getting_started')
            app.processEvents()
            guide.grab().save(str(output/'application_help_he.png'))
            guide.open_parameter('gamma')
            app.processEvents()
            guide.grab().save(str(output/'parameter_reference_he.png'))
            stats['factory_default_stays_fixed'] = FACTORY_DEFAULTS['gamma'] == 1.2
            stats['current_value_separate'] = guide.current_settings['gamma'] == 1.6
            window.close()
            app.processEvents()
            saved = Project.load(project.path)
            stats['invalid_draft_not_saved'] = saved.settings['buffer_kernel_size'] == 5
            stats['other_valid_value_preserved'] = saved.settings['gamma'] == 1.6
            failed = [key for key, value in stats.items() if value is False]
            if failed:
                raise AssertionError('Help and recovery checks failed for ' + ', '.join(failed))
        finally:
            window.close()
            image_pool().waitForDone(5000)
            app.processEvents()
    (output/'verification.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == '__main__':
    main()
