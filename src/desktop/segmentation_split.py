"""Partition an expert-selected native mask using an explicitly drawn separator."""
import cv2
import numpy as np

from .i18n import tr
from .mask_connection import footprint


def split_by_trace(mask, points, width):
    """Assign the traced foreground to one fiber and all remaining pixels to its sibling."""
    mask = np.asarray(mask)
    if mask.ndim != 2 or mask.dtype != np.bool_ or len(points) < 2:
        raise ValueError(tr('Trace the first fiber from end to end and adjust the width.'))
    (x0, y0, x1, y1), stroke = footprint(mask.shape, points, width)
    first = np.zeros_like(mask)
    first[y0:y1, x0:x1] = stroke & mask[y0:y1, x0:x1]
    second = mask & ~first
    if not first.any() or not second.any():
        raise ValueError(tr('Trace the first fiber from end to end and adjust the width.'))
    return [first, second], dict(line_xy=[list(p) for p in points], width=width,
                                 convention='native-local-xy;foreground-tube-first;remainder-second-v1')


def split_with_line(mask, points):
    """Use 8-connected sides and return every stroke pixel to exactly one side."""
    mask = np.asarray(mask)
    xy = np.asarray(points)
    if (mask.ndim != 2 or mask.dtype != np.bool_ or not mask.any()
            or xy.ndim != 2 or xy.shape[1] != 2 or len(xy) < 2 or xy.dtype.kind not in 'iu'):
        raise ValueError(tr('Draw a line across one connected object.'))
    if ((xy < 0).any() or (xy[:, 0] >= mask.shape[1]).any() or (xy[:, 1] >= mask.shape[0]).any()):
        raise ValueError(tr('Draw a line across one connected object.'))
    x, y, w, h = cv2.boundingRect(mask.astype(np.uint8))
    region = mask[y:y+h, x:x+w]
    original = region.astype(np.uint8)
    if cv2.connectedComponents(original, connectivity=8)[0] != 2:
        raise ValueError(tr('Draw a line across one connected object.'))
    cut = original.copy()
    cv2.polylines(cut, [(xy - [x, y]).astype(np.int32)], False, 0, 2, cv2.LINE_8)
    count, regions = cv2.connectedComponents(cut, connectivity=8)
    if count != 3:
        raise ValueError(tr('Extend or redraw the line until it separates the mask into two parts.'))
    # Restore the cut band without creating a strip of artificial background.
    distance_a = cv2.distanceTransform((regions != 1).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    distance_b = cv2.distanceTransform((regions != 2).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    a = np.zeros_like(mask)
    a[y:y+h, x:x+w] = region & (distance_a <= distance_b)
    b = mask & ~a
    if any(cv2.connectedComponents(side[y:y+h, x:x+w].astype(np.uint8), connectivity=8)[0] != 2 for side in (a, b)):
        raise ValueError(tr('Extend or redraw the line until it separates the mask into two parts.'))
    return [a, b], dict(line_xy=xy.tolist(), convention='native-local-xy;opencv-line8-width2;8-connected;nearest-side-ties-first-v1')
