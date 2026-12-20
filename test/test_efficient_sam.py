"""Compare the integrated EfficientSAM mask to the author's TorchScript forward."""
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from src.desktop.sam_backend import OFFICIAL_WEIGHTS, SamError, SamModel, SamRequest, installed_model_files, prepare_image
from src.desktop.sam_worker import Sam2Cache, _efficient_sam

PROFILE = 'efficient_sam_vitt'
ROOT = Path(__file__).resolve().parents[1]


class EfficientSamTests(unittest.TestCase):
    def test_six_coordinates_including_box_corners(self):
        image = np.zeros((14, 43), np.uint8)
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            checkpoint = folder / 'models' / 'sam' / OFFICIAL_WEIGHTS[PROFILE]['filename']
            checkpoint.parent.mkdir(parents=True)
            checkpoint.write_bytes(b'fixture')
            installed = installed_model_files(PROFILE, folder, application_root=folder)
            model = SamModel('efficient_sam', PROFILE, installed['checkpoint'])
            for box, maximum in [(None, 6), ([4, 3, 18, 12], 4)]:
                request = SamRequest(image, np.ones_like(image, bool), points=[(10, 6, 1)] * maximum, box=box)
                self.assertTrue(request.key(model))
                request.points.append((7, 5, 0))
                with self.assertRaises(SamError) as caught:
                    request.key(model)
                self.assertEqual(caught.exception.code, 'prompt_limit')

    def test_rejects_unrecognized_archive_before_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / 'not-model.pt'
            checkpoint.write_bytes(b'unrecognized data')
            model = SamModel('efficient_sam', PROFILE, str(checkpoint))
            with patch('src.desktop.sam_worker.progress'), self.assertRaises(SamError) as caught:
                _efficient_sam(model, None, None, torch=None)
            self.assertEqual(caught.exception.code, 'checkpoint')

    def test_official_forward_matches_cached_adapter(self):
        path = ROOT / '.sam-models' / OFFICIAL_WEIGHTS[PROFILE]['filename']
        if not path.is_file() or find_spec('torch') is None:
            self.skipTest('requires installed official EfficientSAM weights and the optional torch environment')
        import torch
        from src.desktop.sam_backend import file_hash

        self.assertEqual('sha256:' + file_hash(path), OFFICIAL_WEIGHTS[PROFILE]['checksum'])
        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        model = SamModel('efficient_sam', PROFILE, str(path), device=device)
        reference = torch.jit.load(str(path), map_location=device).eval()
        native = np.zeros((71, 113), np.uint16)
        native[23:52, 58:86] = 40000
        native[37:48, 20:49] = 56000
        rgb, _ = prepare_image(native)
        cache = Sam2Cache()
        image_tensor = torch.from_numpy(rgb).permute(2, 0, 1)[None].to(device=device, dtype=torch.float32) / 255.
        with torch.inference_mode(), patch('src.desktop.sam_worker.progress'), \
                patch('src.desktop.sam_worker.prepare_image', wraps=prepare_image) as prepare:
            for index, (points, box) in enumerate([([(71, 38, 1)], None),
                                                  ([(71, 38, 1), (29, 43, 0)], [54, 20, 91, 56])]):
                request = SamRequest(native, np.ones_like(native, bool), points=points, box=box)
                masks, scores, provenance = _efficient_sam(model, request, None, torch=torch, cache=cache,
                                                           model_identity=model.identity(),
                                                           image_key=request.image_key(model))
                coords = [[(71, 38)]] if index == 0 else [[(71, 38), (29, 43), (54, 20), (91, 56)]]
                tags = [[1]] if index == 0 else [[1, 0, 2, 3]]
                logits, ious = reference(image_tensor, torch.tensor([coords], device=device),
                                         torch.tensor([tags], device=device))
                best = int(ious[0, 0].argmax().item())
                np.testing.assert_array_equal(masks[0], (logits[0, 0, best] >= 0).cpu().numpy())
                # Fused and cached float32 operations may round the last bit differently.
                np.testing.assert_array_max_ulp(np.float32(scores[0]),
                                                np.float32(ious[0, 0, best].item()), maxulp=2)
                self.assertEqual(provenance['cache'], dict(model_hit=index > 0, embedding_hit=index > 0))
            self.assertEqual(prepare.call_count, 1)
