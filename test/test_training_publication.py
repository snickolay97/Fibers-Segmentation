"""Accepted training masks enter exact immutable scientific measurements."""
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.object_merging import exact_objects, undo_merge
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_publication import publish_annotations
from src.tile_edits import tile_artifact_path


class TrainingPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.root = Path(self.temp.name)
        self.project = Project.create(self.root/'project.json')
        self.project.settings = PipelineSettings(target_size=64, overview_size=100,
                                                  min_sub_object_area=1, pixel_size_um=.5).to_dict()
        native = np.full((32, 40), 12800, np.uint16)
        base = self.root/'dataset'
        SmartSlicer(settings=PipelineSettings.from_dict(self.project.settings)).slice(
            (native >> 8).astype(np.uint8), native, np.ones(native.shape, np.uint8), 'sample', base)
        self.dataset = dict(id='one', name='sample', source_id='source', path=str(base), labels_dir=None,
                            reviewed=True, results_current=False, settings=self.project.settings)
        self.project.datasets.append(self.dataset)
        self.project.save()
        self.record = next(r for r in service.tile_records(self.dataset) if not r['excluded'])
        self.tile = Path(self.record['filename']).stem
        self.native_path = tile_artifact_path(base, self.record, 'native_filename')
        self.image = cv2.imdecode(np.frombuffer(self.native_path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
        self.valid = cv2.imdecode(np.frombuffer(tile_artifact_path(base, self.record, 'valid_mask').read_bytes(), np.uint8), 0) > 0

    def tearDown(self):
        self.temp.cleanup()

    def session(self):
        return AnnotationSession(self.image, self.valid, dict(source_id='source', dataset_id='one',
            tile_name=self.tile, image_path=str(self.native_path), local_bounds=[0, 0, self.image.shape[1], self.image.shape[0]]))

    def test_publish_exact_hole_without_yolo_or_prior_measurements_and_reopen_targets(self):
        session = self.session()
        ident = session.create_object(points=[[3, 3], [15, 3], [15, 15], [3, 15]])
        session.paint([[8, 8]], 3, erase=True)
        session.set_class(0); session.confirm()
        mask = session.objects[ident]['mask'].copy()
        before = self.native_path.read_bytes()
        summary = publish_annotations(self.project, 'one', self.tile, session)
        self.assertTrue(service.results_are_current(self.dataset))
        _, rows = service.read_results(self.dataset)
        self.assertEqual(len(rows), 1)
        obj = exact_objects(self.dataset, self.tile, rows)[0]
        reconstructed = np.zeros(self.image.shape, bool)
        yy, xx = np.nonzero(obj['mask']); x, y = obj['origin']
        reconstructed[yy+y, xx+x] = True
        np.testing.assert_array_equal(reconstructed, mask)
        self.assertEqual(float(rows[0]['Euler_Number']), 0)
        self.assertEqual(float(rows[0]['Area']), int(mask.sum()))
        self.assertEqual(float(rows[0]['Area_um2']), int(mask.sum())*.25)
        self.assertEqual(before, self.native_path.read_bytes())
        reopened = Project.load(self.project.path).get_dataset('one')
        labels = service.get_object_labels(reopened)
        self.assertEqual(labels['storage'], 'sqlite')
        self.assertEqual(next(iter(labels['labels'].values()))['Manual_Class_ID'], 0)
        self.assertFalse((Path(reopened['results_dir'])/'manual_object_labels.json').exists())
        self.assertEqual(summary['annotation_ids'][ident], int(rows[0]['Object_ID']))

    def test_region_publication_reuses_unchanged_id_and_undo_restores_parent_targets(self):
        session = self.session()
        first = session.create_object(points=[[2, 2], [7, 2], [7, 7], [2, 7]])
        session.set_class(1); session.confirm()
        first_summary = publish_annotations(self.project, 'one', self.tile, session)
        first_id = first_summary['annotation_ids'][first]
        first_dir = self.dataset['results_dir']
        with self.assertRaises(ValueError):
            undo_merge(self.project, 'one', self.dataset['measurement_signature'])
        repeated = publish_annotations(self.project, 'one', self.tile, session)
        self.assertEqual(repeated['annotation_ids'][first], first_id)
        self.assertEqual(len(service.read_results(self.dataset)[1]), 1)
        x0, y0, x1, y1 = 15, 13, 30, 27
        context = dict(session.context, local_bounds=[x0,y0,x1,y1])
        region = AnnotationSession(self.image[y0:y1,x0:x1], self.valid[y0:y1,x0:x1], context)
        ident = region.create_object(points=[[2, 2], [8, 2], [8, 8], [2, 8]])
        region.set_class(5); region.confirm()
        parent_dir = self.dataset['results_dir']
        published = publish_annotations(self.project, 'one', self.tile, region)
        rows = service.read_results(self.dataset)[1]
        obj = next(item for item in exact_objects(self.dataset,self.tile,rows)
                   if int(item['row']['Object_ID']) == published['annotation_ids'][ident])
        yy,xx = np.nonzero(obj['mask']); ox,oy = obj['origin']
        self.assertEqual((int(xx.min())+ox, int(yy.min())+oy), (17,15))
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 2)
        undo_merge(self.project, 'one', self.dataset['measurement_signature'])
        self.assertEqual(self.dataset['results_dir'], parent_dir)
        self.assertEqual(service.get_object_labels(self.dataset)['assigned'], 1)
        undo_merge(self.project, 'one', self.dataset['measurement_signature'])
        self.assertEqual(self.dataset['results_dir'], first_dir)

    def test_disconnected_overlap_changed_pixels_and_cancellation_never_publish(self):
        from src.app_settings import PipelineCancelled
        session = self.session()
        mask = np.zeros(self.image.shape, bool); mask[3:6,3:6]=True; mask[10:13,10:13]=True
        session.create_object(mask=mask); session.set_class(2);session.confirm()
        with self.assertRaises(ValueError):
            publish_annotations(self.project,'one',self.tile,session)
        self.assertFalse(self.dataset.get('results_dir'))
        session = self.session()
        session.create_object(points=[[2,2],[8,2],[8,8],[2,8]])
        session.set_class(1);session.confirm()
        with self.assertRaises(PipelineCancelled):
            publish_annotations(self.project,'one',self.tile,session,cancelled=lambda:True)
        self.assertFalse(self.dataset.get('results_dir'))
        publish_annotations(self.project,'one',self.tile,session)
        old_dir=self.dataset['results_dir']
        second=self.session()
        second.create_object(points=[[5,5],[10,5],[10,10],[5,10]])
        second.set_class(4);second.confirm()
        with self.assertRaises(ValueError):
            publish_annotations(self.project,'one',self.tile,second)
        self.assertEqual(self.dataset['results_dir'],old_dir)
        changed=self.image.copy();changed[3,3]+=1
        cv2.imencode('.png',changed)[1].tofile(self.native_path)
        with self.assertRaises(ValueError):
            publish_annotations(self.project,'one',self.tile,session)
        self.assertEqual(self.dataset['results_dir'],old_dir)

    def test_worker_publication_active_region_coordinates_validity_and_undo(self):
        from src.desktop.training_editor import read_annotation_region
        from src.desktop.tile_edit import TileEdit, TileEditContext
        large = np.full((130,170), 32768, np.uint16)
        base = self.root/'offset_dataset'
        settings = dict(self.project.settings, channel=2, plane=3)
        SmartSlicer(settings=PipelineSettings.from_dict(settings)).slice(
            (large >> 8).astype(np.uint8), large, np.zeros(large.shape,np.uint8), 'offset',base)
        dataset = dict(id='offset', name='offset', path=str(base), labels_dir=None, reviewed=True,
                       results_current=False, settings=settings, source_id='TIFF-B', experiment_id='Experiment-G2')
        self.project.datasets.append(dataset);self.project.save()
        record = next(r for r in service.tile_records(dataset) if r['x1'] > 0 and r['y1'] > 0)
        tile = Path(record['filename']).stem
        target = dict(kind='tile',id='offset',tile_name=record['filename'])
        native = tile_artifact_path(base,record,'native_filename')
        context=TileEditContext(str(self.root),'offset',str(base),record,'native')
        edit=TileEdit(native,context)
        edit.erase([(3,3)],1,'line')
        edit.paint([(16,16)],1,200)
        edit.save()
        image,valid,source = read_annotation_region(self.project,target,0,0,[2,2,22,22])
        self.assertFalse(valid[1,1])
        self.assertEqual((source['channel'],source['plane']), (2,3))
        self.assertEqual(source['source_offset'],[record['x1']+2,record['y1']+2])
        self.assertEqual(source['experiment_id'],'Experiment-G2')
        self.assertTrue(source['contains_synthetic_signal'])
        session=AnnotationSession(image,valid,source)
        session.create_object(points=[[5,5],[12,5],[12,12],[5,12]])
        session.set_class(3);session.confirm()
        saved=session.save(self.project)
        first=service.execute_action(self.project,dict(action='publish_training_annotations',dataset_id='offset',
            tile_name=tile,session_path=str(saved)))
        self.assertEqual(first['objects'],1)
        self.assertTrue(service.results_are_current(dataset))
        run=json.loads((Path(dataset['results_dir'])/'measurement_run.json').read_text(encoding='utf8'))
        self.assertTrue(run['training_annotation']['context']['contains_synthetic_signal'])
        parent=dataset['results_dir']
        service.execute_action(self.project,dict(action='publish_training_annotations',dataset_id='offset',
            tile_name=tile,session_path=str(saved),expected_signature=dataset['measurement_signature']))
        service.execute_action(self.project,dict(action='undo_object_merge',dataset_id='offset',
            expected_signature=dataset['measurement_signature']))
        self.assertEqual(dataset['results_dir'],parent)
        effective=next(r for r in service.tile_records(dataset) if r['id']==record['id'])
        edit2=TileEdit(tile_artifact_path(base,effective,'native_filename'),
            TileEditContext(str(self.root),'offset',str(base),effective,'native',effective['edit_reference']))
        edit2.erase([(26,26)],1,'line');edit2.save()
        dataset.update(results_dir=None,last_csv=None,measurement_signature=None,results_current=False)
        with self.assertRaises(ValueError):
            service.execute_action(self.project,dict(action='publish_training_annotations',dataset_id='offset',
                tile_name=tile,session_path=str(saved)))

    def test_imported_tile_export_does_not_invent_a_tiff_group_from_dataset_id(self):
        from src.desktop.training_editor import read_annotation_region
        self.dataset.pop('source_id')
        image,valid,context=read_annotation_region(self.project,
            dict(kind='tile',id='one',tile_name=self.record['filename']),0,0,[0,0,20,20])
        self.assertIsNone(context['source_id'])
        self.assertTrue(context['source_identity']['requires_group_confirmation'])
        session=AnnotationSession(image,valid,context)
        session.create_object(points=[[3,3],[10,3],[10,10],[3,10]])
        session.set_class(0);session.confirm()
        exported=self.root/'training_export'
        # The pixel locator alone does not grant permission to write into a project.
        with self.assertRaises(ValueError):
            session.export(exported)
        self.assertFalse(exported.exists())
        session.export(exported, project=self.project)
        manifest=json.loads((exported/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(manifest['context']['dataset_id'],'one')
        self.assertIsNone(manifest['context']['source_id'])
        self.assertTrue(manifest['context']['source_identity']['requires_group_confirmation'])

    def test_publication_refuses_changed_native_bit_depth_with_equal_pixel_values(self):
        session=self.session()
        session.create_object(points=[[3,3],[10,3],[10,10],[3,10]])
        session.set_class(0);session.confirm()
        widened=self.image.astype(np.uint16)
        cv2.imencode('.png',widened)[1].tofile(self.native_path)
        with self.assertRaises(ValueError):
            publish_annotations(self.project,'one',self.tile,session)


if __name__ == '__main__':
    unittest.main()
