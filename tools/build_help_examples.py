"""Build local picture examples from disposable Qt fixtures. Run as a module offscreen."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from src.desktop import fiber_dialog, help_targets
from src.desktop.i18n import tr
from src.desktop.main_window import MainWindow
from src.desktop.qt import QtCore, QtWidgets as Q
from src.desktop.widgets import image_pool
from test.test_fiber_measurements import FiberFixture
from test.test_tile_wall_review import WallReviewWorkflowTests

ROOT = Path(__file__).resolve().parents[1] / 'src/desktop/assets/guides'


def settle():
    for _ in range(3):
        Q.QApplication.processEvents()
        image_pool().waitForDone(5000)
        QtCore.QThread.msleep(55)


def build(lang):
    index = {}
    folder = ROOT / lang
    folder.mkdir(parents=True, exist_ok=True)

    def capture(window, name, **widgets):
        settle()
        frame = window.grab().toImage()
        if frame.size() != window.size() or not frame.save(str(folder / (name + '.png'))):
            raise RuntimeError(name)
        for key, widget in widgets.items():
            rect = help_targets.target_rect(widget, key) if key in help_targets.TARGETS else widget.rect()
            if not widget.isVisible() or rect.isEmpty():
                raise ValueError(key)
            rect.moveTopLeft(widget.mapTo(window, rect.topLeft()))
            if not window.rect().contains(rect):
                raise ValueError((key, rect))
            index[key] = [name, *rect.getRect()]

    t = FiberFixture()
    try:
        generate(t, lang, capture, folder, index)
    finally:
        t.doCleanups()


def generate(t, lang, capture, folder, index):
    t.setUp()
    t.project.active_dataset_id = 'ds'
    t.dataset['reviewed'] = True
    t.project.save()
    prefs = QtCore.QSettings(str(t.root/'prefs.ini'), QtCore.QSettings.Format.IniFormat)
    main = MainWindow(t.project, language=lang, preferences=prefs)
    main.resize(1440, 940)
    t.addCleanup(main.close)
    main.show()
    settle()

    def page(number, name, *keys):
        main.sidebar.setCurrentRow(number)
        settle()
        capture(main, name, **{k: help_targets.resolve(main, k) for k in keys})

    with patch.object(main, 'start_job'):
        page(2, 'tiles', 'wall_review', 'boundary_map')
        records = [dict(r, excluded=(i == 0)) for i, r in enumerate(main._tile_records)]
        with patch.object(main, '_tile_records', records):
            main.tile_filter.setCurrentIndex(main.tile_filter.findData('excluded'))
            main.tile_list.setCurrentRow(0)
            page(2, 'excluded', 'tile_filter', 'tile_list', 'tile_restore')
        main.tile_filter.setCurrentIndex(0)
    main.sidebar.setCurrentRow(4)
    settle()
    capture(main, 'results', charts_window=main.analytics.open_charts,
            export_table=help_targets.resolve(main, 'export_table'),
            export_visible=help_targets.resolve(main, 'export_visible'),
            export_excel=help_targets.resolve(main, 'export_excel'))
    main.sidebar.setCurrentRow(3)
    main.object_modes.setCurrentIndex(2)
    main.objects_page.show_key(*t.key)
    for _ in range(20):
        settle()
        if main.objects_page.features.width_label.isVisible():
            break
    features = main.objects_page.features
    capture(main, 'features', fiber=features.fiber_button, dimensions=features.width_label)
    index['dimensions'][1:] = features.width_label.geometry().united(features.length.geometry()).translated(
        features.width_label.parentWidget().mapTo(main, QtCore.QPoint())).getRect()
    d = fiber_dialog.FiberDialog(main, t.project, t.data)
    d.resize(1280, 800)
    d.show()
    capture(d, 'axis', **{k: w for k, (w, _) in d._instructions().items()
                          if k in ('canvas', 'step', 'radius', 'whole', 'calculate')},
            reset_axis=d.reset, graph_button=d.graph_button)
    d.calculate.click()
    if not d.result:
        raise RuntimeError('Missing example calculation')
    capture(d, 'measured', length=d.length, tabs=d.tabs.tabBar(), save_button=d.save_button,
            profile=d.profile)
    def confirm_path(parent, message):
        buttons = Q.QMessageBox.StandardButton
        box = Q.QMessageBox(Q.QMessageBox.Icon.Question, tr('Fiber · 2D'), message,
                           buttons.Yes | buttons.No, parent)
        box.button(buttons.Yes).setText(tr('Yes'))
        box.button(buttons.No).setText(tr('No'))
        box.show()
        capture(box, 'confirm', confirm_path=box.button(buttons.Yes))
        box.close()
        return True

    with patch.object(fiber_dialog, '_ask', confirm_path):
        d.save_button.click()
    if not d.version:
        raise RuntimeError('Missing example version')
    d.tabs.setCurrentWidget(d.compare)
    capture(d, 'version', restore_version=d.restore_button, export_fiber=d.export_button,
            compare_tab=d.tabs.tabBar(), reference=d.compare.length, units=d.compare.units)
    index['compare_tab'][1:] = d.tabs.tabBar().tabRect(3).translated(
        d.tabs.tabBar().mapTo(d, QtCore.QPoint())).getRect()
    d.close()
    features.request_dimensions(t.project, 'ds', t.key)
    for _ in range(20):
        settle()
        if features.width_label.isVisible():
            break
    capture(main, 'confirmed', return_card=features.width_label)
    index['return_card'][1:] = features.width_label.geometry().united(features.length.geometry()).translated(
        features.width_label.parentWidget().mapTo(main, QtCore.QPoint())).getRect()
    main.object_modes.setCurrentIndex(0)
    main.objects_page.masks.select_mode('manual')
    settle()
    editor = main.objects_page.masks.editor
    pixels = editor.session.image
    editor.session.create_object(mask=(pixels == pixels[editor.session.valid].max()) & editor.session.valid)
    editor.session.set_class(1)
    editor._refresh()
    page(3, 'mask', 'mask_draw', 'mask_class', 'mask_confirm', 'mask_ruler', 'mask_manual', 'mask_auto')
    ruler = editor.viewer.ruler_button
    menu = ruler.menu()
    menu.adjustSize()
    menu.show()
    settle()
    menu.grab().save(str(folder/'ruler.png'))
    index['polyline'] = ['ruler', *menu.actionGeometry(ruler.actions_by_key['Polyline ruler']).getRect()]
    menu.close()
    editor.session.confirm()
    buttons = Q.QMessageBox.StandardButton
    prompt = Q.QMessageBox(Q.QMessageBox.Icon.Question, tr('Features'),
                           tr('Publish all reviewed objects in this region ({n}) and open Features for the selected mask? Choose No to view existing measurements only.', n=1),
                           buttons.Yes | buttons.No | buttons.Cancel, main)
    for button, text in ((buttons.Yes, 'Yes'), (buttons.No, 'No'), (buttons.Cancel, 'Cancel')):
        prompt.button(button).setText(tr(text))
    prompt.show()
    capture(prompt, 'publish', publish=prompt.button(buttons.Yes))
    prompt.close()
    wall = WallReviewWorkflowTests()
    wall.app = Q.QApplication.instance()
    wall.setUp()
    dialog = wall.open_dialog()
    dialog.resize(1240, 800)
    settle()
    dialog.include_border.setChecked(False)
    wall.click_outline(dialog, [(5, 2), (90, 2), (90, 97), (5, 97)])
    capture(dialog, 'outline', outline=dialog.overview, border=dialog.include_border, scan=dialog.scan,
            boundaries=dialog.boundaries)
    dialog.scan.click()
    wall.drain()
    dialog.boundaries.click()
    wall.drain()
    capture(dialog, 'candidates', candidates=dialog.overview, apply_tiles=dialog.apply)
    wall.doCleanups()
    main.close()
    settle()
    (folder/'targets.json').write_text(json.dumps(index, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_SCALE_FACTOR'] = '1'
    app = Q.QApplication([])
    for language in ('en', 'ru', 'he'):
        build(language)
