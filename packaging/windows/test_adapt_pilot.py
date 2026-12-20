"""Exercise the pilot's path checks on disposable copies, even under -O."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent


class PilotAdaptationTests(unittest.TestCase):
    def test_unexpected_project_paths_stop_optimized_adaptation(self):
        for filename, marker, message in (
                ('main_window.py', "Path(__file__).resolve().parents[2] / 'data' / 'projects'", 'main_window.py'),
                ('help_center.py', 'data/projects', 'help_center.py'),
                ('help_walkthrough.py', 'data/projects', 'help_walkthrough.py')):
            with self.subTest(file=filename), TemporaryDirectory() as directory:
                root = Path(directory)
                for relative in ('app.py', *('src/desktop/' + name + '.py' for name in (
                        'branding', 'main_window', 'help_center', 'help_walkthrough'))):
                    text = (HERE.parents[1] / relative).read_text(encoding='utf-8')
                    path = root / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if path.name == filename:
                        self.assertIn(marker, text)
                        text = text.replace(marker, 'moved')
                    path.write_text(text, encoding='utf-8')
                result = subprocess.run(  # noqa: S603 - Local staging adapter and temporary source copies only.
                    [sys.executable, '-I', '-O', str(HERE / 'Adapt-Pilot.py'), str(root)],
                    capture_output=True, timeout=20)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(('ValueError: Unexpected project path in ' + message).encode(), result.stderr)


if __name__ == '__main__':
    unittest.main()
