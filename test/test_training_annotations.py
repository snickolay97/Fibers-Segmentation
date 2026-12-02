"""Training annotation actions preserve native evidence and exact binary masks."""
from pathlib import Path
from copy import deepcopy
import json
import tempfile
import unittest

import numpy as np
import tifffile

from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession


class TrainingAnnotationTests(unittest.TestCase):
    def test_malformed_model_mask_cannot_replace_or_modify_a_saved_proposal(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            project=Project.create(Path(temporary)/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint16))
            mask=np.zeros((12,12),bool);mask[2:6,2:6]=True
            session.set_proposals([mask],{'origin':'model','score':1.7})
            saved=session.save(project)
            original_id=session.pending_proposals[0]['id']
            malformed=mask.astype(float);malformed[3,3]=float('nan')
            for name,action in (('replace',lambda:session.set_proposals([mask,malformed],{'origin':'model'})),
                                ('update',lambda:session.update_proposal(0,malformed))):
                with self.subTest(action=name):
                    with self.assertRaises(ValueError):
                        action()
                    self.assertEqual(len(session.pending_proposals),1)
                    self.assertEqual(session.pending_proposals[0]['id'],original_id)
                    np.testing.assert_array_equal(session.pending_proposals[0]['mask'],mask)
            restored=AnnotationSession.load(saved)
            np.testing.assert_array_equal(restored.pending_proposals[0]['mask'],mask)
            self.assertEqual(restored.objects,{})

    def test_invalid_provenance_cannot_partially_update_a_saved_model_proposal(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            project=Project.create(Path(temporary)/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint8))
            mask=np.zeros((12,12),bool);mask[2:6,2:6]=True
            provenance={'origin':'model','score':1.7,'prompts':[[3,3,1]]}
            session.set_proposals([mask],provenance)
            session.save(project)
            changed=mask.copy();changed[8,8]=True
            for malformed in ({'score':float('nan')},{'points':np.array([[1,2]])},{1:'non-string key'}):
                with self.subTest(provenance=malformed):
                    with self.assertRaises(ValueError):
                        session.update_proposal(0,changed,malformed)
                    np.testing.assert_array_equal(session.pending_proposals[0]['mask'],mask)
                    self.assertEqual(session.pending_proposals[0]['provenance'],provenance)
            restored=AnnotationSession.load(session.save(project))
            np.testing.assert_array_equal(restored.pending_proposals[0]['mask'],mask)
            self.assertEqual(restored.pending_proposals[0]['provenance'],provenance)

    def test_new_objects_and_proposals_reject_non_json_provenance_before_mutation(self):
        mask=np.zeros((12,12),bool);mask[2:6,2:6]=True
        for action in ('object','proposals'):
            with self.subTest(action=action),tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
                project=Project.create(Path(temporary)/'project.json')
                session=AnnotationSession(np.zeros((12,12),np.uint8))
                session.set_proposals([mask],{'origin':'model'})
                old_id=session.pending_proposals[0]['id']
                saved=session.save(project)
                with self.assertRaises(ValueError):
                    if action=='object':
                        session.create_object(mask=mask,provenance={'score':float('inf')})
                    else:
                        session.set_proposals([mask],{'points':np.array([[1,2]])})
                self.assertEqual(session.objects,{})
                self.assertEqual(session.pending_proposals[0]['id'],old_id)
                self.assertFalse(session.can_undo)
                np.testing.assert_array_equal(AnnotationSession.load(saved).pending_proposals[0]['mask'],mask)
                ident=session.create_object(mask=mask,provenance={'reviewed':True,'class_id':5,'score':1.8})
                self.assertFalse(session.objects[ident]['reviewed'])
                self.assertIsNone(session.objects[ident]['class_id'])

    def test_native_validity_and_new_object_masks_require_boolean_pixels(self):
        image=np.zeros((12,12),np.uint16)
        mask=np.zeros((12,12),bool);mask[2:6,2:6]=True
        for malformed in (mask.astype(np.uint8),mask.astype(float),np.full(mask.shape,np.nan)):
            with self.subTest(dtype=malformed.dtype):
                with self.assertRaises(ValueError):
                    AnnotationSession(image,malformed)
                session=AnnotationSession(image)
                with self.assertRaises(ValueError):
                    session.create_object(mask=malformed)
                self.assertEqual(session.objects,{})
                self.assertIsNone(session.selected_id)
                self.assertFalse(session.can_undo)

    def test_review_confirmation_requires_an_explicit_boolean_action(self):
        session=AnnotationSession(np.zeros((12,12),np.uint8))
        ident=session.create_object(points=[[2,2],[8,2],[8,8],[2,8]])
        session.set_class(0)
        for malformed in ('false',1,0,None,float('nan')):
            with self.subTest(reviewed=malformed):
                with self.assertRaises(ValueError):
                    session.set_reviewed(malformed)
                self.assertFalse(session.objects[ident]['reviewed'])
        with self.assertRaises(ValueError):
            session.set_class(True)
        self.assertEqual(session.objects[ident]['class_id'],0)
        session.set_reviewed(True)
        self.assertTrue(session.objects[ident]['reviewed'])
        session.set_reviewed(False)
        self.assertFalse(session.objects[ident]['reviewed'])

    def test_reopen_rejects_non_boolean_archive_masks_even_when_truthiness_matches(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            project=Project.create(Path(temporary)/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint8))
            mask=np.zeros((12,12),bool);mask[2:6,2:6]=True
            ident=session.create_object(mask=mask)
            session.paint([[9,9]],1,target='ignore')
            session.set_proposals([mask],{'origin':'model'})
            saved=session.save(project)
            with np.load(saved/'masks.npz',allow_pickle=False) as archive:
                original={key:archive[key].copy() for key in archive.files}
            proposal_key='proposal_'+session.pending_proposals[0]['id']
            for key,point in (('valid',(0,0)),('ignore',(9,9)),(ident,(3,3)),(proposal_key,(3,3))):
                with self.subTest(mask=key):
                    data={name:pixels.copy() for name,pixels in original.items()}
                    data[key]=data[key].astype(float);data[key][point]=float('nan')
                    np.savez_compressed(saved/'masks.npz',**data)
                    with self.assertRaises(ValueError):
                        AnnotationSession.load(saved)

    def test_reopen_rejects_invalid_provenance_catalog_types_and_ambiguous_ids(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            project=Project.create(Path(temporary)/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint8))
            mask=np.zeros((12,12),bool);mask[2:6,2:6]=True
            session.create_object(mask=mask)
            session.set_proposals([mask],{'origin':'model'})
            saved=session.save(project)
            original=json.loads((saved/'annotation.json').read_text(encoding='utf8'))
            documents=[]
            document=deepcopy(original);document['id']='not-a-uuid';documents.append(document)
            document=deepcopy(original);document['class_catalog_version']=2.0;documents.append(document)
            document=deepcopy(original);document['objects'][0]['provenance']={'score':float('nan')};documents.append(document)
            document=deepcopy(original);document['proposals'][0]['provenance']=[];documents.append(document)
            document=deepcopy(original);document['proposals'].append(deepcopy(document['proposals'][0]));documents.append(document)
            for number,document in enumerate(documents):
                with self.subTest(case=number):
                    (saved/'annotation.json').write_text(json.dumps(document),encoding='utf8')
                    with self.assertRaises(ValueError):
                        AnnotationSession.load(saved)

    def test_import_requires_consistent_reviewed_metadata_catalog_and_uuid_identities(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            root=Path(temporary)
            session=AnnotationSession(np.zeros((12,12),np.uint16))
            ident=session.create_object(points=[[2,2],[8,2],[8,8],[2,8]])
            session.set_class(0);session.confirm()
            exported=root/'export';session.export(exported)
            original=json.loads((exported/'manifest.json').read_text(encoding='utf8'))
            self.assertEqual(AnnotationSession.import_export(exported).objects[ident]['class_id'],0)
            documents=[]
            for reviewed in (False,'false'):
                document=deepcopy(original);document['objects'][0]['reviewed']=reviewed;documents.append(document)
            document=deepcopy(original);document['objects'][0]['class_id']=True;documents.append(document)
            document=deepcopy(original);document['objects'][0]['class_id']=1;documents.append(document)
            document=deepcopy(original);document['objects'].append(deepcopy(document['objects'][0]));documents.append(document)
            document=deepcopy(original);document['class_catalog_version']=99;documents.append(document)
            document=deepcopy(original);document['complete']='false';documents.append(document)
            document=deepcopy(original);document['id']='not-a-uuid';documents.append(document)
            document=deepcopy(original);document['objects'][0]['id']='bad';document['instances'][0]['object_id']='bad';documents.append(document)
            document=deepcopy(original);document['objects'][0]['provenance']={'score':float('nan')};documents.append(document)
            for number,document in enumerate(documents):
                with self.subTest(case=number):
                    (exported/'manifest.json').write_text(json.dumps(document),encoding='utf8')
                    with self.assertRaises(ValueError):
                        AnnotationSession.import_export(exported)
            (exported/'manifest.json').write_text(json.dumps(original),encoding='utf8')
            for filename in ('instances.tif','valid.tif','ignore.tif'):
                pixels=tifffile.imread(exported/filename)
                with self.subTest(mask=filename):
                    tifffile.imwrite(exported/filename,pixels.astype(float))
                    with self.assertRaises(ValueError):
                        AnnotationSession.import_export(exported)
                tifffile.imwrite(exported/filename,pixels)

    def test_corrupt_review_metadata_cannot_export_invalid_classes_or_assume_background(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            root=Path(temporary)
            project=Project.create(root/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint8))
            session.create_object(points=[[2,2],[8,2],[8,8],[2,8]])
            saved=session.save(project)
            original=json.loads((saved/'annotation.json').read_text(encoding='utf8'))
            documents=[]
            for reviewed,class_id in [('false',1),(True,None),(True,12),(True,False)]:
                document=deepcopy(original)
                document['objects'][0].update(reviewed=reviewed,class_id=class_id)
                documents.append(document)
            document=deepcopy(original);document['complete']=True;documents.append(document)
            document=deepcopy(original);document['objects'].append(deepcopy(document['objects'][0]));documents.append(document)
            document=deepcopy(original);document['class_catalog_version']=99;documents.append(document)
            for number,document in enumerate(documents):
                with self.subTest(case=number):
                    (saved/'annotation.json').write_text(json.dumps(document),encoding='utf8')
                    with self.assertRaises(ValueError):
                        AnnotationSession.load(saved).export(root/f'export_{number}')

    def test_manual_native_actions_keep_holes_validity_and_undo_redo(self):
        image = np.arange(144, dtype=np.uint16).reshape(12, 12) * 257
        original = image.copy()
        valid = np.ones(image.shape, bool)
        valid[:, 11] = False
        session = AnnotationSession(image, valid, context={'source_id': 'source', 'channel': 0, 'plane': 0})
        ident = session.create_object(points=[[2, 2], [10, 2], [10, 10], [2, 10]])
        self.assertEqual(session.objects[ident]['mask'].sum(), 64)
        session.paint([[5, 5]], 3, erase=True)
        self.assertFalse(session.objects[ident]['mask'][5, 5])
        hole_mask = session.objects[ident]['mask'].copy()
        session.undo()
        self.assertTrue(session.objects[ident]['mask'][5, 5])
        session.redo()
        np.testing.assert_array_equal(session.objects[ident]['mask'], hole_mask)
        session.paint([[11, 5]], 3)
        self.assertFalse(session.objects[ident]['mask'][:, 11].any())
        session.set_class(0)
        session.confirm()
        self.assertTrue(session.objects[ident]['reviewed'])
        session.paint([[3, 3]], 1, erase=True)
        self.assertFalse(session.objects[ident]['reviewed'])
        session.paint([[1, 1]], 1, target='ignore')
        self.assertTrue(session.ignore[1, 1])
        np.testing.assert_array_equal(image, original)

    def test_save_reopen_and_export_round_trip_preserve_id_class_zero_holes_and_ignore(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            root = Path(temporary)
            project = Project.create(root/'project.json')
            image = np.arange(144, dtype=np.uint16).reshape(12, 12) * 257
            session = AnnotationSession(image, context={'source_id': 'TIFF-A', 'experiment_id': 'G7',
                                                        'channel': 2, 'plane': 3, 'bounds': [100, 200, 112, 212]})
            ident = session.create_object(points=[[2, 2], [10, 2], [10, 10], [2, 10]])
            session.paint([[5, 5]], 3, erase=True)
            session.paint([[0, 0]], 1, target='ignore')
            session.set_class(0)
            session.confirm()
            saved = session.save(project)
            reopened = AnnotationSession.load(saved, image=image, context=session.context)
            np.testing.assert_array_equal(reopened.objects[ident]['mask'], session.objects[ident]['mask'])
            self.assertTrue(reopened.ignore[0, 0])
            self.assertEqual(reopened.objects[ident]['class_id'], 0)
            result = reopened.export(root/'training_export')
            self.assertEqual(result['objects'], 1)
            self.assertEqual(tifffile.imread(root/'training_export'/'instances.tif').dtype, np.uint32)
            self.assertEqual(tifffile.imread(root/'training_export'/'unknown.tif')[5, 5], 1)
            restored = AnnotationSession.import_export(root/'training_export')
            np.testing.assert_array_equal(restored.image, image)
            np.testing.assert_array_equal(restored.objects[ident]['mask'], session.objects[ident]['mask'])
            np.testing.assert_array_equal(restored.ignore, session.ignore)
            self.assertFalse(restored.complete)
            self.assertEqual(restored.context['source_id'], 'TIFF-A')
            changed = image.copy(); changed[3, 3] += 1
            with self.assertRaisesRegex(ValueError, 'changed|измен'):
                AnnotationSession.load(saved, image=changed)

    def test_ignore_edit_revokes_review_of_intersected_object(self):
        session = AnnotationSession(np.zeros((16, 16), np.uint8))
        ident = session.create_object(points=[[2, 2], [12, 2], [12, 12], [2, 12]])
        session.set_class(1); session.confirm(); session.set_complete(True)
        session.paint([[5, 5]], 1, target='ignore')
        self.assertFalse(session.objects[ident]['reviewed'])
        self.assertFalse(session.complete)
        with self.assertRaises(ValueError):
            session.confirm()

    def test_reopening_damaged_mask_refuses_silent_scientific_changes(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            project=Project.create(Path(temporary)/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint8))
            ident=session.create_object(points=[[2,2],[9,2],[9,9],[2,9]])
            saved=session.save(project)
            with np.load(saved/'masks.npz',allow_pickle=False) as archive:
                data={key:archive[key].copy() for key in archive.files}
            data[ident][3,3]=False
            np.savez_compressed(saved/'masks.npz',**data)
            with self.assertRaises(ValueError):
                AnnotationSession.load(saved)

    def test_reopen_active_selects_saved_region_and_refuses_changed_native_pixels(self):
        from src.desktop.service import add_sources
        from src.desktop.training_editor import read_annotation_region
        from src.desktop.training_annotations import reopen_active
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            root=Path(temporary)
            image=np.arange(1200,dtype=np.uint16).reshape(30,40)
            tifffile.imwrite(root/'input.tif',image)
            project=Project.create(root/'Study'/'project.json')
            source=add_sources(project,[root/'input.tif'])[0]
            pixels,valid,context=read_annotation_region(project,dict(kind='source',id=source['id']),0,0,[12,9,28,25])
            session=AnnotationSession(pixels,valid,context)
            ident=session.create_object(points=[[2,2],[10,2],[10,10],[2,10]])
            saved=session.save(project)
            reopened=reopen_active(project,saved)
            np.testing.assert_array_equal(reopened.image,image[9:25,12:28])
            np.testing.assert_array_equal(reopened.objects[ident]['mask'],session.objects[ident]['mask'])
            changed=image.copy();changed[11,14]+=1
            tifffile.imwrite(source['path'],changed)
            with self.assertRaises(ValueError):
                reopen_active(project,saved)

    def test_model_proposals_survive_save_reopen_without_becoming_reviewed_objects(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
            root=Path(temporary)
            project=Project.create(root/'project.json')
            session=AnnotationSession(np.zeros((12,12),np.uint16))
            first=np.zeros((12,12),bool);first[2:6,2:6]=True;first[3,3]=False
            second=np.zeros((12,12),bool);second[7:10,7:10]=True
            session.set_proposals([first,second],{'backend':'micro_sam','checkpoint_sha256':'abc','confidence':.98})
            changed=second.copy();changed[7,7]=False
            session.update_proposal(1,changed,{'manually_modified':True})
            ids=[item['id'] for item in session.pending_proposals]
            saved=session.save(project)
            restored=AnnotationSession.load(saved)
            self.assertEqual(restored.objects,{})
            self.assertFalse(restored.complete)
            self.assertEqual([item['id'] for item in restored.pending_proposals],ids)
            np.testing.assert_array_equal(restored.pending_proposals[0]['mask'],first)
            np.testing.assert_array_equal(restored.pending_proposals[1]['mask'],changed)
            self.assertTrue(restored.pending_proposals[1]['provenance']['manually_modified'])
            self.assertEqual(restored.pending_proposals[1]['provenance']['checkpoint_sha256'],'abc')
            with self.assertRaises(ValueError):
                restored.set_complete(True)
            result=restored.export(root/'export')
            self.assertEqual(result['objects'],0)
            self.assertFalse(tifffile.imread(root/'export'/'instances.tif').any())
            restored.remove_proposal(0)
            self.assertEqual(restored.pending_proposals[0]['id'],ids[1])
            restored.clear_proposals()
            self.assertEqual(restored.pending_proposals,[])


if __name__ == '__main__':
    unittest.main()
