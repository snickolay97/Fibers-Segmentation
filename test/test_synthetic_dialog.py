"""End-to-end synthetic tile editing on generated, independent project data."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineCancelled
from src.desktop import mask_library
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtGui, QtWidgets
from src.desktop.service import add_sources
from src.desktop.synthetic_dialog import SyntheticDialog, TOPIC
from src.desktop.synthetic_text import TEXT
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region


class SyntheticDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.project = Project.create(root/'project'/'project.json')
        image = np.full((131, 151), 1000, np.uint16)
        mask = np.zeros_like(image, bool)
        mask[62:69, 46:105] = True
        image[mask] = 48000
        tifffile.imwrite(root/'source.tif', image)
        source = add_sources(self.project, [root/'source.tif'])[0]
        source_ref = dict(kind='source', id=source['id'])
        self.session = AnnotationSession(*read_annotation_region(self.project, source_ref, 0, 0, [0, 0, 151, 131]))
        self.session.create_object(mask=mask)
        self.session.rename_object('Fiber A')
        self.session.set_class(1)
        self.session.confirm()
        self.session.set_complete(True)
        mask_library.add_objects(self.project, self.session)
        self.reference = image

    def dialog(self, tile=True):
        widget = SyntheticDialog(self.project, session=self.session if tile else None)
        self.addCleanup(self.dispose, widget)
        widget.show()
        self.wait(widget)
        return widget

    def dispose(self, widget):
        self.wait(widget)
        widget.close()
        widget.deleteLater()
        self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def wait(self, widget):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            self.app.processEvents()
            if not widget._batch_job and not widget._preview_job:
                return
            time.sleep(.005)
        self.fail('Synthetic preview or batch did not finish')

    def test_library_selection_transforms_and_history_leave_native_input_intact(self):
        w = self.dialog()
        self.assertEqual(len(w.scene['layers']), 1, w.message.text())
        self.assertEqual(w.library.count(), 1)
        w.search.setText('absent')
        self.assertEqual(w.library.count(), 0)
        self.assertFalse(w.add.isEnabled())
        w.search.clear()
        w.add.click()
        w.angle.setValue(90.)
        w._pick(0, True)
        self.wait(w)
        self.assertEqual(w._selected(), [0, 1])
        self.assertEqual(np.count_nonzero(w.result_data['overlaps'] == 2), 49)
        w.canvas.translated.emit(4, 3)
        self.assertEqual([layer['x'] for layer in w.scene['layers']], [79, 79])
        w.randomize.click()
        angles = [layer['angle'] for layer in w.scene['layers']]
        self.assertNotEqual(*angles)
        w.undo.click()
        self.assertEqual([layer['angle'] for layer in w.scene['layers']], [0, 90])
        w.redo.click()
        self.assertEqual([layer['angle'] for layer in w.scene['layers']], angles)
        w._pick(1, True)
        w.lock.click()
        w._pick(1, True)
        w.randomize.click()
        self.assertEqual(w.scene['layers'][0]['angle'], angles[0])
        self.assertNotEqual(w.scene['layers'][1]['angle'], angles[1])
        w.remove.click()
        self.assertEqual(len(w.scene['layers']), 1)
        self.assertTrue(w.scene['layers'][0]['locked'])
        self.wait(w)
        np.testing.assert_array_equal(self.reference, self.session.image)

    def test_target_crossing_save_reopen_and_seeded_batch(self):
        w = self.dialog(False)
        w.search.setText(self.session.context['source_id'])
        self.assertEqual(w.library.count(), 1)
        self.assertIn(self.session.context['source_id'], w.provenance.toolTip())
        w.search.clear()
        w.width_box.setValue(191)
        w.height_box.setValue(191)
        w.new.click()
        w.add.click()
        w.duplicate.click()
        w.layers.selectAll()
        w.cross_angle.setValue(90)
        w.cross.click()
        w.mix.setCurrentIndex(w.mix.findData('max'))
        self.wait(w)
        self.assertTrue(w.generate.isEnabled(), w.stats.text())
        self.assertEqual(w.result_data['crossings'][0]['angle_deg'], 90)
        for i in range(w.view.count()):
            w.view.setCurrentIndex(i)
            self.assertEqual(len(w.canvas.scene().items()), 1)
        expected = w.result_data['image'].copy()
        w.generate.click()
        self.wait(w)
        self.assertIsNotNone(w.last_saved, w.message.text())
        self.assertIn('0', w.message.text().splitlines()[-1])
        self.assertGreaterEqual(len(w.message.text().splitlines()), 2)
        tile = w.last_saved/'Tile_001'
        np.testing.assert_array_equal(tifffile.imread(tile/'image.tif'), expected)
        w.new.click()
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(tile/'recipe.json'), '')):
            w.recipe.click()
        self.wait(w)
        self.assertEqual(w.mix.currentData(), 'max', w.message.text())
        np.testing.assert_array_equal(w.result_data['image'], expected)
        w.count.setValue(2)
        w.vary.setChecked(True)
        w.minimum.setValue(2)
        w.maximum.setValue(3)
        w.target.setChecked(True)
        w.seed.setValue(55)
        w.generate.click()
        self.wait(w)
        self.assertNotEqual(tile.parent, w.last_saved, w.message.text())
        manifest = json.loads((w.last_saved/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(manifest['count'], 2)
        self.assertEqual(manifest['random_count'], [2, 3])
        self.assertEqual(manifest['seed'], 55)
        self.assertTrue(all(row['pairs'] for row in manifest['samples']))

    def test_drag_opacity_axis_fraction_and_archive(self):
        w = self.dialog()
        view = w.canvas
        point = view.viewportTransform().map(QtCore.QPointF(75.5, 65.5))
        delta = QtCore.QPointF(5., 2.) * view.viewportTransform().m11()
        event_type = QtCore.QEvent.Type
        Qt = QtCore.Qt
        for event, pos in [(event_type.MouseButtonPress, point), (event_type.MouseMove, point + delta),
                           (event_type.MouseButtonRelease, point + delta)]:
            button = Qt.MouseButton.LeftButton
            press = button if event != event_type.MouseButtonRelease else Qt.MouseButton.NoButton
            mouse = QtGui.QMouseEvent(event, pos, pos, button, press, Qt.KeyboardModifier.NoModifier)
            self.app.sendEvent(view.viewport(), mouse)
        self.wait(w)
        self.assertEqual(w.scene['layers'][0]['x'], 80)
        self.assertEqual(w.scene['layers'][0]['y'], 67)
        w.add.click()
        w.mix.setCurrentIndex(w.mix.findData('alpha'))
        w.opacity.setValue(35)
        self.assertEqual(w.scene['layers'][1]['alpha'], .35)
        w.select_all.click()
        w.frac_a.setValue(25)
        w.frac_b.setValue(75)
        w.cross_angle.setValue(90)
        w.cross.click()
        self.wait(w)
        self.assertTrue(w.angles.isVisible(), w.stats.text())
        pair, = w.result_data['crossings']
        self.assertAlmostEqual(pair['angle_deg'], 90)
        self.assertGreater(abs(pair['x'] - 80), 8)
        with patch.object(QtWidgets.QMessageBox, 'question', return_value=QtWidgets.QMessageBox.StandardButton.Yes):
            w.archive.click()
        self.assertEqual(w.library.count(), 0)
        self.assertTrue(w.generate.isEnabled())
        self.assertEqual(len(w.scene['layers']), 2)

    def test_existing_tile_background_preserves_native_image_and_excludes_unmoved_mask(self):
        w = self.dialog()
        original = w.scene['layers'][0]['mask'].copy()

        def use_background(dialog):
            picker = dialog.findChild(QtWidgets.QListWidget)
            self.assertEqual(picker.count(), 1)
            picker.item(0).setCheckState(QtCore.Qt.CheckState.Unchecked)
            return 1

        with patch.object(QtWidgets.QDialog, 'exec', use_background):
            w.tile.click()
        self.wait(w)
        self.assertEqual(w.scene['layers'], [])
        np.testing.assert_array_equal(w.result_data['image'], self.reference)
        np.testing.assert_array_equal(w.scene['unknown'], self.reference == 48000)
        self.assertFalse(w.generate.isEnabled())
        w.undo.click()
        self.wait(w)
        np.testing.assert_array_equal(w.scene['layers'][0]['mask'], original)

    def test_clipping_blocks_save_and_close_requests_cancel(self):
        w = self.dialog()
        w.layers.selectAll()
        w.x.setValue(2)
        self.wait(w)
        self.assertIsNone(w.result_data)
        self.assertFalse(w.generate.isEnabled())
        w.undo.click()
        self.wait(w)

        def job(project, scene, *, cancelled, **kwargs):
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not cancelled():
                time.sleep(.005)
            if cancelled():
                raise PipelineCancelled()
            raise RuntimeError('Cancellation was not requested')

        with patch('src.desktop.synthetic_generation.generate_batch', job):
            w.generate.click()
            self.assertFalse(w.scroll.isEnabled())
            w.close()
            self.assertTrue(w.isVisible())
            self.wait(w)
        self.assertTrue(w.generate.isEnabled())
        self.assertIsNone(w.last_saved)
        self.assertEqual(w.message.text(), tr('Generation cancelled.'))

    def test_dialog_translations_and_help(self):
        from src.desktop.help_center import HelpCenter
        self.addCleanup(set_language, get_language())
        for language, i in [('en', 0), ('ru', 1), ('he', 2)]:
            set_language(language)
            for entry in TEXT:
                self.assertEqual(tr(entry[0]), entry[i])
            w = self.dialog()
            self.assertEqual(w.windowTitle(), tr('Synthetic tile builder'))
            self.assertTrue(any(btn.property('helpKey') == TOPIC for btn in w.findChildren(QtWidgets.QToolButton)))
            self.assertEqual(w.generate.text(), tr('Save synthetic tile'))
            guide = HelpCenter(language=language)
            html = guide._topic_html(TOPIC)
            self.assertIn(('Collect fibers', 'Соберите библиотеку', 'איסוף סיבים')[i], html)
            self.assertIn(('Default size', 'Исходный размер', 'גודל התחלתי')[i], html)
            self.assertIn('mask_library', html)
            guide.close()
            w.close()
