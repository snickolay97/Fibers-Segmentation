"""Persistent worker protocol and SAM2 reuse, without importing optional torch."""
from contextlib import contextmanager
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.desktop.sam_backend import SamError, SamModel, SamRequest, SamResult, prepare_image
from src.desktop.sam_worker import Sam2Cache, _run_request, _sam2, _session_main, progress


class Device:
    def __init__(self, name):
        self.name, self.type = name, name.split(':')[0]

    def __str__(self):
        return self.name


class Predictor:
    def __init__(self, model, **options):
        self.model, self.options = model, options
        self.images = 0
        self.fail = None

    def set_image(self, image):
        self.images += 1
        self.image = image.copy()
        if self.fail == 'embedding':
            raise RuntimeError('fixture embedding failure')

    def get_image_embedding(self):
        return SimpleNamespace(device=next(self.model.parameters()).device, dtype='torch.float32')

    def predict(self, point_coords, point_labels, box, **options):
        if self.fail == 'predict':
            raise RuntimeError('fixture prediction failure')
        mask = self.image[:, :, 0] > 0
        for (x, y), label in zip(point_coords, point_labels):
            mask[int(y), int(x)] = bool(label)
        if self.fail == 'response':
            return mask[None].astype(np.float32) + .25, [1.01], None
        return mask[None].astype(np.float32), [1.01], None


@contextmanager
def fake_sam():
    def build(config, checkpoint, device, **options):
        parameter = SimpleNamespace(device=Device('cuda:0' if device == 'cuda' else 'cpu'),
                                    dtype='torch.float32', numel=lambda: 224)
        return SimpleNamespace(parameters=lambda: iter([parameter]))
    build_mock = Mock(side_effect=build)
    predictors = Mock(side_effect=Predictor)
    modules = {'sam2': SimpleNamespace(),
               'sam2.build_sam': SimpleNamespace(build_sam2=build_mock),
               'sam2.sam2_image_predictor': SimpleNamespace(SAM2ImagePredictor=predictors)}
    with (patch.dict(sys.modules, modules), patch('importlib.metadata.version', return_value='fixture'),
          patch('src.desktop.sam_worker.progress')):
        yield build_mock, predictors


def request(image=None, *, context=None, points=None, valid=None):
    image = np.zeros((8, 12), np.uint16) if image is None else image
    return SamRequest(image, np.ones_like(image, bool) if valid is None else valid,
                      {'source_id': 'fixture', 'bounds': [0, 0, 12, 8]} if context is None else context,
                      [(4, 3, 1)] if points is None else points)


def infer(cache, specification, *, identity=None, model=None):
    model = model or SamModel('sam2', 'sam2.1_hiera_small', 'fixture.pt', 'cpu')
    identity = identity or dict(backend=model.backend, profile=model.profile, device=model.device,
                                checkpoint_sha256='fixture-sha256', decoder_sha256=None)
    return _sam2(model, specification, prepare_image(specification.image)[0], cache=cache,
                 model_identity=identity)


