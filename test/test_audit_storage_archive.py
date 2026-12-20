"""A valid archive includes staged annotations and readable scientific masks."""
from importlib import import_module
from pathlib import Path
import os
import shutil
import tempfile
import unittest

from src.desktop import service
from src.desktop.database_dialog import _project_file_report
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.project_archive import save_project_archive, restore_project_archive
from src.desktop.storage_names import filesystem_path


class ArchiveIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        fixture = import_module('test_project_service').ProjectServiceTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.project, self.dataset = fixture.project, fixture.prepared()
        service.extract(self.project, self.dataset['id'], labels_mode='auto')
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.zip = self.root/'copy.zip'

    def pending(self):
        source = self.root/'labels'
        source.mkdir()
        for tile in service.tile_records(self.dataset):
            (source/(Path(tile['filename']).stem+'.txt')).write_text('')
        service.import_labels(self.project, self.dataset['id'], str(source))
        return Path(self.project.workspace) / self.dataset['pending_labels']['folder']

    def test_missing_or_modified_draft_is_reported_and_refuses_archive(self):
        pending = self.pending()
        pending.rename(self.root/'missing')
        for failure in ('missing', 'modified'):
            with self.subTest(failure=failure):
                if failure == 'modified':
                    (self.root/'missing').rename(pending)
                    next(pending.glob('*.txt')).write_bytes(b' ')
                report = _project_file_report(self.project)
                self.assertIn(str(pending), report)
                self.assertIn('Issues: 1', report)
                with self.assertRaises(ValueError):
                    save_project_archive(self.project.path, self.zip)
                self.assertFalse(self.zip.exists())

    def test_pending_annotations_remain_relative_and_checked_after_relocation(self):
        self.pending()
        save_project_archive(self.project.path, self.zip)
        restored = Project.load(restore_project_archive(self.zip, self.root/'moved'))
        pending = restored.datasets[0]['pending_labels']
        self.assertEqual(pending['folder'], self.dataset['pending_labels']['folder'])
        self.assertFalse(Path(pending['folder']).is_absolute())
        self.assertIn(str(Path(restored.workspace)/pending['folder']), _project_file_report(restored))
        service.inspect_labels(restored, self.dataset['id'])

    @unittest.skipUnless(os.name == 'nt', 'Windows long paths')
    def test_deep_archive_checks_actual_measurement_masks(self):
        parent = self.root / ('т' * (135 - len(str(self.root)) - 1))
        parent.mkdir()
        self.addCleanup(shutil.rmtree, filesystem_path(parent))
        archive = parent/'study.zip'
        save_project_archive(self.project.path, archive)
        restored = Project.load(restore_project_archive(archive, parent/('r'*27)))
        original = next((Path(self.dataset['results_dir'])/'verification_masks'/'object_locations').glob('*/*.png'))
        copy = Path(restored.workspace)/original.relative_to(self.project.workspace)
        self.assertGreaterEqual(len(str(copy)), 260)
        self.assertEqual(filesystem_path(copy).read_bytes(), original.read_bytes())
        self.assertTrue(service.results_are_current(restored.datasets[0]))
