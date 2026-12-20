"""A valid manifest snapshot alone cannot certify the rows returned by a query."""
from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import unittest

from src.desktop.project import Project
from src.desktop.project_catalog import CatalogError
from tools.project_database import main
from tools.test_workspace import TemporaryWorkspace


class CheckedCatalogPagesTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryWorkspace()
        self.addCleanup(work.cleanup)
        self.project = Project.create(Path(work.name) / 'project.json')
        self.project.sources = [dict(id='source', name='Sample')]
        self.project.datasets = [dict(id='one', source_id='source', status='ready'),
                                 dict(id='two', source_id='source', status='ready')]
        self.project.add_history('review', dataset_id='two')
        self.catalog = self.project.catalog()
        self.assertEqual(self.catalog.status()['state'], 'current')

    def test_cli_refuses_substituted_payload_without_rewriting_catalog_or_manifest(self):
        with closing(sqlite3.connect(self.catalog.path)) as connection, connection:
            connection.execute('UPDATE datasets SET payload_json=? WHERE position=1', (json.dumps(dict(id='wrong')),))
        before = self.catalog.path.read_bytes(), Path(self.project.path).read_bytes()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['--project', self.project.path, 'list', 'datasets', '--offset', '1'])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('error', json.loads(err.getvalue()))
        self.assertEqual(before, (self.catalog.path.read_bytes(), Path(self.project.path).read_bytes()))
        with self.assertRaises(CatalogError):
            self.catalog.records('datasets', status='ready')

    def test_filtered_page_detects_an_omitted_record(self):
        with closing(sqlite3.connect(self.catalog.path)) as connection, connection:
            connection.execute("UPDATE datasets SET status='pending' WHERE position=0")
        with self.assertRaises(CatalogError):
            self.catalog.records('datasets', status='ready', limit=1)

    def test_historical_links_do_not_return_replaced_names_or_missing_matches(self):
        with closing(sqlite3.connect(self.catalog.path)) as connection, connection:
            connection.execute("UPDATE sources SET name='wrong' WHERE position=0")
            connection.execute("UPDATE datasets SET dataset_id='other' WHERE position=1")
        for kind, ident in (('sources', 'source'), ('datasets', 'two')):
            with self.subTest(kind=kind), self.assertRaises(CatalogError):
                self.catalog.linked_records(kind, [ident])
