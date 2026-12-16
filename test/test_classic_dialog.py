"""Temporary offscreen checks of the layer editor and the language-specific manual."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
import tifffile

from src.desktop.classic_dialog import ClassicDialog, SourceRegionDialog, open_source_layers
from src.desktop.classic_help import HINT
from src.desktop.classic_text import _TEXT
from src.desktop.help import help_text
from src.desktop.help_center import TOPICS, _GUIDED
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.qt import BINDING, QtCore, QtWidgets as Q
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

    def test_drag_in_source_coordinates_and_click_to_center(self):
        if BINDING == 'PySide6':
            from PySide6.QtTest import QTest
        else:
            from PyQt6.QtTest import QTest
        from src.classic_settings import MAX_CROP_SIDE
        for lang in ('en', 'ru', 'he'):
            set_language(lang)
            d = SourceRegionDialog(None, dict(width=23040, height=10800), 1, 3,
                                   np.arange(960*450, dtype=np.uint16).reshape(450, 960))
            self.addCleanup(d.deleteLater)
            d.resize(850, 600)
            d.show()
            self.app.processEvents()
            view = d.view
            self.assertEqual(view.image.sceneBoundingRect(), QtCore.QRectF(0, 0, 23040, 10800))
            view.scale(1.5, 1.5)
            a, b = view.mapFromScene(12340, 6400), view.mapFromScene(10300, 5120)
            button = QtCore.Qt.MouseButton.LeftButton
            QTest.mousePress(view.viewport(), button, pos=a)
            QTest.mouseMove(view.viewport(), b)
            QTest.mouseRelease(view.viewport(), button, pos=b)
            start, end = view.mapToScene(a), view.mapToScene(b)
            self.assertEqual(d.region.box(), (int(end.x()), int(end.y()), int(start.x())+1, int(start.y())+1))
            d.region.set_box((100, 300, 800, 500))
            self.assertEqual(view.rectangle.rect(), QtCore.QRectF(100, 300, 700, 200))
            QTest.mouseClick(view.viewport(), button, pos=a)
            self.assertEqual(d.region.box()[:2], (int(start.x())-350, int(start.y())-100))
            QTest.mousePress(view.viewport(), button, pos=a)
            QTest.mouseRelease(view.viewport(), button, pos=view.mapFromScene(7800, 3000))
            self.assertEqual(view.rectangle.rect().width(), MAX_CROP_SIDE)
            self.assertEqual(view.rectangle.rect().height(), MAX_CROP_SIDE)
            d.close()

    def test_overview_uses_chosen_plane_and_reopens_exact_native_pixels(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'big.tif'
            pixels = np.zeros((2, 2001, 4001), np.uint16)
            pixels[1, 1750:, 3820:] = 45678
            tifffile.imwrite(path, pixels, metadata={'axes':'ZYX'}, photometric='minisblack')
            source = dict(width=4001, height=2001, path=str(path))
            def pick(dialog):
                self.assertEqual(dialog.view.base.max(), 255)
                self.assertLessEqual(max(dialog.view.base.shape), 2048)
                dialog.region.set_box((3800, 1700, 4001, 2001))
                return 1
            with patch.object(SourceRegionDialog, 'exec', pick), patch('src.desktop.classic_dialog._open') as opened:
                open_source_layers(None, source, plane=1)
                load = opened.call_args.args[1]
                data = load(lambda: False)
                left, top = data['origin']
                np.testing.assert_array_equal(data['pixels'], pixels[1, top:, left:])
                self.assertEqual(data['limits'], (3800-left, 1700-top, 4001-left, 2001-top))
                path.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'classic_changed'):
                    load(lambda: False)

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

    def test_inactive_manual_range_cannot_block_automatic_or_binary_layers(self):
        from src.classic_layers import run_classic
        from src.desktop.recipe_format import Recipe

        dialog = self.dialog()
        controls = dialog.controls
        controls.set_parameters(dict(method='manual', low=200))
        controls.fields['high'].setValue(100)
        method = controls.fields['method']
        for binary in (False, True):
            with self.subTest(binary=binary):
                method.setCurrentIndex(method.findData('manual' if binary else 'otsu'))
                controls.set_binary(binary)
                self.assertFalse(controls.fields['low'].isEnabled())
                mask = dialog.pixels > 300 if binary else None
                result = run_classic(dialog.pixels, controls.parameters(), binary=mask)
                if binary:
                    np.testing.assert_array_equal(result.mask, mask)
                else:
                    self.assertIsNotNone(result.summary['cutoff'])
                controls.set_binary(False)
                method.setCurrentIndex(method.findData('manual'))
                self.assertEqual((controls.fields['low'].value(), controls.fields['high'].value()), (200, 100))
                with self.assertRaisesRegex(ValueError, 'classic_range'):
                    run_classic(dialog.pixels, controls.parameters())
        with self.assertRaisesRegex(ValueError, 'classic_range'):
            Recipe(dict(method='otsu', low=200, high=100))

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
