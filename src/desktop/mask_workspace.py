"""Own one native-tile annotation session across inline and detached views."""
from .editor_sessions import prepare_transition
from .help import attach_help
from .i18n import get_language, register_translations, tr
from .image_controls import tool_icon
from .qt import QtCore, QtWidgets


# In this context "Automatic" qualifies a mode, not a numeric spin-box value.
_MODES = {
    'manual': dict(en='Manual', ru='Ручной', he='ידני'),
    'auto': dict(en='Automatic', ru='Автоматический', he='אוטומטי'),
    'deep': dict(en='SAM', ru='SAM', he='SAM'),
}
_TEXT = {
    'Mask mode': ('Режим работы с масками', 'מצב עבודה עם מסכות'),
    'Draw contours or paint masks on this tile.': (
        'Обводите контуры или рисуйте маски кистью на этом тайле.', 'סמנו קווי מתאר או ציירו מסכות במברשת באריח זה.'),
    'Review measured masks or search all active tiles.': (
        'Проверьте измеренные маски или запустите поиск по активным тайлам.',
        'בדקו מסכות שנמדדו או הפעילו חיפוש בכל האריחים הפעילים.'),
    'Use SAM with prompts or generate proposals automatically.': (
        'Используйте SAM с подсказками или получите предложения автоматически.',
        'השתמשו ב־SAM עם הנחיות או הפיקו הצעות באופן אוטומטי.'),
    'Open in separate window': ('В отдельном окне', 'פתיחה בחלון נפרד'),
    'Return to workspace': ('Вернуть на страницу', 'חזרה לסביבת העבודה'),
    'To dataset': ('К датасету', 'מעבר למערך הנתונים'),
    'Open Dataset on this tile. Importing measured masks is a separate step.': (
        'Открыть «Датасет» на этом тайле. Импорт измеренных масок запускается отдельно.',
        'פתיחת מערך הנתונים באריח הזה. ייבוא מסכות שנמדדו מופעל בנפרד.'),
    'Choose tiles for annotation': ('Выберите тайлы для разметки', 'בחירת אריחים לסימון'),
    'Prepare images or open a folder of prepared tiles.': (
        'Подготовьте снимки или откройте папку с готовыми тайлами.',
        'הכינו תמונות או פתחו תיקייה עם אריחים מוכנים.'),
    'Select a project to start annotating.': (
        'Чтобы начать разметку, создайте или откройте проект.', 'כדי להתחיל בסימון, צרו או פתחו פרויקט.'),
    'No active tiles with native pixels. Check the dataset on the Tiles page.': (
        'Нет активных тайлов с исходными пикселями. Проверьте набор в разделе «Тайлы».',
        'אין אריחים פעילים עם פיקסלים מקוריים. בדקו את מערך הנתונים בדף האריחים.'),
    'Annotation will resume when the current task finishes.': (
        'Разметка будет доступна после завершения задачи.', 'הסימון יתחדש בסיום המשימה הנוכחית.'),
    'Go to Preparation': ('К подготовке', 'מעבר להכנה'),
    'Go to Tiles': ('К тайлам', 'מעבר לאריחים'),
    'Retry opening the editor': ('Повторить открытие редактора', 'ניסיון נוסף לפתיחת העורך'),
}
register_translations({k: pair[0] for k, pair in _TEXT.items()}, hebrew={k: pair[1] for k, pair in _TEXT.items()})


