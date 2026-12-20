"""Project metadata diagnostics and bounded SQL browsing for desktop owners."""
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from .i18n import register_translations, tr
from .project_display import dataset_display_name, source_display_name
from .qt import QtCore, QtGui, QtWidgets
from .table_style import configure_table
from .storage_names import filesystem_path, version_path


_TEXT = {
    'Project database…': ('База данных проекта…', 'מסד הנתונים של הפרויקט…'),
    'Project database': ('База данных проекта', 'מסד הנתונים של הפרויקט'),
    'Close': ('Закрыть', 'סגירה'),
    'Help': ('Справка', 'עזרה'),
    'SQLite catalog: current': ('Каталог SQLite актуален', 'קטלוג SQLite מעודכן'),
    'SQLite catalog: missing': ('Каталог SQLite ещё не создан', 'קטלוג SQLite טרם נוצר'),
    'SQLite catalog: unavailable': ('Каталог SQLite требует проверки', 'קטלוג SQLite דורש בדיקה'),
    'Refresh catalog': ('Обновить каталог', 'עדכון הקטלוג'),
    'Check project files': ('Проверить файлы проекта', 'בדיקת קובצי הפרויקט'),
    'Checks paths, tile manifests, pending annotations and manual labels. Image pixels are checked separately.': (
        'Проверяются пути, манифесты нарезки, разметка перед измерением и ручные метки. Пиксели проверяются отдельно.',
        'נבדקים נתיבים, מידע על אריחים, תיוגים ממתינים ותוויות ידניות. הפיקסלים נבדקים בנפרד.'),
    'Pending annotations': ('Разметка перед измерением', 'תיוגים ממתינים'),
    'Manual labels': ('Ручные метки', 'תוויות ידניות'),
    'Paths and manifests checked: {checked}. Issues: {issues}.': (
        'Проверено путей и манифестов: {checked}. Замечаний: {issues}.',
        'נתיבים וקובצי מטא־נתונים שנבדקו: {checked}. בעיות: {issues}.'),
    'No recorded project files to check.': ('В проекте нет зарегистрированных файлов для проверки.', 'אין בפרויקט קבצים רשומים לבדיקה.'),
    'For missing files, open a complete project copy. Check any external paths separately.': (
        'Если файлы отсутствуют, откройте полную копию проекта. Внешние пути проверьте отдельно.',
        'אם חסרים קבצים, פתחו עותק מלא של הפרויקט. בדקו נתיבים חיצוניים בנפרד.'),
    'Source TIFF': ('Исходный TIFF', 'קובץ TIFF מקור'),
    'Prepared tiles': ('Подготовленные тайлы', 'אריחים מוכנים'),
    'Raw tiles folder': ('Папка исходных тайлов', 'תיקיית האריחים הגולמיים'),
    'Annotations folder': ('Папка разметки', 'תיקיית התיוגים'),
    'Measurement folder': ('Папка измерения', 'תיקיית המדידה'),
    'Measurement CSV': ('CSV измерения', 'קובץ CSV של המדידה'),
    'Available': ('Доступно', 'זמין'),
    'Missing or inaccessible': ('Отсутствует или недоступно', 'חסר או אינו נגיש'),
    'External path (check separately)': ('Внешний путь (проверьте отдельно)', 'נתיב חיצוני (יש לבדוק בנפרד)'),
    'No absolute path recorded': ('Абсолютный путь не записан', 'לא נרשם נתיב מוחלט'),
    'Rebuild catalog': ('Пересоздать каталог', 'בנייה מחדש של הקטלוג'),
    'Back up project metadata…': ('Копия метаданных проекта…', 'גיבוי מטא־נתוני הפרויקט…'),
    'Sources: {sources} · Datasets: {datasets} · History entries: {history}': (
        'Исходники: {sources} · Наборы: {datasets} · Записи истории: {history}',
        'מקורות: {sources} · מערכים: {datasets} · רשומות היסטוריה: {history}'),
    'Saved project metadata is indexed here. JSON remains authoritative. Images, masks, manual labels, measurement CSVs and models are stored separately. For a full backup, close SoLoData and copy the entire project folder.': (
        'Здесь учитываются сохранённые метаданные проекта. Основным остаётся JSON. Изображения, маски, ручные метки, CSV измерений и модели хранятся отдельно. Для полной резервной копии закройте SoLoData и скопируйте всю папку проекта.',
        'כאן מקוטלגים מטא־נתונים שמורים של הפרויקט. JSON נשאר המקור הקובע. תמונות, מסכות, תוויות ידניות, CSV של מדידות ומודלים נשמרים בנפרד. לגיבוי מלא סגרו את SoLoData והעתיקו את כל תיקיית הפרויקט.'),
    'Saved datasets': ('Сохранённые наборы', 'מערכים שמורים'),
    'Saved history': ('Сохранённая история', 'היסטוריה שמורה'),
    'Dataset name': ('Название набора', 'שם המערך'),
    'Saved status': ('Сохранённое состояние', 'מצב שמור'),
    'Event time (UTC)': ('Время события (UTC)', 'זמן האירוע (UTC)'),
    'Action key': ('Ключ действия', 'מפתח הפעולה'),
    'Previous page': ('Предыдущая страница', 'העמוד הקודם'),
    'Next page': ('Следующая страница', 'העמוד הבא'),
    'Rows {first}–{last} of {total}': ('Строки {first}–{last} из {total}', 'שורות {first}–{last} מתוך {total}'),
    'Database operation failed': ('Операция с базой не выполнена', 'פעולת מסד הנתונים נכשלה'),
    'Choose a parent folder for the metadata-only backup': (
        'Выберите папку для копии только метаданных', 'בחרו תיקיית אב לגיבוי המטא־נתונים בלבד'),
    'Metadata backup saved: {path}\nImages, masks, labels, CSVs and models are not included.': (
        'Копия метаданных сохранена: {path}\nИзображения, маски, метки, CSV и модели в неё не входят.',
        'גיבוי המטא־נתונים נשמר: {path}\nתמונות, מסכות, תוויות, CSV ומודלים אינם כלולים.'),
    'Previous catalog preserved: {path}': ('Прежний каталог сохранён: {path}', 'הקטלוג הקודם נשמר: {path}'),
    'Unsupported or unrelated project catalog; file preserved': (
        'Каталог другой программы или неподдерживаемой версии; файл сохранён.',
        'הקטלוג שייך ליישום אחר או לגרסה לא נתמכת; הקובץ נשמר.'),
    'Project catalog is out of date; synchronize or rebuild it': (
        'Каталог устарел. Нажмите «Обновить каталог» или «Пересоздать каталог».',
        'הקטלוג אינו מעודכן. בחרו עדכון או בנייה מחדש של הקטלוג.'),
    'Catalog integrity check failed': (
        'Проверка целостности каталога не пройдена. Пересоздайте каталог.',
        'בדיקת תקינות הקטלוג נכשלה. בנו את הקטלוג מחדש.'),
    'The catalog must not be a symbolic link': (
        'Вместо каталога обнаружена символическая ссылка. Используйте обычный локальный файл.',
        'הקטלוג הוא קישור סמלי. השתמשו בקובץ מקומי רגיל.'),
    'Project changed while indexing; retry after the writer finishes': (
        'Проект изменился во время обновления каталога. Повторите после завершения записи.',
        'הפרויקט השתנה בזמן עדכון הקטלוג. נסו שוב לאחר סיום הכתיבה.'),
    'Project changed during rebuild; retry': (
        'Проект изменился во время пересоздания каталога. Повторите операцию.',
        'הפרויקט השתנה בזמן בניית הקטלוג מחדש. נסו שוב.'),
    'Project changed during backup; retry after the writer finishes': (
        'Проект изменился во время резервного копирования. Повторите после завершения записи.',
        'הפרויקט השתנה בזמן הגיבוי. נסו שוב לאחר סיום הכתיבה.'),
    'Backup integrity check failed': ('Копия не прошла проверку целостности.', 'הגיבוי נכשל בבדיקת התקינות.'),
    'file is not a database': (
        'Файл каталога повреждён или не является базой SQLite. Нажмите «Пересоздать каталог».',
        'קובץ הקטלוג פגום או שאינו מסד SQLite. בחרו בנייה מחדש של הקטלוג.'),
    'database is locked': (
        'Каталог занят другим обращением. Повторите после завершения операции.',
        'הקטלוג נעול לשימוש אחר. נסו שוב לאחר סיום הפעולה.'),
}
register_translations({key: value[0] for key, value in _TEXT.items()},
                      hebrew={key: value[1] for key, value in _TEXT.items()})