class SamWorkerSessionTests(unittest.TestCase):
    def test_changed_prompts_reuse_model_embedding_and_match_fresh_prediction(self):
        cache = Sam2Cache()
        with fake_sam() as (build, _):
            first = request()
            first_masks, _, first_provenance = infer(cache, first)
            predictor = cache.predictor
            second = request(points=[(4, 3, 0), (8, 2, 1)])
            masks, scores, provenance = infer(cache, second)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(predictor.images, 1)
            self.assertEqual(first_provenance['cache'], dict(model_hit=False, embedding_hit=False))
            self.assertEqual(provenance['cache'], dict(model_hit=True, embedding_hit=True))
            self.assertFalse(np.array_equal(masks[0], first_masks[0]))
            fresh, fresh_scores, _ = infer(None, second)
            np.testing.assert_array_equal(masks[0], fresh[0])
            self.assertEqual(scores, fresh_scores)
            self.assertEqual(provenance['timings_seconds']['model_load'], 0.)
            self.assertEqual(provenance['timings_seconds']['embedding'], 0.)
            self.assertGreaterEqual(provenance['timings_seconds']['predict'], 0.)

    def test_rgb_shape_and_context_changes_recompute_only_embedding(self):
        cache = Sam2Cache()
        with fake_sam() as (build, _):
            infer(cache, request())
            variants = [request(np.full((8, 12), 256, np.uint16)),
                        request(np.full((8, 12), 256, np.uint16), context={'source_id': 'another'}),
                        request(np.full((12, 8), 256, np.uint16), context={'source_id': 'another'})]
            for specification in variants:
                _, _, provenance = infer(cache, specification)
                self.assertEqual(provenance['cache'], dict(model_hit=True, embedding_hit=False))
            self.assertEqual(build.call_count, 1)
            self.assertEqual(cache.predictor.images, 4)

    def test_unchanged_model_rgb_can_reuse_embedding_but_current_validity_is_applied(self):
        cache = Sam2Cache()
        with fake_sam():
            infer(cache, request(np.full((8, 12), 256, np.uint16)))
            changed_low_bit = np.full((8, 12), 257, np.uint16)
            valid = np.ones((8, 12), bool)
            valid[:, 0] = False
            specification = request(changed_low_bit, valid=valid)
            masks, scores, provenance = infer(cache, specification)
            self.assertTrue(provenance['cache']['embedding_hit'])
            checked = SamResult.from_arrays('current-request', specification, masks, scores, provenance)
            self.assertFalse(checked.masks[0][:, 0].any())
            self.assertTrue(checked.masks[0][:, 1:].all())
            self.assertFalse(checked.provenance['reviewed'])
            self.assertTrue((changed_low_bit == 257).all())

    def test_checkpoint_profile_or_device_change_replaces_cached_model(self):
        cache = Sam2Cache()
        with fake_sam() as (build, _):
            infer(cache, request())
            variants = [dict(identity={'checkpoint_sha256': 'changed'}),
                        dict(model=SamModel('sam2', 'sam2.1_hiera_large', 'fixture.pt', 'cpu')),
                        dict(model=SamModel('sam2', 'sam2.1_hiera_large', 'fixture.pt', 'cuda'))]
            for options in variants:
                previous = cache.predictor
                _, _, provenance = infer(cache, request(), **options)
                self.assertEqual(provenance['cache'], dict(model_hit=False, embedding_hit=False))
                self.assertIsNot(cache.predictor, previous)
            self.assertEqual(build.call_count, 4)

    def test_failed_embedding_prediction_or_response_clears_all_cached_state(self):
        for stage in ('embedding', 'predict', 'response'):
            with self.subTest(stage=stage), fake_sam() as (build, _):
                cache = Sam2Cache()
                infer(cache, request())
                cache.predictor.fail = stage
                with self.assertRaises((RuntimeError, SamError)):
                    infer(cache, request(np.full((8, 12), 256, np.uint16)))
                self.assertIsNone(cache.predictor)
                self.assertIsNone(cache.model_key)
                self.assertIsNone(cache.image_key)
                _, _, provenance = infer(cache, request())
                self.assertFalse(provenance['cache']['model_hit'])
                self.assertEqual(build.call_count, 2)

    def test_invalid_job_clears_cache_before_optional_import(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / 'request.json').write_text('{}', encoding='utf-8')
            cache = Sam2Cache()
            cache.predictor = object()
            with patch('src.desktop.sam_worker.traceback.print_exc'):
                self.assertEqual(_run_request(directory, cache=cache), 1)
            self.assertIsNone(cache.predictor)
            self.assertEqual(json.loads((directory / 'response.json').read_text())['code'], 'protocol')

    def test_session_separates_job_logs_from_json_transport_and_reuses_one_cache(self):
        with tempfile.TemporaryDirectory() as temporary:
            jobs = [Path(temporary) / name for name in ('SAM_001', 'SAM_002')]
            for directory in jobs:
                directory.mkdir()
                (directory / 'request.json').write_text('{}', encoding='utf-8')
                (directory / 'input.npz').write_bytes(b'fixture')
            seen = []

            def run(directory, *, cache):
                seen.append(cache)
                print('third-party diagnostic')
                progress('Loading SAM 2.1 checkpoint')
                (directory / 'response.json').write_text('{}', encoding='utf-8')
                return 0

            commands = ''.join(json.dumps({'job_directory': str(directory)}) + '\n' for directory in jobs)
            output = io.StringIO()
            with patch('src.desktop.sam_worker._run_request', side_effect=run):
                self.assertEqual(_session_main(jobs[0], input_stream=io.StringIO(commands), output_stream=output), 0)
            events = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual([event['type'] for event in events], ['ready', 'progress', 'complete', 'progress', 'complete'])
            self.assertIs(seen[0], seen[1])
            for index, directory in enumerate(jobs):
                self.assertEqual(Path(events[index * 2 + 1]['job_directory']), directory.resolve())
                self.assertTrue(events[index * 2 + 2]['ok'])
                self.assertIn('third-party diagnostic', (directory / 'worker.log').read_text())

    def test_session_rejects_other_parent_and_completed_job_without_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            anchor = root / 'jobs' / 'SAM_001'
            outside = root / 'other' / 'SAM_001'
            for directory in (anchor, outside):
                directory.mkdir(parents=True)
                (directory / 'request.json').write_text('{}', encoding='utf-8')
                (directory / 'input.npz').write_bytes(b'fixture')
            completed = anchor / 'response.json'
            completed.write_text('preserve previous response', encoding='utf-8')
            for directory in (outside, anchor):
                command = json.dumps({'job_directory': str(directory)}) + '\n'
                with patch('src.desktop.sam_worker._run_request') as run, self.assertRaises(SamError):
                    _session_main(anchor, input_stream=io.StringIO(command), output_stream=io.StringIO())
                run.assert_not_called()
            self.assertEqual(completed.read_text(), 'preserve previous response')
            self.assertFalse((outside / 'response.json').exists())

    def test_real_session_process_recovers_from_two_invalid_requests_and_exits_on_eof(self):
        with tempfile.TemporaryDirectory() as temporary:
            jobs = [Path(temporary) / name for name in ('SAM_001', 'SAM_002')]
            for directory in jobs:
                directory.mkdir()
                (directory / 'request.json').write_text('{}', encoding='utf-8')
                np.savez(directory / 'input.npz', image=np.zeros((2, 2), np.uint8), valid=np.ones((2, 2), bool))
            commands = ''.join(json.dumps({'job_directory': str(directory)}) + '\n' for directory in jobs)
            process = subprocess.run(  # noqa: S603 - Fixed session executable and module, test jobs arrive on stdin.
                [sys.executable, '-B', '-m', 'src.desktop.sam_worker', '--session', str(jobs[0])],
                cwd=Path(__file__).resolve().parents[1], input=commands, capture_output=True,
                text=True, encoding='utf-8', timeout=15)
            self.assertEqual(process.returncode, 0, process.stderr)
            events = [json.loads(line) for line in process.stdout.splitlines()]
            self.assertEqual([event['type'] for event in events], ['ready', 'complete', 'complete'])
            self.assertFalse(events[1]['ok'])
            self.assertFalse(events[2]['ok'])
            for directory in jobs:
                response = json.loads((directory / 'response.json').read_text())
                self.assertEqual(response['code'], 'protocol')
                self.assertEqual((directory / 'request.json').read_text(), '{}')
                self.assertIn('Traceback', (directory / 'worker.log').read_text())


if __name__ == '__main__':
    unittest.main()
