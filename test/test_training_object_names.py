"""Readable labels survive annotation history, migration, and training export."""
import csv
import json
from pathlib import Path
import unittest

import numpy as np

from tools.test_workspace import TemporaryWorkspace
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.training_annotations import AnnotationSession


class ObjectNameTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('ru')
        self.session = AnnotationSession(np.zeros((4, 5), np.uint8))

    def test_numbers_survive_deletions_undo_and_reopening(self):
        first = self.session.create_object()
        second = self.session.create_object()
        self.assertEqual(self.session.object_display_name(first), 'Объект 1')
        self.session.delete_object(second)
        self.session.undo()
        self.assertEqual(self.session.object_display_name(second), 'Объект 2')
        self.session.redo()
        with TemporaryWorkspace() as tmp:
            project = Project.create(Path(tmp) / 'project.json')
            loaded = AnnotationSession.load(self.session.save(project))
            self.assertEqual(loaded.object_display_name(loaded.create_object()), 'Объект 3')

    def test_rename_roundtrip_preserves_review_uuid_and_class(self):
        ident = self.session.create_object(mask=np.ones(self.session.image.shape, bool))
        self.session.set_class(0)
        self.session.confirm()
        self.session.set_complete(True)
        self.assertTrue(self.session.rename_object(' Волокно A '))
        self.assertTrue(self.session.complete)
        self.assertTrue(self.session.objects[ident]['reviewed'])
        self.session.undo()
        self.assertEqual(self.session.object_display_name(ident), 'Объект 1')
        self.session.redo()
        with TemporaryWorkspace() as tmp:
            root = Path(tmp)
            project = Project.create(root / 'project.json')
            loaded = AnnotationSession.load(self.session.save(project))
            loaded.export(root / 'export')
            with (root / 'export' / 'objects.csv').open(encoding='utf-8', newline='') as stream:
                self.assertEqual(next(csv.DictReader(stream)),
                                 dict(instance_id='1', object_id=ident, class_id='0',
                                      object_number='1', object_name='Волокно A'))
            imported = AnnotationSession.import_export(root / 'export')
            set_language('he')
            self.assertEqual(imported.object_display_name(ident), 'Волокно A')
            self.assertTrue(imported.rename_object(''))
            self.assertEqual(imported.object_display_name(ident), 'עצם 1')

    def test_legacy_drafts_and_exports_get_names_in_saved_order(self):
        with TemporaryWorkspace() as tmp:
            root = Path(tmp)
            project = Project.create(root / 'project.json')
            names = []
            for index in range(2):
                mask = np.zeros((4, 5), bool)
                mask[1, index] = True
                names.append(self.session.create_object(mask))
                self.session.set_class(index)
                self.session.confirm()
            draft = self.session.save(project)
            self.session.export(root / 'export')
            for folder, manifest, load in ((draft, 'annotation.json', AnnotationSession.load),
                                           (root / 'export', 'manifest.json', AnnotationSession.import_export)):
                with self.subTest(manifest=manifest):
                    path = folder / manifest
                    doc = json.loads(path.read_text(encoding='utf8'))
                    del doc['next_object_number']
                    for item in doc['objects']:
                        del item['number'], item['name']
                    for row in doc.get('instances', []):
                        del row['object_number'], row['object_name']
                    path.write_text(json.dumps(doc), encoding='utf8')
                    loaded = load(folder)
                    self.assertEqual([loaded.object_display_name(key) for key in names],
                                     ['Объект 1', 'Объект 2'])
                    self.assertEqual(loaded.object_display_name(loaded.create_object()), 'Объект 3')
