"""Exercise the persistent process protocol with real pipes and fixture masks."""
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

from src.desktop.sam_backend import (SamError, SamJob, SamModel, SamRequest,
                                     SamWorkerSession, array_hash, digest, prepare_image)


_WORKER = r'''
import json, os, sys, time
from pathlib import Path
import numpy as np
print(json.dumps(dict(type='ready', schema_version=1)), flush=True)
for line in sys.stdin:
    directory = Path(json.loads(line)['job_directory'])
    document = json.loads((directory / 'request.json').read_text(encoding='utf-8'))
    params = document['parameters']
    print(json.dumps(dict(type='progress', job_directory=str(directory), message='Working')), flush=True)
    if params.get('crash'):
        sys.exit(7)
    if params.get('sleep'):
        time.sleep(30)
    with np.load(directory / 'input.npz') as data:
        mask = np.ones(data['image'].shape, bool)
    np.savez(directory / 'result.npz', mask_00000=mask)
    response = dict(schema_version=1, key='wrong' if params.get('stale') else document['key'],
                    mask_keys=['mask_00000'], scores=[0.9], provenance={'pid': os.getpid()})
    (directory / 'response.json').write_text(json.dumps(response), encoding='utf-8')
    reported = directory.parent / 'wrong' if params.get('wrong_event') else directory
    print(json.dumps(dict(type='complete', job_directory=str(reported), ok=True)), flush=True)
'''


