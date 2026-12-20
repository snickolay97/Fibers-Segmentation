"""Persistent local project state, independent of the Qt interface."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import logging
import os
import sqlite3
import stat
import threading
import uuid

from .i18n import register_translations, tr
from .segmentation_lock import OperationLock
from .storage_names import filesystem_path

register_translations({
    'The project file already exists. Open it or choose a different filename.':
        'Файл проекта уже существует. Откройте его или выберите другое имя.',
    'Unsupported SoLoData project version.': 'Неподдерживаемая версия проекта SoLoData.',
    'The project source or dataset list is damaged.': 'Повреждён список исходников или наборов проекта.',
    'Dataset not found in the project.': 'Набор не найден в проекте.',
    'The previous process did not finish. Restart the incomplete stage.':
        'Предыдущий процесс не завершился. Повторите незавершённую стадию.',
})

LAST_PROJECT_KEY = 'projects/last_opened'


class ProjectRevisionError(ValueError):
    """A writer no longer owns the document it is trying to publish."""

    def __init__(self):
        super().__init__(tr('The project changed or cannot be verified. Reopen it before saving.'))


def is_unfinished_preparation(dataset):
    """Preparation records name their intended output before the first tile is written."""
    return (dataset.get('stage') == 'prepare' and not dataset.get('completed_at')
            and dataset.get('status') in ('running', 'error', 'cancelled', 'interrupted'))


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def _private_file(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return True
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _json_bytes(text):
    """Match Path.write_text's native newline conversion on each platform."""
    return text.replace('\n', os.linesep).encode('utf-8')


def atomic_json(path, value, *, check=None, create=False):
    """Stage JSON beside its destination so readers see one complete version."""
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    # Even an ordinary destination can acquire an overlong staging filename.
    # Win32 counts UTF-16 code units, including the terminating NUL.
    if os.name == 'nt' and len(os.path.abspath(temporary).encode('utf-16-le', 'surrogatepass')) >= 2 * 260:
        path, temporary = filesystem_path(path), filesystem_path(temporary)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        text = json.dumps(value, ensure_ascii=False, indent=2)
        temporary.write_text(text, encoding='utf-8')
        if check is not None:
            expected = _json_bytes(text)
            if temporary.read_bytes() != expected:
                raise ProjectRevisionError()
            check()
        if create:
            # A name claimed by another writer during staging is never available.
            if os.name == 'nt':
                os.rename(temporary, path)
            else:
                os.link(temporary, path)
        else:
            os.replace(str(temporary), str(path))
        if check is not None:
            return hashlib.sha256(expected).hexdigest()
    finally:
        if temporary.exists():
            temporary.unlink()


