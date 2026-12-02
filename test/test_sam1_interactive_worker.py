"""Native SAM1 proposal protocol without the optional μSAM automatic stack."""
from collections import OrderedDict
from functools import partial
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


@unittest.skipUnless(find_spec('torch') and find_spec('segment_anything'), 'requires optional SAM1 packages')
class Sam1InteractiveWorkerTests(unittest.TestCase):
    architecture_depths = {'vit_b': 1, 'vit_l': 2, 'vit_h': 3}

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
        constructors = {architecture: partial(self.make_model, depth=depth)
                        for architecture, depth in self.architecture_depths.items()}
        registry = patch.dict(sam_model_registry, constructors)
        registry.start()
        self.addCleanup(registry.stop)

    @staticmethod
    def make_model(depth=1, encoder_channels=32):
        from segment_anything.modeling import ImageEncoderViT, MaskDecoder, PromptEncoder, Sam, TwoWayTransformer

        return Sam(
            image_encoder=ImageEncoderViT(img_size=32, patch_size=8, embed_dim=32, depth=depth,
                                          num_heads=4, out_chans=encoder_channels),
            prompt_encoder=PromptEncoder(embed_dim=32, image_embedding_size=(4, 4),
                                         input_image_size=(32, 32), mask_in_chans=4),
            mask_decoder=MaskDecoder(transformer_dim=32, num_multimask_outputs=3,
                                     transformer=TwoWayTransformer(depth=1, embedding_dim=32,
                                                                   num_heads=4, mlp_dim=32)),
        ).eval()

    def run_request(self, profile, weights, request, *, decoder=None, succeeds=True):
        checkpoint = self.root / f'{profile}.pth'
        self.torch.save(weights, checkpoint)
        model = SamModel('micro_sam', profile, str(checkpoint), decoder=decoder, python=sys.executable)
        job = SamJob.__new__(SamJob)
        job._prepare(model, request, self.root / profile)
        blocked = dict.fromkeys(('micro_sam', 'bioimage_cpp', 'bioimageio', 'numcodecs', 'torch_em'))
        with patch.dict(sys.modules, blocked):
            exit_code = _run_request(job.directory)
        if succeeds:
            self.assertEqual(exit_code, 0, (job.directory / 'response.json').read_text(encoding='utf-8'))
        return job._read_response(exit_code)

    def check_prediction(self, profile, *, points=None, box=None, legacy=False):
        from segment_anything import SamPredictor

        points = points or []
        request = SamRequest(self.image, self.valid, points=points, box=box)
        network = self.make_model(self.architecture_depths[profile.removesuffix('_lm')])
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

    def test_large_and_huge_official_profiles_use_the_matching_sam1_architecture(self):
        for profile in ('vit_l', 'vit_h'):
            with self.subTest(profile=profile):
                self.check_prediction(profile, points=[(9, 6, 1), (2, 2, 0)], box=(4, 2, 14, 9))

    def test_huge_profile_rejects_a_checkpoint_for_a_different_architecture(self):
        request = SamRequest(self.image, self.valid, points=[(9, 6, 1)])
        with self.assertRaises(SamError) as raised:
            self.run_request('vit_h', self.make_model().state_dict(), request, succeeds=False)
        self.assertEqual(raised.exception.code, 'checkpoint')

    def test_vit_b_amg_routes_around_microsam_and_caps_native_proposals(self):
        request = SamRequest(
            self.image, self.valid, mode='amg',
            parameters=dict(points_per_side=2, points_per_batch=2, pred_iou_thresh=0.,
                            stability_score_thresh=0., max_proposals=2),
        )
        network = self.make_model()
        # Ensure the tiny fixture proposes nonempty masks at all grid points.
        network.mask_threshold = -100.
        from segment_anything import sam_model_registry
        constructor = sam_model_registry['vit_b']
        with patch.dict(sam_model_registry, vit_b=lambda: self._amg_fixture(constructor)):
            result = self.run_request('vit_b', network.state_dict(), request)
        self.assertGreater(len(result.masks), 0)
        self.assertLessEqual(len(result.masks), 2)
        self.assertIn(result.provenance['library'], ('segment-anything-py', 'segment-anything'))
        self.assertEqual(result.provenance['mode'], 'amg')
        self.assertTrue(all(np.array_equal(mask, self.valid) for mask in result.masks))

    @staticmethod
    def _amg_fixture(constructor):
        network = constructor()
        network.mask_threshold = -100.
        return network

    def test_vit_b_lm_ais_routes_around_microsam_with_a_separate_decoder(self):
        from segment_anything import sam_model_registry
        from src.desktop.sam1_ais import _InstanceDecoder

        decoder = _InstanceDecoder(transpose=False)
        with self.torch.no_grad():
            decoder.out_conv.weight.zero_()
            decoder.out_conv.bias.copy_(self.torch.tensor([100., -100., -100.]))
        path = self.root / 'decoder.pt'
        self.torch.save(decoder.state_dict(), path)
        request = SamRequest(self.image, self.valid, mode='ais')
        constructor = partial(self.make_model, encoder_channels=256)
        with patch.dict(sam_model_registry, vit_b=constructor):
            result = self.run_request('vit_b_lm', constructor().state_dict(), request, decoder=str(path))
        self.assertEqual(result.provenance['mode'], 'ais')
        self.assertEqual(result.provenance['execution']['embedding_device'], 'cpu')
        self.assertEqual(result.scores, [0.])
        np.testing.assert_array_equal(result.masks[0], self.valid)

    def test_pickle_objects_are_rejected_as_invalid_checkpoint(self):
        request = SamRequest(self.image, self.valid, points=[(9, 6, 1)])
        weights = {'model_state': self.make_model().state_dict(), 'metadata': SimpleNamespace(value=1)}
        with self.assertRaises(SamError) as raised:
            self.run_request('vit_b', weights, request, succeeds=False)
        self.assertEqual(raised.exception.code, 'checkpoint')


if __name__ == '__main__':
    unittest.main()
