"""Analytical masks for graph topology and the proposed (unconfirmed) axis."""
import json
import math
import unittest

import numpy as np

from src.fiber_axis import MAX_AXIS_POINTS, MAX_MASK_PIXELS, MAX_SKELETON_PIXELS, fiber_graph
from src.fiber_sections import validate_axis


def strip(length, width, angle):
    half = math.ceil((length + width) / 2) + 2
    y, x = np.mgrid[-half:half+1, -half:half+1]
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return (np.abs(x*c + y*s) <= length/2 + 1e-10) & (np.abs(y*c - x*s) <= width/2 + 1e-10)


def arc(radius, width, start, sweep=110):
    half = math.ceil(radius + width/2) + 2
    y, x = np.mgrid[-half:half+1, -half:half+1]
    angle = (np.degrees(np.arctan2(y, x)) - (start + sweep/2) + 180) % 360 - 180
    return (np.abs(np.hypot(x, y) - radius) <= width/2) & (np.abs(angle) <= sweep/2 + 1e-10)


def path_length(points, sx=1., sy=1.):
    return math.fsum(math.hypot((u-x)*sx, (v-y)*sy)
                     for (x, y), (u, v) in zip(points, points[1:]))


class GraphTests(unittest.TestCase):
    def check_graph(self, mask):
        mask.setflags(write=False)
        graph = fiber_graph(mask, pixel_size_xy_um=(.2, .7))
        json.dumps(graph, allow_nan=False)
        self.assertEqual(graph, fiber_graph(mask, pixel_size_xy_um=(.2, .7)))
        nodes = {n['id']: n for n in graph['nodes']}
        branches = graph['branches']
        self.assertEqual(sum(n['degree'] for n in nodes.values()), 2 * len(branches))
        self.assertEqual(graph['cycles'], len(branches) - len(nodes) + graph['components'])
        self.assertEqual(graph['cycles'], graph['holes'])
        self.assertEqual(graph['components'], graph['skeleton_components'])
        support = {tuple(p) for n in nodes.values() for p in n['pixels']}
        for branch in branches:
            path = branch['points']
            self.assertIn(path[0], nodes[branch['start']]['pixels'])
            self.assertIn(path[-1], nodes[branch['end']]['pixels'])
            for (x, y), (u, v) in zip(path, path[1:]):
                self.assertEqual(max(abs(u-x), abs(v-y)), 1)
            self.assertAlmostEqual(branch['length_px'], path_length(path))
            self.assertAlmostEqual(branch['length_um'], path_length(path, .2, .7))
            support.update(tuple(p) for p in path)
        self.assertEqual(len(support), graph['skeleton_pixels'])
        self.assertTrue(all(mask[y, x] for x, y in support))
        if graph['reason']:
            self.assertFalse(graph['axis'])
        else:
            validate_axis(mask, graph['axis'])
        return graph

    def test_one_pixel_plus_has_one_junction_and_four_arms(self):
        for n in (3, 9, 17):
            mask = np.zeros((n, n), bool)
            mask[:, n//2] = mask[n//2, :] = True
            g = self.check_graph(mask)
            self.assertEqual((g['endpoints'], g['junctions'], g['reason']), (4, 1, 'junction'))
            self.assertEqual([b['length_px'] for b in g['branches']], [n//2] * 4)
            self.assertEqual(g['skeleton_pixels'], int(mask.sum()))

    def test_odd_and_even_diagonal_crossings_no_artificial_cycle(self):
        for n in (5, 6, 11, 12):
            eye = np.eye(n, dtype=bool)
            g = self.check_graph(eye | eye[:, ::-1])
            self.assertEqual((g['junctions'], g['cycles'], g['endpoints']), (1, 0, 4))
            self.assertEqual(g['reason'], 'junction')
            junction, = [node for node in g['nodes'] if node['kind'] == 'junction']
            self.assertEqual(len(junction['pixels']), 1 if n % 2 else 4)
            self.assertEqual((junction['x'], junction['y'], junction['degree']), ((n-1)/2, (n-1)/2, 4))

    def test_tilted_thick_crossings_never_propose_a_path(self):
        # One physical crossing can produce two nonadjacent graph nodes.
        # Do not silently bridge them or pick a preferred pair of arms.
        for angle in (0, 15, 25, 45, 60, 90, 120):
            for width in (1, 3, 7, 13, 19):
                mask = strip(71, width, angle) | strip(71, width, angle+90)
                graph = fiber_graph(mask)
                self.assertEqual((graph['reason'], graph['endpoints']), ('junction', 4))
                self.assertGreaterEqual(graph['junctions'], 1)
                self.assertFalse(graph['axis'])

    def test_right_angle_retains_two_steps_without_diagonal_shortcut(self):
        mask = np.zeros((5, 6), bool)
        mask[0, :] = mask[:, -1] = True
        g = self.check_graph(mask)
        self.assertEqual((g['reason'], g['cycles'], g['junctions']), ('', 0, 0))
        self.assertEqual(g['branches'][0]['length_px'], 9)
        self.assertAlmostEqual(g['branches'][0]['length_um'], 5*.2 + 4*.7)

    def test_pure_loop_has_a_single_anchor_and_a_closed_branch(self):
        mask = np.zeros((9, 13), bool)
        mask[[0, -1], :] = mask[:, [0, -1]] = True
        g = self.check_graph(mask)
        self.assertEqual((g['reason'], g['cycles'], g['junctions'], g['endpoints']), ('cycle', 1, 0, 0))
        self.assertEqual(g['nodes'][0]['kind'], 'cycle')
        branch, = g['branches']
        self.assertEqual(branch['points'][0], branch['points'][-1])
        self.assertEqual((branch['start'], branch['end'], branch['length_px']), (1, 1, 40))
        self.assertEqual(g['skeleton_pixels'], int(mask.sum()))

    def test_two_loops_have_parallel_branches_not_one_selected_path(self):
        mask = np.zeros((11, 13), bool)
        mask[[0, 5, -1], :] = mask[:, [0, -1]] = True
        g = self.check_graph(mask)
        self.assertEqual((g['cycles'], g['junctions'], len(g['branches'])), (2, 2, 3))
        self.assertFalse(g['axis'])

    def test_isolate_gap_and_mixed_thickness_components(self):
        g = self.check_graph(np.ones((1, 1), bool))
        self.assertEqual((g['reason'], g['isolated'], g['nodes'][0]['degree']), ('isolated', 1, 0))
        mask = np.ones((1, 9), bool)
        mask[0, 4] = False
        g = self.check_graph(mask)
        self.assertEqual((g['components'], g['reason'], len(g['branches'])), (2, 'disconnected', 2))
        mask = np.zeros((12, 32), bool)
        mask[1, :3] = mask[:3, 1] = mask[7:11, 2:26] = mask[4, 30] = True
        g = self.check_graph(mask)
        self.assertEqual((g['components'], g['junctions'], g['isolated'], g['endpoints']), (3, 1, 1, 6))

    def test_compact_solid_and_thick_ring_block_the_axis(self):
        g = self.check_graph(np.ones((17, 17), bool))
        self.assertIn(g['reason'], ('ambiguous', 'isolated'))
        g = self.check_graph(arc(23, 7, 0, 360))
        self.assertEqual((g['cycles'], g['reason']), (1, 'cycle'))

    def test_invalid_inputs_scales_and_work_limits(self):
        for mask in (None, np.empty(0, bool), np.zeros((4, 4), bool), np.ones((1, 1), np.uint8),
                     np.ones((1, MAX_MASK_PIXELS+1), bool), np.ones((1, MAX_SKELETON_PIXELS+1), bool),
                     np.ones((900, 900), bool)):
            with self.assertRaises(ValueError):
                fiber_graph(mask)
        for scale in ((1, np.nan), (0, 1), (-1, 3), (True, 1), (1,), (1, 1, 1), (1e308, 1e308)):
            with self.assertRaises(ValueError):
                fiber_graph(np.eye(8, dtype=bool), pixel_size_xy_um=scale)
        g = fiber_graph(np.ones((1, MAX_AXIS_POINTS+1), bool))
        self.assertEqual(g['reason'], 'axis_limit')
        self.assertFalse(g['axis'])
        self.assertIsNone(g['branches'][0]['length_um'])
        self.assertEqual(g['branches'][0]['length_px'], MAX_AXIS_POINTS)


class AxisProposalTests(unittest.TestCase):
    def check_axis(self, mask):
        graph = fiber_graph(mask)
        self.assertEqual(graph['reason'], '')
        self.assertEqual((graph['endpoints'], graph['junctions'], graph['cycles']), (2, 0, 0))
        validate_axis(mask, graph['axis'])
        return graph['axis']

    def test_axis_aligned_strips_reach_last_centres_including_even_width(self):
        for width in (1, 2, 3, 6, 7, 12):
            for vertical in (False, True):
                mask = np.ones((width, 71), bool)
                axis = self.check_axis(mask.T if vertical else mask)
                middle = (width - 1) / 2
                expected = [[middle, 0], [middle, 70]] if vertical else [[0, middle], [70, middle]]
                np.testing.assert_allclose(axis, expected, atol=1e-6)

    def test_straight_bars_at_multiple_angles_and_resolutions(self):
        # The continuous reference is between the nominal ends. A digital
        # terminal-cell centre can fall short by about one pixel at each end.
        for length in (48, 96, 192):
            for width in (3, 7):
                for angle in (0, 15, 30, 45, 75, 90, 135):
                    with self.subTest(length=length, width=width, angle=angle):
                        axis = self.check_axis(strip(length, width, angle))
                        self.assertAlmostEqual(path_length(axis), length, delta=2.)

    def test_circular_arcs_at_multiple_angles_and_resolutions(self):
        for r in (24, 48, 96):
            expected = r * math.radians(110)
            for width in (1, 3, 7):
                for angle in (0, 15, 30, 60):
                    with self.subTest(radius=r, width=width, angle=angle):
                        mask = arc(r, width, angle)
                        axis = self.check_axis(mask)
                        self.assertGreater(path_length(axis), math.dist(axis[0], axis[-1]))
                        self.assertAlmostEqual(path_length(axis), expected, delta=2.)

    def test_digital_arc_preserves_original_graph_and_avoids_corner_cutting(self):
        mask = arc(45, 1, 15)
        g = fiber_graph(mask)
        self.assertEqual(g['skeleton_pixels'], int(mask.sum()))
        self.assertEqual(g['axis_method'], 'diagonal_contacts')
        self.assertGreater(g['branches'][0]['length_px'], path_length(g['axis']))
        validate_axis(mask, g['axis'])
        g['axis'][0][0] = -1
        self.assertGreaterEqual(g['branches'][0]['points'][0][0], 0)

    def test_thin_arc_turning_point_stays_in_the_outermost_pixel_run(self):
        mask = arc(124, 1, 119, 129)
        points = self.check_axis(mask)
        # With both contacts along the same side, a vertical chord on the
        # column edge would miss the occupied run at the left extremum.
        self.assertAlmostEqual(min(x for x, y in points), np.where(mask)[1].min())
        self.assertAlmostEqual(path_length(points), 124 * math.radians(129), delta=2.)
