import json
import os
from pathlib import Path
import tempfile
import unittest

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

    def test_saturation_and_low_16_bit_signal_are_preserved(self):
        self.raw[25:45, 22:40] = 255
        self.assertEqual(self.assess(), ('glare', 0))
        self.raw = np.zeros_like(self.raw, dtype=np.uint16)
        self.raw[34, 30] = 1
        self.assertEqual(self.assess(), ('signal', 0))


class WallReviewWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from src.desktop.qt import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_draw_inspect_confirm_and_reopen(self):
        from src.desktop import service
        from src.desktop.project import Project
        from src.desktop.qt import QtCore
        from src.desktop.wall_review import WallReviewDialog
        from src.desktop.widgets import image_pool

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            project = Project.create(root / 'project.json')
            source = root / 'source.tif'
            pixels = np.full((100, 200), 30, dtype=np.uint8)
            pixels[20:25, 62:86] = 180
            tifffile.imwrite(source, pixels)
            project.sources = [dict(id='source', path=str(source), name='Synthetic')]
            base = root / 'tiles'
            (base / 'overview').mkdir(parents=True)
            records = []
            for tile_id, x in enumerate((0, 50, 100, 150), start=1):
                mask = f'valid_{tile_id}.png'
                name = f'tiles_tile_{tile_id:04d}.png'
                native = f'native_{tile_id}.png'
                cv2.imwrite(str(base / mask), np.full((100, 50), 255, dtype=np.uint8))
                cv2.imwrite(str(base / name), pixels[:, x:x+50])
                cv2.imwrite(str(base / native), pixels[:, x:x+50])
                records.append(dict(id=tile_id, filename=name, native_filename=native, valid_mask=mask,
                                    x1=x, y1=0, x2=x+50, y2=100, valid_pixels=5000))
            (base / 'overview' / 'tiles_tiles_coords.json').write_text(json.dumps(dict(
                schema_version=3, image_shape=[100, 200], tiles=records)), encoding='utf-8')
            training = root / 'annotations' / 'source' / 'Training' / 'Annotation_001'
            training.mkdir(parents=True)
            (training / 'annotation.json').write_text(json.dumps(dict(
                context=dict(target=dict(kind='source', id='source'), bounds=[171, 20, 185, 40]),
                objects=[dict(reviewed=True)])), encoding='utf-8')
            dataset = dict(id='dataset', name='Tiles', path=str(base), source_id='source',
                           source_signature=service.source_signature(source), results_current=True)
            project.datasets = [dataset]

            def drain():
                self.assertTrue(image_pool().waitForDone(5000))
                self.app.processEvents()

            dialog = WallReviewDialog(None, project, dataset)
            drain()
            self.assertTrue(dialog.draw.isEnabled(), dialog.status.text())
            polygon = dialog.overview.polygon
            polygon.points = [QtCore.QPointF(x, y) for x, y in [(105, 0), (149, 0), (149, 99), (105, 99)]]
            polygon.close_contour()
            dialog.scan.click()
            drain()
            rows = {dialog.tiles.item(i).data(QtCore.Qt.ItemDataRole.UserRole)[1]: dialog.tiles.item(i)
                    for i in range(dialog.tiles.count())}
            self.assertEqual(rows[1].data(QtCore.Qt.ItemDataRole.UserRole)[0], 'candidate', dialog.status.text())
            self.assertEqual(rows[2].data(QtCore.Qt.ItemDataRole.UserRole)[0], 'signal')
            self.assertEqual(rows[4].data(QtCore.Qt.ItemDataRole.UserRole)[0], 'protected')
            self.assertIsNone(rows[1].data(QtCore.Qt.ItemDataRole.CheckStateRole))
            self.assertFalse(dialog.apply.isEnabled())
            dialog.tiles.setCurrentItem(rows[1])
            drain()
            rows[1].setCheckState(QtCore.Qt.CheckState.Checked)
            self.assertTrue(dialog.apply.isEnabled())
            self.assertTrue((base / records[0]['filename']).is_file())
            dialog.apply.click()
            self.assertEqual(dialog.result_ids, [1])
            self.assertEqual(service.exclusion(project, 'dataset', dialog.result_ids)['count'], 1)
            self.assertTrue((base / records[1]['filename']).is_file())
            self.assertFalse(dataset['results_current'])

            saved_project = Project.load(project.path)
            saved_dataset = saved_project.get_dataset('dataset')
            self.assertEqual(saved_project.sources[0]['wall_outlines']['0:0']['points'][0], [105, 0])
            reopened = WallReviewDialog(None, saved_project, saved_dataset)
            drain()
            self.assertTrue(reopened.overview.polygon.closed)
            self.assertTrue(reopened.scan.isEnabled())
            reopened.reject()
            self.assertEqual(service.exclusion(project, 'dataset', [1], excluded=False)['count'], 1)
