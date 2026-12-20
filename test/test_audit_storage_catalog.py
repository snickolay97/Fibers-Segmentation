"""Detect inconsistent but structurally healthy metadata indexes."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.desktop.project import Project
from src.desktop.project_catalog import CatalogError


class CatalogIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = Project.create(self.root/'project.json')
        self.project.sources = [dict(id='s', name='Source')]
        self.project.datasets = [dict(id='a', name='Alpha', source_id='s', flags=1),
                                 dict(id='b', name='Beta', source_id='s')]
        self.project.add_history('sample', dataset_id='a')
        self.catalog = self.project.catalog()

    def test_full_check_rejects_missing_moved_or_changed_rows_and_preserves_authority(self):
        raw = Path(self.project.path).read_bytes()
        for statement in ("DELETE FROM datasets WHERE dataset_id='b'",
                          "UPDATE datasets SET source_id='another' WHERE position=0",
                          "UPDATE sources SET position=5",
                          "UPDATE history SET payload_json='{}'"):
            with self.subTest(statement=statement):
                with closing(sqlite3.connect(self.catalog.path)) as db, db:
                    self.assertEqual(db.execute(statement).rowcount, 1)
                damaged = self.catalog.path.read_bytes()
                self.assertEqual(self.catalog.status()['state'], 'unavailable')
                with self.assertRaises(CatalogError):
                    self.catalog.synchronize()
                with self.assertRaises(CatalogError):
                    self.catalog.backup(self.root/('copy'+str(len(list(self.root.iterdir())))))
                self.assertEqual(self.catalog.path.read_bytes(), damaged)
                result = self.catalog.rebuild()
                self.assertEqual((Path(result['preserved_catalog'])/self.catalog.path.name).read_bytes(), damaged)
                self.assertEqual(self.catalog.status()['state'], 'current')
                self.assertEqual(self.catalog.records('datasets'), self.project.datasets)
                self.assertEqual(Path(self.project.path).read_bytes(), raw)

    def test_numeric_and_boolean_values_are_distinct_json_types(self):
        self.project.datasets[0]['flags'] = True
        self.project.save()
        self.assertIs(self.catalog.records('datasets')[0]['flags'], True)
        self.assertEqual(self.catalog.status()['state'], 'current')
