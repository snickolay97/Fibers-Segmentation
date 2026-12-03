"""Microscopy instance TIFFs enter the native annotation workflow as draft masks."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import tifffile

from src.desktop.microscopy_import import import_microscopy_instances
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession, list_sessions, reopen_active


class MicroscopyImportTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.path = self.folder / 'instance_ids.tiff'
        self.image = np.arange(72, dtype=np.uint8).reshape(8, 9)
        self.context = {'target': {'kind': 'source', 'id': 'microscope-field'},
                        'bounds': [14, 20, 23, 28]}

    def session(self, *, valid=None):
        return AnnotationSession(self.image, valid, self.context)

    def write(self, labels, axes='YX'):
        tifffile.imwrite(self.path, labels, photometric='minisblack', metadata={'axes': axes})

    def test_preserves_touching_ids_holes_and_disconnected_pixels_in_one_undo(self):
        labels = np.zeros(self.image.shape, dtype=np.uint32)
        labels[1:4, 1:4] = 17
        labels[2, 2] = 0
        labels[6, 6] = 17
        labels[1:4, 4:6] = 4_000_000_000
        self.write(labels)
        session = self.session()
        self.assertEqual(import_microscopy_instances(session, self.path), 2)
        self.assertEqual(len(session.objects), 2)
        first, second = session.objects.values()
        for obj, label in ((first, 17), (second, 4_000_000_000)):
            with self.subTest(label=label):
                np.testing.assert_array_equal(obj['mask'], labels == label)
                self.assertEqual(obj['mask'].dtype, np.bool_)
                self.assertIsNone(obj['class_id'])
                self.assertFalse(obj['reviewed'])
                self.assertFalse(obj['shape_reviewed'])
                self.assertEqual(obj['provenance'], {
                    'origin': 'microscopy_instance_map',
                    'source_instance_id': label,
                    'mask_tiff_name': self.path.name,
                    'mask_tiff_sha256': sha256(self.path.read_bytes()).hexdigest(),
                })
        self.assertFalse(session.complete)
        self.assertFalse(session.shape_complete)
        np.testing.assert_array_equal(session.image, self.image)
        self.assertTrue(session.undo())
        self.assertEqual(session.objects, {})
        self.assertFalse(session.can_undo)
        self.assertTrue(session.redo())
        self.assertEqual(set(session.objects), {first['id'], second['id']})

    def test_imported_masks_and_provenance_survive_save_and_reopen(self):
        labels = np.zeros(self.image.shape, dtype=np.uint16)
        labels[3:6, 5:8] = 4096
        self.write(labels)
        session = self.session()
        self.assertEqual(import_microscopy_instances(session, self.path), 1)
        project = Project.create(self.folder / 'project.json')
        saved = session.save(project)
        restored = AnnotationSession.load(saved)
        (obj,) = restored.objects.values()
        np.testing.assert_array_equal(obj['mask'], labels == 4096)
        self.assertEqual(obj['provenance']['source_instance_id'], 4096)
        self.assertEqual(obj['provenance']['mask_tiff_sha256'], sha256(self.path.read_bytes()).hexdigest())
        recorded = restored.feedback.by_id[obj['revision_id']]
        self.assertEqual(recorded['provenance'], obj['provenance'])
        self.assertFalse(obj['shape_reviewed'])

    def test_training_and_microscopy_drafts_for_the_same_region_reopen_independently(self):
        from src.desktop.service import add_sources
        from src.desktop.training_editor import read_annotation_region
        from src.desktop.training_navigation import restored_region

        project = Project.create(self.folder / 'study' / 'project.json')
        tiff = self.folder / 'field.tif'
        tifffile.imwrite(tiff, self.image)
        source = add_sources(project, [tiff])[0]
        target = {'kind': 'source', 'id': source['id']}
        bounds = [0, 0, 9, 8]
        image, valid, training_context = read_annotation_region(project, target, 0, 0, bounds)
        microscopy_region = read_annotation_region(project, target, 0, 0, bounds, microscopy=True)
        training = AnnotationSession(image, valid, training_context)
        microscopy = AnnotationSession(*microscopy_region)
        self.assertEqual(microscopy.context.get('workflow'), 'microscopy_2d')
        training_id = training.create_object(mask=image < 10)
        microscope_id = microscopy.create_object(mask=image > 60)
        training_path = training.save(project)
        microscope_path = microscopy.save(project)

        self.assertEqual((training_path.parent.name, training_path.name), ('Training', 'Annotation_001'))
        self.assertEqual((microscope_path.parent.name, microscope_path.name), ('Microscopy', 'Annotation_001'))
        self.assertEqual({item['path'] for item in list_sessions(project)}, {str(training_path)})
        self.assertEqual({item['path'] for item in list_sessions(project, microscopy.context)}, {str(microscope_path)})
        saves = [event['path'] for event in project.history if event['action'] == 'save_training_annotation']
        self.assertEqual(saves, [str(training_path), str(microscope_path)])
        for saved, original, ident in ((training_path, training, training_id),
                                       (microscope_path, microscopy, microscope_id)):
            reopened = reopen_active(project, saved)
            self.assertEqual(reopened.context, original.context)
            self.assertEqual(reopened.image_fingerprint, original.image_fingerprint)
            self.assertEqual(restored_region(project, image, valid, original.context)[-1].id, original.id)
            np.testing.assert_array_equal(reopened.objects[ident]['mask'], original.objects[ident]['mask'])

    def test_accepts_uint8_and_nonnegative_signed_integer_labels(self):
        for dtype in (np.uint8, np.int16, np.int32):
            with self.subTest(dtype=dtype):
                labels = np.zeros(self.image.shape, dtype=dtype)
                labels[2, 5] = 255
                self.write(labels)
                session = self.session()
                self.assertEqual(import_microscopy_instances(session, self.path), 1)
                (obj,) = session.objects.values()
                np.testing.assert_array_equal(obj['mask'], labels == 255)

    def test_rejects_unsupported_pixel_layout_and_types_before_any_edit(self):
        h, w = self.image.shape
        malformed = [
            ('wrong dimensions', np.ones((h, w - 1), np.uint8), 'YX'),
            ('transposed axes', np.ones((h, w), np.uint8), 'XY'),
            ('stack', np.ones((2, h, w), np.uint8), 'ZYX'),
            ('singleton plane', np.ones((1, h, w), np.uint8), 'ZYX'),
            ('float', np.ones((h, w), np.float32), 'YX'),
            ('bool', np.ones((h, w), np.bool_), 'YX'),
            ('wide integers', np.ones((h, w), np.uint64), 'YX'),
            ('negative label', -np.ones((h, w), np.int16), 'YX'),
            ('background only', np.zeros((h, w), np.uint8), 'YX'),
        ]
        for reason, labels, axes in malformed:
            with self.subTest(reason=reason):
                self.write(labels, axes)
                self.assert_rejected_on_pristine_session()

    def test_rejects_rgb_and_multiple_pages_even_with_a_matching_first_image(self):
        h, w = self.image.shape
        tifffile.imwrite(self.path, np.ones((h, w, 3), np.uint8), photometric='rgb')
        self.assert_rejected_on_pristine_session()

        with tifffile.TiffWriter(self.path) as tiff:
            tiff.write(np.ones((h, w), np.uint8), metadata={'axes': 'YX'})
            tiff.write(np.ones((h + 1, w), np.uint8), metadata={'axes': 'YX'})
        self.assert_rejected_on_pristine_session()

    def test_rejects_corrupt_file(self):
        self.path.write_bytes(b'This is not a TIFF.')
        self.assert_rejected_on_pristine_session()

    def test_rejects_label_image_declared_with_different_orientation(self):
        tifffile.imwrite(self.path, np.ones(self.image.shape, np.uint8),
                         photometric='minisblack', extratags=[(274, 'H', 1, 2, False)])
        self.assert_rejected_on_pristine_session()

    def test_rejects_mask_outside_valid_pixels_without_dropping_any_instances(self):
        labels = np.zeros(self.image.shape, dtype=np.uint8)
        labels[2:4, 2:4] = 5
        labels[5:7, 5:7] = 12
        self.write(labels)
        valid = np.ones(self.image.shape, dtype=bool)
        valid[6, 6] = False
        self.assert_rejected_on_pristine_session(self.session(valid=valid))

    def test_rejects_existing_objects_proposals_coverage_ignore_and_redo_states(self):
        labels = np.zeros(self.image.shape, dtype=np.uint8)
        labels[2:4, 2:4] = 5
        self.write(labels)
        mask = labels == 5

        edited = self.session()
        existing_id = edited.create_object(mask=mask)
        with self.assertRaises(ValueError):
            import_microscopy_instances(edited, self.path)
        self.assertEqual(set(edited.objects), {existing_id})

        proposals = self.session()
        proposals.set_proposals([mask], {'origin': 'model'})
        proposal_id = proposals.pending_proposals[0]['id']
        with self.assertRaises(ValueError):
            import_microscopy_instances(proposals, self.path)
        self.assertEqual(proposals.pending_proposals[0]['id'], proposal_id)

        coverage = self.session()
        coverage.set_shape_complete(True)
        with self.assertRaises(ValueError):
            import_microscopy_instances(coverage, self.path)
        self.assertTrue(coverage.shape_complete)

        ignored = self.session()
        ignored.paint([[1, 1]], 1, target='ignore')
        with self.assertRaises(ValueError):
            import_microscopy_instances(ignored, self.path)
        self.assertTrue(ignored.ignore[1, 1])

        redo = self.session()
        redo.create_object(mask=mask)
        self.assertTrue(redo.undo())
        with self.assertRaises(ValueError):
            import_microscopy_instances(redo, self.path)
        self.assertTrue(redo.redo())

    def test_rejects_tile_target(self):
        self.write(np.ones(self.image.shape, dtype=np.uint8))
        session = AnnotationSession(self.image, context={'target': {'kind': 'tile', 'id': 'tiles'}})
        self.assert_rejected_on_pristine_session(session)

    def test_rejects_excessive_instance_count_without_partial_import(self):
        labels = np.arange(1, 1026, dtype=np.uint16).reshape(25, 41)
        self.write(labels)
        session = AnnotationSession(np.zeros(labels.shape, np.uint8), context=self.context)
        self.assert_rejected_on_pristine_session(session)

    def test_rejects_dense_masks_that_exceed_the_region_memory_budget(self):
        labels = np.zeros((513, 513), np.uint16)
        labels[0, :512] = np.arange(1, 513, dtype=np.uint16)
        self.write(labels)
        session = AnnotationSession(np.zeros(labels.shape, np.uint8), context=self.context)
        self.assert_rejected_on_pristine_session(session)

    def test_preserves_previous_undo_history_of_an_empty_region(self):
        labels = np.ones(self.image.shape, dtype=np.uint8)
        self.write(labels)
        session = self.session()
        original = session.create_object(mask=labels == 1)
        session.delete_object(original)
        self.assertEqual(import_microscopy_instances(session, self.path), 1)
        self.assertTrue(session.undo())
        self.assertEqual(session.objects, {})
        self.assertTrue(session.undo())
        self.assertEqual(set(session.objects), {original})

    def test_accepts_all_ais_proposals_as_distinct_drafts_with_one_undo(self):
        labels = np.zeros(self.image.shape, np.uint8)
        labels[1:4, 1:4] = 1
        labels[1:4, 4:6] = 2
        session = self.session()
        ids = session.set_proposals([labels == 1, labels == 2], {'profile': 'microscopy'}, mode='ais')
        accepted = session.accept_microscopy_proposals()
        self.assertEqual([proposal for _, proposal in accepted], ids)
        self.assertEqual(session.pending_proposals, [])
        for label, (object_id, proposal_id) in enumerate(accepted, start=1):
            obj = session.objects[object_id]
            self.assertEqual(obj['proposal_id'], proposal_id)
            np.testing.assert_array_equal(obj['mask'], labels == label)
            self.assertIsNone(obj['class_id'])
            self.assertFalse(obj['reviewed'])
            self.assertFalse(obj['shape_reviewed'])
            revision = session.feedback.by_id[obj['revision_id']]
            self.assertEqual(revision['kind'], 'accepted_as_draft')
            self.assertEqual(revision['proposal_revision_id'], session.feedback.generated[proposal_id]['id'])
        self.assertTrue(session.undo())
        self.assertFalse(session.can_undo)
        self.assertEqual(session.objects, {})
        self.assertEqual([proposal['id'] for proposal in session.pending_proposals], ids)
        self.assertTrue(session.redo())
        self.assertEqual(list(session.objects), [ident for ident, _ in accepted])

    def test_ais_batch_rejects_pixels_shared_between_proposals_or_existing_objects(self):
        first = np.zeros(self.image.shape, np.bool_)
        first[1:4, 1:4] = True
        second = np.zeros(self.image.shape, np.bool_)
        second[3:6, 3:6] = True
        for other_proposal in (True, False):
            with self.subTest(overlaps_pending_proposal=other_proposal):
                session = self.session()
                if not other_proposal:
                    session.create_object(mask=first)
                masks = [first, second] if other_proposal else [second]
                proposals = session.set_proposals(masks, {'profile': 'microscopy'}, mode='ais')
                state = (tuple(session.objects), len(session.feedback.events), session.can_undo)
                with self.assertRaises(ValueError):
                    session.accept_microscopy_proposals()
                self.assertEqual([item['id'] for item in session.pending_proposals], proposals)
                self.assertEqual((tuple(session.objects), len(session.feedback.events), session.can_undo), state)

    def test_ais_batch_rejects_non_ais_proposals(self):
        session = self.session()
        session.set_proposals([self.image > 0], {'profile': 'microscopy'}, mode='interactive')
        with self.assertRaises(ValueError):
            session.accept_microscopy_proposals()
        self.assertEqual(len(session.pending_proposals), 1)
        self.assertEqual(session.objects, {})

    def assert_rejected_on_pristine_session(self, session=None):
        session = self.session() if session is None else session
        with self.assertRaises(ValueError):
            import_microscopy_instances(session, self.path)
        self.assertEqual(session.objects, {})
        self.assertIsNone(session.selected_id)
        self.assertFalse(session.can_undo)


if __name__ == '__main__':
    unittest.main()
