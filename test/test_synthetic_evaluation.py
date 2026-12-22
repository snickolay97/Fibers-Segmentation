"""Controlled examples for the native full-instance crossing benchmark."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.synthetic_evaluation import _arms, binary_mask, evaluate_crossings
from tools.evaluate_fiber_crossings import evaluate_generation, evaluate_tile, main, self_check


class CrossingEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.a = np.zeros((81, 81), bool)
        self.a[39:42, 10:71] = True
        self.b = self.a.T.copy()
        self.refs = [self.a, self.b]

    def test_analytical_fixture_preserves_foreground_but_loses_continuity(self):
        scores = self_check()
        self.assertTrue(scores['fixture_only'])
        self.assertEqual(scores['full']['crossing_recall'], 1.)
        self.assertEqual(scores['merged']['missed'], 1)
        visible = scores['visible']
        self.assertEqual(visible['pairs'][0]['reason'], 'disconnected')
        self.assertEqual(visible['foreground_iou'], 1.)
        self.assertAlmostEqual(visible['objects'][1]['dice'], 960 / 985)
        json.dumps(scores, allow_nan=False)

    def test_diagonal_tips_on_closed_pixel_corners_keep_their_arms(self):
        y, x = np.mgrid[-40:41, -40:41]
        a = (abs(x+y) <= 21) & (abs(x-y) <= 1)
        b = np.flipud(a).copy()
        # The axis tip (50.5, 50.5) touches three foreground squares.
        # Rounding both coordinates up selects the only background square.
        self.assertFalse(a[51, 51])
        self.assertEqual(evaluate_crossings([a, b], [b, a])['correct_pairs'], 1)

    def test_arm_tip_considers_all_and_only_touching_pixel_squares(self):
        shared = self.a & self.b
        tips = np.array([[9.5, 40.], [70.5, 40.]])
        self.assertIsNotNone(_arms(self.a, shared, tips))
        tips[0, 0] -= 1e-6
        self.assertIsNone(_arms(self.a, shared, tips))
        # An arm and a shared pixel meet at x=41.5. Rounding onto the arm
        # alone would incorrectly admit this reference as unambiguous.
        self.assertIsNone(_arms(self.a, shared, np.array([[10., 40.], [41.5, 40.]])))

    def test_assignment_independent_of_mask_order_and_duplicate_predictions(self):
        ref = np.stack(self.refs)
        ref.setflags(write=False)
        report = evaluate_crossings(ref, ref[::-1])
        self.assertEqual([r['prediction'] for r in report['objects']], [2, 1])
        self.assertTrue(all(r['endpoint_error_px'] == 0 for r in report['objects']))
        self.assertEqual(report['mean_reference_iou'], 1.)
        report = evaluate_crossings(self.refs, [self.a, self.b, self.a])
        self.assertEqual(report['matched'], 2)
        self.assertEqual(report['false_positives'], 1)
        self.assertEqual(report['one_to_many'], 1)
        self.assertEqual(report['crossing_recall'], 1.)

    def test_shortened_fiber_fails_distinct_endpoint_test_even_with_high_iou(self):
        short = self.a.copy()
        short[:, :15] = False
        report = evaluate_crossings(self.refs, [self.b, short])
        self.assertGreater(report['mean_reference_iou'], .95)
        self.assertEqual(report['pairs'][0]['reason'], 'wrong_endpoints')
        self.assertEqual(report['objects'][0]['length_error_px'], -5.)
        self.assertEqual(report['objects'][0]['endpoint_error_px'], 5.)
        self.assertEqual(report['crossing_recall'], 0.)

    def test_reconnecting_wrong_arms_is_not_a_success(self):
        # Two right-angle paths have exactly the same foreground and joint.
        y, x = np.indices(self.a.shape)
        left_up = (self.a & (x <= 41)) | (self.b & (y <= 41))
        right_down = (self.a & (x >= 39)) | (self.b & (y >= 39))
        report = evaluate_crossings(self.refs, [left_up, right_down])
        self.assertEqual(report['foreground_dice'], 1.)
        self.assertEqual(report['crossing_recall'], 0.)

    def test_no_predictions_and_ambiguous_crossing_denominators(self):
        report = evaluate_crossings(self.refs, [])
        self.assertEqual(report['missed'], 2)
        self.assertEqual(report['eligible_pairs'], 1)
        self.assertEqual(report['crossing_recall'], 0.)
        self.assertEqual(report['mean_reference_iou'], 0.)
        for refs in ([self.a], [self.a, self.a], self.refs + [np.eye(81, dtype=bool)]):
            report = evaluate_crossings(refs, refs)
            self.assertIsNone(report['crossing_recall'])
            self.assertTrue(all(p['correct'] is None for p in report['pairs']))
        b = self.b.copy()
        b[:40] = False
        self.assertEqual(evaluate_crossings([self.a, b], [])['pairs'][0]['reason'], 'ambiguous_arms')

    def test_unknown_pixels_excluded_and_partial_axes_do_not_enter_denominator(self):
        known = np.ones_like(self.a)
        known[:, :16] = False
        report = evaluate_crossings(self.refs, [self.a & known, self.b, ~known], known=known)
        self.assertEqual(report['foreground_iou'], 1.)
        self.assertEqual(report['ignored_predictions'], 1)
        self.assertEqual(report['pairs'][0]['reason'], 'partial_reference')
        self.assertEqual(report['excluded_pairs'], 1)
        self.assertIsNone(report['crossing_recall'])
        report = evaluate_crossings(self.refs, self.refs, known=~(self.a & self.b))
        self.assertEqual(report['pairs'][0]['reason'], 'unknown_contact')
        self.assertEqual(report['eligible_pairs'], 0)
        self.assertEqual(report['foreground_iou'], 1.)
        with self.assertRaises(ValueError):
            evaluate_crossings(self.refs, [], known=np.zeros_like(known))

    def test_invalid_instances_are_rejected(self):
        np.testing.assert_array_equal(binary_mask(self.a.astype(np.uint8) * 255), self.a)
        for invalid in (self.a.astype(float), np.stack(self.refs), np.zeros((1, 2), bool),
                        self.a.astype(np.uint8) + self.b, np.array([], bool)):
            with self.assertRaises(ValueError):
                evaluate_crossings(self.refs, [invalid])

    def test_paired_cli_and_reference_integrity(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            ref, baseline = root/'Tile_001', root/'merged'
            (ref/'masks').mkdir(parents=True)
            baseline.mkdir()
            files = {}
            for name, array in [('masks/0001.tif', self.a), ('masks/0002.tif', self.b),
                                ('valid.tif', np.ones_like(self.a)), ('unknown.tif', np.zeros_like(self.a))]:
                tifffile.imwrite(ref/name, array.astype(np.uint8))
                files[name] = sha256((ref/name).read_bytes()).hexdigest()
            recipe = dict(format='solodata-synthetic-tile-v1', files=files)
            (ref/'recipe.json').write_text(json.dumps(recipe), encoding='utf8')
            tifffile.imwrite(baseline/'merged.tif', self.a | self.b)
            output = StringIO()
            with redirect_stdout(output):
                main(['--reference', str(ref), '--predictions', str(ref), '--baseline', str(baseline)])
            result = json.loads(output.getvalue())
            self.assertEqual(result['reference_kind'], 'synthetic')
            self.assertEqual(result['candidate_minus_baseline']['crossing_recall'], 1.)
            self.assertEqual(result['candidate_minus_baseline']['foreground_iou'], 0.)
            self.assertNotIn(str(root), output.getvalue())
            tifffile.imwrite(ref/'unknown.tif', self.a)
            with self.assertRaisesRegex(ValueError, 'recipe'):
                evaluate_tile(ref, ref, complete_reference=True)
            tifffile.imwrite(ref/'masks'/'0003.tif', self.a)
            with self.assertRaisesRegex(ValueError, 'inventory'):
                evaluate_tile(ref, ref)

    def test_external_tiff_coverage_and_multiple_pages(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            folder = root/'masks'
            folder.mkdir()
            tifffile.imwrite(folder/'a.tif', self.a)
            tifffile.imwrite(folder/'b.tif', self.b)
            with self.assertRaisesRegex(ValueError, 'coverage|unknown'):
                evaluate_tile(root, folder)
            result = evaluate_tile(root, folder, complete_reference=True)
            self.assertEqual(result['candidate']['correct_pairs'], 1)
            tifffile.imwrite(root/'valid.tif', np.ones_like(self.a))
            with self.assertRaisesRegex(ValueError, 'unknown'):
                evaluate_tile(root, folder, complete_reference=True)
            tifffile.imwrite(root/'unknown.tif', np.zeros_like(self.a))
            tifffile.imwrite(root/'ignore.tif', self.b & self.a)
            excluded = evaluate_tile(root, folder)['candidate']
            self.assertEqual(excluded['known_pixels'], self.a.size - 9)
            self.assertEqual(excluded['excluded_pairs'], 1)
            tifffile.imwrite(folder/'stack.tif', np.stack(self.refs))
            with self.assertRaisesRegex(ValueError, 'YX'):
                evaluate_tile(root, folder)

    def _generation(self):
        from src.desktop.project import Project
        from src.desktop.synthetic_generation import add_layer, blank_scene, generate_batch
        temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        scene = blank_scene(81, 81)
        for i, mask in enumerate(self.refs):
            item = dict(id=str(i), name='fixture', class_id=1, pixel_source='original', mask=mask,
                        metadata=dict(pixel_source='original'), image=mask.astype(np.uint8)*180, background=0)
            scene['layers'].append(dict(add_layer(scene, item), locked=True))
        batch = generate_batch(Project.create(root/'project.json'), scene, count=2)
        return batch, root/'predictions'

    def test_generation_paired_summary_empty_predictions_and_explicit_manifest(self):
        batch, pred = self._generation()
        masks = pred/'Tile_001'/'masks'
        masks.mkdir(parents=True)
        (pred/'Tile_002').mkdir()
        tifffile.imwrite(masks/'prediction.tif', self.a | self.b)
        checksum = sha256((batch/'manifest.json').read_bytes()).hexdigest()
        output = StringIO()
        with redirect_stdout(output):
            main(['--reference', str(batch), '--predictions', str(batch), '--baseline', str(pred),
                  '--manifest-sha256', checksum])
        result = json.loads(output.getvalue())
        self.assertTrue(result['descriptive_only'])
        self.assertEqual(result['manifest_sha256'], checksum)
        self.assertEqual(result['candidate']['eligible_pairs'], 2)
        self.assertEqual(result['candidate']['correct_pairs'], 2)
        self.assertEqual(result['candidate']['mean_absolute_length_error_px'], 0.)
        self.assertEqual(result['baseline']['merged_predictions'], 1)
        self.assertEqual(result['baseline']['missed'], 3)
        self.assertEqual(result['baseline']['crossing_failures'], {'missing_match': 2})
        self.assertEqual(result['candidate_minus_baseline']['crossing_recall'], 1.)
        self.assertEqual(result['improved_pairs'], 2)
        self.assertEqual(result['regressed_pairs'], 0)
        (pred/'Tile_002'/'wrong.png').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'TIFFs'):
            evaluate_generation(batch, pred)

    def test_generation_rejects_missing_results_wrong_names_and_changed_recipes(self):
        batch, pred = self._generation()
        (pred/'Tile_001'/'masks').mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'Missing'):
            evaluate_generation(batch, pred)
        (pred/'Tile_002'/'masks').mkdir(parents=True)
        self.assertEqual(evaluate_generation(batch, pred)['candidate']['missed'], 4)
        path = pred/'Tile_002'/'masks'/'prediction.tif'
        tifffile.imwrite(path, np.zeros_like(self.a))
        with self.assertRaisesRegex(ValueError, 'Empty prediction'):
            evaluate_generation(batch, pred)
        tifffile.imwrite(path, self.b)
        with self.assertRaisesRegex(ValueError, 'checksum'):
            evaluate_generation(batch, pred, manifest_sha256='0'*64)
        manifest = batch/'manifest.json'
        original = manifest.read_bytes()
        bad = json.loads(original)
        bad['samples'][0]['path'] = '../Tile_001'
        manifest.write_text(json.dumps(bad), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'name'):
            evaluate_generation(batch, pred)
        manifest.write_bytes(original)
        recipe = batch/'Tile_002'/'recipe.json'
        recipe.write_bytes(recipe.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'Tile_002.*checksum'):
            evaluate_generation(batch, pred)
