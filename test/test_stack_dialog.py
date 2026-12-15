"""Exercise stack navigation and read-only failures on synthetic TIFFs."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language, tr

try:
    from src.desktop.qt import QtWidgets as Q
except ImportError:
    Q = None
else:
    from src.desktop.help import help_text
    from src.desktop.help_center import HelpCenter
    from src.desktop.stack_dialog import StackDialog
    from src.desktop.stack_help import HINT
    from src.desktop.stack_text import ERRORS, TEXT


@unittest.skipIf(Q is None, 'Qt binding is not installed')
class StackDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / 'test.tif'
        self.grid = np.arange(2*4*3*5*7, dtype=np.uint16).reshape(2, 4, 3, 5, 7)
        with tifffile.TiffWriter(self.path) as writer:
            writer.write(self.grid, metadata={'axes': 'TZCYX'}, photometric='minisblack')
            writer.write(self.grid[0, 0], metadata={'axes': 'CYX'}, photometric='minisblack')

    def _wait(self, dialog):
        deadline = time.monotonic() + 15.
        while dialog.task is not None or dialog.timer.isActive():
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail('Stack operation timed out')
            time.sleep(.002)
        self.app.processEvents()

    def _close(self, dialog):
        dialog.reject()
        self._wait(dialog)
        dialog.deleteLater()

    def test_load_select_profile_and_export(self):
        dialog = StackDialog(None)
        self.addCleanup(self._close, dialog)
        self.assertFalse(dialog.export.isEnabled())
        self.assertNotIn('{axis}', dialog.first.accessibleName())
        with patch.object(Q.QFileDialog, 'getOpenFileName', return_value=(str(self.path), 'TIFF')):
            dialog.open_button.click()
        self._wait(dialog)
        self.assertTrue(dialog.export.isEnabled(), dialog.status.text())
        self.assertEqual(dialog.series.count(), 2)
        dialog.c.setValue(2)
        dialog.t.setValue(1)
        dialog.z.setValue(3)
        self._wait(dialog)
        np.testing.assert_array_equal(dialog.result.values, self.grid[1, 3, 2])
        dialog.method.setCurrentIndex(dialog.method.findData('profile_z'))
        self.assertFalse(dialog.export.isEnabled())
        dialog._pick(4, 3)
        dialog.width_px.setValue(2)
        dialog.height_px.setValue(2)
        dialog.first.setValue(1)
        dialog.calculate.click()
        self._wait(dialog)
        np.testing.assert_array_equal(dialog.result.values, self.grid[1, 1:, 2, 3:5, 4:6].mean(axis=(1, 2)))
        # The preceding XY view uses square pixels. A profile uses independent
        # axes for slice indices and DN, which may span tens of thousands.
        dialog.canvas.resize(800, 500)
        dialog.canvas.canvas.draw()
        self.assertEqual(dialog.canvas.axes.get_aspect(), 'auto')
        self.assertGreater(dialog.canvas.axes.bbox.width, dialog.canvas.figure.bbox.width / 2)
        with patch.object(Q.QFileDialog, 'getExistingDirectory', return_value=str(self.folder)):
            dialog.export.click()
        self._wait(dialog)
        self.assertTrue((self.folder / 'Stack_001' / 'profile.csv').is_file(), dialog.status.text())
        dialog.series.setCurrentIndex(1)
        self._wait(dialog)
        self.assertFalse(dialog.t.isEnabled())
        self.assertFalse(dialog.z.isEnabled())
        np.testing.assert_array_equal(dialog.result.values, self.grid[0, 0, 0])

    def test_bad_range_blocks_export_and_recovery_reloads_source(self):
        dialog = StackDialog(None, self.path, channel=1)
        self.addCleanup(self._close, dialog)
        self._wait(dialog)
        self.assertEqual(dialog.c.value(), 1)
        dialog.method.setCurrentIndex(dialog.method.findData('sum'))
        dialog.first.setValue(3)
        dialog.method.setCurrentIndex(dialog.method.findData('mean'))
        self.assertEqual(dialog.first.value(), 3)
        dialog.last.setValue(2)
        dialog.calculate.click()
        self._wait(dialog)
        self.assertFalse(dialog.export.isEnabled())
        self.assertEqual(dialog.status.text(), tr(ERRORS['range']))
        dialog.xy.click()
        self._wait(dialog)
        self.assertEqual(dialog.result.selection.method, 'plane')
        self.assertFalse(dialog.export.isEnabled())
        dialog.last.setValue(3)
        dialog.calculate.click()
        self._wait(dialog)
        self.assertTrue(dialog.export.isEnabled())

    def test_navigation_help_and_translations(self):
        guide = HelpCenter(language='en')
        self.addCleanup(guide.deleteLater)
        self.addCleanup(guide.close)
        for i, language in enumerate(('en', 'ru', 'he')):
            with self.subTest(language=language):
                set_language(language)
                guide.retranslate(language)
                self.assertEqual(help_text('stack_viewer'), HINT[i])
                guide.open_topic('stack_viewer')
                rendered = guide.browser.toPlainText()
                for phrase in ('C/Z/T', '65534', '131069', 'manifest.json', 'profile.roi', 'image.tif',
                               'profile.csv', 'Stack_001', '512', 'float32', 'float64', 'int64', 'OME-TIFF'):
                    self.assertIn(phrase, rendered)
                for key, values in TEXT.items():
                    self.assertEqual(tr(key), (key, *values)[i])
                guide.search.setText(tr('Z profile'))
                self.assertIn(('topic', 'stack_viewer'), guide._nav_items)
                guide.search.clear()
