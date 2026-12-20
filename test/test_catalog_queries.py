"""Contract for exact, bounded catalog queries on a synthetic saved project."""
import itertools
from pathlib import Path
import tempfile
import unittest

from src.desktop.project import atomic_json
from src.desktop.project_catalog import CatalogError, ProjectCatalog


class CatalogQueryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'project.json'
        self.source_id = "s'ource א"
        self.dataset_id = 'x? №1'
        self.document = dict(
            schema_version=1,
            sources=[dict(id=self.source_id, name='s', path='s.tif'), dict(id='other'), {}],
            datasets=[
                dict(id=self.dataset_id, source_id=self.source_id, status='', name='d'),
                dict(id='other', source_id=self.source_id, status='ready'),
                dict(id='third', source_id='other', status=''),
                {},
            ],
            history=[
                dict(action='review', dataset_id=self.dataset_id, index=1),
                dict(action='edit', dataset_id=self.dataset_id),
                dict(action='review', dataset_id='other'),
                dict(action='review', dataset_id=self.dataset_id, index=2),
                {},
            ],
        )
        atomic_json(self.path, self.document)
        self.catalog = ProjectCatalog(self.path)
        self.catalog.synchronize()

    def test_all_exact_filter_combinations_match_manifest_order(self):
        for kind, choices, alias in (
            ('sources', dict(source_id=self.source_id), 'source_id'),
            ('datasets', dict(dataset_id=self.dataset_id, status='', source_id=self.source_id), 'dataset_id'),
            ('history', dict(dataset_id=self.dataset_id, action='review'), None),
        ):
            for size in range(len(choices) + 1):
                for subset in itertools.combinations(choices.items(), size):
                    filters = dict(subset)
                    with self.subTest(kind=kind, filters=filters):
                        expected = [
                            row for row in self.document[kind]
                            if all(row.get('id' if key == alias else key) == value
                                   for key, value in subset)
                        ]
                        self.assertEqual(self.catalog.records(kind, **filters), expected)
                        self.assertEqual(self.catalog.records(kind, **filters, offset=1, limit=1),
                                         expected[1:2])

    def test_linked_records_keep_numbers_and_ignore_empty_unknown_and_repeated_ids(self):
        for kind, key, name, path in (
            ('sources', self.source_id, 's', 's.tif'),
            ('datasets', self.dataset_id, 'd', None),
        ):
            with self.subTest(kind=kind):
                ids = (None, '', 'missing', key, key, 'other')
                self.assertEqual(self.catalog.linked_records(kind, iter(ids)), {
                    key: dict(id=key, number=1, name=name, path=path),
                    'other': dict(id='other', number=2, name=None, path=None),
                })
                self.assertEqual(self.catalog.linked_records(kind, []), {})
        with self.assertRaises(KeyError):
            self.catalog.linked_records('history', ['other'])
        self.path.write_bytes(self.path.read_bytes() + b' ')
        with self.assertRaises(CatalogError):
            self.catalog.linked_records('sources', ['other'])

    def test_edit_and_trim_all_tables(self):
        for kind in ('sources', 'datasets', 'history'):
            self.document[kind] = [dict(self.document[kind][0], extra=True)]
        atomic_json(self.path, self.document)
        self.assertTrue(self.catalog.synchronize())
        self.assertEqual(self.catalog.status()['state'], 'current')
        for kind in ('sources', 'datasets', 'history'):
            self.assertEqual(self.catalog.records(kind), self.document[kind])
        self.assertFalse(self.catalog.synchronize())
