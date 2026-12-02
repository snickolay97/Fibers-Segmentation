"""Nonblocking OS-owned locks for model operations and GPU ownership."""
from pathlib import Path
import os
import tempfile

from .i18n import tr


class OperationLock:
    def __init__(self, path):
        self.path = Path(path)
        self.stream = None

    def acquire(self):
        if self.stream is not None:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            stream.close()
            raise RuntimeError(tr('Another SoLoData process is using this resource.')) from error
        self.stream = stream
        return self

    __enter__ = acquire

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None

    def __exit__(self, *args):
        self.close()


def gpu_lease():
    # All local SoLoData subprocesses share the same account's OS temp location.
    # Only applications using this cooperative lock are affected.
    return OperationLock(Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'solodata-segmentation-gpu.lock')
