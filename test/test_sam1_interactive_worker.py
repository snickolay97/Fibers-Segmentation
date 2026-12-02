"""Native SAM1 proposal protocol without the optional μSAM automatic stack."""
from collections import OrderedDict
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from src.desktop.sam_backend import SamError, SamJob, SamModel, SamRequest
from src.desktop.sam_worker import _run_request


class NoMicroSam:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'micro_sam' or fullname.startswith('micro_sam.'):
            raise ImportError('μSAM automatic stack is unavailable in this worker.')


@unittest.skipUnless(find_spec('torch') and find_spec('segment_anything'), 'requires optional SAM1 packages')
class Sam1InteractiveWorkerTests(unittest.TestCase):
    def setUp(self):
        import torch
        from segment_anything import sam_model_registry

        self.torch = torch
        self.addCleanup(torch.set_num_threads, torch.get_num_threads())
        self.temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.image = np.zeros((12, 18), np.uint16)
        self.image[3:9, 5:14] = 55040
        self.valid = np.ones(self.image.shape, bool)
        self.valid[:, -1] = False
        registry = patch.dict(sam_model_registry, vit_b=self.make_model)
        registry.start()
        self.addCleanup(registry.stop)

    @staticmethod
    def make_model():
        from segment_anything.modeling import ImageEncoderViT, MaskDecoder, PromptEncoder, Sam, TwoWayTransformer

        return Sam(
            image_encoder=ImageEncoderViT(img_size=32, patch_size=8, embed_dim=32, depth=1,
                                          num_heads=4, out_chans=32),
            prompt_encoder=PromptEncoder(embed_dim=32, image_embedding_size=(4, 4),
                                         input_image_size=(32, 32), mask_in_chans=4),
            mask_decoder=MaskDecoder(transformer_dim=32, num_multimask_outputs=3,
                                     transformer=TwoWayTransformer(depth=1, embedding_dim=32,
                                                                   num_heads=4, mlp_dim=32)),
        ).eval()

    def run_request(self, profile, weights, request, *, succeeds=True):
        checkpoint = self.root / 'selected-weights.pth'
        self.torch.save(weights, checkpoint)
        model = SamModel('micro_sam', profile, str(checkpoint), python=sys.executable)
        job = SamJob.__new__(SamJob)
        job._prepare(model, request, self.root / 'job')
        with patch.object(sys, 'meta_path', [NoMicroSam(), *sys.meta_path]):
            exit_code = _run_request(job.directory)
        if succeeds:
            self.assertEqual(exit_code, 0, (job.directory / 'response.json').read_text(encoding='utf-8'))
        return job._read_response(exit_code)

    def check_prediction(self, profile, *, points=None, box=None, legacy=False):
        from segment_anything import SamPredictor

        points = points or []
        request = SamRequest(self.image, self.valid, points=points, box=box)
        network = self.make_model()
        weights = network.state_dict()
        if legacy:
            weights = {'model_state': OrderedDict((f'sam.{key}', value) for key, value in weights.items())}
        result = self.run_request(profile, weights, request)

        predictor = SamPredictor(network)
        gray = (self.image >> 8).astype(np.uint8)
        predictor.set_image(np.repeat(gray[:, :, None], 3, axis=2))
        masks, scores, _ = predictor.predict(
            point_coords=np.array([(x, y) for x, y, _ in points], np.float32) if points else None,
            point_labels=np.array([label for _, _, label in points], np.int32) if points else None,
            box=np.asarray(box, np.float32) if box else None, multimask_output=False,
        )
        np.testing.assert_array_equal(result.masks[0], masks[0] & self.valid)
        np.testing.assert_allclose(result.scores, scores, rtol=1e-5, atol=1e-7)
        self.assertEqual(result.masks[0].dtype, np.dtype(bool))
        self.assertEqual(result.provenance['backend'], 'micro_sam')
        self.assertIn(result.provenance['library'], ('segment-anything-py', 'segment-anything'))
        self.assertTrue(result.provenance['library_version'])
        self.assertEqual(result.provenance['execution']['actual_device'], 'cpu')
        self.assertEqual(result.provenance['execution']['embedding_device'], 'cpu')
        self.assertFalse(result.provenance['reviewed'])

    def test_plain_weights_use_native_sam1_with_positive_and_negative_points(self):
        self.check_prediction('vit_b', points=[(9, 6, 1), (1, 1, 0)])

    def test_plain_microscopy_weights_use_native_sam1_with_box_only(self):
        self.check_prediction('vit_b_lm', box=(4, 2, 14, 9))

    def test_legacy_tensor_checkpoint_loads_with_both_prompt_types(self):
        self.check_prediction('vit_b_lm', points=[(9, 6, 1)], box=(4, 2, 14, 9), legacy=True)

    def test_pickle_objects_are_rejected_as_invalid_checkpoint(self):
        request = SamRequest(self.image, self.valid, points=[(9, 6, 1)])
        weights = {'model_state': self.make_model().state_dict(), 'metadata': SimpleNamespace(value=1)}
        with self.assertRaises(SamError) as raised:
            self.run_request('vit_b', weights, request, succeeds=False)
        self.assertEqual(raised.exception.code, 'checkpoint')


if __name__ == '__main__':
    unittest.main()
