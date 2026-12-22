"""Exercise actual camera-grid annotation, scene replay and split pinning on generated inputs."""
import json
from pathlib import Path
import unittest

import numpy as np
import tifffile

from src.app_settings import PipelineCancelled
from src.desktop import mask_library as library, synthetic_generation as generation
from src.desktop.project import Project
from src.desktop.segmentation_snapshot import build_snapshot, load_sample, load_snapshot
from src.desktop.service import add_sources
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region, TrainingEditor
from src.desktop.qt import QtWidgets
from src.synthetic_engine import render
from tools.test_workspace import TemporaryWorkspace


def reviewed(project, root, index):
    image = np.full((144, 160), 1900+index, np.uint16)
    masks = []
    for y, length in ((33, 78), (104, 68)):
        mask = np.zeros_like(image, bool)
        mask[y-2:y+3, 40:40+length] = True
        masks.append(mask)
        image[mask] = 48000 - 100*y
    path = root/f'input_{index}.tif'
    tifffile.imwrite(path, image)
    source = add_sources(project, [path])[0]
    session = AnnotationSession(*read_annotation_region(
        project, dict(kind='source',id=source['id']), 0, 0, (0,0,160,144)))
    for mask in masks:
        session.create_object(mask)
        session.set_class(1)
        session.confirm()
    session.set_complete(True)
    session.save(project)
    return session


def compose(project, session):
    ids = library.add_objects(project, session)
    scene = generation.blank_scene(192, 192)
    for ident in ids:
        scene['layers'].append(generation.add_layer(scene,library.load_item(project,ident)))
    scene['layers'][1]['angle'] = 90.
    return scene


class GenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = TemporaryWorkspace()
        self.root = Path(temp.__enter__())
        self.addCleanup(temp.__exit__, None, None, None)
        self.project = Project.create(self.root/'Project/project.json')
        self.session = reviewed(self.project, self.root, 1)
        self.scene = compose(self.project,self.session)

    def test_fresh_export_full_visibility_and_replay(self):
        folder = generation.generate_batch(self.project,self.scene)
        tile = folder/'Tile_001'
        recipe = json.loads((tile/'recipe.json').read_bytes())
        self.assertEqual(len(recipe['crossings']),1)
        self.assertTrue(recipe['contains_synthetic_signal'])
        for entry in recipe['layers']:
            library.archive_item(self.project,entry['id'])
        again = generation.load_scene(tile)
        result = render(again['background'],again['layers'],mode=again['mode'],valid=again['valid'])
        for key in ('image','foreground','overlaps'):
            np.testing.assert_array_equal(result[key],tifffile.imread(tile/f'{key}.tif'))
        self.assertEqual(result['image'].dtype,np.uint16)
        self.assertTrue((result['masks'][0] & result['masks'][1]).any())
        self.assertFalse((result['visible'][0] & result['visible'][1]).any())
        self.assertTrue(all(v['exclusive_signal_px']>0 for v in recipe['layers']))
        (folder/'inputs/Donor_001.tif').write_bytes(b'broken')
        with self.assertRaises(ValueError):
            generation.load_scene(tile)

    def test_real_copy_keeps_foreign_objects_and_ignore_out_of_supervision(self):
        session = self.session
        session.paint([(18,14)],5,target='ignore')
        original = session.image.copy()
        first,second = session.objects
        scene = generation.scene_from_session(self.project,session,[first])
        self.assertFalse(scene['valid'][14,18])
        self.assertFalse(scene['valid'][session.objects[second]['mask']].any())
        self.assertFalse(np.array_equal(scene['background'],original))
        inserted = render(scene['background'],scene['layers'],mode='replace',valid=scene['valid'])
        np.testing.assert_array_equal(inserted['masks'][0],session.objects[first]['mask'])
        np.testing.assert_array_equal(session.image,original)
        np.testing.assert_array_equal(inserted['image'][session.objects[second]['mask']],
                                      original[session.objects[second]['mask']])
        self.assertEqual(self.project.datasets,[])
        kept = generation.scene_from_session(self.project,session,[])
        np.testing.assert_array_equal(kept['background'],original)
        self.assertEqual(kept['layers'],[])

    def test_seeded_crossing_and_cancellation(self):
        seen = []
        options = dict(count=3,seed=97,crossing_angle=60,random_count=(2,2),gain_jitter=.12)
        with self.assertRaises(PipelineCancelled):
            generation.generate_batch(self.project,self.scene,progress=lambda n,total: seen.append(n),
                                      cancelled=lambda: bool(seen),**options)
        self.assertEqual(seen,[1])
        root = Path(self.project.workspace)/'synthetic'
        self.assertFalse(list(root.glob('Generation_*')))
        self.assertFalse(list(root.glob('.staging-*')))
        a,b = [generation.generate_batch(self.project,self.scene,**options) for _ in range(2)]
        self.assertNotEqual(a,b)
        self.assertEqual((a/'manifest.json').read_bytes(),(b/'manifest.json').read_bytes())
        docs = [json.loads(p.read_bytes()) for p in a.glob('Tile_*/recipe.json')]
        self.assertEqual(len(docs),3)
        self.assertTrue(all(len(doc['crossings'])==1 for doc in docs))
        self.assertGreater(len({doc['layers'][0]['angle'] for doc in docs}),1)

    def test_uncalibrated_or_different_variant_cannot_mix_with_known_layer(self):
        donor=self.scene['layers'][0]
        for key,value in [('pixel_source','active'),('channel',2),('pixel_size_um',.237)]:
            with self.assertRaises(ValueError):
                generation.add_layer(self.scene,dict(donor,metadata={**donor['metadata'],key:value}))

    def test_forced_crossing_requires_one_contact_and_two_arms_on_both_fibers(self):
        a = np.zeros((21, 21), bool)
        b = np.zeros_like(a)
        a[10, 1:20] = b[1:20, 10] = True
        hit = dict(first=1, second=0, angle_deg=15.)
        result = dict(masks=[a, b], crossings=[hit])
        self.assertTrue(generation.verified_crossing(result, {0, 1}, 15))
        self.assertFalse(generation.verified_crossing(result, {0, 1}, 30))
        self.assertFalse(generation.verified_crossing(dict(result, crossings=[hit, hit]), {0, 1}, 15))
        b[:10] = False
        self.assertFalse(generation.verified_crossing(result, {0, 1}, 15))

    def test_stale_session_or_nested_project_blocks_generation(self):
        from src.desktop.project import ProjectRevisionError
        root = Path(self.project.workspace) / 'synthetic'
        with self.assertRaises(ProjectRevisionError):
            generation.generate_batch(self.project, self.scene,
                                      progress=lambda *_: self.project.block_writes())
        self.assertEqual(list(root.glob('Generation_*')), [])
        self.assertEqual(list(root.glob('.staging-*')), [])
        current = Project.load(self.project.path)
        (root / 'project.json').write_text('{}', encoding='utf8')
        with self.assertRaises(ValueError):
            generation.generate_batch(current, self.scene)
        self.assertEqual(list(root.glob('Generation_*')), [])

    def test_lost_signal_and_perfect_overlap_are_reported(self):
        first = self.scene['layers'][0]
        self.scene['layers'][:] = [first, dict(first)]
        folder = generation.generate_batch(self.project, self.scene)
        stats = json.loads((folder/'manifest.json').read_bytes())['counts']
        self.assertEqual(stats['no_exclusive_signal'], 2)
        self.assertEqual(stats['tiles_with_overlaps'], 1)
        for layer in self.scene['layers']:
            self.assertFalse(layer['locked'])
        first['locked'] = True
        folder = generation.generate_batch(self.project, self.scene, count=3, seed=7, crossing_angle=45)
        for tile in folder.glob('Tile_*'):
            saved = generation.load_scene(tile)['layers'][0]
            self.assertTrue(saved['locked'])
            for key in ('angle', 'x', 'y'):
                self.assertEqual(first[key], saved[key])

    def test_editor_confirmation_and_explicit_add(self):
        editor = TrainingEditor(self.project)
        self.addCleanup(editor.close)
        session = self.session
        editor.open_region(session.image,session.valid,session.context,restored=session)
        self.assertFalse(editor.library_auto.isChecked())
        for obj in session.objects:
            library.archive_item(self.project,library.item_from_session(self.project,session,obj)['id'])
        editor.library_save.click()
        self.assertEqual(len(library.list_items(self.project)),1,editor.status.text())
        session.select(next(iter(session.objects)))
        editor.library_auto.setChecked(True)
        editor.confirm_object()
        self.assertEqual(len(library.list_items(self.project)),2,editor.status.text())

    def test_only_called_train_sources_reach_snapshot(self):
        sessions=[self.session,reviewed(self.project,self.root,2),reviewed(self.project,self.root,3)]
        snapshots = Path(self.project.workspace)/'models/segmentation/Snapshots'
        real = build_snapshot(self.project,snapshots/'Snapshot_001')
        train = next(r['source_id'] for r in real['samples'] if r['split']=='train')
        selected = next(s for s in sessions if s.context['source_id']==train)
        batch = generation.generate_batch(self.project,compose(self.project,selected))
        dest = snapshots/'Snapshot_002'
        build_snapshot(self.project,dest,synthetic_generation=batch.name)
        full = load_snapshot(dest)
        extra = [s for s in full['samples'] if s.get('synthetic')]
        self.assertEqual(len(extra),2)
        self.assertEqual({s['split'] for s in extra},{'train'})
        self.assertEqual(real['groups'],full['groups'])
        x,y = [load_sample(dest,s)['target'] for s in extra]
        self.assertTrue((x&y).any())
        for row in extra:
            self.assertTrue(all(not (x&y)[j,i] for i,j,_ in row['points']))
        held = next(s for s in sessions if s.context['source_id']!=train)
        bad = generation.generate_batch(self.project,compose(self.project,held))
        with self.assertRaises(ValueError):
            build_snapshot(self.project,snapshots/'Snapshot_003',synthetic_generation=bad.name)
