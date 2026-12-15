"""Keep editor permissions tied to one opening of the desktop project."""

from pathlib import Path
from weakref import ref

from src.tile_edits import ACTIVE_EDITS_FILE, active_edit_revision, tile_edit_signature
from .i18n import tr
from .project_ownership import require_owned_dataset, require_owned_path
from .qt import QtCore, QtWidgets


def stale():
    return ValueError(tr('This editor no longer owns the project. Reopen the tile.'))


class EditorSession:
    """A generation belongs to one open project. Each dialog gets a revocable child."""

    def __init__(self, window, generation=None):
        self._window = ref(window)
        self._generation = generation
        self._path = Path(window.project.path).resolve()
        self._lock = window._project_lock
        self.active = True

    def fork(self):
        return EditorSession(self.owner(), self)

    def owner(self):
        window = self._window()
        if (not self.active or window is None or window._editor_session is not (self._generation or self)
                or window._project_lock is not self._lock or not self._lock.isLocked()
                or not Path(str(self._path) + '.lock').is_file()
                or Path(window.project.path).resolve() != self._path
                or window.process is not None or window._reload_required):
            raise stale()
        return window

    def check(self, context, target=None):
        """This part may run in a writer thread. Never touch widgets here."""
        project = self.owner().project
        dataset = project.get_dataset(context.dataset_id)
        if (Path(project.workspace).resolve() != Path(context.workspace).resolve()
                or Path(dataset['path']).resolve() != Path(context.dataset_dir).resolve()):
            raise stale()
        require_owned_dataset(project, dataset)
        base = Path(context.dataset_dir)
        require_owned_path(project, base / ACTIVE_EDITS_FILE)
        require_owned_path(project, base / '.tile_edits.lock')
        if target is not None:
            require_owned_path(project, target)
        if active_edit_revision(base, context.record['id']) != context.expected_revision:
            raise ValueError(tr('This tile changed in another window. Reopen it before saving.'))

    def confirm(self, context, directory):
        """A saved status requires both the bundle and its event in the original project."""
        window = self.owner()
        if not (context.record.get('transform') and context.record.get('native_filename')):
            # Legacy copy-only saves have no active version in the dataset.
            self.check(context, directory)
            if (Path(directory) / 'edit.json').is_file():
                return
        if not window._tile_edit_saved(context.dataset_id, context.record['id'], directory):
            raise ValueError(tr('The tile save could not be confirmed. Check the active version before trying again.'))


def confirm_tile(window, dataset_id, tile_id, directory):
    """Return the dataset for a new event, False for a duplicate or None for a stale signal."""
    window._editor_session.owner()
    project = window.project
    try:
        dataset = project.get_dataset(dataset_id)
    except ValueError:
        return None
    base = Path(dataset['path'])
    directory = Path(directory).resolve()
    if not directory.is_relative_to(base.resolve()):
        return None
    require_owned_dataset(project, dataset)
    require_owned_path(project, directory)
    version = active_edit_revision(base, tile_id)
    if not version or (base / version).resolve() != directory:
        return None
    # The signal may be delivered once by the editor and again by a nested viewer.
    if any(event.get('action') == 'tile_edit_saved' and event.get('path') == str(directory)
           and event.get('dataset_id') == dataset_id and event.get('tile_id') == tile_id
           for event in project.history):
        return False
    if tile_edit_signature(base).get(str(tile_id), {}).get('version') != version:
        return None
    previous = dataset.get('results_current')
    dataset['results_current'] = False
    try:
        project.add_history('tile_edit_saved', dataset_id=dataset_id, tile_id=tile_id, path=str(directory))
    except Exception:
        dataset['results_current'] = previous
        raise
    project.require_current()
    return dataset


def ask(editor, project):
    """Button roles and Escape must remain unambiguous after translation."""
    from .tile_editor import TileEditor
    box = QtWidgets.QMessageBox(editor.window())
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    if isinstance(editor, TileEditor):
        box.setWindowTitle(tr('Unsaved tile changes'))
        box.setText(tr('Save changes to tile {tile} in project {project} before continuing?',
                       tile=editor.context.record['id'], project=project.name))
    else:
        box.setWindowTitle(tr('Unsaved annotations'))
        box.setText(tr('Save changes to annotations in project {project} before continuing?', project=project.name))
    buttons = QtWidgets.QMessageBox.StandardButton
    box.setStandardButtons(buttons.Save | buttons.Discard | buttons.Cancel)
    box.button(buttons.Save).setText(tr('Save changes'))
    box.button(buttons.Discard).setText(tr('Discard changes'))
    box.button(buttons.Cancel).setText(tr('Cancel transition'))
    box.setDefaultButton(buttons.Cancel)
    box.setEscapeButton(buttons.Cancel)
    return box.exec()


def prepare_transition(window, only=None):
    """Collect every decision before saving. Discard is deferred until commit."""
    from .tile_editor import TileEditor
    if window._transitioning:
        return None
    window._transitioning = True
    try:
        editors = ([only] if only is not None else
                   [e for e in window.findChildren(TileEditor) if not e._closing and e.context.session])
        training = window._training_dialog if only is None else None
        if training is not None:
            editors.append(training)
        if only is None:
            embedded = window.objects_page.masks.editor
            if embedded is not None:
                editors.append(embedded)
        choices = []
        buttons = QtWidgets.QMessageBox.StandardButton
        for editor in editors:
            if isinstance(editor, TileEditor):
                if editor._task is not None:
                    window.statusBar().showMessage(tr('Wait for the tile operation to finish before continuing.'), 10000)
                    return None
            elif not editor.can_leave():
                return None
            if editor.has_pending_changes():
                decision = ask(editor, window.project)
                if decision not in (buttons.Save, buttons.Discard):
                    return None
                if decision == buttons.Discard and isinstance(editor, TileEditor) and editor._pending_directory:
                    # The activation already happened. Discarding the buffer cannot undo it.
                    message = 'The tile version is already active. Choose Save changes to finish recording it in the project history.'
                    editor._status(message)
                    window.statusBar().showMessage(tr(message), 15000)
                    return None
                if decision == buttons.Discard and not isinstance(editor, TileEditor) and editor.history_pending:
                    message = tr('A draft is already on disk. Choose Save changes to complete the project history.')
                    editor.status.setText(message)
                    window.statusBar().showMessage(message, 15000)
                    return None
                if decision == buttons.Save:
                    choices.append(editor)
        for editor in choices:
            if not editor.save_for_transition():
                return None
        return editors
    finally:
        window._transitioning = False


def retire_editors(window, editors, *, closing=False):
    """Only execute after all writes and candidate checks have succeeded."""
    from .tile_editor import TileEditor
    window._editor_session.active = False
    for editor in editors:
        if isinstance(editor, TileEditor):
            editor.context.session.active = False
            if closing:
                # The main window still owns the dialog until its own destruction.
                # Do not queue deletion ahead of other close handlers.
                editor.window().setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, False)
            editor.window().close()
        elif editor is window.objects_page.masks.editor:
            window.objects_page.masks.release()
        else:
            editor.discard_pending_changes()
            editor.close()