class MaskWorkspace(QtWidgets.QWidget):
    """The host switches to the existing measured canvas for classic detection."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.host = page, page.host
        self.editor = self.dialog = None
        self.mode = 'manual'
        self.controls = QtWidgets.QWidget()
        self.controls.setAccessibleName(tr('Mask mode'))
        row = QtWidgets.QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.buttons = {}
        tips = ('Draw contours or paint masks on this tile.',
                'Review measured masks or search all active tiles.',
                'Use SAM with prompts or generate proposals automatically.')
        for (key, labels), tip in zip(_MODES.items(), tips):
            button = QtWidgets.QToolButton()
            button.setText(labels[get_language()])
            button.setToolTip(tr(tip))
            button.setCheckable(True)
            button.setChecked(key == self.mode)
            button.clicked.connect(lambda checked, name=key: self.select_mode(name))
            row.addWidget(attach_help(button, 'object_workspace'))
            self.buttons[key] = button
        self.detach = QtWidgets.QToolButton()
        self.detach.setProperty('buttonIcon', 'dock')
        self.detach.clicked.connect(self.open_window)
        row.addSpacing(4)
        row.addWidget(attach_help(self.detach, 'mask_start'))
        self._set_detach()
        self.detach.setEnabled(False)
        self.to_dataset = QtWidgets.QToolButton()
        self.to_dataset.setText(tr('To dataset'))
        self.to_dataset.setToolTip(tr('Open Dataset on this tile. Importing measured masks is a separate step.'))
        self.to_dataset.clicked.connect(self._open_dataset)
        row.addWidget(attach_help(self.to_dataset, 'mask_start'))
        self.to_dataset.hide()
        self.body = QtWidgets.QVBoxLayout(self)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        self.empty = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.empty)
        layout.addStretch()
        self.title = QtWidgets.QLabel()
        self.title.setObjectName('sectionTitle')
        self.note = QtWidgets.QLabel()
        self.note.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.note.setObjectName('muted')
        for label in (self.title, self.note):
            label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.action = QtWidgets.QPushButton()
        self.action.clicked.connect(self._empty_action)
        layout.addWidget(self.action, 0, QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        self.body.addWidget(self.empty)
        # Coalesce page, project, dataset and selection changes during one UI update.
        self._sync = QtCore.QTimer(self)
        self._sync.setSingleShot(True)
        self._sync.timeout.connect(self.sync)
        page.review.tile_changing.connect(self.schedule)

    def _set_detach(self):
        title = tr('Return to workspace' if self.dialog else 'Open in separate window')
        self.detach.setText(title)
        self.detach.setToolTip(title)
        self.detach.setAccessibleName(title)
        self.detach.setIcon(tool_icon(self.detach, 'dock'))

    def fit_controls(self, width):
        style = QtCore.Qt.ToolButtonStyle
        self.detach.setToolButtonStyle(style.ToolButtonTextBesideIcon if self.dialog or
                                       width >= 1050 * self.host._ui_scale else style.ToolButtonIconOnly)

    def select_mode(self, mode):
        if mode not in _MODES:
            raise ValueError(mode)
        if mode != self.mode:
            if self.editor is None or (self.leave() if mode == 'auto' else self.editor.set_annotation_mode(mode)):
                self.mode = mode
                self.page.show_surface()
        for name, button in self.buttons.items():
            button.setChecked(name == self.mode)
        self.detach.setVisible(self.mode != 'auto')
        self.to_dataset.setVisible(self.mode == 'auto')
        self._update_dataset_button()
        return self.mode == mode

    def _update_dataset_button(self):
        record = self.page.review.record
        self.to_dataset.setEnabled(bool(record and record.get('native_filename') and not self.host._busy))

    def _open_dataset(self):
        """Keep a transfer explicit. Opening the tab does not create annotations."""
        if self.select_mode('manual'):
            self.sync()
            if self.editor:
                self.editor.tabs.setCurrentIndex(2)
                self.editor.import_button.setFocus()

    def schedule(self):
        self._sync.start(0)

    def _message(self, message, button=None):
        self.title.setText(tr('Choose tiles for annotation') if button else '')
        self.note.setText(message)
        self.action.setVisible(bool(button))
        self.action.setText(tr(button) if button else '')
        self.empty.show()
        self.detach.setEnabled(False)

    def _empty_action(self):
        if self.host.selected_dataset() and self.page.review.record and self.page.review.record.get('native_filename'):
            self.sync()
        else:
            self.host.sidebar.setCurrentRow(2 if self.host.selected_dataset() else 1)

    def sync(self):
        host, review = self.host, self.page.review
        self._update_dataset_button()
        if (host.objects_page is not self.page or host.pages.currentWidget() is not self.page
                or self.page.stack.currentWidget() is not self or not host._editor_session.active
                or host._reload_required or not host._project_lock.isLocked()):
            return
        if host._busy or host.process is not None:
            self._message(tr('Annotation will resume when the current task finishes.'))
            return
        dataset = host.selected_dataset()
        if not host._project_selected:
            self._message(tr('Select a project to start annotating.'))
            return
        if not dataset:
            self._message(tr('Prepare images or open a folder of prepared tiles.'), 'Go to Preparation')
            return
        if not review.dataset or dataset['id'] != review.dataset['id']:
            return
        record = review.record
        if not record or not record.get('native_filename'):
            self._message(host._dataset_error or tr(
                'No active tiles with native pixels. Check the dataset on the Tiles page.'), 'Go to Tiles')
            return
        if self.editor is not None:
            if self.editor.current_tile_name == record['filename']:
                if not self.editor.sync_tile_version(record.get('edit_reference')):
                    # A gesture or a running export still owns the previous draft.
                    self._sync.start(250)
            elif not self.editor.select_tile(record['filename']):
                self._tile_changed(self.editor.current_tile_name)
            return
        from .training_editor import TrainingEditor
        try:
            editor = TrainingEditor(host.project, dataset, record, host, embedded=True, records=host._tile_records)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            self._message(str(error), 'Retry opening the editor')
            return
        self.editor = editor
        # MainWindow already provides F1. Use the local shortcut when detached.
        editor.setProperty('helpKey', 'mask_start')
        editor._help_shortcut.setEnabled(False)
        editor.tileChanged.connect(self._tile_changed)
        # An edit can become active while the previous region is being read.
        editor.regionOpened.connect(self.schedule)
        editor.published.connect(self._published)
        self.body.addWidget(editor, 1)
        self.empty.hide()
        editor.set_annotation_mode(self.mode)
        editor.show()
        self.detach.setEnabled(True)

    def _tile_changed(self, filename):
        if self.editor and filename:
            self.page.review.select_tile(filename)

    def _published(self):
        editor = self.editor
        if editor is None or editor is not self.sender() or not editor.request:
            return
        action, options = editor.request
        annotation = editor.feature_annotation
        if editor.project is self.host.project and self.host.start_job(action, **options):
            self.host._feature_annotation = annotation
            self.select_mode('auto')
        elif self.editor is editor:
            editor.request = None

    def open_window(self):
        if self.dialog:
            self.dialog.close()
            return
        if self.editor is None:
            return
        dialog = self.dialog = QtWidgets.QDialog(self.host)
        dialog.setWindowTitle(tr('Mask editor'))
        dialog.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint, True)
        layout = QtWidgets.QVBoxLayout(dialog)
        self.buttons['auto'].hide()
        self._set_detach()
        self.fit_controls(self.page.width())
        layout.addWidget(self.controls, 0, QtCore.Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.editor, 1)
        self.editor._help_shortcut.setEnabled(True)
        dialog.finished.connect(self._reattach)
        dialog.resize(self.host.size().boundedTo(self.host.screen().availableGeometry().size()))
        dialog.open()

    def _reattach(self):
        dialog, self.dialog = self.dialog, None
        self.page.tools.addWidget(self.controls)
        self.buttons['auto'].show()
        self._set_detach()
        self.fit_controls(self.page.width())
        self.controls.show()
        self.body.addWidget(self.editor, 1)
        self.editor._help_shortcut.setEnabled(False)
        self.editor.show()
        dialog.deleteLater()

    def leave(self):
        """Veto a transition before changing the selected dataset or target."""
        if self.editor is not None:
            if prepare_transition(self.host, only=self.editor) is None:
                return False
            self.release()
        return True

    def release(self):
        self._sync.stop()
        if self.dialog:
            self.dialog.close()
        editor, self.editor = self.editor, None
        if editor is not None:
            editor.discard_pending_changes()
            editor.close()
            self.body.removeWidget(editor)
            editor.deleteLater()
        self.detach.setEnabled(False)
