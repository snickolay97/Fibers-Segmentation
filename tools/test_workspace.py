"""Use ordinary project paths in tests and extended Windows paths for fixture I/O."""

from pathlib import Path
import shutil
import tempfile

from src.desktop.storage_names import filesystem_path


class TemporaryWorkspace:
    """Keep deeply nested output accessible to TemporaryDirectory's cleanup."""

    def __init__(self, *, prefix=None):
        base = Path(tempfile.gettempdir())
        self._directory = tempfile.TemporaryDirectory(dir=filesystem_path(base), prefix=prefix)
        self.name = str(base / Path(self._directory.name).name)

    def __enter__(self):
        return self.name

    def __exit__(self, *exc):
        self.cleanup()

    def cleanup(self):
        self._directory.cleanup()


def copy_workspace(source, destination, **kwargs):
    """Copy a fixture even when a generated filename exceeds MAX_PATH."""
    shutil.copytree(filesystem_path(source), filesystem_path(destination), **kwargs)
