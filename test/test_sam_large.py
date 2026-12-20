"""Architecture dispatch and actual-device evidence without optional torch imports."""
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.desktop.sam_backend import (
    OFFICIAL_WEIGHTS, SAM_PROFILES, SamError, SamModel, SamRequest, SamResult,
    download_official, installed_model_files, installed_worker_python, prepare_image, supported_modes,
    file_hash,
)
from src.desktop.sam_worker import _execution_provenance, _finish_execution, _sam2


class Device:
    def __init__(self, name):
        self.name = name
        self.type = name.split(':')[0]

    def __str__(self):
        return self.name


def network_on(device):
    parameter = SimpleNamespace(device=Device(device), dtype='torch.float32', numel=lambda: 224)
    return SimpleNamespace(parameters=lambda: iter([parameter]))


class SamLargeTests(unittest.TestCase):
    def test_stable_installed_checkpoint_keeps_cheap_hash_reuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / 'checkpoint.pt'
            checkpoint.write_bytes(b'stable-installed-checkpoint')
            old = time.time_ns() - 10_000_000_000
            change_time = old // 100 + 116444736000000000 if os.name == 'nt' else old
            stable_revision = (1, 2, 27, old, old, change_time)
            with patch('src.desktop.sam_backend.file_revision', return_value=stable_revision):
                before = file_hash(checkpoint)
                with patch('pathlib.Path.open', side_effect=AssertionError('Stable weights should reuse their hash')):
                    self.assertEqual(file_hash(checkpoint), before)

    def test_checkpoint_writes_in_one_clock_tick_cannot_reuse_cached_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / 'checkpoint.pt'
            now = time.time_ns()
            change_time = now // 100 + 116444736000000000 if os.name == 'nt' else now
            same_tick = (1, 2, 4, now, now, change_time)
            with patch('src.desktop.sam_backend.file_revision', return_value=same_tick):
                checkpoint.write_bytes(b'old!')
                before = file_hash(checkpoint)
                checkpoint.write_bytes(b'new!')
                self.assertNotEqual(file_hash(checkpoint), before)

    def test_large_profile_requires_sam2_and_uses_separate_local_weights(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / 'models' / 'sam'
            folder.mkdir(parents=True)
            small = folder / OFFICIAL_WEIGHTS['sam2.1_hiera_small']['filename']
            small.write_bytes(b'small-fixture')
            self.assertIsNone(installed_model_files('sam2.1_hiera_large', root, application_root=root))
            large = folder / OFFICIAL_WEIGHTS['sam2.1_hiera_large']['filename']
            large.write_bytes(b'large-fixture')
            selected = installed_model_files('sam2.1_hiera_large', root, application_root=root)
            self.assertEqual(selected, dict(checkpoint=str(large.resolve()), decoder=None))
            model = SamModel('sam2', 'sam2.1_hiera_large', str(large), 'cuda')
            model.validate()
            self.assertEqual(supported_modes(model), ('interactive',))
            with self.assertRaises(SamError):
                SamModel('micro_sam', 'sam2.1_hiera_large', str(large)).validate()
            self.assertEqual(small.read_bytes(), b'small-fixture')

    def test_gpu_interpreter_discovery_never_falls_back_to_cpu(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cpu = root / '.sam-env' / 'python.exe'
            cpu.parent.mkdir()
            cpu.touch()
            cpu_path = Path(installed_worker_python('cpu', application_root=root))
            self.assertEqual(cpu_path, cpu.absolute())
            self.assertTrue(cpu_path.samefile(cpu))
            self.assertIsNone(installed_worker_python('cuda', application_root=root))
            gpu = root / '.sam-gpu-env' / 'Scripts' / 'python.exe'
            gpu.parent.mkdir(parents=True)
            gpu.touch()
            gpu_path = Path(installed_worker_python('cuda', application_root=root))
            self.assertEqual(gpu_path, gpu.absolute())
            self.assertTrue(gpu_path.samefile(gpu))
            with self.assertRaises(SamError):
                installed_worker_python('automatic', application_root=root)

    def test_sam2_architectures_preserve_native_mask_holes_and_uint16_pixels(self):
        native = np.arange(48, dtype=np.uint16).reshape(6, 8) * 1000
        before = native.copy()
        valid = np.ones_like(native, bool)
        valid[:, 0] = False
        request = SamRequest(native, valid, points=[(3, 2, 1)], box=[1, 0, 8, 6])
        returned = np.zeros((1, 6, 8), np.float32)
        returned[0, 1:5, 0:6] = 1
        returned[0, 2, 3] = 0
        for profile in ('sam2.1_hiera_small', 'sam2.1_hiera_large'):
            with self.subTest(profile=profile):
                network = network_on('cuda:0')
                build = Mock(return_value=network)
                predictor = Mock()
                predictor.predict.return_value = (returned.copy(), np.array([1.01]), None)
                predictor.get_image_embedding.return_value = SimpleNamespace(
                    device=Device('cuda:0'), dtype='torch.float32')
                predictor_type = Mock(return_value=predictor)
                modules = {'sam2': SimpleNamespace(),
                           'sam2.build_sam': SimpleNamespace(build_sam2=build),
                           'sam2.sam2_image_predictor': SimpleNamespace(SAM2ImagePredictor=predictor_type)}
                with patch.dict(sys.modules, modules), patch('importlib.metadata.version', return_value='fixture'):
                    masks, scores, provenance = _sam2(SamModel('sam2', profile, 'fixture.pt', 'cuda'),
                                                       request, prepare_image(native)[0])
                build.assert_called_once_with(SAM_PROFILES[profile]['config'], 'fixture.pt', device='cuda',
                                               apply_postprocessing=False)
                predictor_type.assert_called_once_with(network, max_hole_area=0., max_sprinkle_area=0.)
                result = SamResult.from_arrays('fixture', request, masks, scores, provenance)
                self.assertEqual(result.masks[0].dtype, bool)
                self.assertFalse(result.masks[0][2, 3])
                self.assertFalse(result.masks[0][:, 0].any())
                self.assertFalse(result.provenance['reviewed'])
                self.assertEqual(result.provenance['execution']['actual_device'], 'cuda:0')
                self.assertEqual(result.provenance['execution']['embedding_dtype'], 'torch.float32')
                np.testing.assert_array_equal(native, before)

    def test_requested_cuda_without_real_model_and_embedding_placement_is_rejected(self):
        with self.assertRaises(SamError) as mismatch:
            _execution_provenance(network_on('cpu'), 'cuda')
        self.assertEqual(mismatch.exception.code, 'device')
        with self.assertRaises(SamError):
            _execution_provenance(network_on('cuda:0'), 'cuda',
                                  SimpleNamespace(device=Device('cpu'), dtype='torch.float32'))
        actual = _execution_provenance(network_on('cuda:0'), 'cuda')
        self.assertEqual(actual['parameter_dtypes'], ['torch.float32'])
        self.assertFalse(actual['autocast_enabled'])

    def test_gpu_provenance_reads_synchronized_actual_device_allocator(self):
        execution = _execution_provenance(network_on('cuda:1'), 'cuda')
        properties = SimpleNamespace(name='Test GPU', major=12, minor=0, total_memory=16 * 1024**3)
        cuda = Mock()
        cuda.get_device_properties.return_value = properties
        cuda.max_memory_allocated.return_value = 4 * 1024**3
        cuda.max_memory_reserved.return_value = 5 * 1024**3
        torch = SimpleNamespace(device=lambda value: value, cuda=cuda, version=SimpleNamespace(cuda='12.8'))
        result = _finish_execution(execution, torch)
        cuda.synchronize.assert_called_once_with('cuda:1')
        cuda.max_memory_allocated.assert_called_once_with('cuda:1')
        cuda.max_memory_reserved.assert_called_once_with('cuda:1')
        self.assertEqual(result['peak_allocated_bytes'], 4 * 1024**3)
        self.assertEqual(result['gpu_name'], 'Test GPU')
        self.assertEqual(result['gpu_compute_capability'], [12, 0])
        cpu = _execution_provenance(network_on('cpu'), 'cpu')
        self.assertEqual(_finish_execution(cpu, None), cpu)

    def test_explicit_large_download_verifies_hash_and_preserves_existing_file(self):
        data = b'download-fixture-not-model'
        asset = dict(OFFICIAL_WEIGHTS['sam2.1_hiera_large'],
                     checksum='sha256:' + hashlib.sha256(data).hexdigest())
        with tempfile.TemporaryDirectory() as temporary, patch.dict(OFFICIAL_WEIGHTS, {'sam2.1_hiera_large': asset}):
            source = io.BytesIO(data)
            source.headers = {'Content-Length': str(len(data))}
            with patch('urllib.request.OpenerDirector.open', return_value=source) as urlopen:
                result = download_official('sam2.1_hiera_large', temporary)
                urlopen.assert_called_once_with(asset['url'], timeout=30)
            self.assertTrue(result['official_checksum_verified'])
            target = Path(result['path'])
            self.assertEqual(target.read_bytes(), data)
            with patch('urllib.request.OpenerDirector.open') as urlopen, self.assertRaises(SamError):
                download_official('sam2.1_hiera_large', temporary)
            urlopen.assert_not_called()
            self.assertEqual(target.read_bytes(), data)

    def test_corrupt_large_download_is_never_published(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = io.BytesIO(b'corrupt-download')
            source.headers = {}
            with patch('urllib.request.OpenerDirector.open', return_value=source), self.assertRaises(SamError) as failure:
                download_official('sam2.1_hiera_large', temporary)
            self.assertEqual(failure.exception.code, 'checksum')
            self.assertFalse(list(Path(temporary).iterdir()))


if __name__ == '__main__':
    unittest.main()
