"""Offline worker launch, download boundaries and deterministic split regression tests."""

import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

import numpy as np

from src.desktop import sam_backend as sam
from src.desktop import segmentation_runs as runs
from src.desktop.i18n import tr
from src.desktop.model_evaluation import plan_split
from tools import sam3_weights


class WorkerTrustTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / 'sample & study'
        self.project.mkdir()
        self.folder = self.project / 'jobs' / 'SAM_001'
        self.checkpoint = self.project / 'weights.pt'
        self.checkpoint.write_bytes(b'synthetic fixture')
        self.request = sam.SamRequest(np.zeros((4, 4), np.uint8), np.ones((4, 4), bool), points=[(1, 1, 1)])

    def test_only_local_python_interpreters_outside_the_data_project_can_start_workers(self):
        for filename in (self.root / 'python.cmd', self.root / 'run.bat', self.root / 'other.exe',
                         self.project / 'python.exe'):
            filename.touch(mode=0o700)
            model = sam.SamModel('micro_sam', 'vit_b', str(self.checkpoint), python=str(filename))
            with self.subTest(filename=filename.name), patch.object(sam.subprocess, 'Popen') as spawn:
                with self.assertRaises(sam.SamError) as caught:
                    sam.SamJob(model, self.request, self.folder)
                self.assertEqual(caught.exception.code, 'environment')
                spawn.assert_not_called()
                self.assertFalse(self.folder.exists())

    def test_custom_python_paths_and_arguments_for_single_and_resident_workers(self):
        python = sam._worker_python(sys.executable, self.folder)
        self.assertEqual(python, Path(sys.executable).absolute())
        for session in (False, True):
            with self.subTest(session=session), patch.object(sam.subprocess, 'Popen') as spawn, patch.dict(
                    os.environ, {'PYTHONPATH': str(self.project), 'PYTHONHOME': str(self.project)}):
                sam._spawn_sam(python, self.folder, log=None if session else io.BytesIO())
                args, options = spawn.call_args.args[0], spawn.call_args.kwargs
                self.assertEqual(args[0], str(python))
                self.assertEqual(args[-1], str(self.folder))
                self.assertEqual('--session' in args, session)
                self.assertEqual(args[args.index('-m') + 1], 'src.desktop.sam_worker')
                self.assertTrue({'-E', '-s'}.issubset(args))
                self.assertIs(options['shell'], False)
                self.assertEqual(options['cwd'], runs.APP)
                self.assertFalse({'PYTHONPATH', 'PYTHONHOME'}.intersection(options['env']))
                self.assertEqual(options['env']['HF_HUB_OFFLINE'], '1')

    def test_training_runs_use_fixed_module_and_absolute_project_argument(self):
        name = 'Run_001'
        folder = runs.model_root(self.project) / 'Runs' / name
        folder.mkdir(parents=True)
        runs.atomic_json(folder / 'state.json', dict(state='prepared'))
        with patch.object(runs, 'training_python', return_value=Path(sys.executable)), patch.object(
                runs.subprocess, 'Popen', return_value=Mock(pid=42)) as spawn:
            runs.launch(self.project, name)
            args, options = spawn.call_args.args[0], spawn.call_args.kwargs
            self.assertEqual(args[0], sys.executable)
            self.assertEqual(args[args.index('-m') + 1], 'tools.segmentation_training')
            self.assertEqual(args[-4:], ['--project', str(self.project.resolve() / 'project.json'), '--run', name])
            self.assertTrue({'-E', '-s'}.issubset(args))
            self.assertIs(options['shell'], False)
            self.assertEqual(options['cwd'], runs.APP)
            with self.assertRaises(ValueError):
                runs.launch(self.project, '../Run_001')
            spawn.assert_called_once()

    def test_invalid_initial_and_redirect_urls_are_rejected_offline(self):
        asset = sam.OFFICIAL_WEIGHTS['vit_b']
        request = Request('https://dl.fbaipublicfiles.com/fixture')
        handler = sam._WeightRedirects()
        for url in ('file:///weights.pt', 'http://dl.fbaipublicfiles.com/file', 'ftp://example.com/file',
                    'https://example.com/file', 'https://dl.fbaipublicfiles.com.invalid/file',
                    'https://user@dl.fbaipublicfiles.com/file', 'https://dl.fbaipublicfiles.com:8080/file'):
            with self.subTest(url=url), patch.dict(asset, url=url), patch('urllib.request.OpenerDirector.open') as fetch:
                with self.assertRaises(sam.SamError):
                    sam.download_official('vit_b', self.root)
                with self.assertRaises(sam.SamError):
                    handler.redirect_request(request, None, 302, '', {}, url)
                fetch.assert_not_called()
        for profile in sam.OFFICIAL_WEIGHTS.values():
            if 'url' in profile:
                sam._check_download_url(profile['url'])
        redirect = handler.redirect_request(request, None, 302, '', {}, 'https://cdn.fbcdn.net:443/weights?x=1')
        self.assertEqual(redirect.full_url, 'https://cdn.fbcdn.net:443/weights?x=1')

    def test_weight_publication_preserves_existing_metadata_and_competing_files(self):
        payload = b'verified fixture'
        asset = sam.OFFICIAL_WEIGHTS['vit_b']
        target = self.root / asset['filename']
        metadata = target.with_suffix(target.suffix + '.json')
        metadata.write_bytes(b'previous metadata')
        with patch('urllib.request.OpenerDirector.open') as fetch, self.assertRaises(sam.SamError):
            sam.download_official('vit_b', self.root)
        fetch.assert_not_called()
        self.assertEqual(metadata.read_bytes(), b'previous metadata')
        source = io.BytesIO(payload)
        source.headers = {}
        destination = self.root / 'other.pth'
        with patch.dict(asset, checksum='sha256:' + hashlib.sha256(payload).hexdigest(), size_bytes=len(payload)), \
                patch('urllib.request.OpenerDirector.open', return_value=source), self.assertRaises(ValueError):
            sam.download_official('vit_b', destination, progress=lambda *_: destination.write_bytes(b'my weights'))
        self.assertEqual(destination.read_bytes(), b'my weights')
        self.assertFalse(destination.with_suffix('.pth.partial').exists())

    def test_sam3_pins_cover_each_git_id_and_unknown_ids_are_rejected(self):
        self.assertEqual(set(sam3_weights.CONTENT_SHA256), {oid for _, oid in sam3_weights.FILES.values()})
        for sha in sam3_weights.CONTENT_SHA256.values():
            self.assertRegex(sha, r'^[0-9a-f]{64}$')
        self.assertFalse(sam3_weights.verified(self.checkpoint, self.checkpoint.stat().st_size, 'unknown'))

    def test_same_saved_seed_replays_the_partition_and_worker_errors_are_translated(self):
        rows = [dict(group=f'g{g}', target=i % 2) for g in range(6) for i in range(8)]
        for mode in ('group', 'object'):
            plan = plan_split(rows, seed=123, folds=2, split_mode=mode)
            self.assertEqual(plan, plan_split(rows, seed=123, folds=2, split_mode=mode))
        for key in (sam._UNSAFE_WORKER, sam._UNSAFE_URL):
            self.assertEqual(len({tr(key, lang) for lang in ('en', 'ru', 'he')}), 3)
