import importlib.util
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from src.desktop.sam1_automatic import generate_automatic_masks, suppress_duplicate_boxes


class TestSam1Automatic(unittest.TestCase):
    def test_selects_by_score_and_keeps_separate_boxes(self):
        boxes = np.array([[0, 0, 8, 8], [10, 3, 13, 6], [1, 0, 8, 8],
                          [7, 0, 11, 8], [20, 1, 23, 4]])
        scores = np.array([.4, .8, .9, .6, .8])

        self.assertEqual(suppress_duplicate_boxes(boxes, scores), [2, 1, 4, 3])

    def test_empty_predictions_select_no_boxes(self):
        self.assertEqual(suppress_duplicate_boxes(np.empty((0, 4)), np.empty(0)), [])

    @unittest.skipUnless(importlib.util.find_spec('segment_anything'), 'Requires the SAM worker Python')
    def test_grid_returns_ranked_native_masks_and_uses_no_native_nms(self):
        import torch

        image = np.zeros((8, 10, 3), np.uint8)
        first = np.zeros(image.shape[:2], bool)
        first[1:5, 0:3] = True
        second = np.zeros_like(first)
        second[3:8, 6:10] = True
        expected_points = [[2.5, 2], [7.5, 2], [2.5, 6], [7.5, 6]]

        class Predictor:
            device = 'cpu'
            model = SimpleNamespace(mask_threshold=0.0)
            transform = SimpleNamespace(apply_coords=lambda points, dims: points)

            def set_image(self, pixels):
                self.seen = pixels
                self.points = []

            def predict_torch(self, coordinates, labels, *, multimask_output, return_logits):
                self.points.extend(coordinates[:, 0].tolist())
                if not (multimask_output and return_logits and labels.eq(1).all()):
                    raise AssertionError('AMG expects positive point prompts and mask logits')
                scores = [.8, .91] if len(self.points) == 2 else [.1, .4]
                masks = torch.as_tensor(np.stack([first, second]))[:, None]
                logits = torch.where(masks, 2.0, -2.0)
                return logits, torch.tensor(scores)[:, None], logits

        predictor = Predictor()
        with patch('segment_anything.SamPredictor', return_value=predictor), patch(
                'torchvision.ops.nms', side_effect=AssertionError('Native NMS must not be needed')):
            masks, scores, total = generate_automatic_masks(
                predictor.model, image, points_per_side=2, points_per_batch=2,
                pred_iou_thresh=.5, stability_score_thresh=.95, limit=1)

        self.assertIs(predictor.seen, image)
        self.assertEqual(predictor.points, expected_points)
        self.assertEqual(total, 2)
        self.assertEqual(len(masks), 1)
        self.assertEqual(masks[0].dtype, bool)
        np.testing.assert_array_equal(masks[0], second)
        self.assertAlmostEqual(scores[0], .91)


if __name__ == '__main__':
    unittest.main()
