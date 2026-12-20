"""Model selection must survive preview, worker dispatch, artifact loading and inference."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.desktop import service
from src.desktop.model_catalog import OBJECT_MODEL_IDS, normalize_model_ids
from src.desktop.model_evaluation import _estimator_registry, evaluate
from src.desktop.object_labels import RF_PREDICTORS
from src.desktop.object_prediction import _load_classifier
from src.desktop.project import Project, atomic_json


class EstimatorSelectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = Project.create(self.root / 'project.json')
        self.table = self.root / 'reviewed.csv'
        self.write_groups(5)
        self.request = dict(action='model_evaluation', dataset_ids=[], groups={}, area='Area',
                            training_file=str(self.table), seed=42, folds=2, forest_tree_count=3)

    def write_groups(self, count):
        with self.table.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream)
            writer.writerow(['Large_Image', 'Manual_Class_ID', *RF_PREDICTORS])
            for group in range(count):
                for obj in range(4):
                    writer.writerow([f'source-{group}.tif', obj % 2, 5 + obj, 1 + obj % 2, .9, 1, 2, 0])

    def preview(self, **options):
        result = service.execute_action(self.project, dict(self.request, preview=True, **options))
        return json.loads(Path(result['path']).read_text(encoding='utf-8'))

    def test_selectable_classifiers_have_factories_and_the_baseline_is_automatic(self):
        registry = _estimator_registry(self.request['forest_tree_count'])
        self.assertEqual(set(OBJECT_MODEL_IDS), set(registry) - {'dummy'})
        self.assertEqual(normalize_model_ids(), ('tree', 'forest'))
        for key in OBJECT_MODEL_IDS:
            factory, candidates = registry[key]
            self.assertTrue(callable(factory))
            self.assertTrue(candidates)

    def test_worker_fits_only_selected_estimators_and_predicts_from_saved_model(self):
        reference = self.preview()
        for key in ('tree', 'forest'):
            with self.subTest(model=key):
                plan = self.preview(model_ids=[key])
                self.assertEqual(plan['snapshot'], reference['snapshot'])
                self.assertEqual(plan['plan'], reference['plan'])
                self.assertEqual(plan['training_options']['model_ids'], [key])
                self.assertEqual('forest_tree_count' in plan['training_options'], key == 'forest')
                request = self.root / (key + '.json')
                atomic_json(request, dict(self.request, project_path=self.project.path, model_ids=[key],
                                          preview=False, planned_signature=plan['signature']))
                worker = subprocess.run(  # noqa: S603 - Fixed worker module and locally generated model request.
                    [sys.executable, '-B', '-m', 'src.desktop.worker', '--request', str(request)],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, encoding='utf-8', timeout=60)
                self.assertEqual(worker.returncode, 0, worker.stdout + worker.stderr)
                events = [json.loads(line) for line in worker.stdout.splitlines()]
                path = Path(events[-1]['summary']['path'])
                self.assertEqual(list(path.parent.glob('*.joblib')), [path.with_name(key + '.joblib')])
                estimator, saved, provenance = _load_classifier(self.root, path, key, None)
                self.assertEqual(provenance['training_signature'], plan['signature'])
                self.assertEqual(saved['training_options'], plan['training_options'])
                report = saved['report']
                self.assertEqual(list(report['models']), ['dummy', key])
                self.assertEqual('tree_nodes' in report, key == 'tree')
                self.assertEqual('permutation_importance' in report['models'][key], key == 'forest')
                predictions = report['predictions']
                self.assertTrue(predictions)
                for row in predictions:
                    self.assertEqual(set(row['predicted']), {'dummy', key})
                    self.assertEqual('tree_path' in row, key == 'tree')
                self.assertEqual(estimator.predict([row['values'] for row in predictions]).tolist(),
                                 [row['predicted'][key] for row in predictions])
                # One baseline fit, eight candidates on two training folds and one final fit.
                total = 1 + 8 * 2 + 1
                steps = [(event['current'], event['total']) for event in events if 'current' in event]
                self.assertEqual(steps, [(i, total) for i in range(1, total + 1)])

    def test_explicit_selection_is_order_independent_and_bound_to_the_confirmed_plan(self):
        selection = self.preview(model_ids=['forest', 'tree'])
        self.assertEqual(selection['training_options']['model_ids'], ['tree', 'forest'])
        self.assertEqual(selection['signature'], self.preview(model_ids=['tree', 'forest'])['signature'])
        tree = self.preview(model_ids=['tree'])
        self.assertEqual(tree['signature'], self.preview(model_ids=['tree'], forest_tree_count=32)['signature'])
        with patch('src.desktop.model_evaluation_data.evaluate') as fit:
            for models in (['forest'], ['tree', 'forest'], None):
                with self.subTest(models=models), self.assertRaises(ValueError):
                    service.execute_action(self.project, dict(self.request, model_ids=models,
                                                             planned_signature=tree['signature']))
            fit.assert_not_called()
        self.assertFalse((self.root / 'model_evaluations').exists())

    def test_invalid_or_incompatible_models_never_create_a_plan_or_start_training(self):
        for invalid in ([], ['tree', 'tree'], ['dummy'], ['tree', 'sam1_vit_b'], ['pixel_forest'],
                        ['mask2former'], 'forest', [0], [False],
                        {'tree': True}, [['tree']]):
            with self.subTest(models=invalid):
                with self.assertRaises(ValueError):
                    self.preview(model_ids=invalid)
                with self.assertRaises(ValueError):
                    evaluate([], [], {}, model_ids=invalid)
        self.assertFalse(list((self.root / 'jobs').glob('Model_plan_*.json')))

    def test_legacy_signature_and_single_source_demonstration(self):
        self.write_groups(1)
        self.request['folds'] = 0
        legacy = self.preview()
        self.assertEqual(legacy['signature'], service.fingerprint(dict(
            snapshot=legacy['snapshot'], plan=legacy['plan'],
            training_options=dict(forest_tree_count=3, class_ids=None, split_mode='group'))))
        for models in (None, ['tree'], ['forest']):
            with self.subTest(models=models):
                plan = self.preview(model_ids=models)
                result = service.execute_action(self.project, dict(self.request, model_ids=models,
                                                                   planned_signature=plan['signature']))
                saved = json.loads(Path(result['path']).read_text(encoding='utf-8'))
                self.assertTrue(saved['plan']['demo'])
                self.assertEqual(list(saved['report']['models']), models or ['tree', 'forest'])
                self.assertFalse(saved['report']['predictions'])
                for model in saved['report']['models'].values():
                    self.assertNotIn('macro_f1', model)


if __name__ == '__main__':
    unittest.main()
