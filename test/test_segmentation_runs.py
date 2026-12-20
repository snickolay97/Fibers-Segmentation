"""CLI, immutable candidates, model selection and one-use held-out evaluation."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.desktop import segmentation_compare as comparison
from src.desktop import segmentation_runs as runs
from src.desktop import segmentation_snapshot as snapshots
from src.desktop.project import atomic_json
from src.desktop.sam_backend import SAM3_REQUIRED_FILES
from tools.segmentation_training import main


class SegmentationRunTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / 'project.json'
        atomic_json(self.project, {})
        self.base = self.root / 'baseline.pth'
        self.base.write_bytes(b'original baseline')
        self.snapshot = self.make_snapshot('snap', {'training': 'train', 'east': 'validation',
                                                     'west': 'validation', 'reserved': 'test'})
        python = patch.object(runs, 'training_python', return_value=Path(sys.executable))
        self.python = python.start()
        self.addCleanup(python.stop)

    def make_snapshot(self, name, splits):
        folder = self.root / name
        (folder / 'samples').mkdir(parents=True)
        image = np.zeros((9, 9), np.uint8)
        image[4, 4] = 255
        target = image > 0
        valid = np.ones_like(target)
        samples, groups = [], []
        for group, split in splits.items():
            file = folder / 'samples' / (group + '.npz')
            np.savez(file, image=image, target=target, known=valid, valid=valid, ignore=~valid)
            samples.append(dict(id=group, group=group, split=split, region_id=group,
                                source_id=group, pixel_variant='native', points=[[4, 4, 1], [0, 0, 0]],
                                path=file.relative_to(folder).as_posix(), sha256=runs.file_hash(file)))
            groups.append(dict(id=group, split=split, aliases=['source:' + group]))
        manifest = dict(format=snapshots.FORMAT, schema_version=1, seed=123,
                        samples=samples, groups=groups, regions=[],
                        split_mode='source_holdout', prompt_policy='synthetic points',
                        test_lockbox={'groups': [g for g, s in splits.items() if s == 'test']})
        manifest['dataset_sha256'] = snapshots._digest(manifest)
        atomic_json(folder / 'manifest.json', manifest)
        return folder

    def run_cli(self, action, *arguments):
        output = io.StringIO()
        with redirect_stdout(output):
            rc = main([action, '--project', str(self.project), *arguments])
        self.assertEqual(rc, 0)
        return json.loads(output.getvalue())

    def prepared(self, snapshot=None, parent=None):
        return runs.prepare_run(self.root, snapshot or self.snapshot, 'vit_b', self.base,
                                {'device': 'cpu'}, parent_run=parent)

    @staticmethod
    def complete_stage(snapshot, base, profile, folder, config, **kwargs):
        candidate = folder / 'candidate.pth'
        candidate.write_bytes(('candidate ' + folder.name).encode())
        return dict(candidate_sha256=runs.file_hash(candidate))

    def published(self, snapshot=None, parent=None):
        path = self.prepared(snapshot, parent)
        with patch('src.desktop.segmentation_trainer.run_training', self.complete_stage):
            runs.execute(self.root, path.name)
        return path

    def test_cli_start_launch_failure_dependency_failure_and_interrupt_status(self):
        with patch.object(runs.subprocess, 'Popen', return_value=Mock(pid=123)) as popen:
            job = self.run_cli('start', '--snapshot', str(self.snapshot), '--profile', 'vit_b',
                               '--base', str(self.base), '--device', 'cpu')
        self.assertEqual(job, {'run': 'Run_001', 'pid': 123})
        self.assertIn('worker', popen.call_args.args[0])
        path = runs.run_path(self.root, job['run'])
        self.assertEqual(self.run_cli('status', '--run', path.name)['state'], 'starting')
        atomic_json(path / 'state.json', dict(state='running', time=runs.moment()))
        self.assertEqual(runs.status(path)['state'], 'interrupted')
        with patch('src.desktop.segmentation_trainer.run_training', side_effect=ImportError('local torch missing')):
            with self.assertRaisesRegex(ImportError, 'torch'):
                self.run_cli('worker', '--run', path.name)
        self.assertEqual(runs.status(path)['state'], 'failed')
        self.assertIn('torch', runs.status(path)['detail'])
        other = self.prepared()
        with patch.object(runs.subprocess, 'Popen', side_effect=OSError('worker launch denied')):
            with self.assertRaisesRegex(OSError, 'worker launch'):
                runs.launch(self.root, other.name)
        self.assertEqual(runs.status(other)['state'], 'failed')
        self.python.side_effect = FileNotFoundError('install segmentation environment')
        with self.assertRaisesRegex(FileNotFoundError, 'install'):
            self.prepared()
        self.assertEqual(len(list(path.parent.glob('Run_*'))), 2)

    def test_cancel_acknowledgement_and_explicit_resume_from_existing_restart(self):
        path = self.prepared()
        def interrupted(*args, cancelled, progress, **kwargs):
            progress({'step': 1})
            (path / 'restart.pt').write_bytes(b'step one')
            self.assertEqual(self.run_cli('cancel', '--run', path.name)['state'], 'running')
            self.assertTrue(cancelled())
            raise InterruptedError('cancelled at a safe step')
        with patch('src.desktop.segmentation_trainer.run_training', interrupted):
            with self.assertRaises(InterruptedError):
                self.run_cli('worker', '--run', path.name)
        self.assertEqual(runs.status(path)['state'], 'cancelled')
        with patch.object(runs.subprocess, 'Popen', return_value=Mock(pid=124)) as proc:
            self.run_cli('resume', '--run', path.name)
        self.assertIn('--resume', proc.call_args.args[0])
        self.assertFalse((path / 'cancel.request').exists())
        with patch('src.desktop.segmentation_trainer.run_training', side_effect=self.complete_stage) as trainer:
            self.run_cli('worker', '--run', path.name, '--resume')
        self.assertTrue(trainer.call_args.kwargs['resume'])
        self.assertEqual(runs.status(path)['state'], 'completed')
        self.assertEqual(self.base.read_bytes(), b'original baseline')

    def test_no_silent_restart_and_reject_changed_input_before_training(self):
        path = self.prepared()
        atomic_json(path / 'state.json', dict(state='cancelled', time=runs.moment()))
        with patch.object(runs.subprocess, 'Popen') as process:
            with self.assertRaisesRegex(ValueError, 'restart.pt'):
                self.run_cli('resume', '--run', path.name)
            process.assert_not_called()
        with patch('src.desktop.segmentation_trainer.run_training') as trainer:
            with self.assertRaisesRegex(ValueError, 'restart.pt'):
                self.run_cli('worker', '--run', path.name, '--resume')
            (path / 'restart.pt').write_bytes(b'unchanged restart')
            self.base.write_bytes(b'changed weights')
            with self.assertRaisesRegex(ValueError, 'changed'):
                self.run_cli('worker', '--run', path.name, '--resume')
            trainer.assert_not_called()
        self.assertEqual((path / 'restart.pt').read_bytes(), b'unchanged restart')
        self.assertFalse((path / 'candidate.json').exists())

    def test_oom_keeps_restart_and_cannot_publish_a_replaced_candidate(self):
        path = self.prepared()
        restart = path / 'restart.pt'
        restart.write_bytes(b'saved prior step')
        with patch('src.desktop.segmentation_trainer.run_training', side_effect=RuntimeError('out of memory')):
            with self.assertRaisesRegex(RuntimeError, 'out of memory'):
                runs.execute(self.root, path.name, resume=True)
        self.assertEqual(restart.read_bytes(), b'saved prior step')
        self.assertEqual(runs.status(path)['state'], 'failed')
        def replaced(*args, **kwargs):
            summary = self.complete_stage(*args, **kwargs)
            (path / 'candidate.pth').write_bytes(b'replaced before registry publication')
            return summary
        with patch('src.desktop.segmentation_trainer.run_training', replaced):
            with self.assertRaisesRegex(ValueError, 'andidate'):
                runs.execute(self.root, path.name, resume=True)
        self.assertFalse((path / 'candidate.json').exists())

    def test_published_candidate_is_immutable_and_duplicate_worker_preserves_state(self):
        path = self.published()
        before = (path / 'state.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'immutable'):
            runs.execute(self.root, path.name)
        self.assertEqual((path / 'state.json').read_bytes(), before)
        self.assertEqual(runs.verified_candidate(self.root, path.name)['checkpoint_sha256'],
                         runs.file_hash(path / 'candidate.pth'))
        (path / 'candidate.pth').write_bytes(b'changed after publication')
        with self.assertRaisesRegex(ValueError, 'changed'):
            runs.verified_candidate(self.root, path.name)
        with self.assertRaises(ValueError):
            self.run_cli('activate', '--run', path.name, '--reviewed', '--experimental')
        self.assertIsNone(runs.selected_model(self.root))

    def test_status_recovers_interrupted_publication_after_verifying_weights(self):
        path = self.published()
        atomic_json(path / 'state.json', dict(state='running', time=runs.moment(), pid=1))
        self.assertEqual(self.run_cli('status', '--run', path.name)['state'], 'completed')
        self.assertEqual(runs.read_json(path / 'state.json')['state'], 'completed')
        atomic_json(path / 'state.json', dict(state='running', time=runs.moment(), pid=1))
        (path / 'candidate.pth').write_bytes(b'incorrect saved weights')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.run_cli('status', '--run', path.name)
        self.assertEqual(runs.read_json(path / 'state.json')['state'], 'running')

    def test_rollback_checks_pinned_baseline_and_previously_selected_candidate(self):
        a, b = self.published(), self.published()
        settings = dict(profile=['micro_sam', 'vit_b'], checkpoint=str(self.base), device='cpu')
        runs.activate(self.root, a.name, reviewed=True, experimental=True, previous=settings)
        runs.activate(self.root, b.name, reviewed=True, experimental=True)
        weights = a / 'candidate.pth'
        original = weights.read_bytes()
        metadata = runs.read_json(a / 'candidate.json')
        weights.write_bytes(b'replacement')
        forged = {**metadata, 'checkpoint_sha256': runs.file_hash(weights)}
        forged['summary'] = {**metadata['summary'], 'candidate_sha256': forged['checkpoint_sha256']}
        atomic_json(a / 'candidate.json', forged)
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.run_cli('rollback')
        self.assertEqual(runs.selected_model(self.root)['run'], b.name)
        weights.write_bytes(original)
        atomic_json(a / 'candidate.json', metadata)
        self.assertEqual(self.run_cli('rollback')['run'], a.name)
        self.base.write_bytes(b'baseline changed at original path')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.run_cli('rollback')
        self.assertEqual(len(runs.selections(self.root)), 3)
        self.base.write_bytes(b'original baseline')
        self.assertEqual(self.run_cli('rollback')['settings'], settings)
        self.base.write_bytes(b'baseline changed before next project open')
        with self.assertRaisesRegex(ValueError, 'changed'):
            runs.selected_model(self.root)
        with self.assertRaisesRegex(ValueError, 'No previous'):
            self.run_cli('rollback')

    def test_replay_lineage_reference_run_heldout_lockbox_and_promotion(self):
        first = self.published()
        updated = self.make_snapshot('new', {'training':'train', 'fresh':'train', 'east':'validation',
                                             'west':'validation', 'reserved':'test'})
        second = self.published(updated, first.name)
        spec = runs._spec(second)
        self.assertEqual(spec['base_sha256'], runs.file_hash(first / 'candidate.pth'))
        with patch.object(comparison, '_predictor', return_value=lambda row, image, points: image > 0):
            fixed = self.run_cli('compare', '--run', second.name, '--device', 'cpu')
            old = self.run_cli('compare', '--run', second.name, '--device', 'cpu', '--reference-run', first.name)
            self.assertTrue(fixed['eligible_for_review'])
            self.assertFalse(old['eligible_for_review'])
            self.assertEqual(runs.read_json(fixed['report'])['reference_sha256'], runs.file_hash(self.base))
            old_report = runs.read_json(old['report'])
            self.assertEqual(old_report['reference_sha256'], runs.file_hash(first / 'candidate.pth'))
            self.assertEqual(old_report['reference_run'], first.name)
            result = self.run_cli('compare', '--run', first.name, '--device', 'cpu', '--split', 'test')
            self.assertFalse(result['eligible_for_review'])
            with self.assertRaisesRegex(ValueError, 'already been opened'):
                self.run_cli('compare', '--run', second.name, '--device', 'cpu', '--split', 'test')
        self.assertEqual(len(list((runs.model_root(self.root) / 'Lockbox').glob('Final_*/consumed.json'))), 1)
        self.assertEqual(self.run_cli('activate', '--run', second.name, '--reviewed')['run'], second.name)
        self.assertEqual(self.base.read_bytes(), b'original baseline')

    def test_activation_checks_paired_validation_evidence_and_strict_booleans(self):
        path = self.published()
        with patch.object(comparison, '_predictor', return_value=lambda row, image, points: image > 0):
            result = self.run_cli('compare', '--run', path.name, '--device', 'cpu')
        self.assertIs(result['eligible_for_review'], True)
        report = Path(result['report'])
        original = runs.read_json(report)
        broken = runs.read_json(report)
        broken['rows'][0]['candidate']['false_negative_pixels'] = 1
        for key, value in (
                ('eligible_for_review', 'false'), ('eligible_for_review', 1), ('split', 'test'),
                ('split_mode', 'within_source_demo'), ('policy', {}), ('reference_run', path.name),
                ('snapshot_sha256', ''), ('reference_sha256', ''), ('independent_groups', 10),
                ('rows', []), ('rows', [{**original['rows'][0], 'group': 'training'}, *original['rows'][1:]]),
                ('rows', broken['rows']), ('groups', {}), ('macro', {}), ('run', 'Run_099')):
            with self.subTest(field=key, value=value):
                atomic_json(report, {**original, key: value})
                with self.assertRaisesRegex(ValueError, 'independent comparison'):
                    runs.activate(self.root, path.name, reviewed=True)
        atomic_json(report, original)
        for reviewed, experimental in (('false', False), (True, 'false')):
            with self.assertRaisesRegex(ValueError, 'Explicit review'):
                runs.activate(self.root, path.name, reviewed=reviewed, experimental=experimental)
        self.assertIsNone(runs.selected_model(self.root))
        self.assertEqual(runs.activate(self.root, path.name, reviewed=True)['run'], path.name)

    def test_invalid_replay_and_tampered_run_spec_fail_without_new_run(self):
        old = self.published()
        missing = self.make_snapshot('missing', {'new':'train','east':'validation','reserved':'test'})
        mixed = self.make_snapshot('mixed', {'training':'train','reserved':'train','west':'validation','new':'test'})
        with self.assertRaisesRegex(ValueError, 'replay'):
            self.prepared(missing, old.name)
        with self.assertRaisesRegex(ValueError, 'held.out'):
            self.prepared(mixed, old.name)
        unrelated = self.published(mixed)
        with self.assertRaisesRegex(ValueError, 'held.out'):
            comparison.compare(self.root, old.name, split='test', reference_run=unrelated.name)
        self.assertFalse((runs.model_root(self.root) / 'Lockbox').exists())
        spec = runs._spec(old)
        spec['config']['seed'] += 1
        atomic_json(old / 'run.json', spec)
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            runs.verified_candidate(self.root, old.name)

    def test_final_test_aliases_survive_renamed_groups_and_failed_evaluation(self):
        first = self.published()
        renamed = self.make_snapshot('renamed', {'training': 'train', 'east': 'validation', 'new-id': 'test'})
        manifest = snapshots.load_snapshot(renamed)
        group = next(g for g in manifest['groups'] if g['split'] == 'test')
        group['aliases'] = ['source:reserved', 'experiment:new-id']
        manifest.pop('dataset_sha256')
        manifest['dataset_sha256'] = snapshots._digest(manifest)
        atomic_json(renamed / 'manifest.json', manifest)
        second = self.published(renamed)
        predict = Mock(side_effect=RuntimeError('interrupt after first test input'))
        with patch.object(comparison, '_predictor', return_value=predict):
            with self.assertRaisesRegex(RuntimeError, 'first test input'):
                comparison.compare(self.root, first.name, split='test')
            with self.assertRaisesRegex(ValueError, 'already been opened'):
                comparison.compare(self.root, second.name, split='test')
        self.assertEqual(predict.call_count, 1)

    def test_rollback_checks_sam3_configuration_directory(self):
        path = self.published()
        model = self.root / 'sam3'
        model.mkdir()
        for filename in SAM3_REQUIRED_FILES:
            (model / filename).write_bytes(filename.encode())
        settings = dict(profile=['sam3', 'sam3'], checkpoint=str(model), device='cpu')
        runs.activate(self.root, path.name, reviewed=True, experimental=True, previous=settings)
        processor = model / 'processor_config.json'
        processor.write_bytes(b'new input settings')
        with self.assertRaisesRegex(ValueError, 'baseline weights changed'):
            self.run_cli('rollback')
        self.assertEqual(runs.selected_model(self.root)['run'], path.name)
        processor.write_bytes(processor.name.encode())
        self.assertEqual(self.run_cli('rollback')['settings'], settings)
