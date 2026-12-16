"""Show the relationship between sources and preparations and manage the active version."""
from collections import Counter
from datetime import datetime
import json
from pathlib import Path

from src.app_settings import PipelineCancelled
from .dataset_trash import remove_dataset, removed_datasets, restore_dataset, purge_pending
from .dataset_purge import plan_purge, purge_dataset
from .editor_sessions import EditorSession, prepare_transition, retire_editors
from .i18n import register_translations, tr
from .project_archive_dialog import ArchiveProgress
from .project_display import dataset_display_name
from .project_ownership import require_owned_path
from .qt import QtCore, QtWidgets as Q
from .storage_names import filesystem_path


_TEXT = {
    'Dataset actions': ('Действия с набором', 'פעולות במערך הנתונים'),
    'Open dataset folder': ('Открыть папку набора', 'פתיחת תיקיית המערך'),
    'Delete dataset…': ('Удалить набор…', 'הסרת מערך…'),
    'Dataset trash…': ('Корзина наборов…', 'סל המחזור של המערכים…'),
    'Delete permanently…': ('Удалить навсегда…', 'מחיקה לצמיתות…'),
    'Delete permanently': ('Удалить навсегда', 'מחיקה לצמיתות'),
    'Check files for deletion': ('Проверка файлов перед удалением', 'בדיקת קבצים לפני מחיקה'),
    'Unfinished deletion': ('Удаление не завершено', 'מחיקה שלא הושלמה'),
    'Permanently delete this dataset and all files in the folders below?': (
        'Навсегда удалить этот набор и все файлы в указанных ниже папках?',
        'למחוק לצמיתות את המערך ואת כל הקבצים בתיקיות הבאות?'),
    'Tile files and edits · {size}': ('Файлы тайлов и их правки · {size}', 'קובצי האריחים ועריכותיהם · {size}'),
    'This cannot be undone. The source image, separate annotations and measurements stay on disk. Annotations using these tiles may no longer open.': (
        'Отменить удаление невозможно. Исходный снимок, отдельные файлы разметки и измерения останутся на диске. Разметка, которой нужны эти тайлы, может перестать открываться.',
        'אין אפשרות לבטל. תמונת המקור, קובצי סימון נפרדים ומדידות יישארו בכונן. ייתכן שלא יהיה אפשר לפתוח סימונים התלויים באריחים האלה.'),
    'Dataset permanently deleted · {size}': ('Набор удалён навсегда · {size}', 'המערך נמחק לצמיתות · {size}'),
    'Dataset {number}': ('Набор {number}', 'מערך {number}'),
    'Datasets {numbers}': ('Наборы {numbers}', 'מערכים {numbers}'),
    'Auto protection on': ('С автозащитой', 'עם הגנה אוטומטית'),
    'Auto protection off': ('Без автозащиты', 'ללא הגנה אוטומטית'),
    'Checking saved annotations…': ('Проверка сохранённых разметок…', 'בדיקת סימונים שמורים…'),
    'Saved tile annotation versions: {n}': ('Сохранённых версий разметки тайлов: {n}', 'גרסאות שמורות של סימוני אריחים: {n}'),
    'Some annotation records could not be checked.': (
        'Часть записей разметки проверить не удалось.', 'לא ניתן לבדוק חלק מרשומות הסימון.'),
    'Saved measurements or reports are linked to this dataset.': (
        'С набором связаны измерения или отчёты.', 'למערך מקושרים מדידות או דוחות.'),
    'Move this dataset to the project trash?': (
        'Переместить этот набор в корзину проекта?', 'להעביר את המערך הזה לסל המחזור של הפרויקט?'),
    'The source, tiles, annotations and results stay on disk. Use Restore dataset to work with this version again.': (
        'Исходный снимок, тайлы, разметка и результаты останутся на диске. Чтобы вернуть эту версию, откройте «Корзина наборов…» и нажмите «Восстановить набор».',
        'תמונת המקור, האריחים, הסימונים והתוצאות יישארו בכונן. כדי לעבוד שוב עם הגרסה בחרו בשחזור מערך.'),
    'Move to trash': ('В корзину', 'העברה לסל המחזור'),
    'Project trash': ('Корзина проекта', 'סל המחזור של הפרויקט'),
    'Select a dataset to restore or permanently delete.': (
        'Выберите набор для восстановления или окончательного удаления.',
        'בחרו מערך לשחזור או למחיקה לצמיתות.'),
    'Restore dataset': ('Восстановить набор', 'שחזור מערך'),
    'Dataset moved to the project trash.': ('Набор перемещён в корзину проекта.', 'המערך הועבר לסל המחזור של הפרויקט.'),
    'Dataset restored and selected.': ('Набор восстановлен и выбран.', 'המערך שוחזר ונבחר.'),
}
register_translations({en: ru for en, (ru, he) in _TEXT.items()},
                      hebrew={en: he for en, (ru, he) in _TEXT.items()})