def _project_file_report(project):
    """Check active locators, pending imports and labels without opening images."""
    from contextlib import closing
    from .label_database import LabelDatabase
    from .object_labels import LABELS_FILENAME, _load_legacy_document, _measurement
    from .project import is_unfinished_preparation
    from .project_relocation import pending_label_path
    from .service import _measurement_labels, dataset_manifest

    root = Path(project.workspace).resolve()
    checks = {}

    def add(label, value, kind, dataset=None):
        # A source TIFF is commonly registered both on its own and on each run.
        key = (kind, str(value or ''))
        if key in checks:
            return not checks[key][2]
        path = Path(value) if isinstance(value, str) and value.strip() else None
        display = str(path) if path is not None else '—'
        error = ''
        try:
            if path is None or not path.is_absolute():
                error = tr('No absolute path recorded')
            elif not path.is_relative_to(root) or not path.resolve().is_relative_to(root):
                error = tr('External path (check separately)')
            elif kind == 'dataset':
                display = str(path / 'overview' / '*_tiles_coords.json')
                dataset_manifest(dataset)
            elif not (path.is_file() if kind == 'file' else path.is_dir()):
                error = tr('Missing or inaccessible')
        except (KeyError, TypeError, OSError, ValueError, RuntimeError) as exc:
            error = str(exc) or tr('Missing or inaccessible')
        checks[key] = (tr(label), display, error)
        return not error

    for source in project.sources:
        add('Source TIFF', source.get('path'), 'file')
    for dataset in project.datasets:
        if dataset.get('source_path'):
            add('Source TIFF', dataset['source_path'], 'file')
        if is_unfinished_preparation(dataset):
            continue
        accessible = add('Prepared tiles', dataset.get('path'), 'dataset', dataset)
        for field, label, kind in (('raw_path', 'Raw tiles folder', 'dir'),
                                   ('labels_dir', 'Annotations folder', 'dir'),
                                   ('results_dir', 'Measurement folder', 'dir'),
                                   ('last_csv', 'Measurement CSV', 'file')):
            if dataset.get(field):
                add(label, dataset[field], kind)
        if 'pending_labels' in dataset:
            display, error = '—', ''
            try:
                display = str(pending_label_path(project, dataset))
                if accessible:
                    _measurement_labels(project, dataset)
                elif not Path(display).is_dir():
                    error = tr('Missing or inaccessible')
            except (KeyError, TypeError, OSError, ValueError, RuntimeError) as exc:
                error = str(exc) or tr('Missing or inaccessible')
            checks['pending', dataset.get('id')] = (tr('Pending annotations'), display, error)
        if dataset.get('results_dir') and not checks['dir', str(dataset['results_dir'])][2]:
            store = LabelDatabase(dataset['results_dir'])
            label_path = store.path
            error = ''
            try:
                database = store.present
                if not database:
                    reference = f"{dataset.get('id')}:{dataset.get('measurement_signature')}"
                    store.check_checkpoint(reference, (), project=project)
                    store.check_legacy_allowed()
                    label_path = store.output / LABELS_FILENAME
                    if filesystem_path(label_path).is_symlink():
                        raise ValueError(tr('Manual label output must not be a symlink'))
                    if not filesystem_path(label_path).exists():
                        continue
                identity, indexed = None, None
                if dataset.get('last_csv') and not checks['file', str(dataset['last_csv'])][2]:
                    indexed, identity = _measurement(dataset, fresh=True)[-2:]
                if database:
                    with closing(store.connect(readonly=True, recover_journal=False)) as db, db:
                        db.execute('BEGIN')
                        document, events = store.checked_contents(db, identity, indexed=indexed, project=project)
                        store.check_checkpoint(document['measurement_reference'], events, project=project)
                else:
                    if identity is None:
                        raise ValueError(tr('Measurement CSV is missing or outside its measurement directory'))
                    _load_legacy_document(filesystem_path(store.output), indexed, identity)
            except (json.JSONDecodeError, UnicodeError, RecursionError):
                error = tr('Invalid manual object labels')
            except (OSError, ValueError, sqlite3.Error) as exc:
                error = str(exc)
            checks['labels', str(label_path)] = (tr('Manual labels'), str(label_path), error)

    issues = [f'{label} · {error}\n{path}' for label, path, error in checks.values() if error]
    lines = [tr('Paths and manifests checked: {checked}. Issues: {issues}.',
                checked=len(checks), issues=len(issues)),
             tr('Checks paths, tile manifests, pending annotations and manual labels. Image pixels are checked separately.')]
    if issues:
        lines.extend(['', *issues, '', tr('For missing files, open a complete project copy. Check any external paths separately.')])
    elif not checks:
        lines.append(tr('No recorded project files to check.'))
    available = [f'{label} · {path}' for label, path, error in checks.values() if not error]
    if available:
        lines.extend(['', tr('Available'), *available])
    return '\n'.join(lines)


