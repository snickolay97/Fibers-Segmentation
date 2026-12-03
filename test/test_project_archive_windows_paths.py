from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
import unittest

from src.desktop.project import Project
from src.desktop.project_archive import restore_project_archive, save_project_archive
from src.desktop.storage_names import filesystem_path


class ProjectArchiveDeepPathTests(unittest.TestCase):
    def test_round_trip_preserves_bytes_on_deep_paths(self):
        # Both project-owned paths and longer temporary extraction paths can
        # exceed Windows' default 260-character path limit.
        parent = Path(gettempdir())
        for artifact_length in (250, 290):
            with (self.subTest(artifact_length=artifact_length),
                  TemporaryDirectory(dir=filesystem_path(parent)) as temporary):
                root = parent / Path(temporary).name
                project_path = root / 'study' / 'project.json'
                Project.create(project_path)
                directory = project_path.parent / 'artifacts' / ('d' * 45)
                stem_length = artifact_length - len(str(directory)) - len('/.mask')
                artifact = directory / ('m' * stem_length + '.mask')
                self.assertEqual(len(str(artifact)), artifact_length)
                payload = b'Exact project artifact bytes\x00\xff'
                filesystem_path(directory).mkdir(parents=True)
                filesystem_path(artifact).write_bytes(payload)
                archive = root / 'project.zip'
                destination = root / 'restored-project'
                try:
                    save_project_archive(project_path, archive)
                    restored = restore_project_archive(archive, destination)
                except OSError as error:
                    self.fail(f'Archiving and restoring a project with deep paths failed: {error}')
                self.assertEqual(restored, destination / 'project.json')
                copied = destination / artifact.relative_to(project_path.parent)
                self.assertEqual(filesystem_path(copied).read_bytes(), payload)
