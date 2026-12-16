"""Import and process synthetic stills through the same paths as project TIFFs."""
import json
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
        # Keep nested annotation paths below the Windows path-length limit.
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        settings = PipelineSettings(target_size=64, overview_size=90, enable_bilateral=False,
                                    enable_tophat=False, enable_gamma=False)
        self.project = Project.create(self.root / 'project.json', settings=settings.to_dict(),
                                      calibration_mode='auto')

    def test_microscopy_export_identifies_the_original_format_even_with_a_tiff_crop(self):
        from src.desktop.microscopy_measurements import export_microscopy_measurements
        from src.desktop.training_annotations import AnnotationSession
        from src.desktop.training_editor import read_annotation_region

        for ext, tag in (('jpg', 'jpeg'), ('jpeg', 'jpeg'), ('PNG', 'png'), ('bmp', 'bmp'),
                         ('webp', 'webp'), ('tif', 'tiff')):
            with self.subTest(extension=ext):
                path = self.root / ('sample.' + ext)
                Image.new('L', (16, 16), 100).save(path, lossless=True)
                source, = service.add_sources(self.project, [path])
                target = dict(kind='source', id=source['id'])
                image, valid, context = read_annotation_region(
                    self.project, target, 0, 0, (3, 2, 9, 8), microscopy=True)
                session = AnnotationSession(image, valid, context)
                session.create_object(mask=valid.copy())
                session.confirm_shape()
                result = export_microscopy_measurements(session, self.root, {}, project=self.project)
                folder = Path(result['path'])
                self.assertTrue((folder / 'image.tif').is_file())
                manifest = json.loads((folder / 'manifest.json').read_bytes())
                self.assertEqual(manifest['source_sha256'], source['sha256'])
                self.assertEqual(manifest['intensity'], f'unprocessed_source_{tag}_digital_values')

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

    def prepare_png_tile(self):
        image = np.zeros((64, 64), dtype=np.uint16)
        image[10:20, 12:24] = 52737
        path = self.root / 'original.png'
        Image.fromarray(image).save(path)
        service.add_sources(self.project, [path])
        report = service.prepare(self.project, settings=dict(self.project.settings,
                                  save_raw_tiles=False, min_sub_object_area=1))
        return self.project.get_dataset(report['datasets'][0])

    def test_mask_measurements_identify_direct_png_pixels(self):
        from src.desktop.mask_measurements import measure_masks, read_report

        dataset = self.prepare_png_tile()
        service.extract(self.project, dataset['id'], labels_mode='auto')
        measure_masks(self.project, dataset['id'], dataset['measurement_signature'], ['intensity_mean'])
        row, = read_report(self.project, dataset)['rows']
        self.assertEqual(row['intensity_mean'], 52737)
        self.assertEqual(row['provenance']['storage'], 'source_png')

    def test_original_png_tile_reopens_an_unchanged_legacy_draft(self):
        from src.desktop.training_annotations import AnnotationSession, StaleAnnotationError, reopen_active
        from src.desktop.training_editor import read_annotation_region
        from src.desktop.training_navigation import restored_region

        dataset = self.prepare_png_tile()
        record = service.tile_records(dataset)[0]
        target = dict(kind='tile', id=dataset['id'], tile_name=record['filename'], pixel_source='original')
        h, w = record['transform']['native_crop_shape']
        image, valid, context = read_annotation_region(self.project, target, 0, 0, [0, 0, w, h])
        legacy = AnnotationSession(image, valid, dict(context, original_storage='source_tiff'))
        obj = legacy.create_object(mask=image > 0)
        folder = legacy.save(self.project)
        original = (folder / 'annotation.json').read_bytes()
        for draft in (reopen_active(self.project, folder),
                      restored_region(self.project, image, valid, context, strict=True)[-1]):
            draft.require_current_draft()
            self.assertEqual(draft.image_fingerprint, legacy.image_fingerprint)
            np.testing.assert_array_equal(draft.objects[obj]['mask'], image > 0)
        self.assertEqual((folder / 'annotation.json').read_bytes(), original)
        self.assertEqual(context['original_storage'], 'source_png')
        for storage in ('source_jpeg', 'prepared_raw'):
            with self.subTest(storage=storage), self.assertRaises(StaleAnnotationError):
                AnnotationSession.load(folder, image, valid, dict(context, original_storage=storage))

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