class SamSessionTests(unittest.TestCase):
    @contextmanager
    def worker(self, source=_WORKER):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = root / 'fixture.py'
            script.write_text(source, encoding='utf-8')
            checkpoint = root / 'checkpoint.pt'
            checkpoint.write_bytes(b'protocol-fixture')
            model = SamModel('sam2', 'sam2.1_hiera_small', str(checkpoint), python=sys.executable)
            session = SamWorkerSession()
            popen = subprocess.Popen

            def launch(command, **kwargs):
                return popen([sys.executable, '-B', '-u', str(script)], **kwargs)

            try:
                with patch('src.desktop.sam_backend.subprocess.Popen', side_effect=launch):
                    yield root, model, session
            finally:
                session.close()

    def request(self, **parameters):
        return SamRequest(np.zeros((5, 7), np.uint16), np.ones((5, 7), bool),
                          points=[(2, 2, 1)], parameters=parameters)

    def await_result(self, job):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            result = job.poll()
            if result is not None:
                return result
            time.sleep(0.01)
        self.fail('Persistent worker did not finish within the test deadline.')

    def test_reuses_process_for_prompts_and_idle_cancel_preserves_it(self):
        with self.worker() as (root, model, session):
            first = session.start(model, self.request(), root / 'SAM_001')
            result = self.await_result(first)
            self.assertIsInstance(result.provenance['pid'], int)
            self.assertFalse(result.provenance['reviewed'])
            self.assertEqual(first.progress, 'Working')
            session.cancel()
            self.assertIsNone(first.process.poll())
            refined = self.request()
            refined.points.append((4, 3, 0))
            second = session.start(model, refined, root / 'SAM_002')
            second_result = self.await_result(second)
            self.assertNotEqual(first.key, second.key)
            self.assertEqual(first.process.pid, second.process.pid)
            self.assertEqual(result.provenance['pid'], second_result.provenance['pid'])
            self.assertEqual(second_result.key, second.key)
            process = second.process
            session.close()
            self.assertIsNotNone(process.poll())
            self.assertTrue(all(stream.closed for stream in (process.stdin, process.stdout, process.stderr)))

    def test_cancel_active_request_reaps_child_and_next_request_restarts(self):
        with self.worker() as (root, model, session):
            first = session.start(model, self.request(sleep=True), root / 'SAM_001')
            deadline = time.monotonic() + 10
            while not first.progress and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(first.progress)
            started = time.monotonic()
            first.cancel()
            self.assertLess(time.monotonic() - started, 1.0)
            self.assertIsNotNone(first.process.poll())
            with self.assertRaises(SamError) as caught:
                first.poll()
            self.assertEqual(caught.exception.code, 'cancelled')
            second = session.start(model, self.request(), root / 'SAM_002')
            self.await_result(second)
            self.assertNotEqual(first.process.pid, second.process.pid)

    def test_busy_request_fails_without_creating_another_job(self):
        with self.worker() as (root, model, session):
            first = session.start(model, self.request(sleep=True), root / 'SAM_001')
            with self.assertRaises(SamError) as caught:
                session.start(model, self.request(), root / 'SAM_002')
            self.assertEqual(caught.exception.code, 'busy')
            self.assertFalse((root / 'SAM_002').exists())
            first.cancel()

    def test_device_checkpoint_and_project_parent_changes_restart(self):
        with self.worker() as (root, model, session):
            first = session.start(model, self.request(), root / 'SAM_001')
            self.await_result(first)
            cuda_model = replace(model, device='cuda')
            second = session.start(cuda_model, self.request(), root / 'SAM_002')
            self.await_result(second)
            self.assertNotEqual(first.process.pid, second.process.pid)
            Path(model.checkpoint).write_bytes(b'changed-model')
            third = session.start(cuda_model, self.request(), root / 'SAM_003')
            self.await_result(third)
            self.assertNotEqual(second.process.pid, third.process.pid)
            fourth = session.start(cuda_model, self.request(), root / 'another-project' / 'SAM_001')
            self.await_result(fourth)
            self.assertNotEqual(third.process.pid, fourth.process.pid)

    def test_stale_response_is_rejected_and_worker_is_restarted(self):
        with self.worker() as (root, model, session):
            first = session.start(model, self.request(stale=True), root / 'SAM_001')
            with self.assertRaises(SamError) as caught:
                self.await_result(first)
            self.assertEqual(caught.exception.code, 'stale')
            self.assertIsNone(session.process)
            second = session.start(model, self.request(), root / 'SAM_002')
            self.await_result(second)
            self.assertNotEqual(first.process.pid, second.process.pid)

    def test_crash_and_wrong_completion_identity_fail_without_hanging(self):
        for parameters in ({'crash': True}, {'wrong_event': True}):
            with self.subTest(parameters=parameters), self.worker() as (root, model, session):
                job = session.start(model, self.request(**parameters), root / 'SAM_001')
                with self.assertRaises(SamError) as caught:
                    self.await_result(job)
                self.assertEqual(caught.exception.code, 'protocol')
                self.assertIsNone(session.process)

    def test_bad_startup_event_cannot_leave_request_polling_forever(self):
        source = "import sys,time; print('not-json',flush=True); time.sleep(30)"
        with self.worker(source) as (root, model, session):
            original = session._launch

            def launch_and_wait(*args):
                original(*args)
                deadline = time.monotonic() + 5
                while session._session_error is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertIsNotNone(session._session_error)

            with patch.object(session, '_launch', side_effect=launch_and_wait):
                job = session.start(model, self.request(), root / 'SAM_001')
            with self.assertRaises(SamError) as caught:
                job.poll()
            self.assertEqual(caught.exception.code, 'protocol')
            self.assertIsNotNone(job.process.poll())

    def test_fallback_one_shot_is_closed_with_session(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            checkpoint = root / 'checkpoint.pt'
            checkpoint.write_bytes(b'not-real-weights')
            model = SamModel('micro_sam', 'vit_b', str(checkpoint), python=sys.executable)
            session = SamWorkerSession()
            try:
                job = session.start(model, self.request(), root / 'SAM_001')
                self.assertIsInstance(job, SamJob)
                session.close()
                self.assertIsNotNone(job.process.poll())
                self.assertTrue(job._log.closed)
            finally:
                session.close()

    def test_image_key_preserves_digest_without_rgb_allocation(self):
        with self.worker() as (_, model, _session):
            for dtype in (np.uint8, np.uint16):
                image = np.arange(35, dtype=dtype).reshape(5, 7)
                request = self.request()
                request.image = image
                _, preparation = prepare_image(image)
                expected = digest(dict(model=model.identity(), context=request.context,
                                       pixels=array_hash(image), valid=array_hash(request.valid),
                                       preparation=preparation))
                with patch('src.desktop.sam_backend.np.stack', side_effect=AssertionError('RGB allocation')):
                    self.assertEqual(request.image_key(model), expected)


if __name__ == '__main__':
    unittest.main()
