"""Portable recipe v1 on temporary registered synthetic images."""
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import tifffile

from src import image_io
from src.app_settings import PipelineCancelled
from src.desktop import recipe_batch as batch
from src.desktop.project import Project
from src.desktop.recipe_format import Recipe, read_recipe, write_json_export
from src.desktop.service import add_sources


class RecipeFormatTests(unittest.TestCase):
    def test_roundtrip_and_rejection_before_writes(self):
        recipe = Recipe(dict(method='manual', background='rolling_ball', radius=2,
                             filter='outliers', morphology='close', min_area=3),
                        1, 2, (10, 20, 30, 45), False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'recording.json'
            write_json_export(path, recipe.document())
            self.assertEqual(read_recipe(path), recipe)
            with self.assertRaises(ValueError):
                write_json_export(path, {})
            template = recipe.document()
            self.assertEqual(template['units']['low'], 'DN')
            self.assertEqual(template['units']['min_area'], 'px2')
            for change in (
                lambda x: x.update(version=999),
                lambda x: x.update(classic_version=999),
                lambda x: x['actions'].insert(1, {'action': 'macro'}),
                lambda x: x['actions'][0].update(path='not a source'),
                lambda x: x['actions'][0].update(channel=True),
                lambda x: x['actions'][0].update(bbox=[2, 0, 1, 1]),
                lambda x: x['actions'][1]['params'].update(radius=2.5),
                lambda x: x['actions'].reverse(),
                lambda x: x['units'].update(low='px'),
            ):
                data = recipe.document()
                change(data)
                path.write_text(json.dumps(data), encoding='utf8')
                with self.assertRaisesRegex(ValueError, 'recipe_invalid'):
                    read_recipe(path)
            path.write_bytes(b'{"version":1,"version":1}')
            with self.assertRaisesRegex(ValueError, 'recipe_invalid'):
                read_recipe(path)
            self.assertEqual(list(Path(tmp).iterdir()), [path])


class RecipeFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / 'exports'
        self.out.mkdir()
        self.project = Project.create(self.root / 'demo' / 'project.json')
        self.image = image = np.zeros((2, 16, 32), np.uint16)
        image[0] = 5000
        image[1, 4:6, 5:7] = [[256, 511], [512, 65535]]
        image[1, 8:10, 9:12] = 1029
        inputs = []
        for i, xy in enumerate(((.4, .5), (.2, .2), None)):
            path = self.root / f'phantom{i}.ome.tif'
            metadata = dict(axes='CYX')
            if xy:
                metadata.update(PhysicalSizeX=xy[0], PhysicalSizeY=xy[1])
            tifffile.imwrite(path, image, photometric='minisblack', metadata=metadata)
            inputs.append(path)
        missing_channel = self.root / 'gray.tif'
        tifffile.imwrite(missing_channel, image[0])
        add_sources(self.project, [*inputs, missing_channel])
        self.recipe = Recipe(dict(method='manual', low=200), channel=1, bounds=(4, 3, 15, 12))
        self.original = Path(self.project.path).read_bytes()

    def _check(self, recipe=None):
        return batch.preflight(self.project, recipe or self.recipe)

    def _prepare(self, plan, index=0):
        return batch.prepare(self.project, plan, plan.sources[index], self.out)


class RecipeBatchTests(RecipeFixture):
    def test_preflight_checks_full_decode_limit_before_reading_a_small_region(self):
        rgb = self.root / 'rgb.png'
        gray = self.root / 'gray16.png'
        compressed = self.root / 'compressed.tif'
        Image.fromarray(np.zeros((16, 32, 3), dtype=np.uint8)).save(rgb)
        Image.fromarray(self.image[1]).save(gray)
        tifffile.imwrite(compressed, self.image, photometric='minisblack',
                         metadata={'axes': 'CYX'}, compression='deflate')
        add_sources(self.project, [rgb, gray, compressed])
        # 1024 bytes fit exactly for gray16. RGB and the TIFF series need more.
        recipe = Recipe(bounds=(2, 2, 3, 3))
        with patch.object(image_io, 'REGION_DECODE_BYTES', 1024):
            with patch.object(image_io, '_read_still', side_effect=AssertionError), patch.object(
                    tifffile.TiffPageSeries, 'asarray', side_effect=AssertionError):
                plan = self._check(recipe)
            self.assertEqual([s.error for s in plan.sources[-3:]], ['recipe_decode', '', 'recipe_decode'])
            self.assertEqual(plan.sources[0].error, '')  # Uncompressed TIFF can be mapped.
            self.assertEqual(self._prepare(plan, 0).pixels.shape, (1, 1))
            self.assertEqual(self._prepare(plan, -2).pixels.shape, (1, 1))
        self.assertEqual(list(self.out.iterdir()), [])

    def test_individual_xy_scales_original_low_bits_and_exact_review(self):
        plan = self._check()
        self.assertEqual([s.error for s in plan.sources], ['', '', '', 'recipe_channel'])
        self.assertEqual(list(self.out.iterdir()), [])
        for index, area in enumerate((.8, .16, None)):
            draft = self._prepare(plan, index)
            self.assertEqual(len(draft.slices), 2)
            with self.assertRaisesRegex(ValueError, 'recipe_review'):
                batch.publish(self.project, draft)
            with self.assertRaisesRegex(ValueError, 'recipe_review'):
                batch.publish(self.project, draft, [1, 1])
            result = batch.publish(self.project, draft, [1])
            manifest = json.loads((result / 'manifest.json').read_bytes())
            self.assertEqual(manifest['kept_ids'], [1])
            self.assertEqual(manifest['roi_origin_xy'], [4, 3])
            self.assertEqual(manifest['identity']['recipe'], self.recipe.document())
            for filename, digest in manifest['files'].items():
                self.assertEqual(digest, hashlib.sha256((result / filename).read_bytes()).hexdigest())
            ids = tifffile.imread(result / 'instances.tif')
            self.assertEqual(ids.dtype, np.uint32)
            np.testing.assert_array_equal(ids, np.where(draft.labels == 1, 1, 0))
            with (result / 'measurements.csv').open(encoding='utf-8-sig', newline='') as file:
                row, = csv.DictReader(file)
            self.assertEqual(row['result_id'], manifest['result_id'])
            self.assertEqual((row['instance_id'], row['intensity_sum']), ('1', '66814'))
            self.assertEqual((row['bbox_x'], row['bbox_y']), ('5', '4'))
            self.assertEqual(float(row['centroid_y']), 4.5)
            self.assertEqual(row['area_px2'], '4')
            if area is None:
                self.assertEqual(row['area_um2'], '')
            else:
                self.assertAlmostEqual(float(row['area_um2']), area)
            self.assertEqual(self._prepare(plan, index), result)
        self.assertEqual(len(list(self.out.iterdir())), 3)
        self.assertEqual(Path(self.project.path).read_bytes(), self.original)

    def test_resume_only_verified_complete_results(self):
        plan = self._check()
        result = batch.publish(self.project, self._prepare(plan), [2])
        self.assertEqual(read_recipe(result / 'manifest.json'), self.recipe)
        second = self._prepare(plan, 1)
        with self.assertRaises(PipelineCancelled):
            batch.publish(self.project, second, [1], cancelled=lambda: any(self.out.glob('*/result/instances.tif')))
        self.assertEqual(list(self.out.iterdir()), [result])
        self.assertEqual(self._prepare(self._check()), result)
        other = Recipe(dict(method='manual', low=250), channel=1, bounds=self.recipe.bounds)
        self.assertIsInstance(self._prepare(self._check(other)), batch.Draft)
        with patch.object(batch, 'runtime_provenance', return_value={'code_sha256': 'other'}):
            self.assertIsInstance(self._prepare(self._check()), batch.Draft)
        (result / 'measurements.csv').write_bytes(b'changed')
        renewed = batch.publish(self.project, self._prepare(plan), [1])
        self.assertNotEqual(renewed, result)
        self.assertEqual((result / 'measurements.csv').read_bytes(), b'changed')
        self.assertEqual(self._prepare(plan), renewed)
        manifest = renewed / 'manifest.json'
        data = json.loads(manifest.read_bytes())
        data['identity']['recipe']['actions'][0]['channel'] = 0
        manifest.write_text(json.dumps(data), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'recipe_invalid'):
            read_recipe(manifest)
        self.assertIsInstance(self._prepare(plan), batch.Draft)

    def test_stale_source_and_guarded_destinations(self):
        plan = self._check()
        source = plan.sources[0]
        with self.assertRaises(ValueError):
            batch.prepare(self.project, plan, source, Path(self.project.workspace) / 'sources')
        draft = self._prepare(plan)
        path = Path(self.project.sources[0]['path'])
        with path.open('ab') as stream:
            stream.write(b'X')
        with self.assertRaisesRegex(ValueError, 'recipe_changed'):
            batch.publish(self.project, draft, [1])
        with self.assertRaisesRegex(ValueError, 'recipe_changed'):
            self._prepare(plan)
        self.assertEqual(self._check().sources[0].error, 'recipe_changed')
        self.assertEqual(list(self.out.iterdir()), [])

    def test_plane_bounds_cancellation_and_zero_matches(self):
        self.assertEqual(self._check(Recipe(plane=2)).sources[0].error, 'recipe_plane')
        self.assertEqual(self._check(Recipe(bounds=(0, 0, 40, 10))).sources[0].error, 'recipe_bounds')
        with self.assertRaises(PipelineCancelled):
            batch.preflight(self.project, self.recipe, cancelled=lambda: True)
        plan = self._check(Recipe(review=False))
        result = batch.publish(self.project, self._prepare(plan))
        self.assertFalse(tifffile.imread(result / 'instances.tif').any())
        self.assertEqual(len((result / 'measurements.csv').read_text(encoding='utf-8-sig').splitlines()), 1)
        self.assertEqual(json.loads((result / 'manifest.json').read_bytes())['kept_ids'], [])
