"""Exercise the desktop workflow on a synthetic TIFF and isolated preferences.

Run with the scientific Python from the repository root. Screenshots and a
verification report go to data/validation/Interface_check_NNN by default.
Pass --output-parent to store those artifacts elsewhere.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
import tifffile
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.main_window import MainWindow
from src.desktop.object_workspace import GALLERY, OBJECTS
from src.desktop.project import Project
from src.desktop.widgets import image_pool
from src.desktop import service
from src.desktop.storage_names import new_version


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-parent', type=Path, default=ROOT / 'data/validation')
    output = new_version(parser.parse_args().output_parent, 'Interface_check')
    app = QtWidgets.QApplication([])
    stats = dict(source='Synthetic TIFF 260 × 220', expert_labels_assigned=False)

    def pump(predicate, timeout=60):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            app.processEvents()
            if predicate():
                return
            time.sleep(.01)
        raise TimeoutError('UI verification timed out')

    def capture(widget, filename):
        if not widget.grab().save(str(output / filename)):
            raise OSError('Could not save screenshot ' + filename)

    def finish_thumbnails():
        # Only visible cards are decoded. The count depends on the panel size,
        # so wait for the bounded visible batches instead of a fixed total.
        for _ in range(4):
            app.processEvents()
            image_pool().waitForDone(3000)
            app.processEvents()

    with tempfile.TemporaryDirectory(prefix='ui_') as directory:
        base = Path(directory)
        image = np.zeros((220, 260), np.uint8)
        for y in (40, 110, 180):
            for x in (40, 120, 200):
                cv2.circle(image, (x, y), 8, 230, -1)
        sample = base / 'synthetic.tif'
        tifffile.imwrite(sample, image, metadata={'axes': 'YX'})
        before = sample.read_bytes()
        project = Project.create(base / 'project.json', 'Synthetic UI verification')
        project.settings.update(target_size=128, overview_size=300, tophat_radius=8,
                                bilateral_d=3, bridge_kernel_size=3, buffer_kernel_size=3)
        service.add_sources(project, [sample])
        preferences = QtCore.QSettings(str(base / 'preferences.ini'), QtCore.QSettings.Format.IniFormat)
        window = MainWindow(project, language='en', preferences=preferences)
        window.show()
        window.show_log.setChecked(False)
        window.source_table.selectRow(0)
        try:
            window._settings_fields['enable_gamma'].setChecked(False)
            window.sidebar.setCurrentRow(1)
            window.preview_source()
            pump(lambda: window.process is None)
            if window._job_error is not None:
                raise AssertionError(f'Filter preview failed. {window.log.toPlainText()}')
            pump(lambda: window.filtered_preview.original_size != (0, 0))
            window.preview_tabs.setCurrentIndex(1)
            scroll = window._workspaces['preparation'].panels['settings'].widget()
            scroll.ensureWidgetVisible(window._settings_fields['enable_gamma'])
            app.processEvents()
            capture(window, 'filters_en.png')
            stats['filter_selection_preview'] = not window.collect_settings()['enable_gamma']
            window._settings_fields['enable_gamma'].setChecked(True)
            for action, callback in (('prepare', window.prepare_sources),
                                     ('detect', window.extract_features)):
                if action == 'detect':
                    window.objects_page.masks.select_mode('auto')
                    window.sidebar.setCurrentRow(OBJECTS)
                    if not window.detect_objects_button.isVisible():
                        raise AssertionError('The detection button is hidden in automatic mode.')
                start = time.monotonic()
                callback()
                if window.process is None:
                    raise AssertionError(f'The {action} worker did not start.')
                pump(lambda: window.process is None)
                if window._job_error is not None:
                    raise AssertionError(f'The {action} worker failed. {window.log.toPlainText()}')
                status = (window._job_result or {}).get('status')
                if status != 'completed':
                    raise AssertionError(f'The {action} worker returned status {status!r}, expected completed.')
                stats[action + '_seconds'] = round(time.monotonic() - start, 2)
            if window.sidebar.currentRow() != OBJECTS:
                raise AssertionError('The Objects page is no longer selected after detection.')
            window.object_modes.setCurrentIndex(GALLERY)
            if not window.object_gallery.isVisible():
                raise AssertionError('The object gallery is hidden after selecting gallery mode.')
            dataset = window.selected_dataset()
            stats['tiles'] = len(service.tile_records(dataset))
            stats['objects'] = len(window.results_table.rows)
            if stats['objects'] <= 0:
                raise AssertionError('Detection returned no objects for the synthetic TIFF.')
            scientific = Path(dataset['last_csv'])
            scientific_before = scientific.read_bytes()
            target = max(window.results_table.rows, key=lambda row: float(row['Aspect_Ratio']))
            window.object_gallery.select_object(target['Tile_Name'], target['Object_ID'])
            pump(lambda: window.object_view.original_size != (0, 0))
            finish_thumbnails()
            app.processEvents()
            capture(window, 'gallery_en.png')
            dialog = window.object_view.open_fullscreen()
            if dialog is None:
                raise AssertionError('The object viewer did not open a full-screen dialog.')
            app.processEvents()
            if not dialog.isFullScreen():
                raise AssertionError('The object dialog opened outside full-screen mode.')
            capture(dialog, 'object_fullscreen.png')
            window.object_view.close_fullscreen()
            dock = window._workspaces['results'].panels['preview']
            dock.setFloating(True)
            dock.resize(740, 550)
            app.processEvents()
            capture(dock, 'object_detached.png')
            window.sidebar.setCurrentRow(1)
            if not dock.isHidden():
                raise AssertionError('The detached object preview remained visible on the preparation page.')
            window.sidebar.setCurrentRow(OBJECTS)
            if window.object_modes.currentIndex() != GALLERY or not dock.isVisible():
                raise AssertionError('Returning to Objects did not restore the gallery and detached preview.')
            stats['detached_panel_stage_restore'] = True
            window._workspaces['results'].reset_layout()
            window.set_language('ru')
            pump(lambda: window.object_view.original_size != (0, 0))
            finish_thumbnails()
            app.processEvents()
            capture(window, 'gallery_ru.png')
            window.resize(1050, 710)
            app.processEvents()
            capture(window, 'gallery_small_ru.png')
            button = window.classifier.export_button
            rectangle = QtCore.QRect(button.mapTo(window, QtCore.QPoint()), button.size())
            if not window.rect().contains(rectangle):
                raise AssertionError('The export button extends beyond the resized Russian-language window.')
            stats['small_window_export_visible'] = True
            stats['scientific_csv_unchanged'] = scientific.read_bytes() == scientific_before
            stats['source_unchanged'] = before == sample.read_bytes()
            if not stats['scientific_csv_unchanged']:
                raise AssertionError('Browsing objects changed the scientific CSV.')
            if not stats['source_unchanged']:
                raise AssertionError('Browsing objects changed the source TIFF.')
            assigned = service.get_object_labels(window.selected_dataset())['assigned']
            if assigned != 0:
                raise AssertionError(f'Browsing objects assigned {assigned} manual labels, expected zero.')
        finally:
            if window.process is not None:
                window.process.kill()
                window.process.waitForFinished(5000)
            window.close()
            image_pool().waitForDone(5000)
            app.processEvents()
            window.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(window, QtCore.QEvent.Type.DeferredDelete)
    (output / 'verification.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == '__main__':
    main()
