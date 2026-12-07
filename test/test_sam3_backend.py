"""Local bundle discovery and the Transformers SAM 3 prompt path."""
from importlib.util import find_spec
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

import numpy as np

from src.desktop.sam_backend import (
    SAM3_REQUIRED_FILES, SamError, SamModel, SamRequest, SamWorkerSession,
    download_official, installed_model_files, installed_worker_python,
)


class Sam3BundleTests(unittest.TestCase):
    def test_complete_bundle_and_configuration_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / '.sam-models' / 'sam3'
            folder.mkdir(parents=True)
            model = SamModel('sam3', 'sam3', str(folder))
            for name in SAM3_REQUIRED_FILES:
                self.assertIsNone(installed_model_files('sam3', root, application_root=root))
                with self.assertRaises(SamError):
                    model.validate()
                (folder / name).write_bytes(name.encode())
            selected = installed_model_files('sam3', root, application_root=root)
            self.assertEqual(Path(selected['checkpoint']), folder.resolve())
            weight_file = folder / 'model.safetensors'
            weight_file.write_bytes(b'')
            self.assertIsNone(installed_model_files('sam3', root, application_root=root))
            weight_file.write_bytes(b'synthetic weights')
            before = model.identity()
            for name in SAM3_REQUIRED_FILES:
                (folder / name).write_bytes(b'modified')
                after = model.identity()
                self.assertNotEqual(before, after)
                before = after
            with self.assertRaisesRegex(SamError, 'sam3_weights.py'):
                download_official('sam3', root / 'empty')
            self.assertFalse((root / 'empty').exists())

    def test_interpreter_is_specific_to_tracker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gpu = root / '.sam-gpu-env' / 'python.exe'
            gpu.parent.mkdir()
            gpu.touch()
            self.assertIsNone(installed_worker_python('cuda', profile='sam3', application_root=root))
            executable = root / '.sam3-env' / 'Scripts' / 'python.exe'
            executable.parent.mkdir(parents=True)
            executable.touch()
            for device in ('cuda', 'cpu'):
                found = installed_worker_python(device, profile='sam3', application_root=root)
                self.assertEqual(Path(found), executable.resolve())
            self.assertEqual(Path(installed_worker_python('cuda', application_root=root)), gpu.resolve())


class Sam3TrackerTests(unittest.TestCase):
    @unittest.skipUnless(find_spec('transformers'), 'requires the optional SAM 3 environment')
    def test_local_tracker_points_box_and_cached_refinement(self):
        import torch
        from safetensors.torch import save_file
        from transformers import (
            Sam3ImageProcessorFast, Sam3TrackerConfig, Sam3TrackerModel, Sam3TrackerProcessor,
            Sam3ViTConfig, Sam3VisionConfig,
        )

        # Small randomly initialized network exercises the actual offline loader,
        # prompt codec, CUDA/CPU tensors and mask postprocessing without Meta weights.
        backbone = Sam3ViTConfig(image_size=112, patch_size=14, hidden_size=32,
                                 num_hidden_layers=1, num_attention_heads=4,
                                 intermediate_size=64, window_size=4, global_attn_indexes=[0])
        vision = Sam3VisionConfig(backbone_config=backbone, fpn_hidden_size=32,
                                  scale_factors=[4, 2, 1], backbone_feature_sizes=[[32, 32], [16, 16], [8, 8]])
        config = Sam3TrackerConfig(vision_config=vision,
                                   prompt_encoder_config=dict(image_size=112, patch_size=14, hidden_size=32),
                                   mask_decoder_config=dict(hidden_size=32, mlp_dim=64, num_hidden_layers=1,
                                                            num_attention_heads=4, iou_head_hidden_dim=32))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / 'test-only'
            bundle.mkdir()
            network = Sam3TrackerModel(config)
            # facebook/sam3 is a joint video checkpoint. The detector supplies
            # the shared backbone while the image tracker uses its own neck.
            tensors = {}
            for name, value in network.state_dict().items():
                if name.startswith('vision_encoder.backbone.'):
                    key = 'detector_model.' + name
                elif name.startswith('vision_encoder.neck.'):
                    key = name.replace('vision_encoder.neck.', 'tracker_neck.', 1)
                    tensors['detector_model.' + name] = torch.zeros_like(value)
                else:
                    key = 'tracker_model.' + name
                tensors[key] = value
            save_file(tensors, bundle / 'model.safetensors')
            video_config = dict(model_type='sam3_video', architectures=['Sam3VideoModel'],
                                detector_config=dict(model_type='sam3', vision_config=vision.to_dict()),
                                tracker_config=dict(config.to_dict(), model_type='sam3_tracker_video'))
            (bundle / 'config.json').write_text(json.dumps(video_config), encoding='utf-8')
            processor = Sam3TrackerProcessor(Sam3ImageProcessorFast(size=dict(height=112, width=112)))
            processor_config = dict(processor.to_dict(), processor_class='Sam3VideoProcessor',
                                    video_processor=dict(video_processor_type='Sam3VideoVideoProcessor'))
            (bundle / 'processor_config.json').write_text(json.dumps(processor_config), encoding='utf-8')
            loaded, info = Sam3TrackerModel.from_pretrained(bundle, local_files_only=True, output_loading_info=True)
            self.assertFalse(info['missing_keys'] or info['mismatched_keys'])
            torch.testing.assert_close(loaded.state_dict(), network.state_dict(), rtol=0, atol=0)
            image = np.arange(59 * 83, dtype=np.uint16).reshape(59, 83)
            valid = np.ones_like(image, bool)
            valid[:, :10] = False
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
            model = SamModel('sam3', 'sam3', str(bundle), device=device, python=sys.executable)
            session = SamWorkerSession()
            try:
                prompts = [([(43, 28, 1)], None), ([], [10, 2, 62, 39]),
                           ([(43, 28, 1), (12, 7, 0)], [10, 2, 62, 39])]
                for index, (points, box) in enumerate(prompts):
                    request = SamRequest(image=image, valid=valid, points=points, box=box)
                    job = session.start(model, request, root / f'job{index}')
                    deadline = time.monotonic() + 90
                    result = job.poll()
                    while result is None and time.monotonic() < deadline:
                        time.sleep(.05)
                        result = job.poll()
                    self.assertIsNotNone(result)
                    self.assertTrue(result.is_current(model, request))
                    self.assertEqual(result.masks[0].shape, (59, 83))
                    self.assertFalse(result.masks[0][:, :10].any())
                    self.assertEqual(result.provenance['cache'], dict(model_hit=index > 0, embedding_hit=index > 0))
                    self.assertFalse(result.provenance['reviewed'])
                    self.assertEqual(result.provenance['execution']['actual_device'].split(':')[0], device)
            finally:
                session.close()
