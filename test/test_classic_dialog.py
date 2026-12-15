"""Temporary offscreen checks of the layer editor and the language-specific manual."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
import tifffile

from src.desktop.classic_dialog import ClassicDialog
from src.desktop.classic_help import HINT
from src.desktop.classic_text import _TEXT
from src.desktop.help import help_text
from src.desktop.help_center import TOPICS, _GUIDED
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.qt import QtWidgets as Q
from src.desktop.roi_histogram import _Bars


class ClassicDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')

    def dialog(self, pixels=None, **options):
        if pixels is None:
            pixels = np.arange(900, dtype=np.uint16).reshape(30, 30)
        dialog = ClassicDialog(pixels, metadata=dict(storage='source', plane=3, channel=1), **options)
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.close)
        dialog.show()
        self.app.processEvents()
        return dialog

    def test_controls_and_guides_are_localized(self):
        key = 'classic_layers'
        for index, language in enumerate(('en', 'ru', 'he')):
            with self.subTest(language=language):
                set_language(language)
                dialog = self.dialog()
                self.assertEqual(help_text(key), HINT[index])
                self.assertEqual(dialog.windowTitle().split(' · ')[0], tr(TOPICS[key]['title']))
                self.assertTrue(any('65535' in tr(body) for _, body in _GUIDED[key]))
                if index:
                    for en in _TEXT:
                        self.assertNotEqual(en, tr(en))
                    for title, body in _GUIDED[key]:
                        self.assertNotEqual(tr(title), title)
                        self.assertNotEqual(tr(body), body)
                self.assertFalse(dialog.controls.fields['radius'].isEnabled())
                self.assertFalse(dialog.controls.fields['low'].isEnabled())
                dialog.controls.set_parameters(dict(method='manual', low=500))
                self.assertTrue(dialog.controls.fields['low'].isEnabled())
                dialog._calculate()
                self.assertIn('400', dialog.summary.text())
                self.assertTrue(dialog.export.isEnabled())
                dialog.controls.fields['low'].setValue(0)
                self.assertFalse(dialog.export.isEnabled())
                dialog.close()

    def test_switch_to_binary_and_back_never_reuses_a_previous_result(self):
        dialog = self.dialog()
        dialog._calculate()
        dialog._pin()
        ref = dialog.reference.copy()
        binary = np.zeros(dialog.pixels.shape, np.uint8)
        binary[3:8, 4:11] = 255
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'mask.tif'
            tifffile.imwrite(path, binary)
            with patch.object(Q.QFileDialog, 'getOpenFileName', return_value=(str(path), '')), \
                    patch.object(Q.QMessageBox, 'exec', return_value=Q.QMessageBox.StandardButton.Yes):
                dialog._input()
        self.assertIsNone(dialog.result_layers)
        self.assertIsNone(dialog.parameters)
        self.assertFalse(dialog.export.isEnabled())
        self.assertEqual(dialog.layer.currentData(), 'binary')
        self.assertFalse(dialog.controls.fields['filter'].isEnabled())
        dialog._calculate()
        np.testing.assert_array_equal(dialog.result_layers.mask, binary != 0)
        self.assertFalse(dialog.record.isEnabled())
        self.assertTrue(dialog.export.isEnabled())
        dialog._input()
        self.assertIsNone(dialog.result_layers)
        self.assertIsNone(dialog.binary_sha)
        self.assertFalse(dialog.export.isEnabled())
        self.assertFalse(dialog.pin.isEnabled())
        np.testing.assert_array_equal(dialog.reference, ref)
        dialog.region.set_box((3, 2, 29, 26))
        self.assertIsNone(dialog.reference)

    def test_reference_operation_and_recipe_source_offsets(self):
        dialog = self.dialog(source_shape=(80, 90), origin=(25, 30), limits=(3, 4, 22, 20))
        dialog.controls.set_parameters(dict(method='manual', low=0))
        dialog._calculate()
        dialog._pin()
        dialog.controls.fields['low'].setValue(300)
        dialog.operation.setCurrentIndex(dialog.operation.findData('difference'))
        dialog._calculate()
        np.testing.assert_array_equal(dialog.result_layers.mask, dialog.reference & (dialog.pixels < 300))
        self.assertFalse(dialog.record.isEnabled())
        dialog._unpin()
        self.assertIsNone(dialog.result_layers)
        dialog._calculate()
        self.assertTrue(dialog.record.isEnabled())
        with patch('src.desktop.recipe_dialog.save_classic_recipe') as save:
            dialog._record()
            save.assert_called_once_with(dialog, 'en', dialog.parameters, 1, 3, (28, 34, 47, 50))

    def test_original_histogram_accepts_constant_zero_and_sparse_native_counts(self):
        seen = []

        def inspect(window):
            bars = window.findChild(_Bars)
            window.show()
            self.app.processEvents()
            seen.append((bars.low, bars.high, bars.peak))
            window.close()

        for value in (0, 31, 523, 65535):
            with self.subTest(value=value):
                dialog = self.dialog(np.full((12, 17), value, np.uint16))
                with patch.object(Q.QDialog, 'exec', inspect):
                    dialog._histogram()
                self.assertEqual(seen[-1], (value, value, 204))
                dialog.close()

    def test_preparation_preview_honors_settings_and_preserves_native_signal(self):
        settings = dict(enable_bilateral=False, enable_gamma=False, enable_tophat=False)
        image = np.array([[255, 256], [511, 512]], np.uint16)
        dialog = self.dialog(image.copy(), settings=settings)
        dialog.layer.setCurrentIndex(dialog.layer.findData('preparation'))
        np.testing.assert_array_equal(dialog.prepared, image >> 8)
        np.testing.assert_array_equal(dialog.pixels, image)
