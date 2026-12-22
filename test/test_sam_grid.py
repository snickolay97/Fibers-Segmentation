"""Exercise full-tile SAM geometry, request identity and feedback without weights."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

from src.default_settings import ANNOTATION_DEFAULTS
from src.desktop.i18n import get_language, set_language
from src.desktop.sam_backend import SamRequest, SamResult
from src.desktop.sam_grid import SamGrid, model_side
from src.desktop.training_annotations import AnnotationSession
from src.tile_scale import fixed_canvas, scale_metadata


def tile(h=3, w=5, side=3, *, dtype=np.uint16, variant='active', valid=None):
    image = np.arange(1, h*w+1, dtype=dtype).reshape(h, w)
    context = dict(target=dict(kind='tile', id='dataset', tile_name='tile.png', pixel_source=variant),
                   source_offset=[42, 77], bounds=[42, 77, 42+w, 77+h], local_bounds=[0, 0, w, h],
                   transform=scale_metadata(h, w, side))
    return AnnotationSession(image, valid, context)


class SamGridTests(unittest.TestCase):
    def test_geometry_preflight_is_cheap_and_rejects_partial_or_inconsistent_tiles(self):
        with patch('src.desktop.sam_grid.fixed_canvas', side_effect=AssertionError):
            self.assertEqual(model_side(tile(side=2048)), 2048)
            for session in (tile(4097, 1), tile(1, 4097), tile(side=2049), tile(side=-1)):
                with self.assertRaises(ValueError):
                    model_side(session)
            for changes in (dict(target={'kind': 'source'}), dict(local_bounds=[2, 1, 7, 4]),
                            dict(transform={}), dict(transform=scale_metadata(4, 5, 3))):
                session = tile()
                session.context.update(changes)
                with self.assertRaises(ValueError):
                    model_side(session)
            for key, value in (('output_shape', [3, 4]), ('output_shape', [1.5, 1.5]),
                               ('padding_native_ltrb', [0, 2, 0, 0]), ('padded_native_shape', [100000]*2),
                               ('padded_native_shape', [5., 5.]),
                               ('output_pixels_per_source_pixel', 1.0), ('interpolation', 'INTER_LINEAR')):
                session = tile()
                session.context['transform'][key] = value
                with self.assertRaises(ValueError, msg=key):
                    SamGrid(session)

    def test_error_is_localized(self):
        self.addCleanup(set_language, get_language())
        messages = []
        for language in ('en', 'ru', 'he'):
            set_language(language)
            with self.assertRaises(ValueError) as caught:
                model_side(AnnotationSession(np.zeros((2, 2), np.uint8)))
            messages.append(str(caught.exception))
        self.assertEqual(len(set(messages)), 3)

    def test_variant_and_bit_depth_are_preserved_with_top_left_padding(self):
        valid = np.array([[1, 1, 0], [1, 0, 1]], bool)
        for variant, dtype in (('original', np.uint16), ('active', np.uint8)):
            session = tile(2, 3, 4, variant=variant, dtype=dtype, valid=valid)
            original = session.image.copy()
            grid = SamGrid(session)
            self.assertEqual(grid.image.dtype, dtype)
            self.assertEqual(grid.valid.dtype, bool)
            self.assertEqual(grid.scale, 1.)
            np.testing.assert_array_equal(grid.image, [[1, 2, 0, 0], [4, 0, 6, 0], [0]*4, [0]*4])
            np.testing.assert_array_equal(grid.valid, grid.image > 0)
            np.testing.assert_array_equal(session.image, original)
            self.assertEqual(session.context['target']['pixel_source'], variant)

    def test_positive_prompt_on_tiny_owned_island_survives_area_reduction(self):
        valid = np.zeros((33, 33), bool)
        valid[32, 32] = True
        session = tile(33, 33, 1, valid=valid)
        grid = SamGrid(session)
        request = grid.request(session, [(32, 32, 1)], None, 'interactive', {})
        request.validate()
        self.assertTrue(request.valid[0, 0])
        self.assertEqual(request.image[0, 0], 1)
        with self.assertRaises(ValueError):
            grid.request(session, [(31, 31, 1)], None, 'interactive', {})

    def test_manual_canvas_can_exceed_sam_budget_without_allowing_a_request(self):
        session = tile(8, 3, 2049, dtype=np.uint8)
        grid = SamGrid(session, for_display=True)
        self.assertEqual(grid.image.shape, (2049, 2049))
        self.assertEqual(grid.valid.sum(), 24)
        with self.assertRaises(ValueError):
            grid.request(session, [(1, 1, 1)], None, 'interactive', {})
        with self.assertRaises(ValueError):
            model_side(tile(side=4097), for_display=True)

    def test_large_native_crop_uses_only_the_bounded_square_for_sam(self):
        session = tile(2049, 2048, 256, dtype=np.uint8)
        self.assertGreater(session.image.size, ANNOTATION_DEFAULTS['max_sam_pixels'])
        grid = SamGrid(session)
        request = grid.request(session, [(2047, 2048, 1)], None, 'interactive', {})
        request.validate()
        self.assertEqual(request.image.shape, (256, 256))
        self.assertEqual(request.points[0], (255, 255, 1))
        mask = np.zeros_like(request.valid)
        mask[-1, -1] = True
        result = grid.restore(SamResult.from_arrays('key', request, [mask], [.9], {}), session)
        self.assertEqual(result.masks[0].shape, session.image.shape)
        self.assertTrue(result.masks[0][-1, -1])
        self.assertFalse(result.masks[0][0, 0])

    def test_points_use_pixel_centres_and_xyxy_boxes_use_pixel_edges(self):
        session = tile()
        context = deepcopy(session.context)
        grid = SamGrid(session)
        self.assertEqual(grid.scale, .6)
        np.testing.assert_array_equal(grid.image, fixed_canvas(session.image, context['transform']))
        points = [(0, 0, 1), (3, 2, 0), (4, 2, 1)]
        request = grid.request(session, points, [1, 0, 5, 3], 'interactive', {})
        request.validate()
        np.testing.assert_array_equal(request.points, [[0, 0, 1], [2, 1, 0], [2, 1, 1]])
        np.testing.assert_allclose(request.box, [.6, 0., 3., 1.8])
        self.assertEqual(request.context['sam_input_grid'], 'model_tile_YX')
        self.assertEqual(session.context, context)
        self.assertEqual(points[1], (3, 2, 0))
        for bad_points, box in (([(0, 3, 0)], None), ([(-1, 1, 1)], None), ([], [0, 0, 5, 4])):
            with self.assertRaises(ValueError):
                grid.request(session, bad_points, box, 'interactive', {})

    def test_key_distinguishes_native_context_and_ignore_even_on_same_input_array(self):
        model = {'backend': 'micro_sam'}
        session = AnnotationSession(np.zeros((2, 2), np.uint8), context=tile(2, 2, 1).context)
        grid = SamGrid(session)
        first = grid.request(session, [], None, 'amg', {})
        session.ignore[0, 0] = True
        second = grid.request(session, [], None, 'amg', {})
        np.testing.assert_array_equal(first.image, second.image)
        np.testing.assert_array_equal(first.valid, second.valid)
        self.assertNotEqual(first.keys(model), second.keys(model))
        with self.assertRaises(ValueError):
            grid.request(session, [(0, 0, 1)], None, 'interactive', {})
        session.ignore[:] = True
        self.assertFalse(grid.request(session, [], None, 'amg', {}).valid.any())
        same_size = tile(3, 3, 3)
        native = SamRequest(same_size.image, same_size.valid, same_size.context, mode='amg')
        self.assertNotEqual(native.keys(model), SamGrid(same_size).request(same_size, [], None, 'amg', {}).keys(model))
        with self.assertRaises(ValueError):
            grid.request(same_size, [], None, 'amg', {})

    def test_restore_projects_p0_before_exact_native_clipping_and_keeps_attempt_identity(self):
        valid = np.ones((3, 5), bool)
        valid[0, 2] = False
        session = tile(valid=valid)
        session.ignore[2, 3] = True
        domain = session.valid & ~session.ignore
        grid = SamGrid(session)
        request = grid.request(session, [(4, 2, 1)], None, 'interactive', {})
        model_mask = np.array([[0, 1, 0], [1, 0, 1], [1, 1, 1]], bool)
        result = SamResult.from_arrays('model-key', request, [model_mask], [.7],
                                       dict(points=request.points, box=request.box))
        attempt = dict(request_id='test', request_key=result.key, mode='interactive')
        session.record_attempt({}, **attempt, status='started')
        session.ignore[:] = False  # The worker finished after a brush change.
        restored = grid.restore(result, session)
        expected = np.array([[0, 0, 1, 0, 0], [0, 0, 1, 0, 0], [1, 1, 0, 1, 1]], bool)
        np.testing.assert_array_equal(restored.raw_masks[0], expected)
        np.testing.assert_array_equal(restored.masks[0], expected & domain)
        self.assertEqual(restored.key, result.key)
        self.assertEqual(restored.provenance['clipped_invalid_pixels'], 2)
        self.assertEqual(restored.provenance['mask_grid'], 'native_region_YX')
        self.assertEqual(restored.provenance['sam_input_grid'], 'model_tile_YX')
        self.assertNotIn('points', restored.provenance)
        self.assertEqual(restored.provenance['model_points'], request.points)
        self.assertIn('points', result.provenance)
        session.set_proposals(restored.masks, restored.provenance, **attempt,
                              scores=restored.scores, raw_masks=restored.raw_masks, present=False)
        self.assertFalse(session.pending_proposals)

    def test_restore_handles_visible_only_and_limits_native_allocations(self):
        session = tile()
        grid = SamGrid(session)
        masks = [np.ones((3, 3), bool) for _ in range(3)]
        result = SamResult('k', masks, [.8, .6, .5], dict(omitted_proposals=2, clipped_invalid_pixels=3))
        limits = dict(ANNOTATION_DEFAULTS, max_proposal_pixels=2*session.image.size)
        with patch('src.desktop.sam_grid.ANNOTATION_DEFAULTS', limits):
            restored = grid.restore(result, session)
        self.assertIsNone(restored.raw_masks)
        self.assertEqual(restored.scores, [.8, .6])
        self.assertEqual(len(restored.masks), 2)
        self.assertEqual(restored.provenance['omitted_proposals'], 3)
        self.assertEqual(result.provenance['omitted_proposals'], 2)
        for mask in (np.zeros((3, 5), bool), np.ones((3, 3), np.uint8)):
            with self.assertRaises(ValueError):
                grid.restore(SamResult('k', [mask], [.5], {}), session)