class DatabaseDialog(QtWidgets.QDialog):
    """Modal maintenance under the main window's project lock, without a worker."""
    PAGE_SIZE = 100

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.catalog = project.catalog()
        self.project = project
        self._saved_settings = dict(project.settings)
        self._help_center = None
        self.offset = 0
        self.setWindowTitle(tr('Project database'))
        self.resize(900, 590)
        layout = QtWidgets.QVBoxLayout(self)
        explanation = QtWidgets.QLabel(tr(
            'Saved project metadata is indexed here. JSON remains authoritative. Images, masks, manual labels, measurement CSVs and models are stored separately. For a full backup, close SoLoData and copy the entire project folder.'))
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.state = QtWidgets.QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        layout.addWidget(self.state)
        path = QtWidgets.QLabel(str(self.catalog.path))
        path.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        path.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        path.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        path.setWordWrap(True)
        layout.addWidget(path)
        row = QtWidgets.QHBoxLayout()
        self.sync_button = QtWidgets.QPushButton(tr('Refresh catalog'))
        self.sync_button.clicked.connect(lambda: self._operate(self.catalog.synchronize))
        self.rebuild_button = QtWidgets.QPushButton(tr('Rebuild catalog'))
        self.rebuild_button.clicked.connect(self._rebuild)
        self.backup_button = QtWidgets.QPushButton(tr('Back up project metadata…'))
        self.backup_button.clicked.connect(self._backup)
        for button in (self.sync_button, self.rebuild_button, self.backup_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.kind = QtWidgets.QComboBox()
        self.kind.addItem(tr('Saved datasets'), 'datasets')
        self.kind.addItem(tr('Saved history'), 'history')
        self.kind.currentIndexChanged.connect(self._reset_page)
        layout.addWidget(self.kind)
        self.table = QtWidgets.QTableWidget()
        configure_table(self.table)
        self.table.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        pages = QtWidgets.QHBoxLayout()
        self.previous = QtWidgets.QPushButton(tr('Previous page'))
        self.next = QtWidgets.QPushButton(tr('Next page'))
        self.previous.clicked.connect(lambda: self._page(-1))
        self.next.clicked.connect(lambda: self._page(1))
        self.page_label = QtWidgets.QLabel()
        for widget in (self.previous, self.page_label, self.next):
            pages.addWidget(widget)
        layout.addLayout(pages)
        self.file_report = QtWidgets.QPlainTextEdit()
        self.file_report.setReadOnly(True)
        self.file_report.setAccessibleName(tr('Check project files'))
        self.file_report.setVisible(False)
        layout.addWidget(self.file_report, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close |
                                            QtWidgets.QDialogButtonBox.StandardButton.Help)
        self.check_files_button = buttons.addButton(tr('Check project files'), QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        self.check_files_button.clicked.connect(self._check_files)
        buttons.rejected.connect(self.reject)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText(tr('Close'))
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Help).setText(tr('Help'))
        buttons.helpRequested.connect(self._show_help)
        self._help_shortcut = QtGui.QShortcut(QtGui.QKeySequence('F1'), self)
        self._help_shortcut.activated.connect(self._show_help)
        layout.addWidget(buttons)
        self.refresh()

    def _check_files(self):
        self.file_report.setPlainText(_project_file_report(self.project))
        self.file_report.show()
        self.file_report.setFocus()

    def _show_help(self):
        # A child of this modal dialog remains interactive while its owner is blocked.
        from .help_center import HelpCenter
        if self._help_center is None:
            self._help_center = HelpCenter(self, current_settings=self._saved_settings)
        self._help_center.open_topic('database')
        self._help_center.show()
        self._help_center.raise_()
        self._help_center.activateWindow()

    def refresh(self, *, check_integrity=True):
        # Only routine navigation after a successful check may skip a full
        # scan. Never clear a known integrity failure with a freshness check.
        if getattr(self, 'report', {}).get('state') != 'current':
            check_integrity = True
        self.report = self.catalog.status(check_integrity=check_integrity)
        if self.report['state'] == 'current':
            # Label audit events are durable in their measurement database even
            # before the next project JSON/catalog checkpoint.
            self.report['counts']['history'] = len(self.project.history)
        state = self.report['state']
        text = tr('SQLite catalog: ' + state)
        if state == 'current':
            text += '\n' + tr('Sources: {sources} · Datasets: {datasets} · History entries: {history}',
                                **self.report['counts'])
        elif self.report.get('error'):
            text += '\n' + tr(self.report['error'])
        if getattr(self.project, '_label_history_error', None):
            text += '\n' + self.project._label_history_error
        self.state.setText(text)
        self.backup_button.setEnabled(state == 'current')
        self.rebuild_button.setEnabled(state != 'current')
        self._load_page()

    def _reset_page(self):
        self.offset = 0
        self.refresh(check_integrity=False)

    def _page(self, direction):
        self.offset = max(0, self.offset + direction * self.PAGE_SIZE)
        self.refresh(check_integrity=False)

    def _page_values(self, kind):
        if kind == 'history':
            events = self.project.history[self.offset:self.offset + self.PAGE_SIZE]
            datasets = self.catalog.linked_records('datasets', (event.get('dataset_id') for event in events))
            names = {key: dataset_display_name(record, record['number']) for key, record in datasets.items()}
            return [(event.get('time', ''), event.get('action', ''), names.get(event.get('dataset_id'), '—'))
                    for event in events]
        datasets = self.catalog.records('datasets', offset=self.offset, limit=self.PAGE_SIZE)
        sources = self.catalog.linked_records('sources', (record.get('source_id') for record in datasets))
        names = {key: source_display_name(record, record['number']) for key, record in sources.items()}
        return [(dataset_display_name(record, number), record.get('status') or '—',
                 names.get(record.get('source_id'), '—'))
                for number, record in enumerate(datasets, self.offset + 1)]

    def _load_page(self):
        kind = self.kind.currentData()
        total = self.report.get('counts', {}).get(kind, 0)
        self.offset = min(self.offset, max(0, (total - 1) // self.PAGE_SIZE * self.PAGE_SIZE))
        titles = ('Dataset name', 'Saved status', 'Source TIFF') if kind == 'datasets' else (
            'Event time (UTC)', 'Action key', 'Dataset name')
        rows = []
        if self.report['state'] == 'current':
            try:
                rows = self._page_values(kind)
            except (OSError, ValueError, sqlite3.Error) as error:
                self.report.update(state='unavailable', error=str(error))
                self.backup_button.setEnabled(False)
                self.rebuild_button.setEnabled(True)
                self.state.setText(tr('SQLite catalog: unavailable') + '\n' + tr(str(error)))
        self.table.setColumnCount(len(titles))
        self.table.setHorizontalHeaderLabels([tr(title) for title in titles])
        self.table.setRowCount(len(rows))
        for i, values in enumerate(rows):
            for j, value in enumerate(values):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem(str(value)))
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.page_label.setText(tr('Rows {first}–{last} of {total}',
                                   first=self.offset + 1 if rows else 0,
                                   last=self.offset + len(rows), total=total))
        self.previous.setEnabled(self.offset > 0)
        self.next.setEnabled(self.offset + len(rows) < total and bool(rows))

    def _operate(self, operation):
        try:
            result = operation()
        except (OSError, ValueError, sqlite3.Error) as error:
            QtWidgets.QMessageBox.warning(self, tr('Database operation failed'), tr(str(error)))
            result = None
        self.refresh()
        return result

    def _rebuild(self):
        result = self._operate(self.catalog.rebuild)
        if result and result.get('preserved_catalog'):
            self.state.setText(self.state.text() + '\n' + tr('Previous catalog preserved: {path}',
                                                                           path=result['preserved_catalog']))

    def _backup(self):
        parent = QtWidgets.QFileDialog.getExistingDirectory(
            self, tr('Choose a parent folder for the metadata-only backup'), str(self.catalog.project_path.parent))
        if parent:
            destination = version_path(parent, 'Project_metadata_' + datetime.now().strftime('%Y-%m-%d'))
            result = self._operate(lambda: self.catalog.backup(destination))
            if result:
                QtWidgets.QMessageBox.information(self, tr('Project database'),
                    tr('Metadata backup saved: {path}\nImages, masks, labels, CSVs and models are not included.',
                       path=result['path']))
