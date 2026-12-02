"""Numerical and restart contracts of decoder-only local training."""
from importlib.util import find_spec
from contextlib import ExitStack
import hashlib
import importlib.metadata
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.app_settings import PipelineCancelled
from src.desktop import segmentation_trainer as trainer


@unittest.skipUnless(find_spec('torch'), 'requires the optional training environment')
class SegmentationTrainerTests(unittest.TestCase):
    def setUp(self):
        import torch
        self.torch = torch
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root/'base.pth'
        self.base.write_bytes(b'small fixture')
        self.cfg = dict(device='cpu', epochs=3, learning_rate=.05, patience=3, seed=41)
        self.sample = dict(image=np.arange(6, dtype=np.uint16).reshape(2, 3),
                           known=np.array([[1, 1, 0], [1, 1, 0]], bool),
                           target=np.array([[1, 0, 0], [1, 0, 0]], bool))
        rows = [dict(id=str(i), split='train' if i < 3 else 'validation', points=[[0, 0, 1]])
                for i in range(4)]
        self.manifest = dict(dataset_sha256='fixture-digest', split_mode='source_holdout', samples=rows)
        from src.desktop import segmentation_snapshot
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(segmentation_snapshot, 'load_snapshot', side_effect=lambda folder:self.manifest))
        stack.enter_context(patch.object(segmentation_snapshot, 'load_sample', side_effect=lambda folder, row:self.sample))
        stack.enter_context(patch.object(trainer, 'load_predictor', side_effect=self.predictor))
        stack.enter_context(patch.object(trainer, 'predict_sample', side_effect=self.predict))

    def predictor(self, checkpoint, profile, device):
        torch = self.torch
        model = torch.nn.Module()
        model.image_encoder = torch.nn.Linear(1, 1).requires_grad_(False)
        model.mask_decoder = torch.nn.Linear(1, 1)
        return SimpleNamespace(model=model)

    def predict(self, predictor, image, points):
        # Exercise optimizer and torch RNG restoration with a real differentiable step.
        tensor = self.torch.as_tensor(image.astype(np.float32)) / 10
        if predictor.model.mask_decoder.training:
            tensor = tensor + self.torch.rand_like(tensor) / 10
        return predictor.model.mask_decoder(tensor[..., None])[..., 0], None

    def run_job(self, name, **kwargs):
        return trainer.run_training(self.root, self.base, 'vit_b', self.root/name,
                                    self.cfg, **kwargs)

    def test_unknown_cells_have_zero_gradient_and_do_not_change_loss(self):
        torch = self.torch
        target, known = self.sample['target'], self.sample['known']
        scores = torch.zeros(target.shape, requires_grad=True)
        loss = trainer.masked_loss(scores, target, known)
        loss.backward()
        self.assertTrue((scores.grad[~known] == 0).all())
        self.assertTrue((scores.grad[known] != 0).all())
        with torch.no_grad():
            scores[~known] = 1000
        self.assertEqual(trainer.masked_loss(scores, target, known).item(), loss.item())
        with self.assertRaises(ValueError):
            trainer.masked_loss(scores, target, np.zeros_like(known))
        self.assertTrue(torch.isfinite(trainer.masked_loss(scores, np.zeros_like(target), known)))

    def test_cancellation_resumes_same_optimizer_rng_and_candidate(self):
        expected = self.run_job('reference')
        events = []
        with self.assertRaises(PipelineCancelled):
            self.run_job('interrupted', cancelled=lambda:bool(events), progress=events.append)
        self.assertEqual(events[0]['phase'], 'train')
        folder = self.root/'interrupted'
        self.assertFalse((folder/'candidate.pth').exists())
        restart = self.torch.load(folder/'restart.pt', weights_only=True)
        self.assertEqual(restart['position'], 1)
        self.assertTrue(restart['optimizer']['state'])
        interrupted_elapsed = restart['training_elapsed_seconds']
        self.assertGreater(interrupted_elapsed, 0)
        actual = self.run_job('interrupted', resume=True)
        self.assertGreater(actual['training_invocation_elapsed_seconds'], 0)
        self.assertAlmostEqual(actual['training_elapsed_seconds'],
                               interrupted_elapsed + actual['training_invocation_elapsed_seconds'])
        self.assertEqual(expected['training_elapsed_seconds'], expected['training_invocation_elapsed_seconds'])
        environment = actual['dependencies']
        self.assertIsNone(environment['cuda_device'])
        self.assertTrue(environment['python_build'] and environment['platform'])
        installed = {(dist.metadata['Name'], dist.version) for dist in importlib.metadata.distributions()}
        self.assertEqual({(p['name'], p['version']) for p in environment['packages']}, installed)
        payload = json.dumps(environment['packages'], ensure_ascii=False, separators=(',', ':'), sort_keys=True)
        self.assertEqual(environment['packages_sha256'], hashlib.sha256(payload.encode('utf-8')).hexdigest())
        reference = environment.get('installer_constraints_reference')
        if reference:
            constraints = Path(trainer.__file__).resolve().parents[2]/reference['path']
            self.assertEqual(reference['sha256'], hashlib.sha256(constraints.read_bytes()).hexdigest())
        self.assertEqual(actual['history'], expected['history'])
        first = self.torch.load(expected['candidate_path'], weights_only=True)
        second = self.torch.load(actual['candidate_path'], weights_only=True)
        for key in first:
            self.torch.testing.assert_close(first[key], second[key], atol=0, rtol=0)
        self.assertEqual(self.run_job('interrupted', resume=True), actual)
        self.assertEqual(json.loads((folder/'training_summary.json').read_text()), actual)

    def test_cuda_inventory_uses_the_selected_device_index(self):
        torch = Mock(__version__='fixture')
        torch.version.cuda = '12.8'
        torch.cuda.current_device.return_value = 1
        torch.cuda.get_device_properties.return_value = SimpleNamespace(name='Fixture GPU',total_memory=4096)
        torch.cuda.get_device_capability.return_value = (9, 0)
        torch.backends.cudnn.version.return_value = 91001
        device = trainer._dependencies(torch, 'cuda')['cuda_device']
        self.assertEqual(device, dict(index=1,name='Fixture GPU',total_memory_bytes=4096,
                                      compute_capability=[9,0],cudnn_version=91001))
        torch.cuda.get_device_properties.assert_called_once_with(1)
        torch.cuda.get_device_capability.assert_called_once_with(1)

    def test_mismatch_existing_output_and_nonfinite_fail_closed(self):
        with self.assertRaises(PipelineCancelled):
            self.run_job('run', cancelled=lambda:True)
        with self.assertRaises(FileExistsError):
            self.run_job('run')
        for values, key in ((self.cfg, 'seed'), (self.manifest, 'dataset_sha256')):
            original = values[key]
            values[key] = original + 1 if isinstance(original, int) else 'changed'
            with self.assertRaisesRegex(ValueError, 'resume'):
                self.run_job('run', resume=True)
            values[key] = original
        self.base.write_bytes(b'changed fixture')
        with self.assertRaisesRegex(ValueError, 'resume'):
            self.run_job('run', resume=True)
        self.base.write_bytes(b'small fixture')
        with patch.object(trainer, 'predict_sample', return_value=(self.torch.full((2, 3), float('nan')), None)):
            with self.assertRaises(FloatingPointError):
                self.run_job('run', resume=True)
        with patch.object(trainer, 'predict_sample', side_effect=self.torch.OutOfMemoryError('fixture')):
            with self.assertRaisesRegex(RuntimeError, 'out of memory'):
                self.run_job('run', resume=True)
        self.assertFalse((self.root/'run'/'candidate.pth').exists())
        self.assertEqual(self.torch.load(self.root/'run'/'restart.pt', weights_only=True)['position'], 0)

    def test_validation_selects_earlier_best_and_stops_training(self):
        self.cfg.update(epochs=8, patience=1)
        original = trainer._sample_loss
        def score(predictor, sample, record):
            if record['split'] == 'validation':
                return self.torch.tensor(1.)
            return original(predictor, sample, record)
        with patch.object(trainer, '_sample_loss', side_effect=score):
            result = self.run_job('early')
        self.assertEqual((result['best_epoch'], result['epochs_completed']), (1, 2))
        best = self.torch.load(result['candidate_path'], weights_only=True)
        restart = self.torch.load(self.root/'early'/'restart.pt', weights_only=True)
        self.torch.testing.assert_close(best['mask_decoder.weight'], restart['best_decoder']['weight'])
        self.assertFalse(self.torch.equal(best['mask_decoder.weight'], restart['decoder']['weight']))

    def test_interrupted_atomic_writes_recover_without_overwriting_weights(self):
        with self.assertRaises(PipelineCancelled):
            self.run_job('run', cancelled=lambda:True)
        folder = self.root/'run'
        before = (folder/'restart.pt').read_bytes()
        with patch.object(trainer.os, 'replace', side_effect=OSError('interrupted write')):
            with self.assertRaisesRegex(OSError, 'interrupted write'):
                self.run_job('run', resume=True)
        self.assertEqual((folder/'restart.pt').read_bytes(), before)
        self.assertFalse(any(folder.glob('*.tmp')))
        replace = trainer.os.replace
        def stop_at_report(source, destination):
            if Path(destination).name == 'training_summary.json':
                raise OSError('interrupted publication')
            replace(source, destination)
        with patch.object(trainer.os, 'replace', side_effect=stop_at_report):
            with self.assertRaisesRegex(OSError, 'interrupted publication'):
                self.run_job('run', resume=True)
        published = (folder/'candidate.pth').read_bytes()
        repaired = self.run_job('run', resume=True)
        self.assertTrue((folder/'training_summary.json').is_file())
        self.assertEqual((folder/'candidate.pth').read_bytes(), published)
        self.assertEqual(repaired['epochs_completed'], self.cfg['epochs'])
