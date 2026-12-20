"""Select native command paths without implicit Windows working-directory or shell lookup."""

import os
from pathlib import Path


def find_program(name, folder=None):
    """Use the selected folder only, or search absolute PATH entries in order."""
    filename = name + '.exe' if os.name == 'nt' else name
    folders = [folder.absolute()] if folder is not None else map(Path, os.get_exec_path())
    for directory in folders:
        if directory.is_absolute():
            path = directory / filename
            if path.is_file() and os.access(path, os.X_OK):
                return str(path)
    raise FileNotFoundError(f'Cannot find {filename} in the selected directory or PATH.')
