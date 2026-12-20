"""Relocated drafts keep exact pixels, review state and strict stale checks."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np
import tifffile

from tools.test_workspace import TemporaryWorkspace, copy_workspace
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession, image_fingerprint, reopen_active
from tools.verify_project_restore import forbid_roots


class TrainingRelocationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryWorkspace(prefix='draft_relocation_')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.old = self.root/'Original'
        self.new = self.root/'Restored'
        project = Project.create(self.old/'project.json')
        self.image = np.arange(24*32, dtype=np.uint16).reshape(24, 32)
        self.valid = np.ones(self.image.shape, bool)
        self.valid[:, -2:] = False
        self.context = dict(image_path=str(self.old/'tiles'/'native.png'),
            image_revision=[1, 2, 3], validity_path=str(self.old/'tiles'/'valid.png'),
            validity_revision=[4, 5, 6], source_id='source', dataset_id='dataset',
            target=dict(kind='tile', id='dataset', tile_name='tile.png'),
            local_bounds=[0, 0, 32, 24], bounds=[64, 48, 96, 72], channel=0, plane=0,
            active_edit=None, transform=dict(scale=1), source_offset=[64, 48])
        self.session = AnnotationSession(self.image, self.valid, self.context)
        mask = np.zeros(self.image.shape, bool)
        mask[2:8, 2:8] = True
        self.ident = self.session.create_object(mask=mask, provenance=dict(origin='manual', revision='immutable'))
        self.session.set_class(1)
        self.session.confirm()
        proposal = np.zeros(self.image.shape, bool)
        proposal[10:15, 10:15] = True
        self.session.set_proposals([proposal], dict(origin='model', model='fixture', score=0.7))
        self.saved = self.session.save(project)
        self.original_document = (self.saved/'annotation.json').read_bytes()
        copy_workspace(self.old, self.new)
        self.moved_draft = self.new/self.saved.relative_to(self.old)
        self.active = deepcopy(self.context)
        for key in ('image_path', 'validity_path'):
            self.active[key] = str(self.new/Path(self.context[key]).relative_to(self.old))
        self.active.update(image_revision=[7, 8, 9], validity_revision=[10, 11, 12])

    def load(self, *, image=None, valid=None, context=None, roots=None):
        return AnnotationSession.load(self.moved_draft,
            image=self.image if image is None else image,
            valid=self.valid if valid is None else valid,
            context=self.active if context is None else context,
            relocation_roots=(str(self.old),) if roots is None else roots, workspace=self.new)

    def test_relocation_reopens_exact_objects_and_proposals_without_old_root_access(self):
        with forbid_roots([self.old]) as attempts:
            restored = self.load()
        self.assertEqual(attempts, [])
        self.assertEqual(restored.id, self.session.id)
        self.assertEqual(restored.context, self.active)
        self.assertNotEqual(restored.image_fingerprint, self.session.image_fingerprint)
        np.testing.assert_array_equal(restored.image, self.image)
        np.testing.assert_array_equal(restored.valid, self.valid)
        np.testing.assert_array_equal(restored.objects[self.ident]['mask'], self.session.objects[self.ident]['mask'])
        self.assertTrue(restored.objects[self.ident]['reviewed'])
        self.assertEqual(restored.objects[self.ident]['class_id'], 1)
        self.assertEqual(restored.objects[self.ident]['provenance'], self.session.objects[self.ident]['provenance'])
        self.assertEqual(restored.pending_proposals[0]['provenance'], self.session.pending_proposals[0]['provenance'])
        np.testing.assert_array_equal(restored.pending_proposals[0]['mask'], self.session.pending_proposals[0]['mask'])
        self.assertEqual((self.saved/'annotation.json').read_bytes(), self.original_document)
        self.assertEqual((self.moved_draft/'annotation.json').read_bytes(), self.original_document)

    def test_save_retains_previous_context_and_reopens_strictly_at_current_location(self):
        restored = self.load()
        project = Project.load(self.new/'project.json')
        saved = restored.save(project)
        self.assertNotEqual(saved, self.moved_draft)
        doc = json.loads((saved/'annotation.json').read_text(encoding='utf8'))
        self.assertEqual(doc['context'], self.active)
        self.assertEqual(doc['relocation_history'][0]['previous_context'], self.context)
        self.assertEqual(doc['relocation_history'][0]['previous_image_fingerprint'], self.session.image_fingerprint)
        reloaded = AnnotationSession.load(saved, self.image, self.valid, self.active)
        self.assertEqual(reloaded.relocation_history, restored.relocation_history)
        changed = deepcopy(self.active)
        changed['image_revision'] = [100, 101, 102]
        with self.assertRaises(ValueError):
            AnnotationSession.load(saved, self.image, self.valid, changed,
                                   relocation_roots=(str(self.old),), workspace=self.new)

    def test_changed_native_pixels_or_validity_are_not_relocation(self):
        changed_image = self.image.copy()
        changed_image[0, 0] += 1
        changed_valid = self.valid.copy()
        changed_valid[0, 0] = False
        for arguments in (dict(image=changed_image), dict(valid=changed_valid)):
            with self.subTest(arguments=list(arguments)), self.assertRaises(ValueError):
                self.load(**arguments)

    def test_changed_acquisition_or_active_edit_is_not_relocation(self):
        for key, value in (('channel', 1), ('plane', 1), ('bounds', [65, 48, 97, 72]),
                           ('active_edit', 'Edit_002'), ('transform', dict(scale=2)),
                           ('source_id', 'different'), ('source_offset', [65, 48])):
            context = deepcopy(self.active)
            context[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load(context=context)

    def test_unknown_root_external_target_or_different_relative_location_is_rejected(self):
        with self.assertRaises(ValueError):
            self.load(roots=())
        with self.assertRaises(ValueError):
            self.load(roots=(str(self.root/'Unrelated'),))
        for key in ('image_path', 'validity_path'):
            for destination in (self.root/'External'/'native.png', self.new/'other'/'native.png'):
                context = deepcopy(self.active)
                context[key] = str(destination)
                with self.subTest(key=key, destination=destination), self.assertRaises(ValueError):
                    self.load(context=context)

    def test_same_path_revision_change_is_rejected_even_with_recorded_old_roots(self):
        context = deepcopy(self.context)
        context['image_revision'] = [77, 88, 99]
        with self.assertRaises(ValueError):
            self.load(context=context)

    def test_corrupt_saved_native_snapshot_cannot_be_hidden_by_correct_active_image(self):
        changed = self.image.copy()
        changed[0, 0] += 1
        tifffile.imwrite(self.moved_draft/'image.tif', changed)
        with self.assertRaises(ValueError):
            self.load()

    def test_corrupt_saved_validity_cannot_be_hidden_by_correct_active_ownership(self):
        archive = self.moved_draft/'masks.npz'
        with np.load(archive, allow_pickle=False) as data:
            masks = {key: data[key].copy() for key in data.files}
        masks['valid'][0, 0] = False
        np.savez_compressed(archive, **masks)
        with self.assertRaises(ValueError):
            self.load()

    def test_previous_external_locator_is_not_mapped_into_the_project(self):
        path = self.moved_draft/'annotation.json'
        original = json.loads(path.read_text(encoding='utf8'))
        for key in ('image_path', 'validity_path'):
            document = deepcopy(original)
            document['context'][key] = str(self.root/'External'/'source.png')
            document['image_fingerprint'] = image_fingerprint(self.image, self.valid, document['context'])
            path.write_text(json.dumps(document), encoding='utf8')
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load()

    def test_ordinary_project_load_and_reopen_active_resolve_copied_source_draft(self):
        from src.desktop.training_editor import read_annotation_region
        original = self.root/'SourceOriginal'
        restored_root = self.root/'SourceRestored'
        project = Project.create(original/'project.json')
        source_path = original/'sources'/'image.tif'
        source_path.parent.mkdir(exist_ok=True)
        tifffile.imwrite(source_path, self.image)
        source = dict(id='fixture-source', name='image.tif', path=str(source_path))
        project.sources.append(source)
        project.save()
        target = dict(kind='source', id=source['id'])
        image, valid, context = read_annotation_region(project, target, 0, 0, [0, 0, 32, 24])
        session = AnnotationSession(image, valid, context)
        mask = np.zeros(image.shape, bool)
        mask[2:5, 2:5] = True
        ident = session.create_object(mask=mask)
        saved = session.save(project)
        copy_workspace(original, restored_root)
        draft = restored_root/saved.relative_to(original)
        before = (draft/'annotation.json').read_bytes()
        with forbid_roots([original]) as attempts:
            restored_project = Project.load(restored_root/'project.json')
            reopened = reopen_active(restored_project, draft)
            restored_project.save()
            reopened_after_save = reopen_active(Project.load(restored_project.path), draft)
        self.assertEqual(attempts, [])
        self.assertEqual(reopened.context['image_path'], str(restored_root/'sources'/'image.tif'))
        self.assertEqual(reopened_after_save.image_fingerprint, reopened.image_fingerprint)
        np.testing.assert_array_equal(reopened.objects[ident]['mask'], mask)
        self.assertFalse(reopened.objects[ident]['reviewed'])
        self.assertEqual((draft/'annotation.json').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
