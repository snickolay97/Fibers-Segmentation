"""Immutable interactive snapshots from generated TIFFs and ordinary saved annotations."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from src.desktop.project import Project
from src.desktop.service import add_sources
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region
from src.desktop.segmentation_snapshot import build_snapshot, inspect_readiness, load_sample, load_snapshot
from src.desktop.segmentation_evaluation import evaluate_snapshot, score_mask, summarize_pairs


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = Project.create(self.root/'project'/'project.json')
        self.canonical = self.root/'project'/'models'/'segmentation'/'Snapshots'

    def source(self, number, experiment=None):
        path = self.root/f'input{number}.tif'
        tifffile.imwrite(path,np.arange(36*64,dtype=np.uint16).reshape(36,64) + number)
        source = add_sources(self.project,[path])[0]
        if experiment: source['experiment_id']=experiment
        return source

    def session(self, source, bounds=(0,0,24,24)):
        return AnnotationSession(*read_annotation_region(self.project,dict(kind='source',id=source['id']),0,0,bounds))

    def label(self, session, left=2):
        mask = np.zeros(session.image.shape,bool)
        mask[3:13,left:left+7]=True
        mask[6:8,left+2:left+4]=False
        ident = session.create_object(mask=mask)
        session.confirm_shape()
        return ident, mask

    def completed(self, source, bounds=(0,0,24,24)):
        region=self.session(source,bounds)
        self.label(region)
        region.set_shape_complete(True)
        region.save(self.project)
        return region

    def test_versions_unknown_coverage_and_split_line_sibling_prompt(self):
        source=self.source(1)
        region=self.session(source)
        parent,mask=self.label(region)
        region.save(self.project)
        left=mask.copy(); left[:,6:]=False
        right=mask & ~left
        children=region.replace_objects([parent],[left,right],operation='split',geometry={'line_xy':[[6,1],[6,18]]})
        for child in children:
            region.select(child)
            region.confirm_shape()
        region.save(self.project)
        dest=self.root/'snapshot'
        doc=build_snapshot(self.project,dest)
        self.assertEqual(doc['counts']['superseded_versions'],1)
        self.assertEqual(doc['counts']['eligible_samples'],2)
        self.assertEqual(doc['counts']['known_pixels'],int(mask.sum()))
        self.assertEqual(doc['counts']['unknown_pixels'],mask.size-int(mask.sum()))
        self.assertEqual(doc['counts']['negative_sample_pixels'],int(mask.sum()))
        self.assertEqual(doc['counts']['recorded_split_events'],1)
        self.assertEqual(doc['split_mode'],'insufficient')
        for row in doc['samples']:
            data=load_sample(dest,row)
            np.testing.assert_array_equal(data['image'],region.image)
            np.testing.assert_array_equal(data['known'],mask)
            self.assertFalse(data['known'][6,4])
            self.assertEqual(row['split_lineage']['parent_id'],parent)
            self.assertEqual(row['split_lineage']['line_xy'],[[6,1],[6,18]])
            self.assertIsNone(row['recorded_edit_effort']['pointer_down_ms'])
            x,y,label=row['points'][1]
            self.assertEqual(label,0)
            self.assertTrue(data['sibling'][y,x])
            self.assertIsNone(row['class_id'])
        self.assertEqual(load_snapshot(dest)['dataset_sha256'],doc['dataset_sha256'])
        with self.assertRaises(FileExistsError): build_snapshot(self.project,dest)
        with (dest/doc['samples'][0]['path']).open('ab') as f: f.write(b'changed')
        with self.assertRaises(ValueError): load_snapshot(dest)

    def test_partial_single_positive_unknown_and_overlap_are_omitted(self):
        source=self.source(2)
        a=self.session(source)
        self.label(a); a.save(self.project)
        b=self.session(source,(26,0,50,24))
        self.label(b)
        amb,_=self.label(b,14)
        b.select(amb); b.set_ambiguous_crossing(True)
        b.set_shape_complete(True); b.save(self.project)
        self.completed(source,(28,0,52,24))
        doc=inspect_readiness(self.project)
        self.assertEqual(doc['counts']['eligible_samples'],1)
        self.assertEqual(doc['exclusion_counts']['no_known_negative'],1)
        self.assertEqual(doc['exclusion_counts']['overlapping_native_view'],1)

    def test_concurrent_experiment_assignment_prevents_publication(self):
        from src.desktop.segmentation_groups import save_groups
        source = self.source(1)
        self.completed(source)
        dest = self.root/'snapshot'
        def assign_at_completion(done, total):
            if done == total:
                save_groups(self.project, {source['id']:'new-experiment'}, None)
        with self.assertRaisesRegex(ValueError, 'changed'):
            build_snapshot(self.project,dest,progress=assign_at_completion)
        self.assertFalse(dest.exists())

    def test_demo_uses_independent_regions_without_turning_old_train_into_test(self):
        source=self.source(1)
        for x in (0,30): self.completed(source,(x,0,x+24,24))
        demo=build_snapshot(self.project,self.canonical/'Snapshot_001',allow_within_source_demo=True)
        self.assertEqual(demo['split_mode'],'within_source_demo')
        self.assertEqual({s['split'] for s in demo['samples']},{'train','validation'})
        self.assertEqual(demo['test_lockbox']['groups'],[])
        self.completed(self.source(2))
        self.completed(self.source(3))
        new=build_snapshot(self.project,self.canonical/'Snapshot_002',seed=223)
        self.assertEqual(new['split_mode'],'source_holdout')
        self.assertEqual({s['split'] for s in new['samples'] if s['source_id']==source['id']},{'train'})

    def test_fixed_groups_replay_and_stable_test_membership_after_growth(self):
        for i in range(4):
            region=self.session(self.source(i))
            self.label(region)
            region.paint([[2,4]],1,erase=True,gesture_ms=125)
            region.mark_missed_object()
            region.confirm_shape()
            region.set_shape_complete(True)
            region.save(self.project)
        dest=self.canonical/'Snapshot_001'
        doc=build_snapshot(self.project,dest)
        self.assertEqual(doc['split_mode'],'source_holdout')
        splits={g['id']:g['split'] for g in doc['groups']}
        called=[]
        def predict(record,image,points):
            self.assertNotIn('target',record)
            self.assertNotIn('path',record)
            self.assertNotIn('recorded_edit_effort',record)
            called.append((record['id'],points))
            return np.zeros(image.shape,bool)
        report=evaluate_snapshot(dest,predict,predict)
        self.assertEqual(called[::2],called[1::2])
        self.assertEqual(report['macro']['dice']['delta'],0)
        self.assertEqual(report['test_lockbox'],doc['test_lockbox'])
        self.assertEqual(report['recorded_review_events']['marked_missed_objects'],len(report['rows']))
        for row in report['rows']:
            self.assertEqual(row['recorded_edit_effort']['brush_strokes'],1)
            self.assertEqual(row['recorded_edit_effort']['pointer_down_ms'],125)
            self.assertNotIn('recorded_edit_effort',row['candidate'])
        self.completed(self.source(5))
        grown=build_snapshot(self.project,self.canonical/'Snapshot_002',seed=17)
        self.assertTrue(all(splits[g['id']]==g['split'] for g in grown['groups'] if g['id'] in splits))

    def test_consumed_test_is_retired_and_only_new_sources_can_replace_it(self):
        for i in range(3): self.completed(self.source(i))
        first=build_snapshot(self.project,self.canonical/'Snapshot_001')
        groups=first['test_lockbox']['groups']
        lease=self.canonical.parent/'Lockbox'/'Final_001'
        lease.mkdir(parents=True)
        (lease/'consumed.json').write_text(json.dumps({'groups':groups}))
        waiting=build_snapshot(self.project,self.canonical/'Snapshot_002')
        self.assertEqual(waiting['split_mode'],'source_validation_only')
        self.assertEqual(waiting['test_lockbox']['sample_ids'],[])
        self.assertFalse(waiting['ready_for_independent_test'])
        new=self.source(4); self.completed(new)
        grown=build_snapshot(self.project,self.canonical/'Snapshot_003')
        self.assertEqual({s['split'] for s in grown['samples'] if s['group'] in groups},{'retired_test'})
        self.assertEqual({s['source_id'] for s in grown['samples'] if s['split']=='test'},{new['id']})

    def test_score_ignores_unknown_reports_boundary_topology_and_empty_targets(self):
        y=np.zeros((20,20),bool); y[4:14,4:14]=True; y[8:10,8:10]=False
        k=np.ones_like(y); p=y.copy(); p[0,0]=True; k[0,0]=False
        scored=score_mask(y,p,k)
        self.assertEqual((scored['dice'],scored['iou'],scored['boundary_f1']),(1.,1.,1.))
        self.assertIsNone(scored['hole_count_error'])
        p=y.copy(); p[8:10,8:10]=True
        self.assertEqual(score_mask(y,p,np.ones_like(y))['hole_count_error'],1)
        p[:]=False; y[:]=False
        self.assertEqual(score_mask(y,p,k)['dice'],1)

    def test_prompted_error_counts_use_known_connectivity_and_opportunity_denominators(self):
        target=np.zeros((8,12),bool)
        target[3,2:7]=True
        sibling=np.zeros_like(target)
        sibling[3,8:11]=True
        full=np.ones_like(target)
        found=target | sibling
        found[3,7]=True
        scored=score_mask(target,found,full,sibling=sibling)
        self.assertTrue(scored['connected_to_reviewed_sibling'])
        self.assertFalse(scored['single_target_fragmented'])
        partial=full.copy()
        partial[3,7]=False
        screened=score_mask(target,found,partial,sibling=sibling)
        self.assertFalse(screened['connected_to_reviewed_sibling'])
        self.assertIsNone(screened['single_target_fragmented'])
        found[3,4]=False
        self.assertTrue(score_mask(target,found,full)['single_target_fragmented'])
        empty=np.zeros_like(target)
        fp=score_mask(empty,found,partial)
        self.assertTrue(fp['false_positive_on_empty'])
        shared={'kind':'split','event_id':'one-human-split'}
        report=summarize_pairs([dict(group='g',baseline=scored,candidate=scored,recorded_replacement=shared),
                                dict(group='g',baseline=fp,candidate=fp,recorded_replacement=shared)])
        self.assertEqual(report['recorded_review_events']['split_events'],1)
        self.assertEqual(report['prompted_events']['baseline']['false_positive_on_empty'],dict(count=1,eligible=1))

    def test_uncertainty_is_computed_over_paired_groups_with_separate_class_strata(self):
        y=np.zeros((16,16),bool); y[3:10,3:10]=True; known=np.ones_like(y)
        good=score_mask(y,y,known); bad=score_mask(y,np.zeros_like(y),known)
        rows=[dict(id=str(i),group=f'g{i//2}',source_id=f's{i}',class_reviewed=i<8,
                   class_id=2,baseline=bad,candidate=good) for i in range(10)]
        report=summarize_pairs(rows,seed=12)
        self.assertEqual(report['independent_groups'],5)
        self.assertEqual(len(report['by_source']),10)
        self.assertEqual(report['by_class']['2']['groups'],4)
        self.assertEqual(report['macro']['dice']['delta_ci95'],[1.,1.])
        self.assertNotIn('delta_ci95',report['by_class']['2']['macro']['dice'])
        self.assertNotIn('delta_ci95',summarize_pairs(rows,independent=False)['macro']['dice'])

    def test_confirmed_false_positive_is_a_local_empty_target_with_its_own_p0(self):
        region=self.session(self.source(1))
        p0=np.zeros_like(region.valid); p0[5:11,3:7]=True
        region.set_proposals([p0],{'model':'fixture','points':[[4,6,1]]},scores=[.61])
        region.reject_proposal(0,false_positive=True)
        region.set_proposals([~p0],{'model':'fixture'})
        region.reject_proposal(0)
        region.save(self.project)
        dest=self.root/'fp'
        doc=build_snapshot(self.project,dest)
        self.assertEqual(doc['counts']['false_positives'],1)
        row=doc['samples'][0]
        data=load_sample(dest,row)
        self.assertEqual(row['disposition'],'false_positive')
        self.assertEqual(row['score'],.61)
        self.assertFalse(data['target'].any())
        np.testing.assert_array_equal(data['known'],p0)
        np.testing.assert_array_equal(data['baseline'],p0)
        self.assertEqual(row['review_delta']['removed_pixels'],int(p0.sum()))
        bad=dict(row,points=[[0,0,1]])
        with self.assertRaises(ValueError):
            load_sample(dest,bad)

    def test_unresolved_ambiguous_pixels_are_unknown_even_for_fully_checked_region(self):
        region=self.session(self.source(1))
        ident,good=self.label(region)
        amb,ambiguous=self.label(region,14)
        region.select(amb); region.set_ambiguous_crossing(True)
        region.set_shape_complete(True)
        region.save(self.project)
        dest=self.root/'crossing'
        doc=build_snapshot(self.project,dest)
        self.assertEqual(doc['exclusion_counts']['ambiguous_crossing'],1)
        self.assertEqual(doc['samples'][0]['object_id'],ident)
        data=load_sample(dest,doc['samples'][0])
        self.assertFalse(data['known'][ambiguous].any())
        np.testing.assert_array_equal(data['target'],good)

    def test_duplicate_tiff_and_shared_experiment_cannot_land_in_different_splits(self):
        a=self.source(1,'A')
        self.completed(a)
        copy=self.root/'copy.tif'
        copy.write_bytes(Path(a['path']).read_bytes())
        b=add_sources(self.project,[copy])[0]
        b['experiment_id']='B'
        self.completed(b)
        c=self.source(2,'B'); self.completed(c)
        self.completed(self.source(3,'C'))
        self.completed(self.source(4,'D'))
        doc=inspect_readiness(self.project)
        group=next(g for g in doc['groups'] if a['id'] in g['source_ids'])
        self.assertEqual(set(group['source_ids']),{a['id'],b['id'],c['id']})
        self.assertEqual(doc['exclusion_counts']['overlapping_native_view'],1)
        self.assertEqual(doc['counts']['groups'],3)

    def test_recorded_experiment_ids_override_legacy_source_fallback_and_pin_manual_membership(self):
        from src.desktop.segmentation_groups import save_groups, read_groups
        a,b,c=self.source(1,'Acquisition-A'),self.source(2),self.source(3)
        for source in (a,b,c): self.completed(source)
        self.project.datasets.append(dict(id='metadata-only',source_id=a['id'],experiment_id='Preparation-B'))
        legacy=inspect_readiness(self.project)
        self.assertEqual(legacy['counts']['unknown_experiment_sources'],2)
        self.assertEqual(legacy['counts']['experiments'],2)
        save_groups(self.project,{a['id']:'Experiment-X',b['id']:'Experiment-X'},None)
        doc=build_snapshot(self.project,self.canonical/'Snapshot_001')
        self.assertEqual(doc['experiment_grouping']['sha256'],read_groups(self.project.workspace)['sha256'])
        self.assertEqual(doc['counts']['unknown_experiment_sources'],1)
        self.assertEqual(doc['counts']['conflicting_experiment_sources'],1)
        rows={s['source_id']:s for s in doc['samples']}
        self.assertEqual(rows[a['id']]['group'], rows[b['id']]['group'])
        self.assertEqual(rows[c['id']]['experiment_status'],'unknown')
        self.assertIsNone(rows[c['id']]['experiment_id'])
        self.assertEqual(rows[a['id']]['experiment_ids'],['Acquisition-A','Experiment-X','Preparation-B'])
