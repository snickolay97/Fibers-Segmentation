"""Paged browsing keeps freshness checks without repeating full integrity scans."""
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.database_dialog import DatabaseDialog
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class DatabaseBrowsingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='database_browsing_')
        self.addCleanup(temporary.cleanup)
        self.project = Project.create(Path(temporary.name) / 'project.json')
        self.project.datasets = [dict(id=str(i), name='Dataset ' + str(i), status='ready')
                                 for i in range(205)]
        self.project.history = [dict(time=str(i), action='review', dataset_id=str(i))
                                for i in range(205)]
        self.project.save()
        self.catalog = self.project.catalog()
        self.addCleanup(set_language, get_language())
        set_language('en')

    def dialog(self):
        with patch.object(self.project, 'catalog', return_value=self.catalog):
            dialog = DatabaseDialog(self.project)
        self.addCleanup(self.dispose, dialog)
        return dialog

    def dispose(self, dialog):
        dialog.close()
        dialog.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_quick_status_skips_integrity_scan_but_rejects_stale_json_and_schema(self):
        statements = []
        connect = self.catalog._connect

        def traced(**kwargs):
            connection = connect(**kwargs)
            connection.set_trace_callback(statements.append)
            return connection

        with patch.object(self.catalog, '_connect', side_effect=traced):
            quick = self.catalog.status(check_integrity=False)
            self.assertEqual(quick['state'], 'current')
            self.assertNotIn('integrity', quick)
            self.assertFalse(any('integrity_check' in sql.lower() for sql in statements))
            self.assertEqual(quick['counts']['datasets'], 205)
            self.assertEqual(self.catalog.status()['integrity'], ['ok'])
            self.assertTrue(any('integrity_check' in sql.lower() for sql in statements))
        project_path = Path(self.project.path)
        original = project_path.read_bytes()
        project_path.write_bytes(original + b' ')
        self.assertEqual(self.catalog.status(check_integrity=False)['state'], 'unavailable')
        project_path.write_bytes(original)
        with closing(sqlite3.connect(self.catalog.path)) as connection, connection:
            connection.execute('PRAGMA user_version=999')
        self.assertEqual(self.catalog.status(check_integrity=False)['state'], 'unavailable')

    def test_open_and_explicit_refresh_are_full_but_navigation_is_quick(self):
        with patch.object(self.catalog, 'status', wraps=self.catalog.status) as status:
            dialog = self.dialog()
            self.assertEqual(status.call_args.kwargs, {'check_integrity': True})
            dialog.next.click()
            self.assertEqual(status.call_args.kwargs, {'check_integrity': False})
            self.assertEqual(dialog.table.item(0, 0).text(), '101. Dataset 100')
            dialog.kind.setCurrentIndex(1)
            self.assertEqual(status.call_args.kwargs, {'check_integrity': False})
            dialog.refresh()
            self.assertEqual(status.call_args.kwargs, {'check_integrity': True})
            dialog.sync_button.click()
            self.assertEqual(status.call_args.kwargs, {'check_integrity': True})

    def test_navigation_refuses_stale_catalog_for_datasets_and_in_memory_history(self):
        for kind in ('datasets', 'history'):
            with self.subTest(kind=kind):
                # The preceding subtest deliberately changed project.json outside this session.
                self.project = Project.load(self.project.path)
                self.project.save()
                dialog = self.dialog()
                dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
                path = Path(self.project.path)
                path.write_bytes(path.read_bytes() + b' ')
                dialog.next.click()
                self.assertEqual(dialog.report['state'], 'unavailable')
                self.assertEqual(dialog.table.rowCount(), 0)
                self.assertFalse(dialog.backup_button.isEnabled())

    def test_navigation_does_not_clear_a_known_integrity_failure_with_quick_status(self):
        dialog = self.dialog()
        failure = dict(state='unavailable', error='Catalog integrity check failed',
                       integrity=['damaged test index'])
        current = self.catalog.status(check_integrity=False)

        def checked(*, check_integrity=True):
            return dict(failure if check_integrity else current)

        with patch.object(self.catalog, 'status', side_effect=checked) as status:
            dialog.refresh()
            dialog._page(1)
            self.assertEqual(status.call_args.kwargs, {'check_integrity': True})
            self.assertEqual(dialog.report['state'], 'unavailable')
            self.assertEqual(dialog.table.rowCount(), 0)
            self.assertFalse(dialog.backup_button.isEnabled())

    def test_page_read_error_requires_a_full_check_before_further_browsing(self):
        dialog = self.dialog()
        with patch.object(self.catalog, 'records', side_effect=sqlite3.DatabaseError('damaged test page')):
            dialog.next.click()
        self.assertEqual(dialog.report['state'], 'unavailable')
        self.assertFalse(dialog.backup_button.isEnabled())
        with patch.object(self.catalog, 'status', wraps=self.catalog.status) as status:
            dialog._page(-1)
            self.assertEqual(status.call_args.kwargs, {'check_integrity': True})
            self.assertEqual(dialog.table.rowCount(), 100)


if __name__ == '__main__':
    unittest.main()
