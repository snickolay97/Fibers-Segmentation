import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np
import tifffile

from src.tile_wall import assess_tile


class WallReviewTests(unittest.TestCase):
    def setUp(self):
        self.raw = np.full((90, 130), 30, dtype=np.uint8)
        self.outline = np.array([[60, 1], [129, 1], [129, 88], [60, 88]], dtype=np.int32)
        self.box = (20, 15, 95, 75)
        self.valid = np.zeros((60, 75), dtype=bool)
        self.valid[:, :35] = True

    def assess(self, **options):
        return assess_tile(self.raw, self.box, self.valid, self.outline, 2, **options)

    def test_uses_owned_pixels_and_preserves_outside_structure(self):
        self.assertEqual(self.assess(), ('candidate', 0))
        self.raw[33:36, 30:54] = 190
        self.assertEqual(self.assess(), ('signal', 0))
        self.raw[33:36, 30:54] = 0
        self.assertEqual(self.assess(), ('signal', 0))

    def test_mixed_and_already_confirmed_objects_require_review(self):
        self.assertEqual(self.assess(protected=True), ('protected', 0))
        self.valid[:, 60:] = True
        self.assertEqual(self.assess(), ('boundary', 900))

    def test_diagonal_outline_counts_owned_pixels_on_the_source_grid(self):
        outline = np.array([[56, 40], [43, 43], [19, 38], [23, 30], [47, 3]], dtype=np.int32)
        box = (47, 40, 53, 43)
        valid = np.zeros((3, 6), dtype=bool)
        valid[1, 4:] = True
        valid[2, 2:] = True
        raster = np.zeros(self.raw.shape, dtype=np.uint8)
        cv2.fillPoly(raster, [outline], 1)
        expected = int(np.count_nonzero(valid & raster[40:43, 47:53]))
        self.assertEqual(expected, 3)
        self.assertEqual(assess_tile(self.raw, box, valid, outline, 2), ('boundary', expected))

    def test_saturation_and_low_16_bit_signal_are_preserved(self):
        self.raw[25:45, 22:40] = 255
        self.assertEqual(self.assess(), ('glare', 0))
        self.raw = np.zeros_like(self.raw, dtype=np.uint16)
        self.raw[34, 30] = 1
        self.assertEqual(self.assess(), ('signal', 0))

    def test_noise_outline_targets_only_fully_enclosed_owned_pixels(self):
        self.assertEqual(self.assess(mode='noise'), ('outside', 0))
        self.valid[:, 60:] = True
        self.assertEqual(self.assess(mode='noise'), ('boundary', 900))
        self.valid[:, :35] = False
        self.assertEqual(self.assess(mode='noise'), ('candidate', 900))
        self.assertEqual(self.assess(mode='noise', protected=True), ('protected', 900))
        self.raw[33:36, 80:94] = 190
        self.assertEqual(self.assess(mode='noise'), ('signal', 900))


class WallReviewWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from src.desktop.qt import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        from src.desktop import service
        from src.desktop.project import Project

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.project = Project.create(root / 'project.json')
        source = root / 'source.tif'
        pixels = np.full((100, 200), 30, dtype=np.uint8)
        pixels[20:25, 62:86] = 180
        tifffile.imwrite(source, pixels)
        self.project.sources = [dict(id='source', path=str(source), name='Synthetic')]
        self.base = root / 'tiles'
        (self.base / 'overview').mkdir(parents=True)
        self.records = []
        for tile_id, x in enumerate((0, 50, 100, 150), start=1):
            mask = f'valid_{tile_id}.png'
            name = f'tiles_tile_{tile_id:04d}.png'
            native = f'native_{tile_id}.png'
            valid = np.full((100, 50), 255, dtype=np.uint8)
            if tile_id == 1:
                valid.fill(0)
                valid[8:92, 8:42] = 255
            cv2.imwrite(str(self.base / mask), valid)
            cv2.imwrite(str(self.base / name), pixels[:, x:x+50])
            cv2.imwrite(str(self.base / native), pixels[:, x:x+50])
            self.records.append(dict(id=tile_id, filename=name, native_filename=native, valid_mask=mask,
                                     x1=x, y1=0, x2=x+50, y2=100, valid_pixels=int(np.count_nonzero(valid))))
        (self.base / 'overview' / 'tiles_tiles_coords.json').write_text(json.dumps(dict(
            schema_version=3, image_shape=[100, 200], tiles=self.records)), encoding='utf-8')
        annotations = root / 'annotations' / 'source' / 'Microscopy' / 'Annotation_001'
        annotations.mkdir(parents=True)
        (annotations / 'annotation.json').write_text(json.dumps(dict(
            context=dict(target=dict(kind='source', id='source'), bounds=[171, 20, 185, 40]),
            objects=[dict(reviewed=True)])), encoding='utf-8')
        self.dataset = dict(id='dataset', name='Tiles', path=str(self.base), source_id='source',
                            source_signature=service.source_signature(source), results_current=True)
        self.project.datasets = [self.dataset]

    def drain(self):
        from src.desktop.widgets import image_pool
        self.assertTrue(image_pool().waitForDone(5000))
        self.app.processEvents()

    def dispose_window(self, widget):
        # Release the Qt object tree between tests, before another window is built.
        from src.desktop.qt import QtCore
        widget.close()
        self.drain()
        widget.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(widget, QtCore.QEvent.Type.DeferredDelete)

    def open_dialog(self, project=None):
        from src.desktop.wall_review import WallReviewDialog
        project = project or self.project
        dialog = WallReviewDialog(None, project, project.get_dataset('dataset'))
        dialog.show()
        self.addCleanup(self.dispose_window, dialog)
        self.drain()
        self.assertTrue(dialog.draw.isEnabled(), dialog.status.text())
        return dialog

    def click_outline(self, dialog, points):
        from src.desktop.qt import BINDING, QtCore
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest
        view = dialog.overview.view
        for x, y in points:
            QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton,
                             pos=view.mapFromScene(QtCore.QPointF(x, y)))
        self.assertEqual(len(dialog.overview.polygon.points), len(points))

    def proposals(self, dialog):
        from src.desktop.qt import QtCore
        return {dialog.tiles.item(i).data(QtCore.Qt.ItemDataRole.UserRole)[1]: dialog.tiles.item(i)
                for i in range(dialog.tiles.count())}

    def test_window_has_resize_controls_and_a_smaller_usable_layout(self):
        from src.desktop.qt import QtCore, QtGui
        dialog = self.open_dialog()
        flags = QtCore.Qt.WindowType
        self.assertTrue(dialog.windowFlags() & flags.WindowMaximizeButtonHint)
        self.assertTrue(dialog.isSizeGripEnabled())
        dialog.setFont(QtGui.QFont(dialog.font().family(), 14))
        dialog.resize(820, 560)
        self.drain()
        self.assertEqual(dialog.size(), QtCore.QSize(820, 560))
        self.assertTrue(dialog.overview.view.isVisible())

    def test_boundaries_follow_masks_for_unchecked_checked_and_excluded_tiles(self):
        from src.desktop import service
        from src.desktop.qt import QtCore

        service.exclusion(self.project, 'dataset', [4])
        dialog = self.open_dialog()
        self.assertFalse(dialog.boundaries.isChecked())
        dialog.boundaries.click()
        self.drain()
        layer = dialog._boundary_layer
        self.assertTrue(layer.isVisible(), dialog.status.text())
        self.assertEqual(layer.acceptedMouseButtons(), QtCore.Qt.MouseButton.NoButton)
        image = layer.pixmap().toImage()
        for x in (8, 41, 50, 99, 100, 149, 150, 199):
            self.assertEqual(image.pixelColor(x, 50).alpha(), 255)
        for x in (0, 25, 75, 125, 175):
            self.assertEqual(image.pixelColor(x, 50).alpha(), 0)
        self.click_outline(dialog, [(5, 2), (90, 2), (90, 97), (5, 97)])
        dialog.scan.click()
        self.drain()
        self.assertEqual({r.tile_id for r in dialog._checked()}, {2, 3})
        self.assertTrue(layer.isVisible())
        self.assertGreater(layer.zValue(), dialog._tile_overlays[2].zValue())
        dialog.boundaries.click()
        self.assertFalse(layer.isVisible())
        self.assertEqual({r.tile_id for r in dialog._checked()}, {2, 3})
        dialog.boundaries.click()
        self.assertIs(dialog._boundary_layer, layer)
        dialog.noise_area.click()
        self.assertTrue(layer.isVisible())

    def test_draw_save_inspect_confirm_and_reopen(self):
        from src.desktop import service
        from src.desktop.project import Project
        from src.desktop.qt import QtCore

        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        self.assertFalse(dialog.overview.polygon.closed)
        self.assertTrue(dialog.save.isEnabled())
        dialog.save.click()
        self.assertTrue(dialog.overview.polygon.closed)
        dialog.scan.click()
        self.drain()
        role = QtCore.Qt.ItemDataRole.UserRole
        rows = self.proposals(dialog)
        self.assertEqual(rows[1].data(role)[0], 'candidate', dialog.status.text())
        self.assertEqual(rows[2].data(role)[0], 'signal')
        self.assertEqual(rows[4].data(role)[0], 'protected')
        checked = QtCore.Qt.CheckState.Checked
        unchecked = QtCore.Qt.CheckState.Unchecked
        self.assertEqual({tile_id for tile_id, item in rows.items() if item.checkState() == checked}, {1, 2, 3, 4})
        rows[3].setCheckState(unchecked)
        rows[2].setCheckState(unchecked)
        rows[4].setCheckState(unchecked)
        self.assertTrue(dialog.apply.isEnabled())
        self.assertTrue((self.base / self.records[0]['filename']).is_file())
        dialog.apply.click()
        self.assertEqual(dialog.result_ids, [1])
        self.assertEqual(service.exclusion(self.project, 'dataset', dialog.result_ids)['count'], 1)
        self.assertTrue((self.base / self.records[1]['filename']).is_file())
        self.assertFalse(self.dataset['results_current'])

        reopened = self.open_dialog(Project.load(self.project.path))
        self.assertTrue(reopened.overview.polygon.closed)
        self.assertTrue(reopened.scan.isEnabled())
        self.assertEqual(service.exclusion(self.project, 'dataset', [1], excluded=False)['count'], 1)

    def test_can_save_both_modes_without_a_successful_scan(self):
        from src.desktop.project import Project

        # Previously saved working contours must still be available.
        dialog = self.open_dialog()
        legacy_outline = [[105, 5], [145, 5], [145, 94], [105, 94]]
        self.project.sources[0]['wall_outlines'] = {'0:0': dict(source=dialog.identity, points=legacy_outline)}
        self.project.save()
        dialog.reject()

        dialog = self.open_dialog(self.project)
        old_working = dialog._geometry()
        self.assertTrue(old_working)
        dialog.noise_area.click()
        self.assertFalse(dialog.overview.polygon.points)
        self.click_outline(dialog, [(5, 5), (95, 5), (95, 95), (5, 95)])
        with patch.object(self.project, 'save', side_effect=PermissionError('Synthetic save error')):
            dialog.save.click()
            self.assertIn('Synthetic save error', dialog.status.text())
        self.assertEqual(self.project.sources[0]['wall_outlines']['0:0']['points'], legacy_outline)
        with patch('src.desktop.wall_review.scan_outline', side_effect=OSError('Synthetic scan error')):
            dialog.save.click()
            dialog.scan.click()
            self.drain()
            self.assertIn('Synthetic scan error', dialog.status.text())
        noise_outline = dialog._geometry()
        dialog.reject()

        reopened = self.open_dialog(Project.load(self.project.path))
        self.assertEqual(reopened._geometry(), old_working)
        reopened.noise_area.click()
        self.assertEqual(reopened._geometry(), noise_outline)

    def test_unchecking_outside_tile_updates_original_image_highlights(self):
        from src.desktop import service
        from src.desktop.qt import QtCore, QtWidgets

        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        dialog.scan.click()
        self.drain()
        rows = self.proposals(dialog)

        def visible_numbers():
            return {int(item.text()) for item in dialog.overview.scene.items()
                    if isinstance(item, QtWidgets.QGraphicsSimpleTextItem) and item.isVisible()}

        self.assertEqual(visible_numbers(), set(rows))
        self.assertEqual({tile_id for tile_id, overlay in dialog._tile_overlays.items() if overlay.isVisible()},
                         {1, 2, 3, 4})
        self.assertTrue(dialog._tile_overlays[2].isVisible())
        mask = dialog._tile_overlays[1].pixmap().toImage()
        self.assertEqual(mask.pixelColor(2, 2).alpha(), 0)
        self.assertGreater(mask.pixelColor(25, 25).alpha(), 0)
        dialog.tiles.setCurrentItem(rows[2])
        self.drain()
        self.assertTrue(dialog._detail_overlay.isVisible())
        rows[2].setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertFalse(dialog._tile_overlays[2].isVisible())
        self.assertFalse(dialog._detail_overlay.isVisible())
        self.assertTrue(dialog._tile_overlays[1].isVisible())
        self.assertEqual(visible_numbers(), {1, 3, 4})
        rows[3].setCheckState(QtCore.Qt.CheckState.Unchecked)
        rows[4].setCheckState(QtCore.Qt.CheckState.Unchecked)
        dialog.apply.click()
        self.assertEqual(dialog.result_ids, [1])
        self.assertEqual(service.exclusion(self.project, 'dataset', dialog.result_ids)['count'], 1)
        self.assertEqual([record['id'] for record in service.tile_records(self.dataset) if record['excluded']], [1])

    def test_confirm_applies_outside_and_crossing_tiles_without_inspecting_each_tile(self):
        from src.desktop import service

        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        dialog.scan.click()
        self.drain()
        self.assertTrue(dialog.apply.isEnabled())
        dialog.apply.click()
        self.assertEqual(set(dialog.result_ids), {1, 2, 3, 4})
        self.assertEqual(service.exclusion(self.project, 'dataset', dialog.result_ids)['count'], 4)
        self.assertTrue(all(record['excluded'] for record in service.tile_records(self.dataset)))

    def test_review_distinguishes_inside_contact_from_padding_and_nearby_pixels(self):
        from src.desktop.qt import QtCore

        # Tile 1 owns x=8..41, y=8..91. Its crop also includes unused padding.
        dialog = self.open_dialog()
        checked = QtCore.Qt.CheckState.Checked
        for left, touches in ((8, True), (7, False)):
            with self.subTest(left=left):
                dialog.draw.click()
                points = [(left, 2), (90, 2), (90, 97), (left, 97)]
                dialog.overview.polygon._restore(([QtCore.QPointF(x, y) for x, y in points], True))
                dialog.scan.click()
                self.drain()
                rows = self.proposals(dialog)
                if touches:
                    self.assertEqual(rows[1].checkState(), checked)
                    self.assertEqual(rows[1].data(QtCore.Qt.ItemDataRole.UserRole).inside, 100)
                else:
                    self.assertEqual(rows[1].checkState(), QtCore.Qt.CheckState.Unchecked)
                    self.assertTrue(rows[1].data(QtCore.Qt.ItemDataRole.UserRole).interior)

    def test_map_click_toggles_owned_pixels_and_leaves_contour_and_padding_alone(self):
        from src.desktop.qt import BINDING, QtCore
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest

        dialog = self.open_dialog()
        self.click_outline(dialog, [(5, 2), (90, 2), (90, 97), (5, 97)])
        dialog.scan.click()
        self.drain()
        geometry = dialog._geometry()
        view = dialog.overview.view
        dialog.boundaries.click()
        self.drain()
        self.assertTrue(dialog._boundary_layer.isVisible())
        def click(x):
            QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton,
                             pos=view.mapFromScene(QtCore.QPointF(x, 50)))
            QTest.qWait(self.app.doubleClickInterval() + 80)
            self.drain()

        click(46)
        self.assertIsNone(dialog.tiles.currentItem())
        click(25)
        self.assertTrue(dialog._tile_numbers[1].isVisible())
        self.assertTrue(dialog._detail_overlay.isVisible())
        dialog.include_border.click()
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 3, 4})
        click(125)
        self.assertFalse(dialog._tile_numbers[3].isVisible())
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 4})
        click(125)
        self.assertTrue(dialog._tile_overlays[3].isVisible())
        start = view.mapFromScene(QtCore.QPointF(125, 50))
        end = start + QtCore.QPoint(15, 0)
        left = QtCore.Qt.MouseButton.LeftButton
        QTest.mousePress(view.viewport(), left, pos=start)
        QTest.mouseMove(view.viewport(), end)
        QTest.mouseRelease(view.viewport(), left, pos=end)
        QTest.qWait(self.app.doubleClickInterval() + 80)
        self.assertTrue(dialog._tile_overlays[3].isVisible())
        QTest.mouseClick(view.viewport(), left, pos=view.mapFromScene(QtCore.QPointF(125, 50)))
        dialog.apply.click()
        self.assertFalse(dialog._tile_overlays[3].isVisible())
        self.assertEqual(dialog.result_ids, [])
        self.assertEqual(dialog._geometry(), geometry)
        dialog.edit_outline.click()
        self.assertFalse(dialog.overview.polygon.pass_through)
        self.assertEqual(dialog._geometry(), geometry)
        self.assertFalse(dialog.apply.isEnabled())

    def test_reduced_map_resolves_native_ownership_in_a_mixed_preview_cell(self):
        from src.image_io import read_tiff_view

        def reduced(path, channel, plane, size, **kwargs):
            return read_tiff_view(path, channel, plane, 67, **kwargs)

        with patch('src.desktop.wall_review.read_tiff_view', reduced):
            dialog = self.open_dialog()
        self.assertEqual(dialog.step, 3)
        dialog.boundaries.click()
        self.drain()
        image = dialog._boundary_layer.pixmap().toImage()
        self.assertEqual((image.width(), image.height()), (67, 34))
        self.assertEqual(image.pixelColor(2, 16).alpha(), 255)
        self.assertEqual(image.pixelColor(66, 16).alpha(), 255)
        self.click_outline(dialog, [(35, 2), (49, 2), (49, 30), (35, 30)])
        dialog.scan.click()
        self.drain()
        # Source columns 6, 7 and 8 share a preview cell. Only 8 is owned.
        dialog.overview.clicked.emit(7.1, 50)
        self.assertIsNone(dialog.tiles.currentItem())
        dialog.overview.clicked.emit(8.1, 50)
        self.drain()
        self.assertIs(dialog.tiles.currentItem(), self.proposals(dialog)[1])
        self.assertFalse(dialog._tile_overlays[1].isVisible())
        dialog.apply.click()
        self.assertEqual(set(dialog.result_ids), {2, 3, 4})

    def test_border_switch_includes_disconnected_ownership_and_preserves_outside_choices(self):
        from src.default_settings import TILE_VIEW_DEFAULTS
        from src.desktop.qt import QtCore

        path = self.base / self.records[0]['valid_mask']
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        mask[8:92, 21:29] = 0
        mask[8:92, :8] = 255
        self.assertTrue(cv2.imwrite(str(path), mask))
        dialog = self.open_dialog()
        self.assertEqual(dialog.include_border.isChecked(), TILE_VIEW_DEFAULTS['exclude_boundary_tiles'])
        self.click_outline(dialog, [(24, 2), (90, 2), (90, 97), (24, 97)])
        dialog.scan.click()
        self.drain()
        rows = self.proposals(dialog)
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 2, 3, 4})
        rows[4].setCheckState(QtCore.Qt.CheckState.Unchecked)
        dialog.include_border.click()
        self.assertEqual([r.tile_id for r in dialog._checked()], [3])
        self.assertFalse(dialog._tile_numbers[1].isVisible())
        rows[2].setCheckState(QtCore.Qt.CheckState.Checked)
        self.assertEqual({r.tile_id for r in dialog._checked()}, {2, 3})
        dialog.include_border.click()
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 2, 3})
        self.assertTrue(dialog._tile_numbers[1].isVisible())
        dialog.noise_area.click()
        self.assertTrue(dialog.include_border.isHidden())

    def test_new_review_includes_restored_outside_and_boundary_tiles(self):
        from src.desktop import service
        from src.desktop.qt import QtCore

        service.exclusion(self.project, 'dataset', [1, 2, 3, 4])
        service.exclusion(self.project, 'dataset', '1-4', excluded=False)
        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        dialog.include_border.click()
        dialog.scan.click()
        self.drain()
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 2, 4})
        self.assertTrue(dialog.apply.isEnabled())
        self.assertFalse(dialog._tile_overlays[3].isVisible())
        dialog.include_border.click()
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 2, 3, 4})
        self.assertTrue(all(layer.isVisible() for layer in dialog._tile_overlays.values()))
        dialog.include_border.click()
        self.assertEqual({r.tile_id for r in dialog._checked()}, {1, 2, 4})
        dialog.include_border.click()
        self.proposals(dialog)[1].setCheckState(QtCore.Qt.CheckState.Unchecked)
        dialog.apply.click()
        self.assertEqual(set(dialog.result_ids), {2, 3, 4})
        self.assertFalse(any(row['excluded'] for row in service.tile_records(self.dataset)))

    def test_arrow_navigation_keeps_the_latest_selected_crop(self):
        from src.desktop.qt import BINDING, QtCore
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest

        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        QTest.mouseClick(dialog.scan, QtCore.Qt.MouseButton.LeftButton)
        self.drain()
        for key in (QtCore.Qt.Key.Key_Right, QtCore.Qt.Key.Key_Right,
                    QtCore.Qt.Key.Key_Down, QtCore.Qt.Key.Key_Left):
            QTest.keyClick(dialog.focusWidget(), key)
        self.assertEqual(dialog.tiles.currentRow(), 1)
        self.drain()
        self.drain()
        self.assertIs(dialog.tiles.currentItem(), self.proposals(dialog)[2])
        self.assertEqual(dialog.detail._base_image.pixelColor(13, 22).red(), 180)
        dialog.tiles.setFocus()
        QTest.keyClick(dialog.tiles, QtCore.Qt.Key.Key_Left)
        self.drain()
        self.assertIs(dialog.tiles.currentItem(), self.proposals(dialog)[1])
        self.assertEqual(dialog.detail._base_image.pixelColor(13, 22).red(), 30)

    def test_crossing_tile_can_be_unchecked_rechecked_and_restored(self):
        from src.desktop import service
        from src.desktop.qt import QtCore

        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        dialog.scan.click()
        self.drain()
        rows = self.proposals(dialog)
        for tile_id in (1, 2, 4):
            rows[tile_id].setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertTrue(dialog.apply.isEnabled())
        self.assertEqual(rows[3].checkState(), QtCore.Qt.CheckState.Checked)
        rows[3].setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertFalse(dialog.apply.isEnabled())
        dialog.tiles.setCurrentItem(rows[3])
        self.drain()
        self.assertEqual(rows[3].checkState(), QtCore.Qt.CheckState.Unchecked)
        self.assertTrue(rows[3].flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable)
        rows[3].setCheckState(QtCore.Qt.CheckState.Checked)
        self.assertTrue(dialog._tile_overlays[3].isVisible())
        self.assertTrue(dialog._detail_overlay.isVisible())
        dialog.apply.click()
        self.assertEqual(dialog.result_ids, [3])
        service.exclusion(self.project, 'dataset', dialog.result_ids)
        self.assertEqual([row['id'] for row in service.tile_records(self.dataset) if row['excluded']], [3])
        service.exclusion(self.project, 'dataset', dialog.result_ids, excluded=False)
        self.assertFalse(any(row['excluded'] for row in service.tile_records(self.dataset)))

    def map_window(self):
        from src.desktop.main_window import MainWindow
        from src.desktop.qt import QtCore

        self.project.active_dataset_id = self.dataset['id']
        self.project.save()
        self.assertTrue(cv2.imwrite(str(self.base / 'overview' / 'tiles_TILE_INDEX_MAP_200px.png'),
                                   np.full((100, 200), 30, dtype=np.uint8)))
        settings_path = self.base.parent / 'preferences.ini'
        preferences = QtCore.QSettings(str(settings_path), QtCore.QSettings.Format.IniFormat)
        window = MainWindow(self.project, language='en', preferences=preferences)
        self.addCleanup(self.dispose_window, window)
        window._black_scan_attempts.add(self.dataset['id'])
        window.show()
        window.sidebar.setCurrentRow(2)
        self.drain()
        return window

    def test_preview_opens_the_selected_native_tile_and_follows_the_list(self):
        from src.desktop.qt import BINDING, QtCore
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest

        window = self.map_window()
        self.assertTrue(hasattr(window, 'tile_preview_button'))
        self.assertFalse(window.tile_preview_button.isEnabled())
        self.drain()
        view = window.overview_view.view
        QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton,
                         pos=view.mapFromScene(QtCore.QPointF(20, 22)))
        deadline = time.monotonic() + 10
        while not window.tile_preview_button.isEnabled() and window._job_error is None and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(window.process)
        self.assertIsNone(window._job_error)
        self.assertTrue(window.tile_preview_button.isEnabled())
        images = window._workspaces['tiles'].panels['images']
        images.hide()
        window.tile_preview_button.click()
        self.drain()
        self.assertTrue(images.isVisible())
        self.assertIs(window.tile_tabs.currentWidget(), window.native_view)
        self.assertEqual(Path(window.native_view.filename).name, self.records[0]['native_filename'])
        window.tile_list.setCurrentRow(1)
        self.drain()
        self.assertEqual(Path(window.native_view.filename).name, self.records[1]['native_filename'])
        window.tile_tabs.setCurrentWidget(window.overview_view)
        window.tile_list.itemActivated.emit(window.tile_list.currentItem())
        self.assertIs(window.tile_tabs.currentWidget(), window.native_view)

    def test_map_drag_up_at_fit_does_not_pick_and_fit_restores_center(self):
        from src.desktop.qt import BINDING, QtCore
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest

        window = self.map_window()
        viewer = window.overview_view
        view = viewer.view
        QTest.qWait(100)
        with patch.object(window, 'start_job') as job:
            for button in (QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.MiddleButton):
                viewer.fit()
                QTest.qWait(40)
                center = QtCore.QPointF(100, 50)
                start = view.mapFromScene(center)
                end = start - QtCore.QPoint(0, 46)
                QTest.mousePress(view.viewport(), button, pos=start)
                QTest.mouseMove(view.viewport(), end, 15)
                QTest.mouseRelease(view.viewport(), button, pos=end)
                QTest.qWait(30)
                self.assertAlmostEqual(view.mapFromScene(center).y(), end.y(), delta=2)
                viewer.fit()
                QTest.qWait(40)
                self.assertAlmostEqual(view.mapFromScene(center).y(), start.y(), delta=2)
            QTest.qWait(self.app.doubleClickInterval() + 40)
            job.assert_not_called()

    def test_map_pick_preserves_zoom_and_edit_first_opens_only_picked_tile(self):
        from src.desktop.qt import BINDING, QtCore
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest

        window = self.map_window()
        window._workspaces['tiles'].panels['browser'].hide()
        viewer = window.overview_view
        QTest.qWait(100)
        view = viewer.view
        viewer.zoom(3)
        view.centerOn(119, 70)
        zoom = view.transform().m11()
        point = QtCore.QPointF(120, 70)
        pos = view.mapFromScene(point)
        with patch.object(window.native_view, 'open_original') as opened:
            window.edit_selected_tile_button.click()
            opened.assert_not_called()
            QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=pos)
            deadline = time.monotonic() + 15
            while not window.tile_preview_button.isEnabled() and time.monotonic() < deadline:
                QTest.qWait(10)
            self.drain()
            QTest.qWait(90)
            self.assertIsNone(window._job_error)
            self.assertEqual(window._selected_tile['id'], 3)
            self.assertTrue(window.edit_selected_tile_button.isEnabled())
            self.assertAlmostEqual(view.transform().m11(), zoom, delta=.001)
            self.assertLessEqual((view.mapFromScene(point)-pos).manhattanLength(), 3)
            self.assertEqual(Path(window.native_view.filename).name, self.records[2]['native_filename'])
            opened.assert_called_once_with(start_editor=True)
            window.tile_search.setText('no such tile')
            self.assertIsNone(window._selected_tile)
            window.edit_selected_tile_button.click()
            opened.assert_called_once_with(start_editor=True)

    def test_cancel_map_edit_and_ownership_gap_do_not_open_an_old_tile(self):
        from src.desktop.qt import BINDING
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest

        window = self.map_window()
        QTest.qWait(80)
        button = window.edit_selected_tile_button
        self.assertTrue(button.isEnabled())
        with patch.object(window.native_view, 'open_original') as opened:
            button.click()
            self.assertTrue(window._choosing_tile)
            button.click()
            self.assertFalse(window._choosing_tile)
            window._overview_clicked(20, 20)
            deadline = time.monotonic() + 15
            while window.process is not None and time.monotonic() < deadline:
                QTest.qWait(15)
            self.drain()
            self.assertIn('0001', button.text())
            opened.assert_not_called()
            window._overview_clicked(2, 2)
            deadline = time.monotonic() + 15
            while window.process is not None and time.monotonic() < deadline:
                QTest.qWait(15)
            self.drain()
            self.assertIsNone(window._selected_tile)
            self.assertIsNone(window.native_view._tile_editor)
            button.click()
            opened.assert_not_called()

    def test_changed_ownership_clears_highlights_and_blocks_confirmation(self):
        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        dialog.scan.click()
        self.drain()
        self.assertTrue(dialog.apply.isEnabled())
        path = self.base / self.records[0]['valid_mask']
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        mask[10, 10] = 0
        self.assertTrue(cv2.imwrite(str(path), mask))
        dialog.apply.click()
        self.assertEqual(dialog.result_ids, [])
        self.assertEqual(dialog.tiles.count(), 0)
        self.assertFalse(dialog._tile_overlays)
        self.assertFalse(dialog.apply.isEnabled())

    def test_noisy_area_proposals_cannot_carry_over_to_working_area(self):
        from src.desktop.qt import QtCore

        dialog = self.open_dialog()
        self.click_outline(dialog, [(105, 6), (148, 6), (148, 94), (105, 94)])
        dialog.save.click()
        working = dialog._geometry()
        dialog.noise_area.click()
        self.click_outline(dialog, [(1, 2), (48, 2), (48, 97), (1, 97)])
        dialog.scan.click()
        self.drain()
        rows = self.proposals(dialog)
        self.assertEqual(list(rows), [1], dialog.status.text())
        self.assertEqual(rows[1].data(QtCore.Qt.ItemDataRole.UserRole)[0], 'candidate')
        self.assertIsNone(rows[1].data(QtCore.Qt.ItemDataRole.CheckStateRole))
        dialog.overview.clicked.emit(25, 50)
        self.drain()
        self.assertIs(dialog.tiles.currentItem(), rows[1])
        self.assertFalse(dialog.apply.isEnabled())
        dialog.overview.clicked.emit(25, 50)
        self.assertTrue(dialog.apply.isEnabled())
        dialog.keep_area.click()
        self.assertEqual(dialog._geometry(), working)
        self.assertEqual(dialog.tiles.count(), 0)
        self.assertFalse(dialog.apply.isEnabled())
        self.assertTrue((self.base / self.records[0]['filename']).is_file())
