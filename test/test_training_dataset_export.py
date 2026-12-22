import csv
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import tifffile

from tools.test_workspace import TemporaryWorkspace
from src.app_settings import PipelineCancelled, PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop.project import Project
from src.desktop.service import add_sources, tile_records
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_dataset_export import export_training_dataset
from src.desktop.training_editor import read_annotation_region


class TrainingDatasetExportTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryWorkspace()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.native = np.arange(32*80, dtype=np.uint16).reshape(32, 80) * 19
        tifffile.imwrite(self.root/'input.tif', self.native)
        self.project = Project.create(self.root/'study'/'project.json')
        self.source = add_sources(self.project, [self.root/'input.tif'])[0]
        self.target = self.root/'dataset'

    def region(self, box):
        target = dict(kind='source', id=self.source['id'])
        return AnnotationSession(*read_annotation_region(self.project, target, 0, 0, box))

    def confirm(self, session, mask, class_id):
        ident = session.create_object(mask=mask)
        session.set_class(class_id)
        session.confirm()
        return ident

    def ring(self, session):
        mask = np.zeros(session.image.shape, bool)
        mask[3:10, 2:12] = True
        mask[5:8, 5:9] = False
        return mask

    def test_native_targets_partial_unknown_and_current_revisions(self):
        whole = self.region([0, 0, 20, 20])
        shape = self.ring(whole)
        ident = self.confirm(whole, shape, 3)
        whole.save(self.project)
        whole.set_class(0)
        whole.confirm()
        whole.rename_object('Particle A')
        whole.set_complete(True)
        whole.save(self.project)
        partial = self.region([20, 0, 40, 20])
        self.confirm(partial, shape, 4)
        partial.save(self.project)
        overlap = self.region([12, 0, 32, 20])
        self.confirm(overlap, shape, 1)
        overlap.save(self.project)

        result = export_training_dataset(self.project, self.target, native=True)
        self.assertEqual([result[k] for k in ('regions','objects','coco_images','coco_objects','skipped')],
                         [3, 3, 1, 1, 0])
        doc = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(doc['superseded_versions'], 1)
        self.assertEqual(len(doc['overlaps']), 2)
        self.assertEqual(len(doc['split_groups']), 1)
        by_x = {row['context']['source_offset'][0]: row for row in doc['regions']}
        self.assertEqual(set(by_x), {0, 12, 20})
        first, second = by_x[0], by_x[20]
        self.assertEqual(len({row['split_group'] for row in by_x.values()}), 1)
        np.testing.assert_array_equal(tifffile.imread(self.target/first['native_image']), self.native[:20, :20])
        for sample in (first, second):
            self.assertEqual(tifffile.imread(self.target/sample['instances']).dtype, np.uint32)
            np.testing.assert_array_equal(tifffile.imread(self.target/sample['foreground']), shape)
        self.assertFalse(tifffile.imread(self.target/first['unknown']).any())
        np.testing.assert_array_equal(tifffile.imread(self.target/second['unknown']), ~shape)
        with (self.target/'objects.csv').open(encoding='utf8', newline='') as handle:
            labels = list(csv.DictReader(handle))
        self.assertEqual(labels[0]['object_id'], ident)
        self.assertEqual(labels[0]['object_name'], 'Particle A')
        self.assertEqual(labels[0]['class_key'], 'particle')
        self.assertEqual((int(labels[0]['x']), int(labels[0]['y']), int(labels[0]['width']),
                          int(labels[0]['height']), int(labels[0]['area_px'])), (2, 3, 10, 7, 58))
        coco = json.loads((self.target/'coco'/'instances.json').read_text(encoding='utf8'))
        self.assertEqual(coco['annotations'][0]['category_id'], 1)
        self.assertEqual(coco['annotations'][0]['bbox'], [2,3,10,7])
        with Image.open(self.target/'coco'/coco['images'][0]['file_name']) as image:
            self.assertEqual(image.mode, 'RGB')
            np.testing.assert_array_equal(np.asarray(image)[:,:,0], self.native[:20,:20] >> 8)
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.target)

    def test_padded_export_shares_one_grid_and_excludes_padding_from_supervision(self):
        self.project.settings = PipelineSettings(target_size=32).to_dict()
        for box in ([0, 0, 20, 16], [20, 0, 50, 27]):
            session = self.region(box)
            self.confirm(session, self.ring(session), 2)
            session.set_complete(True)
            session.save(self.project)
        export_training_dataset(self.project, self.target)
        doc = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(doc['export_side'], 32)
        self.assertEqual(len(doc['regions']), 2)
        expected_mask = self.ring(self.region([0, 0, 32, 32]))
        for region in doc['regions']:
            x, y, right, bottom = region['context']['bounds']
            expected = np.zeros((32, 32), np.uint16)
            expected[:bottom-y, :right-x] = self.native[y:bottom, x:right]
            valid = np.zeros_like(expected, bool)
            valid[:bottom-y, :right-x] = True
            folder = self.target/'regions'/region['id']
            np.testing.assert_array_equal(tifffile.imread(folder/'image.tif'), expected)
            np.testing.assert_array_equal(tifffile.imread(folder/'valid.tif'), valid)
            np.testing.assert_array_equal(tifffile.imread(folder/'unknown.tif'), ~valid)
            np.testing.assert_array_equal(tifffile.imread(folder/'ignore.tif'), np.zeros_like(expected))
            for layer in ('instances', 'foreground'):
                mask = tifffile.imread(folder/(layer+'.tif'))
                self.assertEqual(mask.shape, (32, 32))
                np.testing.assert_array_equal(mask, expected_mask)
        coco = json.loads((self.target/'coco'/'instances.json').read_text(encoding='utf8'))
        self.assertEqual(len(coco['images']), 2)
        for row, obj in zip(coco['images'], coco['annotations'], strict=True):
            self.assertEqual([row['height'], row['width']], [32, 32])
            self.assertEqual(obj['segmentation']['size'], [32, 32])
            self.assertEqual(obj['bbox'], [2, 3, 10, 7])
            image = tifffile.imread(self.target/'regions'/row['solodata_region']/'image.tif')
            with Image.open(self.target/'coco'/row['file_name']) as rgb:
                np.testing.assert_array_equal(np.asarray(rgb)[:, :, 0], image >> 8)

    def test_reduced_instances_boxes_and_areas_share_the_same_pixel_centres(self):
        self.project.settings = PipelineSettings(target_size=32).to_dict()
        session = self.region([0, 0, 64, 32])
        mask = self.ring(session)
        self.confirm(session, mask, 1)
        self.confirm(session, np.roll(mask, 32, axis=1), 2)
        session.set_complete(True)
        session.save(self.project)
        export_training_dataset(self.project, self.target)
        folder = self.target/'regions'/'000001'
        instances = tifffile.imread(folder/'instances.tif')
        expected = np.pad((mask + np.roll(mask, 32, axis=1)*2)[1::2, 1::2], ((0, 16), (0, 0)))
        np.testing.assert_array_equal(instances, expected)
        self.assertEqual(instances.dtype, np.uint32)
        np.testing.assert_array_equal(tifffile.imread(folder/'foreground.tif'), expected != 0)
        coco = json.loads((self.target/'coco'/'instances.json').read_text(encoding='utf8'))
        with (self.target/'objects.csv').open(encoding='utf8', newline='') as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 2)
        for row, obj in zip(rows, coco['annotations'], strict=True):
            y, x = np.where(expected == int(row['instance_id']))
            bbox = [x.min(), y.min(), x.max()-x.min()+1, y.max()-y.min()+1]
            self.assertEqual(obj['bbox'], bbox)
            self.assertEqual([int(row[k]) for k in ('x', 'y', 'width', 'height')], bbox)
            self.assertEqual(obj['area'], len(x))
            self.assertEqual(int(row['area_px']), len(x))

    def test_small_object_uses_its_projected_pixel_without_expanding_the_batch(self):
        self.project.settings = PipelineSettings(target_size=32).to_dict()
        for width in (64, 20):
            session = self.region([0, 0, width, 32])
            mask = np.zeros_like(session.image, bool)
            mask[4, 4] = True
            self.confirm(session, mask, 3)
            session.save(self.project)
        result = export_training_dataset(self.project, self.target)
        self.assertEqual(result['export_side'], 32)
        self.assertEqual(result['objects'], 2)
        self.assertEqual(result['projected_objects'], 1)
        for folder in (self.target/'regions').iterdir():
            actual = tifffile.imread(folder/'instances.tif')
            self.assertEqual(actual.shape, (32, 32))
            meta = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
            xy = 2 if meta['export_transform']['native_crop_shape'][1] == 64 else 4
            self.assertEqual(actual[xy, xy], 1)
            np.testing.assert_array_equal(tifffile.imread(folder/'unknown.tif'), actual == 0)

    def test_two_instances_in_one_pixel_are_reported_without_overwriting_labels(self):
        self.project.settings = PipelineSettings(target_size=32).to_dict()
        session = self.region([0, 0, 64, 32])
        ids = []
        for xy in (4, 5):
            mask = np.zeros_like(session.image, bool)
            mask[xy, xy] = True
            ids.append(self.confirm(session, mask, 1))
        session.set_complete(True)
        session.save(self.project)
        result = export_training_dataset(self.project, self.target)
        self.assertEqual((result['export_side'], result['objects'], result['lost_objects']), (32, 1, 1))
        doc = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(doc['regions'][0]['lost_object_ids'], ids[:1])
        folder = self.target/'regions'/'000001'
        self.assertEqual(tifffile.imread(folder/'instances.tif')[2, 2], 2)
        self.assertEqual(result['coco_images'], 0)
        for root in (folder, self.target):
            with (root/'objects.csv').open(encoding='utf8', newline='') as f:
                self.assertEqual([row['object_id'] for row in csv.DictReader(f)], ids[1:])

    def test_full_tile_reads_prepared_image_and_maps_labels_with_saved_transform(self):
        settings = PipelineSettings(target_size=32, overview_size=200)
        base = self.root/'tiles'
        pixels = (self.native[:, :64] >> 8).astype(np.uint8)
        SmartSlicer(settings=settings).slice(pixels, pixels, np.ones_like(pixels), 'sample', base)
        dataset = dict(id='tiles', name='sample', path=str(base), settings=settings.to_dict())
        self.project.datasets.append(dataset)
        record, = tile_records(dataset)
        target = dict(kind='tile', id='tiles', tile_name=record['filename'])
        session = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, 64, 32]))
        thin = np.zeros_like(pixels, bool)
        thin[4, 4:18] = True
        self.confirm(session, thin, 1)
        session.set_complete(True)
        session.save(self.project)
        with patch('src.desktop.training_dataset_export.fixed_canvas', side_effect=AssertionError('resized again')):
            result = export_training_dataset(self.project, self.target)
        self.assertEqual(result['export_side'], 32)
        row = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))['regions'][0]
        self.assertEqual(row['export_transform'], record['transform'])
        with Image.open(base/record['filename']) as saved:
            np.testing.assert_array_equal(tifffile.imread(self.target/row['image']), np.array(saved))
        mask = np.zeros((32, 32), bool)
        mask[2, 2:9] = True
        np.testing.assert_array_equal(tifffile.imread(self.target/row['instances']), mask)
        self.assertEqual(result['coco_objects'], 1)

        def change_png(done, total):
            if done == total:
                Image.fromarray(np.zeros((32, 32), np.uint8)).save(base/record['filename'])
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root/'changed', progress=change_png)
        self.assertFalse((self.root/'changed').exists())

    def test_mixed_tile_grids_use_the_largest_exported_side(self):
        self.project.settings = PipelineSettings(target_size=256).to_dict()
        for side in (64, 96, 128):
            settings = PipelineSettings(target_size=side, overview_size=200)
            base = self.root / str(side)
            pixels = np.ones((23, 46), np.uint8)
            SmartSlicer(settings=settings).slice(pixels, pixels, pixels, 'sample', base)
            dataset = dict(id=str(side), name='sample', path=str(base), settings=settings.to_dict())
            self.project.datasets.append(dataset)
            target = dict(kind='tile', id=str(side), tile_name=tile_records(dataset)[0]['filename'])
            session = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, [0, 0, 46, 23]))
            if side != 128:
                self.confirm(session, self.ring(session), 0)
            session.save(self.project)
        result = export_training_dataset(self.project, self.target)
        self.assertEqual((result['export_side'], result['regions'], result['skipped']), (96, 2, 1))
        doc = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))
        for row in doc['regions']:
            original = int(row['context']['dataset_id'])
            self.assertEqual(row['export_transform'], row['context']['transform'])
            self.assertEqual(row['outer_padding_ltrb'], [0, 0, 96-original, 96-original])
            self.assertEqual(row['image_source'], 'prepared_png')
        for path in (self.target/'regions').glob('*/*.tif'):
            self.assertEqual(tifffile.imread(path).shape, (96, 96))

    def test_irregular_region_exports_only_wholly_known_whole_objects(self):
        session = self.region([0, 0, 60, 24])
        shape = self.ring(session)
        bad = self.confirm(session, shape, 2)
        good = self.confirm(session, np.roll(shape, 35, axis=1), 5)
        session.ignore[6, 6] = True  # an unreviewable pixel inside the first object's hole
        session.set_complete(True)
        session.save(self.project)
        result = export_training_dataset(self.project, self.target)
        self.assertEqual((result['objects'], result['coco_objects']), (2, 1))
        coco = json.loads((self.target/'coco'/'instances.json').read_text(encoding='utf8'))
        self.assertEqual(coco['annotations'][0]['solodata_object_id'], good)
        summary = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))['regions'][0]
        self.assertEqual(summary['coco_omitted_objects'], [bad])
        bounds = coco['images'][0]['region_crop_xyxy']
        self.assertFalse(session.ignore[bounds[1]:bounds[3], bounds[0]:bounds[2]].any())
        with Image.open(self.target/'coco'/coco['images'][0]['file_name']) as exported:
            rgb = np.asarray(exported)
            self.assertEqual(rgb.shape[:2], tuple(coco['annotations'][0]['segmentation']['size']))
            self.assertFalse(rgb[:24, :60][shape].any())
            self.assertEqual(int(rgb[4, 38, 0]), int(self.native[4, 38] >> 8))

    def test_latest_draft_can_retract_old_positives_and_cancel_preserves_destination(self):
        session = self.region([0, 0, 20, 20])
        self.confirm(session, self.ring(session), 3)
        session.save(self.project)
        session.delete_object()
        session.save(self.project)
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.target)
        self.assertFalse(self.target.exists())
        session.set_complete(True)
        session.save(self.project)
        checks = []
        with self.assertRaises(PipelineCancelled):
            export_training_dataset(self.project, self.target, progress=lambda i,t: checks.append(i),
                                    cancelled=lambda: checks == [0, 1])
        self.assertFalse(self.target.exists())
        result = export_training_dataset(self.project, self.target)
        self.assertEqual((result['regions'], result['objects'], result['coco_images']), (1, 0, 1))
        tifffile.imwrite(self.source['path'], self.native+1)
        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.root/'stale')
        self.assertFalse((self.root/'stale').exists())

    def test_pycocotools_decodes_holes_and_mask_pixel_area(self):
        try:
            from pycocotools.coco import COCO
        except ImportError:
            self.skipTest('Install pycocotools to check the external COCO reader.')
        session = self.region([0, 0, 20, 20])
        mask = self.ring(session)
        self.confirm(session, mask, 5)
        session.set_complete(True)
        session.save(self.project)
        export_training_dataset(self.project, self.target)
        dataset = COCO(str(self.target/'coco'/'instances.json'))
        ann = dataset.loadAnns(dataset.getAnnIds())[0]
        side = dataset.imgs[ann['image_id']]['width']
        np.testing.assert_array_equal(dataset.annToMask(ann), np.pad(mask, ((0, side-20), (0, side-20))))
        self.assertEqual(ann['area'], int(mask.sum()))

    def test_restored_pixels_select_the_newest_matching_annotation(self):
        box = [0, 0, 20, 20]
        original = self.region(box)
        expected = self.confirm(original, self.ring(original), 4)
        original.save(self.project)
        original_path = self.source['path']
        changed_path = self.root/'changed.tif'
        tifffile.imwrite(changed_path, self.native+1)
        self.source['path'] = str(changed_path)
        edited = self.region(box)
        self.confirm(edited, self.ring(edited), 2)
        edited.save(self.project)
        self.source['path'] = original_path
        export_training_dataset(self.project, self.target)
        with (self.target/'objects.csv').open(encoding='utf8') as file:
            result = list(csv.DictReader(file))
        self.assertEqual([row['object_id'] for row in result], [expected])

    def test_native_change_during_export_aborts_publication(self):
        region = self.region([0, 0, 20, 20])
        region.set_complete(True)
        region.save(self.project)

        def change_source(done, total):
            if done == total:
                tifffile.imwrite(self.source['path'], self.native+5)

        with self.assertRaises(ValueError):
            export_training_dataset(self.project, self.target, progress=change_source)
        self.assertFalse(self.target.exists())

    def test_tile_variants_and_source_roi_preserve_each_object_with_overlap_provenance(self):
        settings = PipelineSettings(target_size=64, overview_size=100, min_sub_object_area=1)
        base = self.root/'tiles'
        SmartSlicer(settings=settings).slice(np.full(self.native.shape, 41, np.uint8),
            self.native, np.zeros(self.native.shape, np.uint8), 'sample', base)
        dataset = dict(id='tiles', name='sample', path=str(base), source_id=self.source['id'],
                       source_path=self.source['path'], settings=settings.to_dict())
        self.project.datasets.append(dataset)
        record = tile_records(dataset)[0]
        target = dict(kind='tile', id='tiles', tile_name=record['filename'])
        bounds = [4, 3, 24, 23]
        active = AnnotationSession(*read_annotation_region(self.project, target, 0, 0, bounds))
        original = AnnotationSession(*read_annotation_region(self.project, dict(target, pixel_source='original'),
                                                            0, 0, bounds))
        source = self.region(active.context['bounds'])
        shape = self.ring(active)
        expected_ids = {self.confirm(s, shape, 0) for s in (active, original, source)}
        unique = np.zeros_like(shape)
        unique[13:17, 13:16] = True
        expected_ids.add(self.confirm(original, unique, 5))
        for session in (active, original, source):
            session.set_complete(True)
            session.save(self.project)
        export_training_dataset(self.project, self.target)
        doc = json.loads((self.target/'manifest.json').read_text(encoding='utf8'))
        with (self.target/'objects.csv').open(encoding='utf8') as handle:
            self.assertEqual({row['object_id'] for row in csv.DictReader(handle)}, expected_ids)
        self.assertEqual(len(doc['regions']), 3)
        self.assertEqual(len(doc['split_groups']), 1)
        self.assertEqual(len(doc['repeated_masks']), 1)
        self.assertEqual(len(doc['repeated_masks'][0]['objects']), 3)
        self.assertEqual(doc['repeated_masks'][0]['source_bounds_xyxy'], [6, 6, 16, 13])
        self.assertEqual(sorted(p['shared_valid_pixels'] for p in doc['overlaps']), [400]*3)
        self.assertEqual(sorted(p['foreground_disagreement_pixels'] for p in doc['overlaps']), [0, 12, 12])
