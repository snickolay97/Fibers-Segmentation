"""Single-classifier evaluations remain usable through the saved report and prediction UI."""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import service
from src.desktop.i18n import set_language
from src.desktop.model_evaluation_charts import PerformanceChartsDialog
from src.desktop.model_evaluation_ui import _class_name
from src.desktop.model_names import save_model_name
from src.desktop.model_split_gallery import ModelSplitGallery
from src.desktop.object_prediction import load_prediction
from src.desktop.object_prediction_ui import PredictionSetupDialog
from src.desktop.project import atomic_json
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.widgets import image_pool

if __package__:
    from . import test_model_evaluation as fixtures
else:
    import test_model_evaluation as fixtures


class SelectedModelReportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.fixture = fixtures.ModelEvaluationTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.project = self.fixture.project

    def keep(self, dialog):
        self.addCleanup(self.dispose, dialog)
        return dialog

    def dispose(self, dialog):
        dialog.close()
        image_pool().waitForDone(5000)
        dialog.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(dialog, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def fit(self, key, training):
        request = dict(self.fixture.request, dataset_ids=training, folds=0, model_ids=[key])
        preview = service.execute_action(self.project, request)
        plan = json.loads(Path(preview['path']).read_text(encoding='utf-8'))
        run = service.execute_action(self.project, dict(
            request, preview=False, planned_signature=plan['signature']))
        path = Path(run['path'])
        return path, json.loads(path.read_text(encoding='utf-8'))

    def test_single_estimator_scores_gallery_history_and_real_inference(self):
        training = [self.fixture.add_dataset(i) for i in range(5)]
        target = self.fixture.add_dataset(5)
        service.assign_object_class(self.project, target, 'tile', 2, None)
        self.project.active_dataset_id = target
        labels = Path(service.get_object_labels(self.project.get_dataset(target))['path'])
        before = labels.read_bytes()
        saved = {}
        for key, title in (('tree', 'Decision tree'), ('forest', 'Random forest')):
            path, payload = self.fit(key, training)
            saved[key] = path, payload
            report = payload['report']
            self.assertEqual(set(report['models']), {'dummy', key})
            charts = self.keep(PerformanceChartsDialog(None, report, _class_name))
            self.assertEqual(charts.tabs.count(), 3 if key == 'forest' else 2)
            gallery = self.keep(ModelSplitGallery(None, self.project.workspace, payload, _class_name))
            self.assertEqual(gallery.model.currentData(), key)
            self.assertEqual(gallery.model.currentText(), title)
            self.assertEqual(gallery.model.itemText(gallery.model.findData('dummy')), 'Majority-class baseline')
            gallery.part.setCurrentIndex(gallery.part.findData('test'))
            for index, row in zip(payload['plan']['test'], report['predictions']):
                self.assertEqual(gallery._prediction(index), row['predicted'][key])
            save_model_name(path, key, 'Trained ' + key)
        for key, (path, payload) in saved.items():
            with self.subTest(key=key):
                preferred = str(path), key
                dialog = self.keep(PredictionSetupDialog(self.project, preferred_model=preferred))
                self.assertEqual(dialog.models.count(), 2)
                self.assertEqual(dialog.models.currentData(), preferred)
                self.assertIn('Trained ' + key, dialog.models.currentText())
                self.assertTrue(dialog.predict.isEnabled())
                dialog.predict.click()
                result = service.execute_action(self.project, dict(action='object_prediction', **dialog.request))
                prediction = load_prediction(self.project, result['path'])
                self.assertEqual(prediction['model']['name'], key)
                self.assertEqual(prediction['model']['training_signature'], payload['signature'])
                self.assertEqual([r['object_id'] for r in prediction['snapshot']['rows']], [2])
                self.assertEqual(labels.read_bytes(), before)

    def test_an_unavailable_preference_never_silently_selects_another_estimator(self):
        path, _ = self.fit('tree', [self.fixture.add_dataset(0)])
        for language, key, title in (('en', 'dummy', 'Decision tree'), ('ru', 'forest', 'Дерево решений'),
                                     ('he', 'forest', 'עץ החלטה')):
            set_language(language)
            dialog = self.keep(PredictionSetupDialog(self.project, preferred_model=(str(path), key)))
            self.assertEqual(dialog.models.currentIndex(), -1)
            self.assertFalse(dialog.model_notice.isHidden())
            self.assertFalse(dialog.predict.isEnabled())
            dialog.predict.click()
            self.assertIsNone(dialog.request)
            dialog.models.setCurrentIndex(0)
            self.assertEqual(dialog.models.currentData(), (str(path), 'tree'))
            self.assertIn(title, dialog.models.currentText())
            self.assertTrue(dialog.model_notice.isHidden())
            self.assertTrue(dialog.predict.isEnabled())

    def test_report_cannot_enable_classifier_not_selected_in_training_plan(self):
        source = self.fixture.add_dataset(0)
        path, payload = self.fit('forest', [source])
        service.assign_object_class(self.project, source, 'tile', 2, None)
        payload['training_options']['model_ids'] = ['tree']
        payload['signature'] = service.fingerprint({
            key: payload[key] for key in ('snapshot', 'plan', 'training_options')})
        atomic_json(path, payload)
        with patch('joblib.load', side_effect=AssertionError('Conflicting plan must fail before model loading')):
            with self.assertRaisesRegex(ValueError, 'damaged or incompatible'):
                service.execute_action(self.project, dict(action='object_prediction', dataset_id=source,
                                                           model_key='forest', evaluation_path=str(path)))

    def test_archived_scores_can_be_plotted_without_a_runnable_estimator(self):
        scores = dict(models={'archived': dict(macro_f1=.5)}, classes=[0, 1])
        chart = self.keep(PerformanceChartsDialog(None, scores, _class_name))
        self.assertEqual(chart.tabs.count(), 1)
        scores['models']['archived']['confusion'] = [[1, 1], [1, 1]]
        chart = self.keep(PerformanceChartsDialog(None, scores, _class_name))
        self.assertEqual(chart.tabs.count(), 2)
