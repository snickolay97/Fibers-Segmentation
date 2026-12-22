"""Regression checks for current group identity and unresolved native shapes."""
from pathlib import Path
import json
import os
import sys
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import segmentation_compare as comparison, segmentation_runs as runs
from src.desktop import service
from src.desktop.i18n import set_language, get_language, tr
from src.desktop.project import Project
from src.desktop.qt import QtWidgets
from src.desktop.segmentation_groups import SourceGroups, save_groups
from src.desktop.segmentation_snapshot import build_snapshot, inspect_readiness, load_sample
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_dataset_export import export_training_dataset
from src.desktop.training_editor import TrainingEditor, read_annotation_region
from tools.test_workspace import TemporaryWorkspace


def read(path):
    return json.loads(path.read_bytes())


class SegmentationIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        self.folder = Path(self.enterContext(TemporaryWorkspace()))
        self.project = Project.create(self.folder / 'p/project.json')
        self.workspace = Path(self.project.workspace)
        self.snapshot = self.workspace / 'models/segmentation/Snapshots/Snapshot_001'

    def add(self, number, copy_of=None):
        path = self.folder / f'synthetic_{number}.tif'
        if copy_of:
            path.write_bytes(Path(copy_of['path']).read_bytes())
        else:
            image = np.zeros((64, 64), np.uint8)
            image[12:22, 8:18] = 200 - number
            image[41:48, 40:56] = 235
            tifffile.imwrite(path, image)
        return service.add_sources(self.project, [path])[0]

    def annotated(self, source, *, two=False):
        target = dict(kind='source', id=source['id'])
        session = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, 64, 64]))
        session.create_object(mask=session.image > 220)
        session.set_class(1)
        session.confirm()
        if two:
            session.create_object(mask=(session.image > 100) & (session.image <= 220))
            session.set_class(0)
            session.confirm()
        session.set_complete(True)
        return session

    def test_unannotated_copy_links_snapshot_and_portable_export(self):
        a = self.add(0)
        duplicate = self.add(1, a)
        b, c = self.add(2), self.add(3)
        for source in (a, b, c):
            self.annotated(source).save(self.project)
        save_groups(self.project, {duplicate['id']: 'E', b['id']: 'E'}, None)
        destination = self.folder / 'export'
        export_training_dataset(self.project, destination)
        exported = read(destination / 'manifest.json')
        snapshot = build_snapshot(self.project, self.snapshot, seed=305)
        with self.subTest('export'):
            groups = {r['context']['source_id']: r['split_group'] for r in exported['regions']}
            self.assertEqual(groups[a['id']], groups[b['id']])
            self.assertNotEqual(groups[a['id']], groups[c['id']])
            self.assertEqual(len(exported['split_groups']), 2)
            row = next(r for r in exported['regions'] if r['context']['source_id'] == a['id'])
            self.assertEqual(row['experiment_ids'], [])
            self.assertEqual(row['linked_experiment_ids'], ['E'])
        with self.subTest('snapshot'):
            self.assertEqual(len(snapshot['groups']), 2)
            self.assertEqual(snapshot['split_mode'], 'insufficient')
            self.assertFalse(snapshot['ready_for_independent_test'])
            row = next(s for s in snapshot['samples'] if s['source_id'] == a['id'])
            self.assertEqual(row['experiment_ids'], [])
            self.assertEqual(row['experiment_status'], 'unknown')

    def test_source_groups_follow_transitive_aliases_and_normalize_hex(self):
        a = self.add(0)
        duplicate = self.add(1, a)
        b = self.add(2)
        duplicate['experiment_id'] = 'recorded'
        save_groups(self.project, {duplicate['id']: 'explicit', b['id']: 'explicit'}, None)
        groups = SourceGroups(self.project)
        context = dict(source_id=a['id'], source_identity=dict(recorded_source=dict(sha256=a['sha256'].upper())))
        self.assertEqual(groups.identify(context), (a['sha256'], ['explicit', 'recorded']))
        self.assertEqual(groups.linked_experiments(sha256=b['sha256']), ['explicit', 'recorded'])
        self.assertEqual(groups.linked_experiments(source_id=a['id']), ['explicit', 'recorded'])
        context['source_identity']['recorded_source']['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            groups.identify(context)

    def test_unresolved_shape_cannot_be_reconfirmed_or_exported_as_background(self):
        session = self.annotated(self.add(0), two=True)
        current = session.objects[session.selected_id]
        disputed = current['mask'].copy()
        session.set_ambiguous_crossing(True)
        session.set_shape_complete(True)
        session.set_complete(True)
        saved = session.save(self.project)
        target = self.folder / 'portable'
        export_training_dataset(self.project, target, native=True)
        region = read(target / 'manifest.json')['regions'][0]
        coco = read(target / 'coco/instances.json')
        with self.subTest('semantic'):
            self.assertTrue((tifffile.imread(target / region['unknown'])[disputed] == 1).all())
            self.assertFalse(tifffile.imread(target / region['foreground'])[disputed].any())
            self.assertEqual(region['objects'], 1)
        with self.subTest('coco'):
            self.assertEqual(len(coco['annotations']), 1)
            for image in coco['images']:
                x, y, x1, y1 = image['region_crop_xyxy']
                self.assertFalse(disputed[y:y1, x:x1].any())
        with self.subTest('roundtrip'):
            imported = AnnotationSession.import_export((target / region['manifest']).parent)
            self.assertTrue(imported.ignore[disputed].all())
            self.assertEqual(len(imported.objects), 1)
        doc = build_snapshot(self.project, self.snapshot)
        self.assertFalse(load_sample(self.snapshot, doc['samples'][0])['known'][disputed].any())
        for method in ('confirm', 'confirm_shape'):
            with self.subTest(method):
                restored = AnnotationSession.load(saved)
                restored.select(current['id'])
                with self.assertRaisesRegex(ValueError, 'crossing'):
                    getattr(restored, method)()
        session.set_ambiguous_crossing(False)
        self.assertFalse(current['reviewed'])
        session.confirm()
        session.set_complete(True)
        self.assertTrue(current['shape_reviewed'] and current['reviewed'])

    def test_training_editor_blocks_both_confirmations_in_all_languages(self):
        for index, language in enumerate(('en', 'ru', 'he')):
            with self.subTest(language):
                set_language(language)
                session = self.annotated(self.add(index))
                editor = TrainingEditor(self.project)
                try:
                    editor.open_region(session.image, session.valid, session.context, restored=session)
                    editor.ambiguous.setChecked(True)
                    self.app.processEvents()
                    self.assertIn(tr('Unresolved crossing'), editor.objects.currentItem().text())
                    self.assertFalse(editor.shape_button.isEnabled())
                    self.assertFalse(editor.confirm_button.isEnabled())
                    with self.assertRaises(ValueError) as error:
                        session.confirm()
                    self.assertIn(('crossing', 'пересечении', 'ההצטלבות')[index], str(error.exception))
                    editor.ambiguous.setChecked(False)
                    self.assertTrue(editor.shape_button.isEnabled())
                    self.assertTrue(editor.confirm_button.isEnabled())
                    self.assertFalse(session.objects[session.selected_id]['reviewed'])
                finally:
                    editor.close()
                    editor.deleteLater()
                    self.app.processEvents()

    def trained(self):
        for i in range(8):
            self.annotated(self.add(i)).save(self.project)
        manifest = build_snapshot(self.project, self.snapshot, seed=827)
        roles = {role:[s['source_id'] for s in manifest['samples'] if s['split'] == role]
                 for role in ('train', 'test', 'validation')}
        base = self.folder / 'synthetic.pth'
        base.write_bytes(b'Synthetic weights for testing')
        with patch.object(runs, 'training_python', return_value=Path(sys.executable)):
            run = runs.prepare_run(self.workspace, self.snapshot, 'vit_b', base)

        def simulated(snapshot, base, profile, folder, config, **kwargs):
            file = folder / 'candidate.pth'
            file.write_bytes(b'Synthetic candidate for testing')
            return dict(candidate_sha256=runs.file_hash(file))

        with patch('src.desktop.segmentation_trainer.run_training', simulated):
            runs.execute(self.workspace, run.name)
        self.enterContext(patch.object(comparison, '_predictor', return_value=lambda row, image, points: image > 220))
        return run, roles

    def test_recheck_regrouping_before_validation_deployment_and_consuming_test(self):
        run, roles = self.trained()
        snapshot_bytes = (self.snapshot / 'manifest.json').read_bytes()
        original = comparison.compare(self.workspace, run.name)
        self.assertTrue(original['eligible_for_review'])
        report_path = Path(original['report'])
        report_bytes = report_path.read_bytes()
        changed = save_groups(self.project, {ids[0]: 'Merged' for ids in roles.values()}, None)
        with self.assertRaises(ValueError):
            inspect_readiness(self.project)
        with self.subTest('validation'), self.assertRaisesRegex(ValueError, 'group'):
            comparison.compare(self.workspace, run.name)
        with self.subTest('activation'), self.assertRaisesRegex(ValueError, 'group'):
            runs.activate(self.workspace, run.name, reviewed=True)
        with self.subTest('final'), self.assertRaisesRegex(ValueError, 'group'):
            comparison.compare(self.workspace, run.name, split='test')
        lockbox = runs.model_root(self.workspace) / 'Lockbox'
        self.assertFalse(list(lockbox.glob('Final_*/consumed.json')))
        self.assertEqual(snapshot_bytes, (self.snapshot / 'manifest.json').read_bytes())
        self.assertEqual(report_bytes, report_path.read_bytes())
        save_groups(self.project, {roles['validation'][0]: 'Renamed'}, changed['sha256'])
        self.assertTrue(comparison.compare(self.workspace, run.name)['eligible_for_review'])
        self.assertFalse(runs.activate(self.workspace, run.name, reviewed=True)['experimental'])
        self.assertEqual(comparison.compare(self.workspace, run.name, split='test')['split'], 'test')
        with self.assertRaisesRegex(ValueError, 'already been opened'):
            comparison.compare(self.workspace, run.name, split='test')

    def test_new_alias_of_validation_cannot_join_held_out_groups(self):
        run, roles = self.trained()
        first, second = roles['validation'][:2]
        duplicate = self.add(8, next(source for source in self.project.sources if source['id'] == first))
        save_groups(self.project, {duplicate['id']: 'E', second: 'E'}, None)
        with self.assertRaisesRegex(ValueError, 'group'):
            comparison.compare(self.workspace, run.name)

    def test_rollback_cannot_restore_standard_status_after_experiment_merge(self):
        run, roles = self.trained()
        comparison.compare(self.workspace, run.name)
        runs.activate(self.workspace, run.name, reviewed=True)
        runs.activate(self.workspace, run.name, reviewed=True, experimental=True)
        saved = runs.selections(self.workspace)
        changed = save_groups(self.project, {ids[0]: 'E' for ids in roles.values()}, None)
        with self.assertRaisesRegex(ValueError, 'group'):
            runs.rollback(self.workspace)
        self.assertEqual(runs.selections(self.workspace), saved)
        self.assertTrue(runs.selected_model(self.workspace)['experimental'])
        save_groups(self.project, {}, changed['sha256'])
        self.assertFalse(runs.rollback(self.workspace)['experimental'])

    def test_legacy_copy_blocks_stale_plans_and_current_training_before_torch(self):
        first, roles = self.trained()
        source = next(s for s in self.project.sources if s['id'] == roles['train'][0])
        alias = self.add(8, source)
        alias.pop('sha256')
        self.project.save()
        base = self.folder / 'synthetic.pth'
        with patch.object(runs, 'training_python', return_value=Path(sys.executable)):
            planned = runs.prepare_run(self.workspace, self.snapshot, 'vit_b', base)
            self.assertTrue(comparison.compare(self.workspace, first.name)['eligible_for_review'])
            save_groups(self.project, {alias['id']: 'E', roles['validation'][0]: 'E'}, None)
            with self.subTest('prepare'), self.assertRaisesRegex(ValueError, 'group'):
                runs.prepare_run(self.workspace, self.snapshot, 'vit_b', base)
        with self.subTest('validation'), self.assertRaisesRegex(ValueError, 'group'):
            comparison.compare(self.workspace, first.name)
        with self.subTest('activation'), self.assertRaisesRegex(ValueError, 'group'):
            runs.activate(self.workspace, first.name, reviewed=True)
        with patch('src.desktop.segmentation_trainer.run_training') as trainer:
            with self.assertRaisesRegex(ValueError, 'group'):
                runs.execute(self.workspace, planned.name)
            trainer.assert_not_called()
        self.assertFalse((planned / 'candidate.json').exists())

    def test_group_merge_during_training_prevents_candidate_publication(self):
        _, roles = self.trained()
        with patch.object(runs, 'training_python', return_value=Path(sys.executable)):
            path = runs.prepare_run(self.workspace, self.snapshot, 'vit_b', self.folder / 'synthetic.pth')

        def merge_while_training(snapshot, base, profile, folder, config, **kwargs):
            save_groups(self.project, {ids[0]: 'E' for ids in roles.values()}, None)
            candidate = folder / 'candidate.pth'
            candidate.write_bytes(b'Synthetic changed grouping')
            return dict(candidate_sha256=runs.file_hash(candidate))

        with patch('src.desktop.segmentation_trainer.run_training', merge_while_training):
            with self.assertRaisesRegex(ValueError, 'group'):
                runs.execute(self.workspace, path.name)
        self.assertFalse((path / 'candidate.json').exists())
        self.assertEqual(runs.status(path)['state'], 'failed')

    def test_concurrent_merge_during_prediction_prevents_a_passing_report(self):
        run, roles = self.trained()
        merged = False

        def predict(row, image, points):
            nonlocal merged
            if not merged:
                save_groups(self.project, {ids[0]: 'Merged' for ids in roles.values()}, None)
                merged = True
            return image > 220

        with patch.object(comparison, '_predictor', return_value=predict):
            with self.assertRaisesRegex(ValueError, 'group'):
                comparison.compare(self.workspace, run.name)
        self.assertTrue(merged)
        self.assertFalse(list(run.glob('Comparisons/Comparison_*/report.json')))
