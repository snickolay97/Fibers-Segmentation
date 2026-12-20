"""Failed SQLite setup must release its handle without waiting for garbage collection."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from src.desktop.label_database import LabelDatabase
from src.desktop.project_catalog import ProjectCatalog


class DatabaseConnectionTests(unittest.TestCase):
    def test_corrupt_database_setup_closes_connection_and_preserves_bytes(self):
        real_connect = sqlite3.connect
        with tempfile.TemporaryDirectory(prefix='database_connections_') as directory:
            root = Path(directory)
            labels = LabelDatabase(root)
            catalog = ProjectCatalog(root / 'project.json')
            for store, connect in ((labels, labels.connect), (catalog, catalog._connect)):
                with self.subTest(database=store.path.name):
                    damaged = b'broken database fixture'
                    store.path.write_bytes(damaged)
                    opened = []

                    def capture_connection(*args, connections=opened, **kwargs):
                        connection = real_connect(*args, **kwargs)
                        connections.append(connection)
                        return connection

                    try:
                        with patch('sqlite3.connect', side_effect=capture_connection):
                            with self.assertRaises(sqlite3.DatabaseError):
                                connect()
                        self.assertEqual(len(opened), 1)
                        # Keep a strong reference: GC must not hide a leaked handle.
                        with self.assertRaises(sqlite3.ProgrammingError):
                            opened[0].execute('SELECT 1')
                        renamed = store.path.with_suffix('.preserved')
                        store.path.rename(renamed)
                        self.assertEqual(renamed.read_bytes(), damaged)
                        renamed.rename(store.path)
                    finally:
                        for connection in opened:
                            connection.close()


if __name__ == '__main__':
    unittest.main()
