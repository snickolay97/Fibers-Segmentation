"""Project-local fiber crops, review rules, traceability and catalogue recovery."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import mask_library as library
from src.desktop.i18n import get_language, set_language, tr
from src.desktop.project import Project
from src.desktop.segmentation_groups import save_groups
from src.desktop.service import add_sources, tile_records
from src.desktop.storage_names import filesystem_path
from src.desktop.training_annotations import AnnotationSession, reopen_active
from src.desktop.training_editor import read_annotation_region


class LongDonorPathTests(unittest.TestCase):
    def test_import_staging_and_donor_payload_exceed_windows_path_limit(self):
        # Keep the published paths short enough for ordinary Windows consumers.
        with tempfile.TemporaryDirectory(dir=filesystem_path(Path.cwd())) as temp:
            root = Path.cwd()/Path(temp).name
            folder = root/('p' * max(1, 215 - len(str(root).encode('utf-16-le'))//2))
            project = Project.create(folder/'project.json')
            image = np.zeros((32, 48), np.uint16)
            image[8:11, 5:41] = 60232
            original = root/'sample_donor.tif'
            tifffile.imwrite(original, image)
            source, = add_sources(project, [original])
            expected = folder/'sources'/original.name
            self.assertEqual(source['path'], str(expected))
            self.assertEqual(Project.load(project.path).sources[0]['path'], str(expected))
            self.assertEqual(expected.read_bytes(), original.read_bytes())
            self.assertFalse(list(expected.parent.glob('.import_*')))
            session = AnnotationSession(*read_annotation_region(
                project, dict(kind='source', id=source['id']), 0, 0, [0, 0, 48, 32]))
            session.create_object(mask=image > 0)
            session.set_class(1)
            session.confirm()
            ident, = library.add_objects(project, session)
            self.assertEqual(library.load_item(project, ident)['area_px'], int((image > 0).sum()))


class MaskLibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=filesystem_path(Path.cwd()))
        self.addCleanup(folder.cleanup)
        self.root = Path.cwd()/Path(folder.name).name
        self.project = Project.create(self.root/'project'/'project.json')
        self.directory = Path(self.project.workspace)/'mask_library'
        self.db = self.directory/'library.sqlite3'
        self.mask = np.zeros((32, 52), bool)
        self.mask[10:15, 8:42] = True
        self.image = np.full((40, 60), 500, np.uint16)
        self.image[3:35, 7:59][self.mask] = 53001
        self.image[13, 15] = 1372
        self.image[12, 21] = 0
        tifffile.imwrite(self.root/'demo.tif', self.image)
        self.source = add_sources(self.project, [self.root/'demo.tif'])[0]
        self.target = dict(kind='source', id=self.source['id'])
        self.session = self.region()

    def region(self, target=None):
        return AnnotationSession(*read_annotation_region(
            self.project, target or self.target, 0, 0, [7, 3, 59, 35]))

    def add(self, mask=None, *, session=None, approved=True, class_id=1):
        s = session or self.session
        key = s.create_object(mask=self.mask if mask is None else mask)
        s.set_class(class_id)
        if approved:
            s.confirm()
        return key

    def test_current_native_crop_without_writes_and_round_trip_with_exact_repeated_review(self):
        self.project.settings['pixel_size_um'] = 0.25
        self.project.save()
        save_groups(self.project, {self.source['id']: 'group-1'}, None)
        key = self.add()
        self.session.rename_object('Donor 1')
        self.session.set_complete(True)
        saved = self.session.save(self.project)
        current = reopen_active(self.project, saved)
        originals = (self.project.path, self.source['path'], saved/'annotation.json')
        before = [filesystem_path(p).read_bytes() for p in originals]
        self.assertEqual(library.list_items(self.project), [])
        preview = library.item_from_session(self.project, current, key)
        self.assertFalse(self.directory.exists())
        ids = library.add_objects(self.project, current, [key, key])
        self.assertEqual(ids, [preview['id']])
        self.assertEqual(ids, library.add_objects(self.project, current))
        listing = library.list_items(Project.load(self.project.path))
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]['name'], 'Donor 1')
        item = library.load_item(self.project, ids[0])
        meta = item['metadata']
        self.assertEqual(meta, preview['metadata'])
        self.assertEqual(meta['object_id'], key)
        self.assertEqual(meta['source_id'], self.source['id'])
        self.assertEqual(meta['source_sha256'], sha256(before[1]).hexdigest())
        self.assertEqual(meta['experiment_id'], 'group-1')
        self.assertEqual(meta['pixel_source'], 'original')
        self.assertEqual(meta['pixel_size_um'], 0.25)
        self.assertEqual(meta['crop_bounds'], [4, 6, 46, 19])
        self.assertEqual(meta['source_bounds'], [11, 9, 53, 22])
        self.assertTrue(meta['background_verified'])
        self.assertTrue(meta['axis_xy'])
        self.assertTrue(meta['length_px'])
        self.assertTrue(meta['widths_px'])
        self.assertAlmostEqual(meta['mean_width_px'], self.mask.sum()/meta['length_px'])
        self.assertEqual(item['background'], 500)
        self.assertFalse((item['background_mask'] & item['mask']).any())
        np.testing.assert_array_equal(item['image'], self.image[9:22, 11:53])
        np.testing.assert_array_equal(item['mask'], self.mask[6:19, 4:46])
        self.assertIsNone(item['peer_image'])
        self.assertEqual(before, [filesystem_path(p).read_bytes() for p in originals])

    def test_bulk_filters_and_explicit_batch_never_publishes_partial_result(self):
        a = self.add()
        other = np.zeros_like(self.mask)
        other[22:26, 10:45] = True
        b = self.add(other, approved=False)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session, [a, b])
        self.assertFalse(self.directory.exists())
        keys = library.add_objects(self.project, self.session)
        self.assertEqual(len(keys), 1)
        self.assertFalse(library.load_item(self.project, keys[0])['metadata']['background_verified'])
        self.session.set_class(0)
        self.session.confirm()
        self.assertEqual(keys, library.add_objects(self.project, self.session))
        self.session.set_class(1)
        self.session.confirm()
        self.assertEqual(len(library.add_objects(self.project, self.session)), 2)

    def test_archived_ids_replay_old_pixels_and_new_reviews_are_immutable(self):
        key = self.add()
        first, = library.add_objects(self.project, self.session)
        library.archive_item(self.project, first)
        self.assertEqual(library.list_items(self.project), [])
        old = library.load_item(self.project, first)
        self.assertEqual(library.add_objects(self.project, self.session), [first])
        self.session.paint([[19, 11]], 1, erase=True)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session, [key])
        self.session.confirm()
        new, = library.add_objects(self.project, self.session)
        self.assertNotEqual(first, new)
        self.assertEqual(library.load_item(self.project, new)['area_px'], old['area_px']-1)
        np.testing.assert_array_equal(library.load_item(self.project, first)['mask'], old['mask'])

    def test_locale_changes_labels_without_duplicating_a_review(self):
        self.add()
        self.addCleanup(set_language, get_language())
        ids = library.add_objects(self.project, self.session)
        for lang in ('ru', 'he', 'en'):
            set_language(lang)
            self.assertEqual(ids, library.add_objects(self.project, self.session))
            self.assertEqual(library.list_items(self.project)[0]['name'], tr('Object {number}', number=1))
            for key in library._TEXT:
                self.assertTrue(tr(key))
                if lang != 'en':
                    self.assertNotEqual(key, tr(key))

    def test_unreviewed_neighbour_and_ignore_ring_cannot_bias_background(self):
        key = self.add()
        self.session.ignore[7, 10] = True
        neighbor = np.zeros_like(self.mask)
        neighbor[6:9, 22:26] = True
        self.add(neighbor, approved=False)
        ident, = library.add_objects(self.project, self.session, [key])
        item = library.load_item(self.project, ident)
        ring = item['background_mask']
        self.assertTrue(item['ignore'][1, 6])
        self.assertFalse((ring & item['ignore']).any())
        self.assertFalse((ring & neighbor[6:19, 4:46]).any())
        self.assertTrue(item['valid'].all())

    def test_edge_disconnected_ambiguous_and_contaminated_inputs_are_excluded(self):
        edge = self.mask.copy()
        edge[10, 0:9] = True
        disconnected = self.mask.copy()
        disconnected[29, 10] = True
        for mask in (edge, disconnected):
            session = self.region()
            self.add(mask, session=session)
            with self.assertRaises(ValueError):
                library.add_objects(self.project, session)
        a = self.add()
        self.session.set_ambiguous_crossing(True)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session)
        self.session.set_ambiguous_crossing(False)
        self.session.confirm()
        self.session.ignore[9, 10] = True
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session)
        self.session.ignore[:] = False
        other = np.zeros_like(self.mask)
        other[15:21, 42] = True
        self.add(other, approved=False)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session, [a])
        self.assertFalse(self.directory.exists())

    def test_changed_source_or_superseded_annotation_cannot_become_donors(self):
        self.add()
        old = reopen_active(self.project, self.session.save(self.project))
        self.session.paint([[9, 11]], 1, erase=True)
        self.session.save(self.project)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, old)
        self.session.confirm()
        self.image[-1, -1] += 1
        tifffile.imwrite(self.source['path'], self.image)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session)
        self.assertFalse(self.directory.exists())

    def test_active_tile_keeps_exact_aligned_original_and_blocks_drawn_signal(self):
        from src.desktop.tile_edit import TileEdit, TileEditContext
        from src.tile_edits import tile_artifact_path
        # The private .edit-* folder is longer than the published Edit_001.
        # Exercise that difference while keeping the final tile paths portable.
        workspace = Path(self.project.workspace)
        pad = max(0, 201 - len(str(workspace).encode('utf-16-le'))//2)
        base = workspace/('tiles' + 'x'*pad)
        settings = PipelineSettings(target_size=128, overview_size=160)
        processed = (self.image >> 8).astype(np.uint8)
        SmartSlicer(settings=settings).slice(processed, self.image, np.zeros_like(processed), 'input', base)
        dataset = dict(id='sample', name='input', path=str(base), source_id=self.source['id'],
                       settings=settings.to_dict(), labels_dir=None)
        self.project.datasets.append(dataset)
        self.project.save()
        tile = next(row for row in tile_records(dataset) if not row['excluded'])
        target = dict(kind='tile', id='sample', tile_name=tile['filename'])
        s = self.region(target)
        self.add(session=s)
        ident, = library.add_objects(self.project, s)
        active = library.load_item(self.project, ident)
        self.assertEqual(active['pixel_source'], 'active')
        np.testing.assert_array_equal(active['peer_image'], self.image[9:22, 11:53])
        np.testing.assert_array_equal(active['image'], s.image[6:19, 4:46])
        edit = TileEdit(tile_artifact_path(base, tile, 'native_filename'),
                        TileEditContext(str(self.project.workspace), dataset['id'], str(base), tile, 'native'))
        edit.paint([(20, 15)], 1, 214)
        edit.save()
        drawn = self.region(target)
        self.add(session=drawn)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, drawn)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, s)
        original = self.region(dict(target, pixel_source='original'))
        self.add(session=original)
        self.assertIsNone(library.items_from_session(self.project, original)[0]['peer_image'])

    def test_foreign_database_is_never_replaced(self):
        self.add()
        self.directory.mkdir()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('CREATE TABLE some_table (id INTEGER PRIMARY KEY)')
        before = self.db.read_bytes()
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session)
        self.assertEqual(self.db.read_bytes(), before)

    def test_modified_pixels_and_missing_database_do_not_trigger_a_rebuild(self):
        self.add()
        ident, = library.add_objects(self.project, self.session)
        pixels = next(filesystem_path(self.directory/'objects').glob('*.npz'))
        pixels.write_bytes(b'damaged')
        with self.assertRaises(ValueError):
            library.load_item(self.project, ident)
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session)
        self.assertEqual(pixels.read_bytes(), b'damaged')
        self.db.rename(self.root/'lost.sqlite3')
        with self.assertRaises(ValueError):
            library.add_objects(self.project, self.session)
        self.assertFalse(self.db.exists())

    def test_catalogue_metadata_cannot_silently_reassign_a_donor(self):
        self.add()
        ident, = library.add_objects(self.project, self.session)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('UPDATE donors SET metadata=replace(metadata, ?,?)',
                       (self.source['id'], 'unrelated'))
        with self.assertRaises(ValueError):
            library.load_item(self.project, ident)
        with self.assertRaises(ValueError):
            library.list_items(self.project)
        with self.assertRaises(ValueError):
            library.load_item(self.project, '../other')

    def test_interrupted_batch_rolls_back_and_can_retry(self):
        self.add()
        second = np.zeros_like(self.mask)
        second[20:23, 8:33] = True
        self.add(second)
        publish = library.publish_new
        def fail_second(staged, path):
            if list(path.parent.glob('*.npz')):
                raise OSError('no space')
            publish(staged, path)
        with patch.object(library, 'publish_new', fail_second):
            with self.assertRaises(OSError):
                library.add_objects(self.project, self.session)
        self.assertEqual(library.list_items(self.project), [])
        self.assertEqual(len(library.add_objects(self.project, self.session)), 2)


if __name__ == '__main__':
    unittest.main()
