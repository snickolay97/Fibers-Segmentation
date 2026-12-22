"""Analytical controls for native-pixel synthetic fiber scenes."""
import json
import unittest

import numpy as np

from src.desktop.i18n import get_language, set_language
from src.fiber_sections import validate_axis
from src.synthetic_engine import place_crossing, render, restore_background


def bar(length=41, width=3, value=120, dtype=np.uint8):
    mask = np.zeros((width + 12, length + 4), bool)
    mask[6:6 + width, 2:2 + length] = True
    image = np.full(mask.shape, 250, dtype)
    image[mask] = value
    return dict(id='a', image=image, mask=mask, x=40., y=40., background=0, angle=0., gain=1.)


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self.bg = np.zeros((81, 81), np.uint8)

    def test_exact_crossing_preserves_individual_objects_and_visibility(self):
        a = bar()
        b = place_crossing(a, dict(a, id='b'), 90.)
        scene = render(self.bg, [a, b])
        first, second = scene['masks']
        horizontal = np.zeros_like(first)
        horizontal[39:42, 20:61] = True
        np.testing.assert_array_equal(first, horizontal)
        np.testing.assert_array_equal(second, horizontal.T)
        np.testing.assert_array_equal(scene['foreground'], first | second)
        np.testing.assert_array_equal(scene['visible'][0], first & ~second)
        np.testing.assert_array_equal(scene['visible'][1], second)
        np.testing.assert_array_equal(scene['image'], 120 * scene['overlaps'])
        self.assertEqual(scene['overlaps'].dtype, np.uint16)
        self.assertEqual(scene['quality'][0]['visible_px'], 114)
        cross, = scene['crossings']
        self.assertEqual(cross['area_px'], 9)
        self.assertEqual((cross['x'], cross['y']), (40., 40.))
        self.assertAlmostEqual(cross['angle_deg'], 90.)
        json.dumps([scene[key] for key in ('crossings', 'axes', 'quality')], allow_nan=False)

    def test_native_reconstruction_and_positive_angle_in_screen_coordinates(self):
        a = bar(length=20, width=4, dtype=np.uint16)
        a['image'][:] = np.arange(a['image'].size).reshape(a['image'].shape) + 40000
        a.update(x=39.5, y=41.5)
        bg = np.full_like(self.bg, 4000, dtype=np.uint16)
        for angle in (0, 90, 180, -90, 360):
            scene = render(bg, [dict(a, angle=angle)], mode='replace')
            expected = bg.copy()
            mask = np.rot90(a['mask'], angle // 90)
            h, w = mask.shape
            y, x = 42-h//2, 40-w//2
            expected[y:y+h, x:x+w][mask] = np.rot90(a['image'], angle // 90)[mask]
            np.testing.assert_array_equal(scene['image'], expected)
            self.assertEqual(scene['image'].dtype, np.uint16)
        self.assertTrue((bg == 4000).all())
        self.assertEqual(a['angle'], 0.)

    def test_thin_diagonal_area_texture_and_connectivity(self):
        a = bar(length=61, width=1)
        for angle in (13, 22.5, 45, 72, 130):
            scene = render(self.bg, [dict(a, angle=angle)])
            stats, = scene['quality']
            self.assertEqual(stats['area_px'], 61)
            self.assertEqual(stats['components'], 1)
            mask, = scene['masks']
            self.assertTrue((scene['image'][mask] == 120).all())
            self.assertFalse(scene['image'][~mask].any())

    def test_thin_strand_ties_at_half_pixel_centre_every_degree(self):
        # A 101 x 1 bar at 45 degrees would occupy only 71 cells with
        # nearest-neighbour centre sampling. Ties also occur near zero.
        bg = np.zeros((160, 160), np.uint8)
        a = dict(bar(101, 1), x=79.5, y=79.5, metadata=dict(axis_xy=[[2., 6.], [102., 6.]]))
        for angle in range(180):
            stats, = render(bg, [dict(a, angle=angle)])['quality']
            self.assertEqual((stats['area_px'], stats['components'], stats['holes']), (101, 1, 0))
            self.assertAlmostEqual(stats['axis_length_px'], 100.)

    def test_cardinal_half_cell_tie_preserves_whole_crop_without_dithering(self):
        a = dict(bar(), x=39.5, y=39.5)
        scene = render(self.bg, [a])
        mask, = scene['masks']
        self.assertEqual(scene['quality'][0]['grid_shift_xy'], [.5, .5])
        self.assertEqual(mask.sum(), 123)
        self.assertTrue(mask[39:42, 20:61].all())

    def test_transformed_axis_is_recorded_separately_from_raster_proposal(self):
        bg = np.zeros((171, 171), np.uint8)
        mask = np.zeros((15, 111), bool)
        mask[7, 5:106] = True
        a = dict(id='a', image=mask.astype(np.uint8)*120, mask=mask, background=0.,
                 x=85., y=85., metadata=dict(axis_xy=[[5., 7.], [105., 7.]]))
        for angle in range(180):
            result = render(bg, [dict(a, angle=angle)])
            path, = result['axes']
            quality, = result['quality']
            raster, = result['masks']
            self.assertEqual(quality['axis_kind'], 'transformed')
            self.assertEqual(len(path), 2)
            self.assertAlmostEqual(quality['axis_length_px'], 100.)
            if quality['raster_axis_valid']:
                validate_axis(raster, path)
                self.assertEqual(quality['raster_axis_xy'], [])
            else:
                with self.assertRaises(ValueError):
                    validate_axis(raster, path)
                validate_axis(raster, quality['raster_axis_xy'])

    def test_modes_and_gain(self):
        a = dict(bar(value=180), background=30., gain=1.)
        b = dict(a, gain=.5, alpha=.25)
        bg = self.bg + 40
        for mode, expected in [('add', 255), ('max', 190), ('replace', 105), ('alpha', 109)]:
            out = render(bg, [a, b], mode=mode)
            self.assertEqual(out['image'][40, 40], expected)
            self.assertEqual(out['overlaps'][40, 40], 2)
            self.assertFalse(out['visible'][0].any())
        self.assertTrue((render(bg, [], mode='max')['image'] == bg).all())

    def test_unmoved_original_preserves_dark_pixels_and_lower_layer(self):
        bg = np.arange(self.bg.size, dtype=np.uint16).reshape(self.bg.shape)
        a = dict(bar(dtype=np.uint16), original_pose=[40., 40.], angle=360., background=3500.)
        b = dict(bar(dtype=np.uint16, value=453), angle=90., background=320.)
        for mode in ('add', 'max', 'replace', 'alpha'):
            scene = render(bg, [a, b], mode=mode)
            first, second = scene['masks']
            self.assertTrue((scene['image'][first & ~second] == 120).all())
            self.assertEqual(scene['image'][40, 40],
                             {'add': 253, 'max': int(bg[40, 40]) + 133, 'replace': 453, 'alpha': 286}[mode])
            reverse = render(bg, [b, a], mode=mode)
            self.assertTrue((reverse['image'][first & ~second] == 120).all())
            if mode == 'add':
                np.testing.assert_array_equal(scene['image'], reverse['image'])
        for changes in (dict(gain=.5), dict(angle=90.), dict(x=42.)):
            image = render(bg, [dict(a, **changes)], mode='add')['image']
            self.assertNotEqual(image[40, 40], 120)
        with self.assertRaises(ValueError):
            render(bg, [dict(a, original_pose=[40.])])

    def test_multiple_contacts_hole_and_missing_axis_are_not_collapsed(self):
        ring = bar()
        ring['mask'][:] = False
        ring['mask'][1:-1, 10:-10] = True
        ring['mask'][4:-4, 13:-13] = False
        scene = render(self.bg, [ring, bar()])
        self.assertEqual(scene['quality'][0]['holes'], 1)
        self.assertEqual(scene['axes'][0], [])
        self.assertEqual(len(scene['crossings']), 2)
        for contact in scene['crossings']:
            self.assertIsNone(contact['angle_deg'])
            self.assertEqual(contact['area_px'], 9)
        with self.assertRaises(ValueError):
            place_crossing(ring, bar(), 60.)

    def test_three_fibers_and_saturation(self):
        a = bar()
        layers = [a, place_crossing(a, a, 60.), place_crossing(a, a, -60.)]
        scene = render(self.bg, layers)
        self.assertEqual(scene['overlaps'][40, 40], 3)
        self.assertEqual(scene['image'][40, 40], 255)
        np.testing.assert_array_equal(np.sum(scene['visible'], axis=0), scene['foreground'])
        np.testing.assert_array_equal(np.sum(scene['masks'], axis=0), scene['overlaps'])
        self.assertEqual(len(scene['crossings']), 3)
        for contact in scene['crossings']:
            self.assertAlmostEqual(contact['angle_deg'], 60.)
        self.assertEqual(sum(v[40, 40] for v in scene['visible']), 1)
        self.assertTrue(scene['visible'][-1][40, 40])

    def test_donor_padding_can_extend_past_field_but_not_material(self):
        a = dict(bar(), x=20.)
        scene = render(self.bg, [a])
        self.assertTrue(scene['masks'][0][40, 0])
        with self.assertRaises(ValueError):
            render(self.bg, [dict(a, x=19.9)])
        with self.assertRaises(ValueError):
            render(self.bg, [dict(a, metadata=dict(axis_xy=[[0, 0], [10, 1]]))])

    def test_crossing_uses_local_tangent_and_arc_fraction(self):
        a = bar()
        a['mask'][:] = False
        a['mask'][2:8, 10] = True
        a['mask'][7, 10:31] = True
        a['metadata'] = dict(axis_xy=[[10, 2], [10, 7], [30, 7]])
        b = bar(length=15)
        target = place_crossing(a, b, 90., first_fraction=.1)
        self.assertAlmostEqual(target['angle'], 0.)
        self.assertAlmostEqual(target['x'], 28.)
        self.assertAlmostEqual(target['y'], 37.5)
        self.assertEqual(b['x'], 40.)
        self.assertEqual(b['angle'], 0.)

    def test_guardrails(self):
        a = bar()
        valid = np.ones_like(self.bg, bool)
        valid[40, 20] = False
        with self.assertRaises(ValueError):
            render(self.bg, [a], valid=valid)
        for fields in (dict(angle=np.nan), dict(mask=a['mask'].astype(np.uint8)),
                       dict(gain=0), dict(x=-1), dict(y=80), dict(angle=float('inf')),
                       dict(image=a['image'].astype(np.uint16)), dict(mask=~np.ones_like(a['mask']))):
            with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                render(self.bg, [dict(a, **fields)])
        with self.assertRaises(ValueError):
            render(self.bg, [a]*65)
        with self.assertRaises(ValueError):
            render(np.broadcast_to(np.uint8(0), (1500, 1500)), [a]*57)
        with self.assertRaises(ValueError):
            place_crossing(a, a, 30., first_fraction=-.01)
        with self.assertRaises(ValueError):
            render(self.bg, [a], mode='invalid')
        self.assertFalse(self.bg.any())

    def test_localized_errors(self):
        self.addCleanup(set_language, get_language())
        messages = set()
        for language in ('en', 'ru', 'he'):
            set_language(language)
            with self.assertRaises(ValueError) as exc:
                render(self.bg, [dict(bar(), angle=45., x=1.)])
            messages.add(str(exc.exception))
        self.assertEqual(len(messages), 3)

    def test_restore_preserves_native_depth_and_ignores_invalid_and_protected(self):
        bg = np.full(self.bg.shape, 22345, np.uint16)
        known = np.ones_like(self.bg, bool)
        protected = ~known
        target = ~known
        target[11:14, 10:42] = True
        protected[10, 10:42] = True
        known[14:, :] = False
        bg[~known] = 0
        bg[target | protected] = 65535
        result = restore_background(bg, [target], valid=known, protected=protected)
        np.testing.assert_array_equal(result[~target], bg[~target])
        self.assertTrue((result[target] == 22345).all())
        self.assertTrue((bg[target] == 65535).all())
        with self.assertRaises(ValueError):
            restore_background(bg, [target], protected=target)
        with self.assertRaises(ValueError):
            restore_background(bg, [target], valid=~target)
        with self.assertRaises(ValueError):
            restore_background(bg, [np.ones_like(target)])
