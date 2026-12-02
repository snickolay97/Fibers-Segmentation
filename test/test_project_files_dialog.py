"""Check project paths on demand without reading pixels or changing saved files."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import service
from src.desktop.database_dialog import DatabaseDialog
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets


class ProjectFilesDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / 'Study'
        self.project = Project.create(self.root / 'project.json')
        self.addCleanup(set_language, get_language())
        set_language('en')

    def open_dialog(self):
        dialog = DatabaseDialog(self.project)
        dialog.show()
        self.addCleanup(self.close_dialog, dialog)
        return dialog

    def close_dialog(self, dialog):
        dialog.close()
        dialog.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(dialog, QtCore.QEvent.Type.DeferredDelete)

    def test_checks_only_on_click_reports_paths_and_preserves_every_file(self):
        source = self.root / 'source.tif'
        source.write_bytes(b'no pixels required')
        base = self.root / 'dataset'
        overview = base / 'overview'
        overview.mkdir(parents=True)
        (overview / 'sample_tiles_coords.json').write_text('{"schema_version":3,"tiles":[]}', encoding='utf-8')
        missing = self.root / 'measurements' / 'absent.csv'
        self.project.sources = [dict(id='source', path=str(source))]
        self.project.datasets = [dict(id='sample', name='sample', path=str(base), source_path=str(source),
                                      raw_path=str(self.root / 'raw'), labels_dir=str(self.root / 'annotations'),
                                      results_dir=str(missing.parent), last_csv=str(missing), status='completed')]
        self.project.save()

        def files():
            return {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

        before = files()
        with patch.object(service, 'dataset_manifest', wraps=service.dataset_manifest) as lookup:
            dialog = self.open_dialog()
            self.assertTrue(dialog.file_report.isHidden())
            lookup.assert_not_called()
            dialog.check_files_button.click()
            lookup.assert_called_once_with(self.project.datasets[0])
        report = dialog.file_report.toPlainText()
        self.assertIn('checked: 6. Issues: 4', report)
        self.assertEqual(report.count(str(source)), 1)
        for path in (missing, self.root / 'raw', self.root / 'annotations', missing.parent, overview):
            self.assertIn(str(path), report)
        self.assertTrue(dialog.file_report.isReadOnly())
        dialog.file_report.selectAll()
        self.assertTrue(dialog.file_report.textCursor().hasSelection())
        self.assertEqual(dialog.report['state'], 'current')
        self.assertEqual(files(), before)

    def test_unfinished_preparations_and_external_paths_are_not_read(self):
        outside = self.root.parent / 'outside'
        outside.mkdir()
        failed = self.root / 'unfinished'
        self.project.datasets = [
            dict(id='failed', name='failed', status='error', stage='prepare', path=str(failed),
                 raw_path=str(self.root / 'raw')),
            dict(id='outside', name='external', status='completed', path=str(outside)),
        ]
        self.project.catalog().path.unlink()
        with patch.object(service, 'dataset_manifest') as lookup:
            dialog = self.open_dialog()
            dialog.check_files_button.click()
            lookup.assert_not_called()
        report = dialog.file_report.toPlainText()
        self.assertIn('checked: 1. Issues: 1', report)
        self.assertIn('External path', report)
        self.assertIn(str(outside), report)
        self.assertNotIn(str(failed), report)
        self.assertEqual(dialog.report['state'], 'missing')
        self.assertFalse(self.project.catalog().path.exists())

    def test_missing_manifest_localized_report_even_with_fresh_catalog(self):
        base = self.root / 'tiles' / 'sample'
        base.mkdir(parents=True)
        self.project.datasets = [dict(id='set', name='sample', path=str(base), status='awaiting_review')]
        self.project.save()
        for language, button, issues in (('en', 'Check project files', 'Issues: 1'),
                                         ('ru', 'Проверить файлы проекта', 'Замечаний: 1'),
                                         ('he', 'בדיקת קובצי הפרויקט', 'בעיות: 1')):
            with self.subTest(language=language):
                set_language(language)
                dialog = self.open_dialog()
                self.assertEqual(dialog.check_files_button.text(), button)
                dialog.check_files_button.click()
                report = dialog.file_report.toPlainText()
                self.assertIn(issues, report)
                self.assertIn(str(base / 'overview' / '*_tiles_coords.json'), report)
                self.assertEqual(dialog.report['state'], 'current')

    def test_overview_resolving_outside_dataset_is_rejected_before_open(self):
        base = self.root / 'tiles'
        overview = base / 'overview'
        overview.mkdir(parents=True)
        self.project.datasets = [dict(id='set', name='sample', path=str(base), status='awaiting_review')]
        original_resolve = Path.resolve

        def resolved(path, *args, **kwargs):
            if path == overview:
                return self.root.parent / 'elsewhere'
            return original_resolve(path, *args, **kwargs)

        dialog = self.open_dialog()
        with patch.object(Path, 'resolve', resolved), patch('src.partition_geometry.read_manifest') as read:
            dialog.check_files_button.click()
            read.assert_not_called()
        report = dialog.file_report.toPlainText()
        self.assertIn('Issues: 1', report)
        self.assertIn(str(overview), report)


if __name__ == '__main__':
    unittest.main()
