"""Local command selection, argument handling and error propagation without external jobs."""

from contextlib import chdir, redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import check_openai_secrets as secrets
from tools import sam_smoke
from tools import segmentation_training as training
from tools import segmentation_training_smoke as smoke
from tools.local_executables import find_program


class ToolCommandTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()

    def test_smoke_never_reports_success_after_unexpected_cpu_fallback(self):
        args = ['sam_smoke', '--profile', 'vit_b', '--device', 'cuda', '--python', sys.executable,
                '--output', str(self.root)]
        result = Mock(masks=[], provenance={'execution': {'actual_device': 'cpu'}, 'reviewed': False})
        result.is_current.return_value = True
        with (patch.object(sys, 'argv', args), patch.object(sam_smoke, 'SamJob') as job,
              redirect_stdout(Mock())):
            job.return_value.poll.return_value = result
            with self.assertRaisesRegex(ValueError, 'wrong device'):
                sam_smoke.main()
        self.assertFalse((self.root / 'smoke_summary.json').exists())

    def test_program_lookup_skips_relative_path_and_honors_explicit_folder(self):
        selected = self.root / 'JDK bin'
        selected.mkdir()
        name = 'java.exe' if os.name == 'nt' else 'java'
        (self.root / name).touch()
        (selected / name).touch()
        with (chdir(self.root), patch('os.get_exec_path', return_value=['.', '', str(selected)]),
              patch('os.access', return_value=True)):
            self.assertEqual(find_program('java'), str(selected / name))
            self.assertEqual(find_program('java', Path('.')), str(self.root / name))
            with self.assertRaises(FileNotFoundError):
                find_program('java', Path('other'))

    def test_secret_inspection_uses_same_git_for_listing_and_blob(self):
        git = str(self.root / 'Git bin' / 'git.exe')
        oid = b'0' * 40
        for revision, listing, options in (
            (None, b'100644 ' + oid + b' 0', ['ls-files', '-s', '-z']),
            ('HEAD', b'100644 blob ' + oid, ['ls-tree', '-r', '-z', 'HEAD']),
        ):
            worker = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(oid + b' blob 2\nok\n'), returncode=0)
            output = listing + b'\tsample.txt\0'
            with (self.subTest(revision=revision), patch.object(secrets, 'find_program', return_value=git),
                  patch.object(secrets.subprocess, 'check_output', return_value=output) as read,
                  patch.object(secrets.subprocess, 'Popen') as start):
                start.return_value.__enter__.return_value = worker
                self.assertEqual(list(secrets.snapshot(revision)), [('sample.txt', b'ok')])
                read.assert_called_once_with([git, *options])
                self.assertEqual(start.call_args.args[0], [git, 'cat-file', '--batch'])

    def test_empty_or_option_revision_does_not_start_git(self):
        with patch.object(secrets.subprocess, 'check_output') as read:
            for revision in ('', ' ', '--help'):
                with self.assertRaises(ValueError):
                    list(secrets.snapshot(revision))
            read.assert_not_called()

    def test_compare_passes_absolute_project_and_selected_reference(self):
        project = self.root / 'test project.json'
        project.write_text('{}', encoding='utf-8')
        python = self.root / 'training env' / 'python.exe'
        for reference in (['--reference-run', 'Run_001'], ['--reference', 'vit_b'], []):
            with (self.subTest(reference=reference), chdir(self.root),
                  patch.object(training.runs, 'training_python', return_value=python),
                  patch.object(training.subprocess, 'run', return_value=Mock(returncode=7)) as run):
                options = ['--run', 'Run_002', '--split', 'test', '--device', 'cpu', *reference]
                result = training.main(['compare', '--project', project.name, *options])
                self.assertEqual(result, 7)
                run.assert_called_once_with(
                    [str(python), '-B', '-m', 'tools.segmentation_training', 'compare',
                     '--project', str(project), *options], cwd=training.runs.APP)

    def test_trace_requires_interpreter_before_creating_output(self):
        output = self.root / 'new'
        args = ['smoke', str(output), '--trace-split', '--training-python', str(self.root / 'missing')]
        with (patch.object(sys, 'argv', args), patch.object(smoke, 'build_trace_fixture') as build,
              patch.object(smoke.subprocess, 'run') as run, redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as stopped):
            smoke.main()
        self.assertEqual(stopped.exception.code, 2)
        self.assertFalse(output.exists())
        build.assert_not_called()
        run.assert_not_called()

    def test_profiles_forward_selected_inference_environment(self):
        output = self.root / 'profile test'
        models = self.root / '.sam-models'
        models.mkdir()
        (models / smoke.PROFILES['vit_b']).touch()
        args = ['smoke', str(output), '--profiles', 'vit_b', '--device', 'cpu',
                '--training-python', sys.executable, '--inference-python', sys.executable]
        manifest = {'dataset_sha256': 'fixture', 'samples': []}
        with (patch.object(sys, 'argv', args), patch.object(smoke, 'ROOT', self.root),
              patch.object(smoke, 'build_fixture', return_value=manifest),
              patch.object(smoke.subprocess, 'run') as run, redirect_stdout(io.StringIO())):
            smoke.main()
        run.assert_called_once_with(
            [sys.executable, '-B', str(Path(smoke.__file__).resolve()), str(output),
             '--device', 'cpu', '--verify-profile', 'vit_b', '--inference-python', sys.executable],
            check=True)

    def test_trace_uses_selected_python_without_inference_environment(self):
        output = self.root / 'trace test'
        args = ['smoke', str(output), '--trace-split', '--device', 'cpu',
                '--training-python', sys.executable, '--inference-python', str(self.root / 'missing')]
        with (patch.object(sys, 'argv', args), patch.object(smoke, 'build_trace_fixture') as build,
              patch.object(smoke.subprocess, 'run') as run):
            smoke.main()
        build.assert_called_once_with(output)
        run.assert_called_once_with(
            [sys.executable, '-B', str(Path(smoke.__file__).resolve()),
             str(output), '--device', 'cpu', '--trace-backward'], check=True)


if __name__ == '__main__':
    unittest.main()
