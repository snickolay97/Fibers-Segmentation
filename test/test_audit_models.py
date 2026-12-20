"""Regression cases for identity, grouping and review of synthetic training data."""

import csv
import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from tools.test_workspace import TemporaryWorkspace
from src.app_settings import PipelineSettings
from src.default_settings import MODEL_DEFAULTS, PIXEL_SEGMENTATION_DEFAULTS, SEGMENTATION_TRAINING_DEFAULTS
from src.desktop import model_evaluation_ui as ui, service
from src.desktop.i18n import tr
from src.desktop.model_evaluation import plan_split
from src.desktop.model_evaluation_data import assemble_snapshot
from src.desktop.model_training_input import read_training_rows
from src.desktop.object_labels import RF_PREDICTORS
from src.desktop.pixel_segmentation import train_pixel_segmentation
from src.desktop.project import Project
from src.desktop.segmentation_evaluation import summarize_pairs
from src.desktop.segmentation_groups import save_groups
from src.desktop.segmentation_snapshot import build_snapshot, inspect_readiness
from src.desktop.tile_edit import TileEdit, TileEditContext
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_dataset_export import export_training_dataset
from src.desktop.training_editor import read_annotation_region
from src.tile_edits import tile_artifact_path


class ModelAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        settings = PipelineSettings(target_size=64, overview_size=100, enable_bilateral=False,
                                    enable_tophat=False, enable_gamma=False)
        self.project = Project.create(self.root / 'p/project.json', settings=settings.to_dict(),
                                      calibration_mode='auto')

    def annotated(self, copies=False):
        sessions = []
        for i in range(2):
            path = self.root / f's{i}.tif'
            if copies and i:
                path.write_bytes((self.root / 's0.tif').read_bytes())
            else:
                tifffile.imwrite(path, np.arange(32 * 32, dtype=np.uint16).reshape(32, 32) + i)
            source = service.add_sources(self.project, [path])[0]
            target = dict(kind='source', id=source['id'])
            session = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, 26, 26]))
            mask = np.zeros((26, 26), bool)
            mask[8:13, 7:14] = True
            session.create_object(mask=mask)
            session.set_class(0)
            session.confirm()
            session.set_complete(True)
            session.save(self.project)
            sessions.append(session)
        return sessions

    def check_export(self):
        self.assertEqual(len(inspect_readiness(self.project)['groups']), 1)
        dest = self.root / 'dataset'
        export_training_dataset(self.project, dest)
        doc = json.loads((dest / 'manifest.json').read_bytes())
        coco = json.loads((dest / 'coco/instances.json').read_bytes())
        self.assertEqual(len(doc['split_groups']), 1)
        self.assertEqual(len(coco['images']), 2)
        self.assertEqual(len({i['solodata_split_group'] for i in coco['images']}), 1)
        return doc

    def test_duplicate_tiffs_share_export_and_snapshot_group(self):
        self.annotated(copies=True)
        self.assertTrue(self.check_export()['overlaps'])

    def test_experiment_keeps_distinct_tiffs_together(self):
        self.annotated()
        save_groups(self.project, {s['id']: 'Exp-A' for s in self.project.sources}, None)
        self.assertFalse(self.check_export()['overlaps'])

    def test_previous_snapshot_keeps_related_tiffs_together_after_group_edit(self):
        self.annotated()
        first = save_groups(self.project, {s['id']: 'Exp-A' for s in self.project.sources}, None)
        folder = Path(self.project.workspace) / 'models/segmentation/Snapshots/Snapshot_001'
        build_snapshot(self.project, folder)
        save_groups(self.project, {self.project.sources[0]['id']: 'New name'}, first['sha256'])
        self.check_export()

    def test_lost_deletion_cannot_resurrect_a_training_mask(self):
        session = self.annotated()[0]
        session.delete_object()
        latest = session.save(self.project)
        self.assertEqual(inspect_readiness(self.project)['counts']['eligible_samples'], 1)
        latest.rename(self.root / 'omitted_from_copy')
        with self.assertRaises(ValueError):
            inspect_readiness(self.project)
        with self.assertRaises(ValueError):
            build_snapshot(self.project, self.root / 'snapshot', allow_within_source_demo=True)
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root / 'dataset')
        self.assertFalse((self.root / 'snapshot' / 'manifest.json').exists())

    def test_excluded_classes_retain_experiment_membership_and_conflicts(self):
        path = self.root / 'training.csv'
        with path.open('w', newline='', encoding='utf8') as stream:
            writer = csv.writer(stream)
            writer.writerow(['Large_Image', 'Experiment_Group', 'Manual_Class_ID', 'Reviewed', *RF_PREDICTORS])
            for image in ('A.tif', 'B.tif'):
                for label in (0, 1, 2):
                    writer.writerow([image, 'E' if label == 2 else '', label, 'true', 12 + label, 1, 1, 1, 0, 0])
        for labels in (None, [0, 1]):
            _, rows, _ = read_training_rows(path, 'Area', lambda: None, labels)
            self.assertEqual({r['group'] for r in rows}, {'group:e'})
            self.assertTrue(plan_split(rows, split_mode='group')['demo'])
        with path.open('a', newline='', encoding='utf8') as stream:
            csv.writer(stream).writerow(['a.tif', 'different', '', 'false'])
        with self.assertRaises(ValueError):
            read_training_rows(path, 'Area', lambda: None, [0, 1])

    def measured(self, count=1):
        image = np.zeros((64, 64), np.uint8)
        image[12:22, 8:18] = 200
        image[41:48, 40:56] = 235
        tifffile.imwrite(self.root / 's0.tif', image)
        for i in range(count):
            path = self.root / f's{i}.tif'
            if i:
                path.write_bytes((self.root / 's0.tif').read_bytes())
            service.add_sources(self.project, [path])
        self.assertEqual(service.prepare(self.project)['processed'], count)
        for dataset in self.project.datasets:
            service.mark_reviewed(self.project, dataset['id'])
            self.measure_and_label(dataset)
        return self.project.datasets[0]

    def measure_and_label(self, dataset):
        self.assertEqual(service.extract(self.project, dataset['id'], 'auto')['objects'], 2)
        for row, key in zip(service.read_results(dataset)[1], ('particle', 'fiber')):
            service.assign_object_class(self.project, dataset['id'], row['Tile_Name'], row['Object_ID'], key)

    def snapshot(self):
        return assemble_snapshot(self.project, [d['id'] for d in self.project.datasets], {}, 'Area')

    def test_replacing_one_of_two_copies_cannot_create_an_independent_split(self):
        dataset = self.measured(2)
        with self.assertRaises(ValueError):
            self.snapshot()
        tifffile.imwrite(dataset['source_path'], np.full((64, 64), 13, np.uint8))
        with self.assertRaises(ValueError):
            self.snapshot()
        dataset['source_signature']['sha256'] = hashlib.sha256(Path(dataset['source_path']).read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_imported_tiles_retain_duplicate_identity_even_with_different_manual_groups(self):
        original = self.measured()
        imports = []
        for directory in ('a', 'b'):
            copied = shutil.copytree(original['path'], self.root / directory / 'copy')
            dataset = service.connect_dataset(self.project, copied)['dataset']
            self.assertFalse(dataset.get('source_id'))
            service.mark_reviewed(self.project, dataset['id'])
            self.measure_and_label(dataset)
            imports.append(dataset['id'])
            record = next(r for r in service.tile_records(dataset) if not r.get('excluded'))
            height, width = record['transform']['native_crop_shape']
            target = dict(kind='tile', id=dataset['id'], tile_name=record['filename'])
            session = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, width, height]))
            session.create_object(mask=session.valid.copy())
            session.set_class(0)
            session.confirm()
            session.set_complete(True)
            session.save(self.project)

        for first, second in (imports, (original['id'], imports[0])):
            with self.subTest(first=first), self.assertRaises(ValueError):
                assemble_snapshot(self.project, [first, second], {first: 'A', second: 'B'}, 'Area')
        single = imports[0]
        self.assertFalse(assemble_snapshot(self.project, [single], {}, 'Area')['rows'])
        confirmed = assemble_snapshot(self.project, [single], {single: 'A'}, 'Area')
        self.assertTrue(confirmed['rows'])
        self.assertIs(confirmed['datasets'][0]['source_verified'], False)
        self.assertEqual(confirmed['datasets'][0]['source_sha256'], original['source_signature']['sha256'])
        self.assertFalse(inspect_readiness(self.project)['counts']['eligible_samples'])
        dest = self.root / 'export'
        export_training_dataset(self.project, dest)
        doc = json.loads((dest / 'manifest.json').read_bytes())
        self.assertEqual(len(doc['regions']), 2)
        self.assertEqual(len(doc['split_groups']), 1)
        self.assertTrue(doc['split_groups'][0]['requires_group_confirmation'])

    def test_changed_mask_or_origin_cannot_supply_pixel_training(self):
        dataset = self.measured()
        index = Path(dataset['results_dir']) / 'verification_masks/object_locations.json'
        index_bytes = index.read_bytes()
        manifest = json.loads(index_bytes)
        entry = manifest['objects'][0]
        path = index.parent / entry['mask']
        original = path.read_bytes()
        mask = cv2.imdecode(np.frombuffer(original, np.uint8), cv2.IMREAD_GRAYSCALE)
        path.write_bytes(cv2.imencode('.png', np.roll(mask, 1, axis=0))[1].tobytes())
        with self.assertRaises(ValueError):
            train_pixel_segmentation(self.project, [dataset['id']], [0, 1], forest_tree_count=1)
        path.write_bytes(original)
        entry['origin_xy'][0] += 6
        index.write_text(json.dumps(manifest), encoding='utf8')
        with self.assertRaises(ValueError):
            train_pixel_segmentation(self.project, [dataset['id']], [0, 1], forest_tree_count=1)
        index.write_bytes(index_bytes)

        def change_after_sampling(event):
            if event['message'] == 'Fitting the pixel model':
                path.write_bytes(b'replaced during fit')

        with self.assertRaises(ValueError):
            train_pixel_segmentation(self.project, [dataset['id']], [0, 1], forest_tree_count=1,
                                     progress=change_after_sampling)
        self.assertEqual(path.read_bytes(), b'replaced during fit')
        self.assertFalse(list((Path(self.project.workspace) / 'pixel_segmentation').glob('Model_*')))

    def test_reports_pin_original_and_edited_tiles_and_warn_if_the_version_is_lost(self):
        dataset = self.measured()
        original = self.snapshot()
        record = service.tile_records(dataset)[0]
        context = TileEditContext(str(self.project.workspace), dataset['id'], dataset['path'], record, 'native')
        native = tile_artifact_path(dataset['path'], record, 'native_filename')
        edit = TileEdit(native, context)
        edit.apply_gamma(1.1)
        saved = edit.save()
        self.measure_and_label(dataset)
        previous = self.snapshot()
        edit.apply_gamma(1.2)
        current = edit.save()
        self.assertNotEqual(current, saved)
        for report, expected in ((original, native), (previous, saved / 'native.png')):
            self.assertEqual(ui.evaluation_tile(self.project, report['datasets'][0], report['rows'][0]), expected)
        (saved / 'native.png').rename(self.root / 'omitted.png')
        page = SimpleNamespace(window=SimpleNamespace(project=self.project))
        with patch.object(ui.QtWidgets.QMessageBox, 'warning') as warning, \
                patch.object(ui.ImageViewer, 'open_image_window') as viewer:
            ui.ModelEvaluationPage.open_tile(page, previous['rows'][0], None, previous['datasets'][0])
        warning.assert_called_once()
        viewer.assert_not_called()

    def test_catalog_seeds_and_translated_tile_action(self):
        for function, defaults in ((plan_split, MODEL_DEFAULTS), (train_pixel_segmentation, PIXEL_SEGMENTATION_DEFAULTS),
                                   (build_snapshot, SEGMENTATION_TRAINING_DEFAULTS),
                                   (summarize_pairs, SEGMENTATION_TRAINING_DEFAULTS)):
            self.assertEqual(inspect.signature(function).parameters['seed'].default, defaults['seed'])
        self.assertEqual(len({tr('Open object tile', lang) for lang in ('en', 'ru', 'he')}), 3)
