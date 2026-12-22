"""Train-only synthetic augmentation, with frozen real groups and held-out examples."""
from hashlib import sha256
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.project import Project
from src.desktop.segmentation_snapshot import build_snapshot, inspect_readiness, load_sample, load_snapshot
from src.desktop.service import add_sources
from src.desktop.training_annotations import AnnotationSession
from src.desktop.training_editor import read_annotation_region


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


class SyntheticTrainingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = Project.create(self.root/'project'/'project.json')
        self.batch = self.root/'project'/'synthetic'/'Generation_001'
        self.batch.mkdir(parents=True)
        self.index = dict(format='solodata-synthetic-v1', samples=[])
        self.image = np.arange(24 * 32, dtype=np.uint16).reshape(24, 32)
        self.a = np.zeros_like(self.image, dtype=bool)
        self.a[11:13, 1:31] = True
        self.b = np.zeros_like(self.a)
        self.b[1:23, 13:17] = True

    def add_source(self, number):
        file = self.root/f'example{number}.tif'
        tifffile.imwrite(file, self.image + number)
        source = add_sources(self.project, [file])[0]
        for x in (0, 16):
            session = AnnotationSession(*read_annotation_region(
                self.project, dict(kind='source', id=source['id']), 0, 0, (x, 0, x+16, 24)))
            session.create_object(mask=self.a[:, x:x+16])
            session.confirm_shape()
            session.set_shape_complete(True)
            session.save(self.project)
        return dict(source_id=source['id'], source_sha256=checksum(file), experiment_id=None)

    def split(self):
        sources = [self.add_source(i) for i in range(3)]
        self.real = build_snapshot(self.project, self.root/'project/models/segmentation/Snapshots/Snapshot_001')
        self.donors = {g['split']:next(s for s in sources if s['source_id'] in g['source_ids'])
                       for g in self.real['groups']}
        return self.donors['train']

    def tile(self, source, second=None, background=None, masks=None, signal=1):
        name = f"Tile_{len(self.index['samples'])+1:03d}"
        tile = self.batch/name
        (tile/'masks').mkdir(parents=True)
        sources = [source]
        for entry in (second, background):
            if entry and entry not in sources:
                sources.append(entry)
        doc = dict(format='solodata-synthetic-tile-v1', sources=sources, background_source=background,
                   layers=[], files={}, pixel_source='original')
        valid = np.ones_like(self.a, dtype=np.uint8)
        valid[0] = 0
        unknown = np.zeros_like(valid)
        unknown[:, 0] = 1
        arrays = {'image.tif':self.image, 'valid.tif':valid, 'unknown.tif':unknown}
        for i, mask in enumerate(masks or [self.a, self.b], 1):
            doc['layers'].append(dict(id=f'layer{i}', class_id=1, source=source if i == 1 else second or source))
            if i == 1 or signal is not None:
                doc['layers'][-1]['exclusive_signal_px'] = 1 if i == 1 else signal
            arrays[f'masks/{i:04}.tif'] = mask.astype(np.uint8)
        for path, data in arrays.items():
            tifffile.imwrite(tile/path, data)
            doc['files'][path] = checksum(tile/path)
        (tile/'recipe.json').write_text(json.dumps(doc), encoding='utf8')
        self.index['samples'].append(dict(id=name, path=name, sha256=checksum(tile/'recipe.json')))
        self.write_index()
        return tile

    def write_index(self):
        (self.batch/'manifest.json').write_text(json.dumps(self.index),encoding='utf8')

    def test_full_targets_unique_prompts_immutable_split_and_shared_pixels(self):
        donor = self.split()
        self.tile(donor)
        default = inspect_readiness(self.project)
        self.assertNotIn('synthetic_samples', default['counts'])
        path = self.root/'augmented'
        probed = inspect_readiness(self.project, synthetic_generation=self.batch.name)
        doc = build_snapshot(self.project, path, synthetic_generation=self.batch.name)
        self.assertEqual(doc['counts'], probed['counts'])
        self.assertEqual(doc['test_lockbox'], self.real['test_lockbox'])
        self.assertEqual(doc['groups'], self.real['groups'])
        self.assertEqual(doc['counts']['synthetic_samples'], 2)
        self.assertEqual(doc['counts']['sources'], 3)
        self.assertEqual(doc['counts']['distinct_objects'], self.real['counts']['distinct_objects'])
        self.assertEqual([s for s in doc['samples'] if not s.get('synthetic')], self.real['samples'])
        self.batch.rename(self.root/'offline')
        selected = [s for s in load_snapshot(path)['samples'] if s.get('synthetic')]
        self.assertEqual(len(selected), 2)
        targets = []
        for record in selected:
            self.assertEqual(record['split'], 'train')
            data = load_sample(path, record)
            self.assertFalse(data['known'][0].any())
            self.assertFalse(data['known'][:, 0].any())
            self.assertTrue(np.array_equal(self.image, data['image']))
            targets.append(data['target'])
            for x, y, label in record['points']:
                self.assertEqual(bool(label), data['target'][y,x])
                self.assertTrue(self.a[y,x] ^ self.b[y,x])
        np.testing.assert_array_equal(targets[0] & targets[1], self.a & self.b)
        self.assertEqual(selected[0]['shared'], selected[1]['shared'])
        (path/selected[0]['shared']['path']).write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            load_snapshot(path)
        with self.assertRaises(ValueError):
            load_sample(path, selected[0])

    def test_mixed_sources_background_unknown_and_changed_bytes(self):
        good = self.split()
        self.tile(good, second=self.donors['validation'])
        self.tile(good, background=self.donors['test'])
        self.tile(good, background=dict(source_id=None, source_sha256=None))
        self.tile(dict(good, source_sha256='a'*64))
        self.tile(dict(good, experiment_id='not-assigned'))
        self.tile(good, masks=[self.a, self.a])
        with self.assertRaises(ValueError):
            build_snapshot(self.project, self.root/'excluded', synthetic_generation=self.batch.name)
        self.assertFalse((self.root/'excluded').exists())
        self.tile(good)
        doc = inspect_readiness(self.project, synthetic_generation=self.batch.name)
        self.assertEqual(doc['counts']['synthetic_skipped_tiles'], 6)
        self.assertEqual(doc['counts']['synthetic_samples'], 2)

    def test_bad_checksum_and_paths_block_publication(self):
        tile = self.tile(self.split())
        for name in ('../Generation_001', str(self.batch)):
            with self.assertRaises(ValueError):
                inspect_readiness(self.project, synthetic_generation=name)
        row = self.index['samples'][0]
        row['path'] = '../Tile_001'
        self.write_index()
        with self.assertRaises(ValueError):
            inspect_readiness(self.project, synthetic_generation=self.batch.name)
        row['path'] = row['id']
        self.write_index()
        (tile/'masks'/'0002.tif').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            build_snapshot(self.project, self.root/'rejected', synthetic_generation=self.batch.name)
        self.assertFalse((self.root/'rejected').exists())

    def test_no_signal_on_even_one_layer_excludes_whole_scene(self):
        good = self.split()
        self.tile(good, signal=None)
        self.tile(good, signal=0)
        self.tile(good)
        result = build_snapshot(self.project, self.root/'visible', synthetic_generation=self.batch.name)
        self.assertEqual(result['counts']['synthetic_samples'], 2)
        self.assertEqual(result['counts']['synthetic_skipped_tiles'], 2)
        self.assertEqual(result['synthetic']['skipped'], {'no_exclusive_signal':2})
        self.assertEqual(result['synthetic']['tiles'][0]['name'], 'Tile_003')

    def test_demo_and_insufficient_forbidden(self):
        self.tile(self.add_source(0))
        for demo in (False, True):
            with self.assertRaises(ValueError):
                inspect_readiness(self.project, allow_within_source_demo=demo, synthetic_generation=self.batch.name)

    def test_fraction_cap_selects_whole_tiles(self):
        good = self.split()
        for _ in range(3):
            self.tile(good)
        options = dict(synthetic_generation=self.batch.name, synthetic_percent=50)
        details = inspect_readiness(self.project, **options)
        self.assertEqual(details['counts']['split_train'], 4)
        self.assertEqual(details['counts']['synthetic_tiles'], 1)
        self.assertEqual(details['counts']['synthetic_skipped_tiles'], 2)
        result = build_snapshot(self.project, self.root/'limited', **options)
        self.assertEqual([t['id'] for t in details['synthetic']['tiles']],
                         [t['id'] for t in result['synthetic']['tiles']])

    def test_panel_opt_in_only_for_new_snapshot(self):
        from src.desktop.qt import QtWidgets
        from src.desktop.segmentation_panel import SegmentationPanel
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        parent = QtWidgets.QDialog()
        parent.project = self.project
        self.tile(self.split())
        panel = SegmentationPanel(parent)
        panel.refresh()
        with patch.object(panel, '_command') as launch:
            panel.readiness.click()
            launch.assert_called_with('readiness', [])
            panel.synthetic.setCurrentIndex(1)
            panel.snapshot.click()
            launch.assert_called_with('snapshot', ['--synthetic-generation', self.batch.name])
            panel.synthetic_share.setCurrentIndex(1)
            panel.readiness.click()
            launch.assert_called_with('readiness', ['--synthetic-generation', self.batch.name, '--synthetic-percent','20'])
        parent.deleteLater()
        app.processEvents()

    def test_operator_can_read_synthetic_skip_counts_in_all_languages(self):
        from src.desktop.i18n import get_language, set_language, tr
        from src.desktop.segmentation_panel import SegmentationPanel
        from src.desktop.segmentation_messages import operator_error
        from src.desktop.synthetic_training import _EMPTY, _INVALID, _SPLIT
        self.addCleanup(set_language,get_language())
        good = self.split()
        self.tile(good)
        self.tile(good,signal=0)
        result = inspect_readiness(self.project, synthetic_generation=self.batch.name)
        for lang in ('en','ru','he'):
            set_language(lang)
            summary = SegmentationPanel._count_text(None, result)
            self.assertIn(self.batch.name,summary)
            self.assertIn(tr('No separate signal')+' 1',summary)
            if lang != 'en':
                self.assertNotIn('No separate signal',summary)
                for message in (_EMPTY, _INVALID, _SPLIT):
                    self.assertNotEqual(operator_error(message,lang),message)

    def test_generated_crossing_cli_and_viewer(self):
        from src.desktop import mask_library, synthetic_generation
        from src.desktop.i18n import tr
        from src.desktop.qt import QtWidgets
        from src.desktop.segmentation_snapshot_view import TrainingSnapshotViewer
        from tools.segmentation_training import main
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        donors = {}
        for i in range(3):
            raw = np.full((64,64), 11+i, dtype=np.uint8)
            mask = np.zeros_like(raw, dtype=bool)
            mask[30:34,9:55] = True
            raw[mask] = 140
            file = self.root/f'fiber{i}.tif'
            tifffile.imwrite(file,raw)
            source = add_sources(self.project,[file])[0]
            target = dict(kind='source', id=source['id'])
            session = AnnotationSession(*read_annotation_region(self.project,target,0,0,(0,0,64,64)))
            session.create_object(mask=mask)
            session.set_class(1)
            session.confirm()
            session.set_complete(True)
            session.save(self.project)
            donors[source['id']] = mask_library.add_objects(self.project,session)[0]
        split = inspect_readiness(self.project)
        donor = next(r['source_id'] for r in split['samples'] if r['split']=='train')
        scene = synthetic_generation.blank_scene(96,96)
        item = mask_library.load_item(self.project,donors[donor])
        for angle in (0,90):
            layer = synthetic_generation.add_layer(scene,item)
            scene['layers'].append(dict(layer,angle=angle))
        generation = synthetic_generation.generate_batch(self.project,scene)
        output = StringIO()
        with redirect_stdout(output):
            code = main(['snapshot','--project',str(self.project.path),'--synthetic-generation',generation.name])
        self.assertEqual(code,0)
        doc = load_snapshot(json.loads(output.getvalue().splitlines()[-1])['path'])
        self.assertEqual(doc['counts']['synthetic_samples'],2)
        parent = QtWidgets.QDialog()
        parent.project = self.project
        viewer = TrainingSnapshotViewer(parent)
        viewer.refresh()
        row = next(i for i,r in enumerate(doc['samples']) if r.get('synthetic'))
        viewer.examples.setCurrentCell(row,0)
        app.processEvents()
        self.assertIn(tr('Synthetic tile'),viewer.examples.item(row,0).text())
        self.assertIsNotNone(viewer.target_view._base_image)
        parent.deleteLater()
        app.processEvents()
