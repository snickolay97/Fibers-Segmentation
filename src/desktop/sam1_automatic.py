"""Single-image SAM1 point-grid proposals with portable box suppression."""

import numpy as np


def suppress_duplicate_boxes(boxes, scores, iou_threshold=.7):
    """Return indices of boxes retained by score-ordered overlap suppression."""
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    remaining = np.argsort(-scores, kind='stable')
    retained = []
    while remaining.size:
        best = remaining[0]
        retained.append(int(best))
        remaining = remaining[1:]
        top_left = np.maximum(boxes[best, :2], boxes[remaining, :2])
        bottom_right = np.minimum(boxes[best, 2:], boxes[remaining, 2:])
        sides = np.maximum(bottom_right - top_left, 0)
        intersection = sides[:, 0] * sides[:, 1]
        union = areas[best] + areas[remaining] - intersection
        overlap = np.divide(intersection, union, out=np.zeros(len(union)), where=union > 0)
        remaining = remaining[overlap <= iou_threshold]
    return retained


def generate_automatic_masks(network, rgb, *, points_per_side, points_per_batch,
                             pred_iou_thresh, stability_score_thresh, limit, progress=None):
    """Apply SAM's full-image grid and materialize only the selected native masks."""
    import torch
    from segment_anything import SamPredictor
    from segment_anything.utils.amg import (batch_iterator, batched_mask_to_box, build_point_grid,
                                            calculate_stability_score, mask_to_rle_pytorch, rle_to_mask)

    predictor = SamPredictor(network)
    count = (points_per_side ** 2 + points_per_batch - 1) // points_per_batch
    height, width = rgb.shape[:2]
    points = build_point_grid(points_per_side) * np.asarray([width, height])
    all_boxes, all_scores, compressed = [], [], []
    with torch.inference_mode():
        predictor.set_image(rgb)
        for current, (batch,) in enumerate(batch_iterator(points_per_batch, points), 1):
            transformed = predictor.transform.apply_coords(batch, rgb.shape[:2])
            xy = torch.as_tensor(transformed[:, None, :], dtype=torch.float32, device=predictor.device)
            labels = torch.ones(xy.shape[:2], dtype=torch.int32, device=predictor.device)
            logits, scores, _ = predictor.predict_torch(xy, labels, multimask_output=True, return_logits=True)
            logits, scores = logits.flatten(0, 1), scores.flatten()
            if pred_iou_thresh > 0:
                keep = scores > pred_iou_thresh
                logits, scores = logits[keep], scores[keep]
            if stability_score_thresh > 0:
                stability = calculate_stability_score(logits, network.mask_threshold, 1.0)
                keep = stability >= stability_score_thresh
                logits, scores = logits[keep], scores[keep]

            if scores.numel():
                masks = logits > network.mask_threshold
                all_boxes.append(batched_mask_to_box(masks).cpu().numpy())
                all_scores.append(scores.cpu().numpy())
                compressed.extend(mask_to_rle_pytorch(masks))
            if progress is not None:
                progress(current, count)

    if not compressed:
        return [], [], 0
    scores = np.concatenate(all_scores)
    retained = suppress_duplicate_boxes(np.concatenate(all_boxes), scores)
    selected = retained[:limit]
    return [rle_to_mask(compressed[i]) for i in selected], [float(scores[i]) for i in selected], len(retained)
