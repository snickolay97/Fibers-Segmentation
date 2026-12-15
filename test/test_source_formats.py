"""Import and process synthetic stills through the same paths as project TIFFs."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from src.app_settings import PipelineSettings
from src.desktop import service
from src.desktop.project import Project
from src.desktop.roi_channels import measure_rois
from src.image_io import inspect_tiff, load_tiff_channel, open_tiff_array, read_tiff_view


class SourceFormatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        settings = PipelineSettings(target_size=64, overview_size=90, enable_bilateral=False,
                                    enable_tophat=False, enable_gamma=False)
        self.project = Project.create(self.root / 'project.json', settings=settings.to_dict(),
                                      calibration_mode='auto')

    def test_rgb_stills_keep_original_bytes_channels_and_uncalibrated_grid(self):
        files = []
        for ext in ('PNG', 'jpg', 'jpeg', 'bmp', 'webp'):
            path = self.root / ('снимок.' + ext)
            Image.new('RGB', (64, 48), (217, 52, 8)).save(path, dpi=(600, 600), lossless=True)
            files.append(path)
        sources = service.add_sources(self.project, files)
        self.assertEqual(len(sources), len(files))
        self.assertEqual(service.add_sources(self.project, files), [])
        for file, source in zip(files, sources):
            with self.subTest(file=file):
                owned = Path(source['path'])
                self.assertEqual(owned.read_bytes(), file.read_bytes())
                self.assertEqual(source['shape'], [48, 64, 3])
                self.assertEqual(source['axes'], 'YXS')
                self.assertIsNone(source['calibration']['pixel_size_um'])
                self.assertEqual(source['plane_count'], 1)
                with Image.open(file) as original:
                    expected = np.asarray(original.convert('RGB'))
                for c in range(3):
                    native, view = load_tiff_channel(owned, c)
                    np.testing.assert_array_equal(native, expected[:, :, c])
                    np.testing.assert_array_equal(view, native)
                with self.assertRaises(ValueError):
                    load_tiff_channel(owned, 0, 1)
                with self.assertRaises(BufferError):
                    open_tiff_array(inspect_tiff(owned), max_decode_bytes=32)
        report = service.prepare(self.project)
        self.assertEqual(report['processed'], len(files), report)
        for dataset_id in report['datasets']:
            dataset = self.project.get_dataset(dataset_id)
            self.assertIsNotNone(service.hit_test_tile(dataset, 12, 13))
            self.assertIsNone(dataset['settings']['pixel_size_um'])

    def test_png_uint16_native_preview_and_roi(self):
        image = np.arange(64 * 64, dtype=np.uint16).reshape(64, 64) * 16
        path = self.root / 'native.png'
        Image.fromarray(image).save(path)
        source, = service.add_sources(self.project, [path])
        self.assertEqual(source['axes'], 'YX')
        self.assertEqual(source['dtype'], 'uint16')
        raw, view = load_tiff_channel(source['path'])
        np.testing.assert_array_equal(raw, image)
        np.testing.assert_array_equal(view, image >> 8)
        crop, _, _ = read_tiff_view(source['path'], 0, 0, 64, preserve_uint16=True)
        np.testing.assert_array_equal(crop, image)
        roi = dict(id='p', name='Point', kind='point', points=[[2, 1]], creation_channel=0)
        rows, _ = measure_rois(source['path'], 0, [roi], [0], source_sha256=source['sha256'])
        self.assertEqual(rows[0]['intensity_mean'], image[1, 2])
        self.assertEqual(service.preview(self.project, source_id=source['id'])['status'], 'completed')

    def test_png_16_bit_rgba_is_not_reduced_or_composited(self):
        path = self.root / 'rgba.png'
        bgra = np.full((16, 32, 4), [1234, 23456, 65534, 0], np.uint16)
        path.write_bytes(cv2.imencode('.png', bgra)[1].tobytes())
        source, = service.add_sources(self.project, [path])
        self.assertEqual(source['channels'], 4)
        for c, value in enumerate((65534, 23456, 1234, 0)):
            np.testing.assert_array_equal(load_tiff_channel(source['path'], c)[0], value)

    def test_animated_or_corrupt_input_is_not_registered(self):
        path = self.root / 'animated.png'
        Image.new('RGB', (10, 10)).save(path, save_all=True, append_images=[Image.new('RGB', (10, 10), 'red')])
        with self.assertRaises(ValueError):
            service.add_sources(self.project, [path])
        path.write_bytes(b'bad png')
        with self.assertRaises(ValueError):
            service.add_sources(self.project, [path])
        self.assertFalse(self.project.sources)
        self.assertEqual(list((self.root / 'sources').iterdir()), [])


class SourceDialogTests(unittest.TestCase):
    def test_pick_images_and_review_at_minimum_window_size(self):
        from src.desktop.qt import QtWidgets, QtCore
        from src.desktop.main_window import MainWindow
        from src.desktop.i18n import get_language, set_language
        self.addCleanup(set_language, get_language())
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefs = QtCore.QSettings(str(root / 'test.ini'), QtCore.QSettings.Format.IniFormat)
            window = MainWindow(Project.create(root / 'project.json'), language='en', preferences=prefs)
            try:
                window.resize(1050, 710)
                window.show()

                def bounds(widget):
                    return QtCore.QRect(widget.mapTo(window, QtCore.QPoint()), widget.size())

                for lang in ('en', 'ru', 'he'):
                    window.set_language(lang)
                    window.sidebar.setCurrentRow(3)
                    window.object_modes.setCurrentIndex(3)
                    workspace = window._workspaces['results']
                    preview = workspace.panels['preview']
                    classes = workspace.panels['classes']
                    preview.raise_()
                    app.processEvents()
                    for stacked in (False, True):
                        if stacked:
                            # Simulate the two right-hand docks saved by the first installer.
                            workspace.addDockWidget(QtCore.Qt.DockWidgetArea.RightDockWidgetArea, preview)
                            workspace.splitDockWidget(preview, classes, QtCore.Qt.Orientation.Vertical)
                            workspace.resizeDocks([preview], [315], QtCore.Qt.Orientation.Horizontal)
                        for _ in range(4):
                            app.processEvents()
                        controls = window.object_view._actions
                        self.assertTrue(controls.isVisible())
                        self.assertTrue(classes.titleBarWidget().isVisible())
                        self.assertTrue(bounds(preview).contains(bounds(controls)), lang)
                        self.assertFalse(bounds(controls).intersects(bounds(classes.titleBarWidget())), lang)
                    with patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=(['a.png'], '')) as pick, \
                            patch.object(window, 'start_job') as start:
                        window.add_sources()
                        start.assert_called_once_with('add_sources', paths=['a.png'])
                        patterns = pick.call_args.args[3].split('(')[1].rstrip(')').split()
                        for ext in ('tif', 'tiff', 'png', 'jpg', 'jpeg', 'bmp', 'webp'):
                            self.assertIn('*.' + ext, patterns)
            finally:
                window.close()
                window.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(window, QtCore.QEvent.Type.DeferredDelete)