def source_links(datasets):
    """Match by stable source ID. Imported datasets may have no source."""
    links = {}
    for number, record in enumerate(datasets, 1):
        if record.get('source_id'):
            links.setdefault(record['source_id'], []).append(str(number))
    return links


def linked_status(numbers, *, compact=False):
    if len(numbers) == 1:
        return tr('Dataset {number}', number=numbers[0])
    visible = ', '.join(numbers[:3]) + '…' if compact and len(numbers) > 3 else ', '.join(numbers)
    return tr('Datasets {numbers}', numbers=visible)


def _date(record):
    try:
        return datetime.fromisoformat(record['created_at']).astimezone().strftime('%Y-%m-%d %H:%M')
    except (TypeError, ValueError, KeyError, OSError, OverflowError):
        return ''


def _protection(record):
    settings = record.get('settings')
    if isinstance(settings, dict) and (record.get('source_id') or 'auto_protection' in settings):
        # Runs predating the optional protection step did not execute it.
        return tr('Auto protection on' if settings.get('auto_protection') else 'Auto protection off')
    return ''


def dataset_choices(datasets, status_name):
    names = Counter(record.get('name') for record in datasets)
    versions = Counter((record.get('name'), _protection(record)) for record in datasets)
    for number, record in enumerate(datasets, 1):
        name = record.get('name')
        protection, date = _protection(record), _date(record)
        title = dataset_display_name(record, number)
        parts = [title]
        if names[name] > 1:
            parts.append(protection)
            if versions[name, protection] > 1:
                parts.append(date)
        status = status_name(record.get('status', 'ready'))
        parts.append(status)
        details = [title, status, protection, date, record.get('path')]
        yield ' · '.join(filter(None, parts)), '\n'.join(filter(None, details))


