"""Regression cases for the local microscopy instance decoder."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

import numpy as np


@unittest.skipUnless(importlib.util.find_spec('torch'), 'optional SAM worker environment')
class Sam1AisTests(unittest.TestCase):
    def test_plateau_masks_and_diagonal_seed_connectivity(self):
        from src.desktop.sam1_ais import instance_labels

        foreground = np.ones((4, 6), dtype=np.float32)
        foreground[:, 3] = 0
        center = np.ones_like(foreground)
        center[0, 0] = center[1, 1] = center[3, 2] = 0
        labels = instance_labels(np.stack([foreground, center, np.zeros_like(center)]),
                                 foreground_smoothing=0, distance_smoothing=0)
        expected = np.array([[1, 2, 2, 0, 0, 0],
                             [2, 1, 2, 0, 0, 0],
                             [2, 2, 2, 0, 0, 0],
                             [2, 2, 2, 0, 0, 0]])
        np.testing.assert_array_equal(labels, expected)
        size_filtered = instance_labels(np.stack([foreground, center, np.zeros_like(center)]),
                                        foreground_smoothing=0, distance_smoothing=0, min_size=4)
        np.testing.assert_array_equal(size_filtered, np.where(expected == 2, 1, 0))

    def test_postprocessing_matches_microsam_on_masked_and_noisy_maps(self):
        try:
            from micro_sam.instance_segmentation import InstanceSegmentationWithDecoder
        except ImportError as error:
            self.skipTest(f'upstream optional reference unavailable: {error}')
        from src.desktop.sam1_ais import instance_labels

        upstream = InstanceSegmentationWithDecoder(None, None)
        rng = np.random.default_rng(50)
        for iteration in range(30):
            maps = rng.random((3, 21, 32), dtype=np.float32)
            maps[0, :3] = 0
            maps[0, -4:] = 0
            upstream._foreground, upstream._center_distances, upstream._boundary_distances = maps
            upstream._is_initialized = True
            kwargs = dict(min_size=iteration % 5, distance_smoothing=(0., 1., 1.6)[iteration % 3])
            np.testing.assert_array_equal(instance_labels(maps, **kwargs), upstream.generate(**kwargs))

    def test_official_decoder_matches_upstream_and_rejects_mismatched_state(self):
        import torch
        from segment_anything.modeling import ImageEncoderViT
        try:
            from micro_sam.instance_segmentation import get_decoder
        except ImportError as error:
            self.skipTest(f'upstream optional reference unavailable: {error}')
        from src.desktop.sam1_ais import load_instance_decoder
        from src.desktop.sam_backend import SamError

        checkpoint = (Path(__file__).resolve().parents[1] / '.sam-models' / 'vit_b_lm_decoder.pt')
        if not checkpoint.is_file():
            self.skipTest('official microscopy decoder is not installed')
        old_threads = torch.get_num_threads()
        torch.set_num_threads(min(4, old_threads))
        self.addCleanup(torch.set_num_threads, old_threads)
        state = torch.load(checkpoint, map_location='cpu', weights_only=True)
        encoder = ImageEncoderViT(img_size=64, patch_size=8, embed_dim=32, depth=1, num_heads=4, out_chans=256)
        upstream = get_decoder(encoder, state, device='cpu')
        decoder = load_instance_decoder(checkpoint, 'cpu')
        inputs = torch.rand((1, 256, 4, 4), generator=torch.Generator().manual_seed(85))
        with torch.inference_mode():
            expected = upstream(inputs, (64, 51), (19, 15))
            actual = decoder(inputs, (64, 51), (19, 15), 64)
        torch.testing.assert_close(actual, expected, rtol=0, atol=0)
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as work:
            full_unetr = Path(work) / 'full_unetr.pt'
            torch.save(dict(state, **{'encoder.example': torch.zeros(1)}), full_unetr)
            loaded = load_instance_decoder(full_unetr, 'cpu')
            torch.testing.assert_close(loaded.out_conv.weight, decoder.out_conv.weight, rtol=0, atol=0)
            malformed = Path(work) / 'wrong.pt'
            torch.save({'out_conv.bias': torch.zeros(3)}, malformed)
            with self.assertRaises(SamError):
                load_instance_decoder(malformed, 'cpu')


if __name__ == '__main__':
    unittest.main()
