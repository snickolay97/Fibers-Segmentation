"""End-to-end controls for classifier tables, model copies and review images."""

import csv
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import cv2
import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.desktop import service
from src.desktop.evaluation_crops import EvaluationCrops
from src.desktop.model_chart_text import SOURCE_WARNING, split_warning
from src.desktop.model_evaluation_data import assemble_snapshot, run_evaluation
from src.desktop.model_evaluation_ui import ModelEvaluationPage
from src.desktop.model_training_input import read_training_rows
from src.desktop.object_prediction import load_prediction, predict_objects, save_review
from src.desktop.project import Project
from src.desktop.qt import QtWidgets
from src.desktop.result_exports import export_ml_bundle, export_training_workbook
from src.desktop.segmentation_groups import save_groups
from tools.test_workspace import TemporaryWorkspace


class ClassifierProvenanceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryWorkspace()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        settings = PipelineSettings(target_size=96, overview_size=100, enable_bilateral=False,
                                    enable_tophat=False, enable_gamma=False)
        self.project = Project.create(self.root / 'p/project.json', settings=settings.to_dict(),
                                      calibration_mode='auto')

    def measure(self, *, copies=False):
        for i in range(2):
            path = self.root / f'input{i}.tif'
            if copies and i:
                path.write_bytes((self.root / 'input0.tif').read_bytes())
            else:
                image = np.zeros((64,64), np.uint8)
                image[12:22, 8:18] = 200 - i
                image[41:48, 40:56] = 235
                tifffile.imwrite(path, image)
            service.add_sources(self.project, [path])
        self.assertEqual(service.prepare(self.project)['processed'], 2)
        for d in self.project.datasets:
            service.mark_reviewed(self.project, d['id'])
            self.assertEqual(service.extract(self.project, d['id'], 'auto')['objects'], 2)
            for row, label in zip(service.read_results(d)[1], ('particle', 'fiber')):
                service.assign_object_class(self.project, d['id'], row['Tile_Name'], row['Object_ID'], label)
        self.ids = [d['id'] for d in self.project.datasets]

    def exports(self):
        rows = []
        for i, dataset in enumerate(self.project.datasets):
            path = self.root / f'part{i}.csv'
            service.export_training_csv(dataset, path, project=self.project)
            with path.open(encoding='utf-8', newline='') as stream:
                rows.extend(csv.DictReader(stream))
        return rows

    def write(self, rows):
        path = self.root / 'data.csv'
        with path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return path

    def plan(self, table=None, *, project=None):
        output = run_evaluation(project or self.project, self.ids if not table else [], {}, 'Area',
                                17, 0, preview=True, training_file=table)
        return json.loads(Path(output['path']).read_bytes())

    def test_duplicate_bytes_do_not_become_a_holdout_through_csv_or_legacy_references(self):
        self.measure(copies=True)
        with self.assertRaises(ValueError):
            self.plan()
        rows = self.exports()
        external = Project.create(self.root / 'external/project.json')
        with self.assertRaises(ValueError):
            self.plan(self.write(rows), project=external)
        for row in rows:
            for key in ('Source_ID', 'Source_SHA256', 'Experiment_Group'):
                row.pop(key, None)
        with self.assertRaises(ValueError):
            self.plan(self.write(rows))

    def test_project_experiment_survives_export_and_renaming_one_member(self):
        self.measure()
        save_groups(self.project, dict.fromkeys((s['id'] for s in self.project.sources), 'Run A'), None)
        self.assertTrue(self.plan()['plan']['demo'])
        snapshot = assemble_snapshot(self.project, self.ids, {self.ids[0]:'Manual group'}, 'Area')
        self.assertEqual(len({r['group'] for r in snapshot['rows']}), 1)
        rows = self.exports()
        self.assertEqual({r['Source_SHA256'] for r in rows}, {s['sha256'] for s in self.project.sources})
        self.assertEqual({r['Experiment_Group'].casefold() for r in rows}, {'run a'})
        outside = Project.create(self.root / 'other/project.json')
        self.assertTrue(self.plan(self.write(rows), project=outside)['plan']['demo'])
        workbook = self.root / 'reviewed.xlsx'
        export_training_workbook(self.project.datasets[0], workbook, project=self.project)
        _, _, audits = read_training_rows(workbook, 'Area', lambda: None)
        self.assertEqual(audits[0]['source_sha256'], rows[0]['Source_SHA256'])
        self.assertEqual(audits[0]['group'], 'group:run a')
        bundle = self.root / 'reviewed.zip'
        export_ml_bundle(self.project.datasets[0], bundle, project=self.project)
        with ZipFile(bundle) as archive:
            manifest = json.loads(archive.read('manifest.json'))
        self.assertEqual(manifest.get('source_sha256'), rows[0]['Source_SHA256'])
        self.assertEqual(manifest.get('experiment_group'), 'Run A')

    def test_table_origin_conflicts_and_excluded_metadata(self):
        self.measure()
        rows = self.exports()
        rows[0]['Source_SHA256'] = '0' * 64
        rows[0]['Reviewed'] = 'false'
        with self.assertRaises(ValueError):
            self.plan(self.write(rows))
        rows[1]['Source_SHA256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.plan(self.write(rows))

    def test_legacy_names_alone_do_not_certify_source_independence(self):
        self.measure()
        rows = self.exports()
        for row in rows:
            for key in ('Source_ID', 'Source_SHA256', 'Dataset_ID', 'Measurement_Reference'):
                row.pop(key, None)
        table = self.write(rows)
        plan = self.plan(table)
        self.assertTrue(plan['plan']['test'])
        self.assertIs(plan['plan'].get('source_identity_verified'), False)
        fitted = run_evaluation(self.project, [], {}, 'Area', 17, 0, training_file=table,
                                planned_signature=plan['signature'])
        report = json.loads(Path(fitted['path']).read_bytes())
        self.assertIs(report['report']['source_identity_verified'], False)
        self.assertEqual(split_warning(report, language='en'), (SOURCE_WARNING,))
        for language in ('ru', 'he'):
            self.assertNotIn(SOURCE_WARNING, split_warning(report, language=language))
        del report['plan']['source_identity_verified']
        self.assertEqual(split_warning(report, language='en'), (SOURCE_WARNING,))

    def test_import_verified_only_against_the_original_measurement_bytes(self):
        self.measure()
        rows = self.exports()
        self.assertTrue(self.plan(self.write(rows))['plan']['source_identity_verified'])
        dataset = self.project.datasets[0]
        source = Path(dataset['last_csv'])
        with source.open(encoding='utf-8-sig', newline='') as stream:
            measured = list(csv.DictReader(stream))
        measured[0]['Area'] = rows[0]['Area'] = str(float(measured[0]['Area']) + 3)
        with source.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(measured[0]))
            writer.writeheader()
            writer.writerows(measured)
        self.assertFalse(service.results_are_current(dataset))
        stale = self.plan(self.write(rows))
        self.assertFalse(stale['plan']['source_identity_verified'])
        self.assertEqual(split_warning(stale, language='en'), (SOURCE_WARNING,))
        gallery = EvaluationCrops(self.project.workspace)
        references = {r['Measurement_Reference'] for r in rows}
        entries = gallery.table_measurements(references, self.project.datasets)
        paths = gallery.table_object_paths(stale['snapshot'], entries)
        self.assertEqual(set(paths), {2, 3})

    def test_experiment_linked_through_unmeasured_copy_is_not_split(self):
        self.measure()
        source, other = self.project.sources
        copy = self.root / 'copy.tif'
        copy.write_bytes((self.root / 'input0.tif').read_bytes())
        duplicate, = service.add_sources(self.project, [copy])
        save_groups(self.project, {duplicate['id']:'group', other['id']:'group'}, None)
        self.assertNotEqual(source['id'], duplicate['id'])
        self.assertTrue(self.plan()['plan']['demo'])
        self.assertEqual({row['Experiment_Group'] for row in self.exports()}, {'group'})

    def test_reject_mixed_measurement_space_in_explicit_training_rows(self):
        self.measure()
        rows = self.exports()
        rows[1]['Measurement_Space'] = 'tile_pixels'
        with self.assertRaises(ValueError):
            read_training_rows(self.write(rows), 'Area', lambda: None)
        rows[1]['Reviewed'] = 'false'
        _, included, _ = read_training_rows(self.write(rows), 'Area', lambda: None)
        self.assertEqual(len(included), 3)

    def fit(self):
        self.measure()
        plan = self.plan()
        result = run_evaluation(self.project, self.ids, {}, 'Area', 17, 0, planned_signature=plan['signature'])
        return Path(result['path'])

    def test_model_export_checks_the_actual_staged_bytes_before_publication(self):
        path = self.fit()
        page = SimpleNamespace(window=SimpleNamespace(project=self.project), models=Mock(), status=Mock(),
                               current_result=json.loads(path.read_bytes()), current_result_path=path)
        page.models.currentData.return_value = 'tree'
        page._model_artifact = lambda: ModelEvaluationPage._model_artifact(page)
        target = self.root / 'tree.joblib'
        def wrong_copy(source, staged):
            staged.write_bytes(source.with_name('forest.joblib').read_bytes())
        with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(target), '')), \
                patch.object(QtWidgets.QMessageBox, 'warning') as warning, \
                patch('src.desktop.model_evaluation_ui.shutil.copyfile', wrong_copy):
            ModelEvaluationPage.export_selected_model(page)
        self.assertFalse(target.exists())
        warning.assert_called_once()

    def test_old_model_export_without_hash_requires_explicit_consent(self):
        path = self.fit()
        page = SimpleNamespace(window=SimpleNamespace(project=self.project), models=Mock(), status=Mock(),
                               current_result=json.loads(path.read_bytes()), current_result_path=path)
        page.models.currentData.return_value = 'tree'
        page._model_artifact = lambda: ModelEvaluationPage._model_artifact(page)
        del page.current_result['report']['models']['tree']['artifact_sha256']
        target = self.root / 'legacy.joblib'
        button = QtWidgets.QMessageBox.StandardButton
        with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(target), '')), \
                patch.object(QtWidgets.QMessageBox, 'warning', side_effect=(button.Cancel, button.Save)) as prompt:
            ModelEvaluationPage.export_selected_model(page)
            self.assertFalse(target.exists())
            self.assertEqual(prompt.call_args.args[-1], button.Cancel)
            ModelEvaluationPage.export_selected_model(page)
            self.assertEqual(target.read_bytes(), path.with_name('tree.joblib').read_bytes())
            self.assertEqual(prompt.call_count, 2)

    def predict(self):
        path = self.fit()
        data = self.project.datasets[0]
        row = service.read_results(data)[1][0]
        service.assign_object_class(self.project, data['id'], row['Tile_Name'], row['Object_ID'], None)
        result = predict_objects(self.project, path, 'tree', data['id'])
        report = Path(result['path'])
        row, = load_prediction(self.project, report)['snapshot']['rows']
        return report, data, row

    def test_altered_mask_cannot_support_a_saved_review_or_be_presented_as_exact(self):
        path, d, row = self.predict()
        viewer = EvaluationCrops(self.project.workspace)
        key = row['tile_name'], row['object_id']
        self.assertEqual(viewer.resolve(d['results_dir'], *key)[1], 'exact')
        mask = Path(self.project.workspace) / row['mask_path']
        original = mask.read_bytes()
        pixels = cv2.imdecode(np.frombuffer(original, np.uint8), cv2.IMREAD_UNCHANGED)
        pixels[pixels.shape[0]//2, pixels.shape[1]//2] = 0
        mask.write_bytes(cv2.imencode('.png', pixels)[1].tobytes())
        self.assertNotEqual(viewer.resolve(d['results_dir'], *key)[1], 'exact')
        with self.assertRaises(ValueError):
            load_prediction(self.project, path)
        with self.assertRaises(ValueError):
            save_review(self.project, path, *key, 'correct')
        self.assertFalse(path.with_name('review.json').exists())
        mask.write_bytes(original)
        self.assertTrue(save_review(self.project, path, *key, 'correct'))

    def test_changed_index_and_review_crop_invalidate_the_evidence(self):
        path, d, row = self.predict()
        key = row['tile_name'], row['object_id']
        for file in (Path(d['results_dir']) / 'verification_masks/object_locations.json',
                     Path(self.project.workspace) / row['crop_path']):
            with self.subTest(artifact=file.name):
                original = file.read_bytes()
                file.write_bytes(original + b' ')
                with self.assertRaises(ValueError):
                    save_review(self.project, path, *key, 'correct')
                file.write_bytes(original)

    def test_unsigned_binary_mask_is_never_called_exact(self):
        folder = self.root / 'old/verification_masks'
        folder.mkdir(parents=True)
        mask = folder / 'mask.png'
        mask.write_bytes(cv2.imencode('.png', np.full((2, 3), 255, np.uint8))[1].tobytes())
        index = dict(schema_version=1, objects=[dict(tile_name='tile', object_id=1, mask=mask.name)])
        (folder / 'object_locations.json').write_text(json.dumps(index), encoding='utf-8')
        self.assertEqual(EvaluationCrops(self.root).resolve('old', 'tile', 1), (mask, 'unverified'))