def annotation_count(project, dataset_id, *, progress=None, cancelled=None):
    """Count exact tile references in both workflows, never infer them from a shared TIFF."""
    root = Path(project.workspace) / 'annotations'
    try:
        require_owned_path(project, root)
        if not root.exists():
            return 0
        count = 0
        for folder in root.iterdir():
            if cancelled and cancelled():
                raise PipelineCancelled()
            require_owned_path(project, folder)
            if not folder.is_dir():
                continue
            for workflow in ('Training', 'Microscopy'):
                parent = require_owned_path(project, folder / workflow)
                for version in parent.glob('Annotation_*'):
                    if cancelled and cancelled():
                        raise PipelineCancelled()
                    path = require_owned_path(project, version / 'annotation.json')
                    doc = json.loads(filesystem_path(path).read_bytes())
                    if doc['context'].get('dataset_id') == dataset_id:
                        count += 1
        return count
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def _display_path(project, record):
    path = Path(record.get('path') or '')
    root = Path(project.workspace)
    return (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()


def confirm_removal(host, record):
    title = tr('Checking saved annotations…')
    progress = ArchiveProgress(title, lambda **kw: annotation_count(host.project, record['id'], **kw), host)
    progress.label.setText(title)
    try:
        count = progress.run()
        if progress.task.isInterruptionRequested():
            return False
    finally:
        progress.deleteLater()
    details = [host.dataset_combo.currentText(), _display_path(host.project, record),
               tr('Saved tile annotation versions: {n}', n=count) if count is not None else
               tr('Some annotation records could not be checked.')]
    if any(record.get(k) for k in ('last_csv', 'measurement_signature', 'measured_at',
                                    'mask_measurements', 'fiber_measurements')):
        details.append(tr('Saved measurements or reports are linked to this dataset.'))
    details.append(tr('The source, tiles, annotations and results stay on disk. Use Restore dataset to work with this version again.'))
    box = Q.QMessageBox(host)
    box.setWindowTitle(tr('Delete dataset…'))
    box.setIcon(Q.QMessageBox.Icon.Warning)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setText(tr('Move this dataset to the project trash?'))
    box.setInformativeText('\n\n'.join(details))
    remove = box.addButton(tr('Move to trash'), Q.QMessageBox.ButtonRole.DestructiveRole)
    cancel = box.addButton(tr('Cancel'), Q.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec()
    return box.clickedButton() is remove


def _size(size):
    return QtCore.QLocale().formattedDataSize(size, 2)


class _DeletionProgress(ArchiveProgress):
    """Do not interrupt a deletion after the user has confirmed it."""

    def reject(self):
        if not self.task.isRunning():
            super().reject()

    def closeEvent(self, event):
        if self.task.isRunning():
            event.ignore()
        else:
            super().closeEvent(event)


def _purge_selected(host, dialog, ident):
    project = host.project
    title = tr('Check files for deletion')

    def inspect(**kwargs):
        plan = plan_purge(project, ident, **kwargs)
        return plan, annotation_count(project, ident, **kwargs)

    check = ArchiveProgress(title, inspect, dialog)
    check.label.setText(title)
    try:
        result = check.run()
        if not result or check.task.isInterruptionRequested():
            return False
        plan, count = result
    finally:
        check.deleteLater()
    box = Q.QMessageBox(dialog)
    box.setWindowTitle(tr('Delete permanently…'))
    box.setIcon(Q.QMessageBox.Icon.Warning)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setText(tr('Permanently delete this dataset and all files in the folders below?'))
    paths = [path.relative_to(project.workspace).as_posix() for path in plan.roots]
    details = [*paths, tr('Tile files and edits · {size}', size=_size(plan.size)),
               tr('Saved tile annotation versions: {n}', n=count) if count is not None else
               tr('Some annotation records could not be checked.'),
               tr('This cannot be undone. The source image, separate annotations and measurements stay on disk. Annotations using these tiles may no longer open.')]
    box.setInformativeText('\n\n'.join(details))
    remove = box.addButton(tr('Delete permanently'), Q.QMessageBox.ButtonRole.DestructiveRole)
    cancel = box.addButton(tr('Cancel'), Q.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec()
    if box.clickedButton() is not remove or not host.dataset_actions._ready() or host.project is not project:
        return False
    host._archiving = True
    try:
        title = tr('Deleting tile files…')
        work = _DeletionProgress(title, lambda progress, cancelled: purge_dataset(project, plan, progress=progress), dialog)
        work.label.setText(title)
        work.cancel_button.hide()
        work.setWindowFlag(QtCore.Qt.WindowType.WindowCloseButtonHint, False)
        try:
            work.run()
        finally:
            work.deleteLater()
    finally:
        host._archiving = False
        host.dataset_actions.sync()
    host.statusBar().showMessage(tr('Dataset permanently deleted · {size}', size=_size(plan.size)), 10000)
    return True


def choose_removed(host):
    records = removed_datasets(host.project)
    if not records:
        return None
    dialog = Q.QDialog(host)
    dialog.setWindowTitle(tr('Project trash'))
    dialog.resize(650, 340)
    layout = Q.QVBoxLayout(dialog)
    layout.addWidget(Q.QLabel(tr('Select a dataset to restore or permanently delete.')))
    versions = Q.QListWidget()
    layout.addWidget(versions)
    path = Q.QLabel()
    path.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    path.setWordWrap(True)
    path.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
    layout.addWidget(path)
    for record in reversed(records):
        item = Q.QListWidgetItem(' · '.join(filter(None, [record.get('name') or Path(record['path']).name,
                                                          _date(record), _protection(record)])))
        item.setData(QtCore.Qt.ItemDataRole.UserRole, record['id'])
        item.setToolTip(record.get('path', ''))
        item.setData(QtCore.Qt.ItemDataRole.StatusTipRole, _display_path(host.project, record))
        versions.addItem(item)
    buttons = Q.QDialogButtonBox()
    restore = buttons.addButton(tr('Restore dataset'), Q.QDialogButtonBox.ButtonRole.AcceptRole)
    purge = buttons.addButton(tr('Delete permanently…'), Q.QDialogButtonBox.ButtonRole.DestructiveRole)
    purge.setAutoDefault(False)
    restore.setDefault(True)

    def select(item):
        pending = bool(item and purge_pending(host.project, item.data(QtCore.Qt.ItemDataRole.UserRole)))
        restore.setEnabled(bool(item) and not pending)
        path.setText((tr('Unfinished deletion') + ' · ' if pending else '') + (item.statusTip() if item else ''))

    def delete_selected():
        item = versions.currentItem()
        if item is None or not host.dataset_actions._ready():
            return
        try:
            if _purge_selected(host, dialog, item.data(QtCore.Qt.ItemDataRole.UserRole)):
                versions.takeItem(versions.currentRow())
                if not versions.count():
                    dialog.reject()
        except Exception as error:
            select(item)
            host._error(error)

    versions.currentItemChanged.connect(select)
    versions.setCurrentRow(0)
    purge.clicked.connect(delete_selected)
    buttons.addButton(tr('Cancel'), Q.QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    try:
        if dialog.exec() and versions.currentItem():
            return versions.currentItem().data(QtCore.Qt.ItemDataRole.UserRole)
    finally:
        dialog.deleteLater()


class DatasetActions(Q.QToolButton):
    """Keep the trash available even when the last preparation was removed."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        title = tr('Dataset actions')
        self.setText('•••')
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setProperty('helpKey', 'dataset')
        self.setPopupMode(Q.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = Q.QMenu(title, self)
        self.open_folder = menu.addAction(tr('Open dataset folder'), self._open)
        menu.addSeparator()
        self.remove = menu.addAction(tr('Delete dataset…'), lambda: self._change(False))
        self.restore = menu.addAction(tr('Dataset trash…'), lambda: self._change(True))
        self.setMenu(menu)

    def _ready(self):
        w = self.host
        return (w._project_selected and w._project_lock.isLocked() and w.process is None and
                not (w._busy or w._archiving or w._transitioning or w._reload_required))

    def sync(self):
        ready = self._ready()
        current = self.host.dataset_combo.currentData() is not None
        trash = bool(removed_datasets(self.host.project))
        self.setEnabled(ready and (current or trash))
        self.menu().menuAction().setEnabled(self.isEnabled())
        self.open_folder.setEnabled(ready and current)
        self.remove.setEnabled(ready and current)
        self.restore.setEnabled(ready and trash)

    def _open(self):
        if self._ready():
            dataset = self.host.selected_dataset()
            if dataset:
                self.host._open_folder(dataset.get('path'))

    def _change(self, restoring):
        if not self._ready():
            return
        w = self.host
        try:
            if restoring:
                ident = choose_removed(w)
            else:
                record = w.selected_dataset()
                if not record or not confirm_removal(w, record):
                    return
                ident = record['id']
            if not ident or not self._ready():
                return
            editors = prepare_transition(w)
            if editors is None or not self._ready():
                return
            # A failed save must not discard an editor or its uncommitted changes.
            (restore_dataset if restoring else remove_dataset)(w.project, ident)
            retire_editors(w, editors)
            w._editor_session = EditorSession(w)
            w.refresh_project(preserve_settings=True)
            w.statusBar().showMessage(tr('Dataset restored and selected.' if restoring else
                                         'Dataset moved to the project trash.'), 10000)
        except Exception as error:
            w._error(error)