@dataclass
class Project:
    """Persist identities, paths and run state while scientific files live beside the JSON."""

    path: str
    name: str = 'SoLoData'
    workspace: str = ''
    sources: list = field(default_factory=list)
    datasets: list = field(default_factory=list)
    settings: dict = field(default_factory=dict)
    active_dataset_id: str = None
    history: list = field(default_factory=list)
    schema_version: int = 1

    @staticmethod
    def creation_path(path):
        """Return the canonical JSON path for a requested new project name."""
        path = Path(path).resolve()
        if path.name.casefold() != 'project.json':
            path = path.parent / path.stem / 'project.json'
        return path

    @classmethod
    def create(cls, path, name='SoLoData', *, settings=None, calibration_mode=None):
        from src.app_settings import PipelineSettings
        path = Path(path).resolve()
        if path.exists():
            raise FileExistsError(tr('The project file already exists. Open it or choose a different filename.'))
        # A project owns a directory, rather than sharing the parent of an
        # arbitrary JSON file with other projects. Keep the established
        # <folder>/project.json form; a chosen study.json becomes
        # <folder>/study/project.json.
        path = cls.creation_path(path)
        if path.exists():
            raise FileExistsError(tr('The project file already exists. Open it or choose a different filename.'))
        project = cls(path=str(path), name=name, workspace=str(path.parent),
                      settings=PipelineSettings.from_dict(settings).to_dict())
        project._opened_path = path
        project._revision = None
        project._extra_fields = {'storage_layout_version': 2}
        if calibration_mode in ('auto', 'manual'):
            project._extra_fields['calibration_mode'] = calibration_mode
        project.save()
        return project

    @classmethod
    def load(cls, path, *, recover_labels=True):
        path = Path(path).resolve()
        raw = path.read_bytes()
        value = json.loads(raw)
        if (not isinstance(value, dict) or type(value.get('schema_version')) is not int
                or value['schema_version'] != 1):
            raise ValueError(tr('Unsupported SoLoData project version.'))
        fields = cls.__dataclass_fields__
        project = cls(**{k: v for k, v in value.items() if k in fields})
        # Preserve unrelated extensions when saving or repairing settings.
        project._extra_fields = {k:v for k,v in value.items() if k not in fields}
        # Resolve owned active locators before recovery can open an old folder.
        project.path = str(path)
        project.workspace = str(path.parent)
        project._opened_path = path
        project._revision = hashlib.sha256(raw).hexdigest()
        if any(not isinstance(items, list) or any(not isinstance(item, dict) for item in items)
               for items in (project.sources, project.datasets)):
            raise ValueError(tr('The project source or dataset list is damaged.'))
        from .project_relocation import apply_relocation
        apply_relocation(project, value, raw)
        if recover_labels:
            project._recover_label_history()
        return project

    def _recover_label_history(self):
        from .label_database import recover_project_label_history
        try:
            recover_project_label_history(self)
        except (OSError, ValueError, sqlite3.Error) as error:
            # A damaged label authority blocks labeling/export, not opening the
            # project to inspect its other measurements or restore a backup.
            self._label_history_error = str(error)
            logging.getLogger(__name__).warning('Label history recovery unavailable: %s', error)

    @property
    def revision(self):
        """Digest of the exact loaded or published bytes, independent of drafts."""
        return self._revision

    def block_writes(self):
        """Revoke a detached or unreadable session until a fresh load."""
        self._writes_blocked = True

    def _check_target(self):
        path = Path(self.path)
        if (getattr(self, '_writes_blocked', False) or path != getattr(self, '_opened_path', None)
                or Path(self.workspace) != path.parent or path.resolve() != path
                or not _private_file(path)
                or type(self.schema_version) is not int or self.schema_version != 1):
            self.block_writes()
            raise ProjectRevisionError()
        return path

    def require_current(self):
        """Reject stale, missing or unreadable manifests before touching owned data."""
        try:
            path = self._check_target()
            if self.revision is None:
                if path.exists():
                    raise FileExistsError(tr('The project file already exists. Open it or choose a different filename.'))
            elif hashlib.sha256(path.read_bytes()).hexdigest() != self.revision:
                self.block_writes()
                raise ProjectRevisionError()
        except FileExistsError:
            raise
        except OSError as error:
            self.block_writes()
            raise ProjectRevisionError() from error
        return self.revision

    def accept_saved(self, saved):
        """Adopt a worker revision only after a complete in-memory refresh."""
        if self._check_target() != saved._check_target() or self.to_dict() != saved.to_dict():
            self.block_writes()
            raise ProjectRevisionError()
        self._revision = saved.require_current()

    def save(self):
        """Apply the same settings validation used by the form before publishing."""
        from src.app_settings import inspect_settings, SettingsValidationError
        issues = inspect_settings(self.settings)
        if issues:
            raise SettingsValidationError(issues)
        with self.write_guard():
            self._publish()

    @contextmanager
    def write_guard(self):
        """Keep related file changes and their JSON commit under one writer lock."""
        path = self._check_target()
        owner = threading.get_ident()
        if getattr(self, '_writer_thread', None) == owner:
            # The enclosing operation owns this handle's lock. A second
            # handle, including one on the same thread, must still acquire it.
            self.require_current()
            yield
            return
        # The desktop retains the session lock while delegating jobs. A separate
        # short OS lock serializes all participating writers, including workers.
        lock = OperationLock(path.with_name('.' + path.name + '.write.lock'))
        if not _private_file(lock.path) or lock.path.resolve() != lock.path:
            raise ProjectRevisionError()
        try:
            lock.acquire()
        except RuntimeError as error:
            raise ValueError(tr('Another operation is saving this project. Try again.')) from error
        try:
            self._writer_thread = owner
            self.require_current()
            yield
        finally:
            self._writer_thread = None
            lock.close()

    def _publish(self):
        from .project_relocation import prepare_relocation_save, acknowledge_relocation_save
        document = self.to_dict()
        relocation = prepare_relocation_save(self, document, timestamp())
        try:
            self._revision = atomic_json(self.path, document, check=self.require_current,
                                         create=self.revision is None)
        except BaseException as error:
            # A failed acknowledgment can follow a successful replacement.
            # Accept only the complete, changed document we intended to write.
            if self.revision is None:
                raise
            expected = _json_bytes(json.dumps(document, ensure_ascii=False, indent=2))
            digest = hashlib.sha256(expected).hexdigest()
            if digest == self.revision or self._check_target().read_bytes() != expected:
                raise
            self._revision = digest
            if not isinstance(error, OSError):
                # An interrupt must propagate, but file rollback must know that
                # the new manifest is already authoritative.
                acknowledge_relocation_save(self, relocation)
                raise
        acknowledge_relocation_save(self, relocation)
        # The JSON commit remains sufficient even if a derived index is locked,
        # corrupt, from a newer release, or cannot fit on the current disk.
        self._catalog_error = None
        try:
            self.catalog().synchronize()
        except Exception as error:
            # Even an unexpected index fault must not make a caller roll back
            # artifacts referenced by the already committed manifest.
            self._catalog_error = str(error) or type(error).__name__
            logging.getLogger(__name__).warning('Project saved; SQLite catalog unavailable: %s', error)

    def catalog(self):
        """Return the saved-state SQL index; queries refuse an outdated snapshot."""
        from .project_catalog import ProjectCatalog
        return ProjectCatalog(self.path)

    def to_dict(self):
        result = dict(getattr(self, '_extra_fields', {}))
        result.update({key: getattr(self, key) for key in self.__dataclass_fields__})
        return result

    @property
    def active_sources(self):
        """Keep all source identities resolvable for existing datasets and archives."""
        return [source for source in self.sources if not source.get('trashed_at')]

    def set_source_trashed(self, source_id, trashed):
        """Change the working list without moving the original or the project copy."""
        matches = [s for s in self.sources if s['id'] == source_id]
        if len(matches) != 1:
            raise ValueError(tr('The project source or dataset list is damaged.'))
        source, = matches
        previous = source.get('trashed_at')
        if bool(previous) == trashed:
            return
        revision = self.revision
        if trashed:
            source['trashed_at'] = timestamp()
        else:
            del source['trashed_at']
        try:
            self.add_history('trash_source' if trashed else 'restore_source', source_id=source_id)
        except BaseException:
            if self.revision == revision:
                if previous:
                    source['trashed_at'] = previous
                else:
                    source.pop('trashed_at', None)
            raise

    def get_dataset(self, dataset_id):
        for dataset in self.datasets:
            if dataset['id'] == dataset_id:
                return dataset
        raise ValueError(tr('Dataset not found in the project.'))

    def add_history(self, action, **details):
        previous = self.revision
        event = dict(time=timestamp(), action=action, **details)
        self.history.append(event)
        try:
            self.save()
        except BaseException:
            if self.revision == previous and self.history and self.history[-1] is event:
                self.history.pop()
            raise

    def recover_interrupted(self):
        """Mark unfinished stages after an earlier writer process disappeared."""
        changed = False
        for dataset in self.datasets:
            if dataset.get('status') == 'running':
                dataset['status'] = 'interrupted'
                dataset['error'] = tr('The previous process did not finish. Restart the incomplete stage.')
                changed = True
        if changed:
            self.add_history('recover_interrupted')
        return changed
