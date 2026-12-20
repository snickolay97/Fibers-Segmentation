"""Behavior at the optional segmenter request/result boundary; no model download."""
import sys
import os
import json
import subprocess
from contextlib import contextmanager
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.desktop.sam_backend import (SamError, SamJob, SamModel, SamRequest,
                                     SamResult, prepare_image, supported_modes)


class SamBoundaryTests(unittest.TestCase):
    @contextmanager
    def completed_worker(self, exit_code=0):
        """Replace only the OS process boundary; exchange actual JSON/NPZ files."""
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / 'local.pt'
            checkpoint.write_bytes(b'protocol-fixture-not-a-model')
            model = SamModel('micro_sam', 'vit_b', str(checkpoint), python=sys.executable)
            request = SamRequest(np.zeros((3, 4), np.uint8), np.ones((3, 4), bool), points=[(1, 1, 1)])
            with patch('src.desktop.sam_backend.subprocess.Popen', return_value=SimpleNamespace(poll=lambda:exit_code)):
                job = SamJob(model, request, Path(tmp) / 'SAM_001')
            directory = Path(tmp) / 'SAM_001'
            np.savez(directory / 'result.npz', mask_00000=np.ones((3, 4), bool))
            response = dict(schema_version=1, key=job.key, mask_keys=['mask_00000'],
                            scores=[1.002486], provenance={'reviewed':False})
            try:
                yield job, directory, response
            finally:
                job.cancel()

    def test_response_preserves_native_p0_before_validity_while_display_is_clipped(self):
        with self.completed_worker() as (job, directory, response):
            job.request.valid[:, 0] = False
            response.update(mask_domain='native_before_validity')
            response['provenance']['clipped_invalid_pixels'] = 3
            (directory/'response.json').write_text(json.dumps(response), encoding='utf8')
            result = job.poll()
            self.assertTrue(result.raw_masks[0].all())
            self.assertFalse(result.masks[0][:, 0].any())
            self.assertEqual(result.provenance['clipped_invalid_pixels'], 3)

    def test_uint16_request_preparation_preserves_native_pixels(self):
        native = np.array([[0, 255, 256, 65535], [513, 1024, 4096, 32768]], np.uint16)
        before = native.copy()
        rgb, transformation = prepare_image(native)
        np.testing.assert_array_equal(rgb[:, :, 0], [[0, 0, 1, 255], [2, 4, 16, 128]])
        np.testing.assert_array_equal(native, before)
        self.assertEqual(rgb.shape, (2, 4, 3))
        self.assertEqual(transformation['uint16_to_uint8'], 'right_shift_8')

    def test_changed_pixels_model_and_prompts_cannot_reuse_request_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / 'local.pt'
            checkpoint.write_bytes(b'local-test-checkpoint')
            model = SamModel('micro_sam', 'vit_b', str(checkpoint))
            image = np.zeros((12, 20), np.uint16)
            request = SamRequest(image, np.ones_like(image, bool), {'bounds': [8, 9, 28, 21]}, [(7, 3, 1)])
            original, embedding = request.key(model), request.image_key(model)
            request.points.append((2, 2, 0))
            self.assertNotEqual(request.key(model), original)
            self.assertEqual(request.image_key(model), embedding)
            image[0, 0] = 1
            self.assertNotEqual(request.image_key(model), embedding)
            self.assertNotEqual(request.key(model), original)

    def test_checkpoint_replacement_invalidates_request_even_when_size_and_mtime_are_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / 'local.pt'
            checkpoint.write_bytes(b'weights-001')
            original_stat = checkpoint.stat()
            model = SamModel('micro_sam', 'vit_b', str(checkpoint))
            request = SamRequest(np.zeros((3, 4), np.uint8), np.ones((3, 4), bool), points=[(1, 1, 1)])
            original = request.key(model)
            checkpoint.write_bytes(b'weights-002')
            os.utime(checkpoint, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
            self.assertNotEqual(request.key(model), original)

    def test_returned_native_mask_keeps_holes_and_rejects_transposed_grid(self):
        image = np.zeros((9, 13), np.uint8)
        request = SamRequest(image, np.ones_like(image, bool), points=[(4, 4, 1)])
        mask = np.zeros_like(image, bool)
        mask[2:7, 3:10] = True
        mask[3:6, 5:8] = False
        result = SamResult.from_arrays('request-key', request, [mask], [.5], {})
        self.assertEqual(int(result.masks[0].sum()), 26)
        self.assertFalse(result.masks[0][4, 6])
        with self.assertRaises(SamError):
            SamResult.from_arrays('request-key', request, [mask.T], [.5], {})

    def test_result_rejects_nonbinary_arrays_and_inconsistent_scores(self):
        request = SamRequest(np.zeros((3, 4), np.uint8), np.ones((3, 4), bool), points=[(1, 1, 1)])
        mask = np.ones((3, 4), bool)
        for masks, scores, provenance in (
                ([np.full((3, 4), np.nan)], [.9], {}),
                ([np.ones((3, 4), np.uint8)], [.9], {}),
                ([mask], [], {}),
                ([mask], [float('nan')], {}),
                ([mask], [float('inf')], {}),
                ([mask], ['.9'], {}),
                ([mask], [True], {}),
                ([mask], [.9], [])):
            with self.subTest(dtype=str(np.asarray(masks[0]).dtype), scores=scores, provenance=provenance):
                with self.assertRaises(SamError) as failure:
                    SamResult.from_arrays('request-key', request, masks, scores, provenance)
                self.assertEqual(failure.exception.code, 'protocol')
        result = SamResult.from_arrays('request-key', request, [mask], [1.002486], {})
        self.assertEqual(result.scores, [1.002486])

    def test_completed_worker_rejects_malformed_response_envelopes(self):
        cases = (
            ('version', {'schema_version':2}), ('boolean_version', {'schema_version':True}),
            ('mask_keys_string', {'mask_keys':'mask_00000'}),
            ('duplicate_keys', {'mask_keys':['mask_00000','mask_00000'], 'scores':[.9,.9]}),
            ('nonstring_key', {'mask_keys':[0]}), ('score_count', {'scores':[]}),
            ('nonfinite', {'scores':[float('nan')]}), ('provenance_type', {'provenance':[]}),
            ('nonfinite_provenance', {'provenance':{'invalid':float('inf')}}),
            ('invalid_error', {'error':4, 'code':'backend'}),
            ('mixed_error_success', {'error':'failed', 'code':'backend'}),
            ('missing_key', {'key':None}), ('stale_key', {'key':'another-request'}),
        )
        for name, updates in cases:
            with self.subTest(name=name), self.completed_worker() as (job, directory, document):
                document.update(updates)
                (directory / 'response.json').write_text(json.dumps(document), encoding='utf-8')
                with self.assertRaises(SamError):
                    job.poll()
        for raw in ('{', '[]', 'null', 'true'):
            with self.subTest(raw=raw), self.completed_worker() as (job, directory, _):
                (directory / 'response.json').write_text(raw, encoding='utf-8')
                with self.assertRaises(SamError):
                    job.poll()

    def test_nonzero_worker_exit_cannot_publish_a_success_envelope(self):
        with self.completed_worker(exit_code=1) as (job, directory, document):
            (directory / 'response.json').write_text(json.dumps(document), encoding='utf-8')
            with self.assertRaises(SamError) as failure:
                job.poll()
            self.assertEqual(failure.exception.code, 'protocol')

    def test_invalid_array_containers_are_recoverable_protocol_errors(self):
        for contents in ('corrupt_zip', 'npy_instead_of_npz'):
            with self.subTest(contents=contents), self.completed_worker() as (job, directory, document):
                (directory / 'response.json').write_text(json.dumps(document), encoding='utf-8')
                if contents == 'corrupt_zip':
                    (directory / 'result.npz').write_bytes(b'PK\x03\x04broken')
                else:
                    with (directory / 'result.npz').open('wb') as stream:
                        np.save(stream, np.ones((3, 4), bool))
                with self.assertRaises(SamError) as failure:
                    job.poll()
                self.assertEqual(failure.exception.code, 'protocol')
        request = SamRequest(np.zeros((3, 4), np.uint8), np.ones((3, 4), bool), points=[(1, 1, 1)])
        with self.assertRaises(SamError):
            SamResult.from_arrays('request-key', request, [[[True], [True, False]]], [.9], {})

    def test_valid_success_and_error_envelopes_keep_their_meaning(self):
        with self.completed_worker() as (job, directory, document):
            (directory / 'response.json').write_text(json.dumps(document), encoding='utf-8')
            result = job.poll()
            self.assertEqual(result.scores, [1.002486])
            self.assertFalse(result.provenance['reviewed'])
            self.assertTrue(result.masks[0].all())
        with self.completed_worker(exit_code=1) as (job, directory, document):
            error = dict(schema_version=1, key=document['key'], error='Dependency is unavailable.', code='dependencies')
            (directory / 'response.json').write_text(json.dumps(error), encoding='utf-8')
            with self.assertRaises(SamError) as failure:
                job.poll()
            self.assertEqual(failure.exception.code, 'dependencies')

    def test_malformed_public_requests_raise_recoverable_sam_errors(self):
        cases = (
            {'valid':np.ones((3, 4), np.uint8)}, {'context':[]},
            {'context':{'coordinate':float('nan')}}, {'context':{'unsupported':set()}},
            {'points':42}, {'points':[None]}, {'points':[(1, 1)]},
            {'points':[(True, 1, 1)]}, {'points':[(1, 1, True)]}, {'points':[(1, 1, '1')]},
            {'points':[(float('nan'), 1, 1)]}, {'points':[(10**500, 1, 1)]},
            {'box':'0,0,3,3'}, {'box':[0, 0, 3]}, {'box':[0, 0, float('inf'), 3]},
            {'parameters':[]}, {'parameters':{'threshold':float('nan')}}, {'mode':'unknown'},
        )
        for updates in cases:
            with self.subTest(updates=str(updates)):
                arguments = dict(image=np.zeros((3, 4), np.uint8), valid=np.ones((3, 4), bool), points=[(1, 1, 1)])
                arguments.update(updates)
                with self.assertRaises(SamError):
                    SamRequest(**arguments).validate()

    def test_worker_cli_rejects_invalid_envelopes_before_optional_torch_import(self):
        key = 'a' * 64
        for raw in ('{', '[]', 'null', json.dumps({'schema_version':2, 'key':key}),
                    json.dumps({'schema_version':True, 'key':key}),
                    json.dumps({'schema_version':1, 'key':key, 'model':[]})):
            with self.subTest(raw=raw), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                (directory / 'request.json').write_text(raw, encoding='utf-8')
                completed = subprocess.run(  # noqa: S603 - Malformed test inputs stay in files outside the command.
                    [sys.executable, '-B', '-m', 'src.desktop.sam_worker', str(directory)],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=15)
                self.assertNotEqual(completed.returncode, 0)
                self.assertTrue((directory / 'response.json').is_file(), completed.stderr.decode('utf-8', errors='replace'))
                response = json.loads((directory / 'response.json').read_text(encoding='utf-8'))
                self.assertEqual(response['schema_version'], 1)
                self.assertEqual(response['code'], 'protocol')
                self.assertTrue(response['error'])

    def test_prompt_coordinates_and_native_result_respect_valid_pixels(self):
        image = np.zeros((8, 16), np.uint8)
        valid = np.ones_like(image, bool)
        valid[:, :3] = False
        request = SamRequest(image, valid, points=[(10, 2, 1), (2, 7, 0)], box=[3, 0, 16, 8])
        request.validate()
        result = SamResult.from_arrays('request-key', request, [np.ones_like(valid)], [.9], {})
        self.assertEqual(result.masks[0].shape, (8, 16))
        self.assertFalse(result.masks[0][:, :3].any())
        self.assertTrue(result.masks[0][:, 3:].all())
        with self.assertRaises(SamError):
            SamRequest(image, valid, points=[(2, 10, 1)]).validate()

    def test_validity_clipping_provenance_survives_both_worker_and_client_validation(self):
        valid = np.ones((3, 4), bool)
        valid[:, 0] = False
        request = SamRequest(np.zeros((3, 4), np.uint8), valid, points=[(1, 1, 1)])
        worker = SamResult.from_arrays('request-key', request, [np.ones((3, 4), bool)], [1.01], {})
        client = SamResult.from_arrays('request-key', request, worker.masks, worker.scores, worker.provenance)
        self.assertEqual(client.provenance['clipped_invalid_pixels'], 3)
        self.assertFalse(client.masks[0][:, 0].any())

    def test_missing_weights_fail_before_model_import_and_modes_require_decoder(self):
        model = SamModel('micro_sam', 'vit_b', '/missing/checkpoint.pt', python=sys.executable)
        self.assertEqual(supported_modes(model), ('interactive', 'amg'))
        request = SamRequest(np.zeros((4, 4), np.uint8), np.ones((4, 4), bool), points=[(2, 2, 1)])
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SamError) as failure:
            SamJob(model, request, tmp)
        self.assertEqual(failure.exception.code, 'checkpoint')

    def test_cancelled_local_request_never_publishes_a_proposal(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / 'local.pt'
            checkpoint.write_bytes(b'not-a-real-model')
            model = SamModel('sam2', 'sam2.1_hiera_small', str(checkpoint), python=sys.executable)
            request = SamRequest(np.zeros((4, 4), np.uint8), np.ones((4, 4), bool), points=[(2, 2, 1)])
            job = SamJob(model, request, Path(tmp) / 'SAM_001')
            job.cancel()
            with self.assertRaises(SamError) as failure:
                job.poll()
            self.assertEqual(failure.exception.code, 'cancelled')

    def test_no_optional_dependencies_return_recoverable_error_without_affecting_manual_data(self):
        import importlib.util
        if importlib.util.find_spec('torch') is not None:
            self.skipTest('This check targets the normal app environment without optional torch.')
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / 'local.pt'
            checkpoint.write_bytes(b'not-a-real-model')
            model = SamModel('micro_sam', 'vit_b', str(checkpoint), python=sys.executable)
            native = np.zeros((4, 4), np.uint16)
            native[2, 2] = 65535
            request = SamRequest(native, np.ones((4, 4), bool), points=[(2, 2, 1)])
            job = SamJob(model, request, Path(tmp) / 'SAM_001')
            deadline = time.monotonic() + 15
            with self.assertRaises(SamError) as failure:
                while time.monotonic() < deadline:
                    if job.poll() is not None:
                        self.fail('An unavailable dependency returned a model proposal.')
                    time.sleep(.02)
                job.cancel()
                self.fail('Optional worker did not terminate.')
            self.assertEqual(failure.exception.code, 'dependencies')
            self.assertEqual(int(native[2, 2]), 65535)



if __name__ == '__main__':
    unittest.main()
