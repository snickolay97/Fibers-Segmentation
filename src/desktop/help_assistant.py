"""Opt-in help chat, explicit screenshot review and local guided tours."""

from html import escape
from queue import Empty, SimpleQueue
from threading import Thread

from src.default_settings import AI_HELP_DEFAULTS as CONFIG
from . import help_chat_store, help_credentials, help_openai, help_screens, help_tour
from .help_transcript import Transcript
from .help_ai_text import label
from .help_session import Exchange, worker
from .help_safety import review_answer
from .parameter_reference import PARAMETER_REFERENCE
from .qt import QtCore, QtGui, QtWidgets


_CHAT_ID = QtCore.Qt.ItemDataRole.UserRole
_UPDATED = int(_CHAT_ID) + 1


_GUIDES = {
    'import_guide': ('data_page', 'add_images', 'source_table'),
    'size_guide': ('preparation_page', 'tile_size', 'preview'),
    'gamma_guide': ('preparation_page', 'enable_gamma', 'gamma', 'preview'),
    'tiles_guide': ('tiles_page', 'tile_list', 'tile_model', 'tile_native'),
    'sam_guide': ('objects_page', 'objects_masks', 'mask_sam'),
    'table_guide': ('results_page', 'feature_table', 'export_table'),
    'model_guide': ('models_page', 'model_classes', 'model_split'),
    'solo_guide': ('soloimage_page', 'soloimage_search', 'soloimage_open'),
}


class _ChatList(QtWidgets.QListWidget):
    """Explicit row requests activate a chat. Qt focus and cursor moves do not."""

    def setCurrentRow(self, row, *args):
        super().setCurrentRow(row, *args)
        if row >= 0 and self.currentRow() == row:
            self.itemActivated.emit(self.currentItem())


class _Composer(QtWidgets.QPlainTextEdit):
    """Multiline input. Never send a paste or a modifier-assisted newline."""

    def text(self):
        return self.toPlainText()

    def setText(self, text):
        self.setPlainText(text)

    def keyPressEvent(self, event):
        if event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            mods = event.modifiers() & ~QtCore.Qt.KeyboardModifier.KeypadModifier
            if mods == QtCore.Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText('\n')
                event.accept()
                return
            if mods == QtCore.Qt.KeyboardModifier.NoModifier:
                if not event.isAutoRepeat():
                    self.send_button.click()
                event.accept()
                return
        super().keyPressEvent(event)


class Assistant(QtWidgets.QDialog):
    def __init__(self, center):
        super().__init__(center)
        self.center = center
        self.main = center.parentWidget()
        self.language = center.language
        self.targets = help_tour.catalog(self.language)
        self.history = []
        self.previous_parameters = ()
        self.turns = []
        self.chat_id = None
        self.chat_updated = None
        self.resume_chat = None
        self.needs_choice = False
        self.floating = None
        self.selected = -1
        self.image = None
        self.retry_pending = False
        self.account_id = None
        self.exchange = None
        self.guide = None
        self.busy = self.saved = self.available = False
        self.setWindowTitle(self.text('title') + ' · ' + CONFIG['model_label'])
        self.setLayoutDirection(center.layoutDirection())
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint)
        self.setSizeGripEnabled(True)
        self.resize(QtCore.QSize(1080, 755).boundedTo(
            self.screen().availableGeometry().size() - QtCore.QSize(35, 65)))
        self._fit_controls()
        self.results = SimpleQueue()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.poll)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(8)

        def note(parent, name=None, bold=False):
            widget = QtWidgets.QLabel(self.text(name) if name else '')
            widget.setWordWrap(True)
            widget.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            if bold:
                font = widget.font()
                font.setBold(True)
                widget.setFont(font)
            parent.addWidget(widget)
            return widget

        def button(row, name, action):
            widget = QtWidgets.QPushButton(self.text(name))
            widget.setAutoDefault(False)
            widget.clicked.connect(action)
            row.addWidget(widget)
            return widget

        header = QtWidgets.QHBoxLayout()
        layout.addLayout(header)
        self.chats_toggle = button(header, 'chats', self.toggle_chats)
        self.chats_toggle.setCheckable(True)
        self.chats_toggle.setChecked(True)
        self.clear_chat = button(header, 'clear', self.reset_chat)
        self.budget = note(header, bold=True)
        header.setStretch(2, 1)
        self.manual = button(header, 'help_button', lambda: self.navigate('topic', 'ai_help'))
        self.manual.setToolTip(self.text('manual'))
        self.settings = button(header, 'settings', self.toggle_account)
        self.settings.setCheckable(True)
        self.meter = QtWidgets.QProgressBar()
        self.meter.setRange(0, CONFIG['budget_usd'] * 100)
        self.meter.setTextVisible(False)
        self.meter.setMaximumHeight(6)
        self.meter.setStyleSheet('QProgressBar { min-height: 4px; max-height: 4px; border: none; }')
        layout.addWidget(self.meter)
        self.account = QtWidgets.QGroupBox('OpenAI · ' + CONFIG['model_label'])
        account_layout = QtWidgets.QVBoxLayout(self.account)
        layout.addWidget(self.account)
        keys = QtWidgets.QHBoxLayout()
        account_layout.addLayout(keys)
        self.key = QtWidgets.QLineEdit()
        self.key.setPlaceholderText(self.text('key'))
        self.key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.key.setMaxLength(513)
        self.key.setDragEnabled(False)
        self.key.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        keys.addWidget(self.key, 1)
        self.save = button(keys, 'save', self.save_key)
        self.remove = button(keys, 'remove', self.remove_key)
        self.check = button(keys, 'test', lambda: self.start(check=True))
        self.status = note(account_layout)
        note(account_layout, 'billing')
        self.split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        layout.addWidget(self.split, 1)
        self.sidebar = QtWidgets.QWidget()
        side = QtWidgets.QVBoxLayout(self.sidebar)
        side.setContentsMargins(0, 0, 5, 0)
        note(side, 'past', bold=True)
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText(self.text('find'))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.filter_chats)
        side.addWidget(self.filter)
        self.chats = _ChatList()
        self.chats.setWordWrap(True)
        self.chats.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chats.setSpacing(3)
        self.chats.currentItemChanged.connect(self.update_delete)
        self.chats.itemClicked.connect(self.choose_chat)
        self.chats.itemActivated.connect(self.choose_chat)
        side.addWidget(self.chats, 1)
        self.store_status = note(side, 'local')
        self.delete_chat = button(side, 'delete_chat', self.remove_chat)
        self.split.addWidget(self.sidebar)
        content = QtWidgets.QWidget()
        panel = QtWidgets.QVBoxLayout(content)
        panel.setContentsMargins(4, 0, 0, 0)
        self.split.addWidget(content)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([min(220, self.width() // 4), 820])

        self.conversation = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.conversation.setChildrenCollapsible(False)
        panel.addWidget(self.conversation, 1)
        form = QtWidgets.QWidget()
        top = QtWidgets.QVBoxLayout(form)
        top.setContentsMargins(0, 0, 0, 3)
        self.context = note(top, 'context', bold=True)
        self.question = _Composer()
        self.question.setPlaceholderText(self.text('prompt'))
        self.question.setMinimumHeight(48)
        self.question.setTabChangesFocus(True)
        top.addWidget(self.question, 1)
        options = QtWidgets.QHBoxLayout()
        top.addLayout(options)
        self.hybrid = QtWidgets.QCheckBox(self.text('hybrid_short'))
        self.hybrid.setChecked(CONFIG['hybrid'])
        self.hybrid.setToolTip(self.text('search_help'))
        options.addWidget(self.hybrid)
        self.private_retry = QtWidgets.QCheckBox(self.text('private_retry'))
        self.private_retry.setToolTip(self.text('retry_help'))
        self.private_retry.hide()
        options.addWidget(self.private_retry)
        options.addStretch()
        self.attach = button(options, 'attach', self.attach_window)
        self.attach.setVisible(isinstance(self.main, QtWidgets.QMainWindow))
        self.preview = button(options, 'preview_short', self.show_preview)
        self.send = button(options, 'send', lambda: self.start(check=False))
        self.send.setProperty('primary', True)
        self.question.send_button = self.send
        self.conversation.addWidget(form)
        self.frame = QtWidgets.QWidget()
        self.reader = QtWidgets.QVBoxLayout(self.frame)
        self.reader.setContentsMargins(0, 3, 0, 0)
        actions = QtWidgets.QHBoxLayout()
        self.reader.addLayout(actions)
        self.info = note(actions)
        actions.setStretch(0, 1)
        self.recent = button(actions, 'back_to_chat', self.show_history)
        self.float_button = button(actions, 'detach_window', self.toggle_float)
        self.answer = Transcript(self.language, self.frame)
        self.answer.setPlaceholderText(self.text('welcome'))
        self.answer.sourceRequested.connect(self.open_source)
        self.answer.stepsRequested.connect(self.open_steps)
        self.reader.addWidget(self.answer, 1)
        self.conversation.addWidget(self.frame)
        self.conversation.setStretchFactor(1, 1)
        self.conversation.setSizes([125 if self.height() < 670 else 154, 440])
        self.sources = QtWidgets.QComboBox()
        self.sources.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sources.activated.connect(self.follow)
        panel.addWidget(self.sources)
        guides = QtWidgets.QWidget()
        guide_layout = QtWidgets.QHBoxLayout(guides)
        guide_layout.setContentsMargins(0, 0, 0, 0)
        self.paths = QtWidgets.QComboBox()
        self.paths.setToolTip(self.text('guides'))
        self.paths.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for name, steps in _GUIDES.items():
            self.paths.addItem(self.text(name), steps)
        guide_layout.addWidget(self.paths, 1)
        self.pictures = button(guide_layout, 'pictures', lambda: self.walk(False))
        self.live = button(guide_layout, 'live', lambda: self.walk(True))
        panel.addWidget(guides)
        guides.setVisible(isinstance(self.main, QtWidgets.QMainWindow))
        self.privacy = note(layout, 'privacy')
        self.previewing = False
        self.key.textChanged.connect(self.request_changed)
        self.question.textChanged.connect(self.request_changed)
        self.hybrid.toggled.connect(self.request_changed)
        self.private_retry.toggled.connect(self.request_changed)

    def _fit_controls(self):
        # The main window can span a much larger screen than this dialog.
        scale = getattr(self.main, '_ui_scale', 1.)
        ceiling = max(15, min(self.width() // 54, self.height() // 43))
        compact = scale * 13 > ceiling or self.width() < 895 or self.height() < 680
        pixels = min(ceiling, round(13 * scale))
        style = (
            f'QWidget {{ font-size: {pixels}px; }}'
            'QPlainTextEdit, QTextBrowser, QLineEdit, QComboBox { padding: 4px; }'
            'QPushButton { padding: 4px 7px; }'
            'QGroupBox { margin-top: 10px; padding-top: 10px; }'
        ) if compact else ''
        if self.styleSheet() != style:
            self.setStyleSheet(style)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_controls()

    def toggle_chats(self):
        self.sidebar.setVisible(self.chats_toggle.isChecked())

    def toggle_float(self):
        if self.floating is not None:
            self.floating.close()
            return
        window = QtWidgets.QDialog(self)
        window.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint)
        window.setWindowTitle(self.text('answer_window') + ' · SoLoData')
        window.setSizeGripEnabled(True)
        detached = QtWidgets.QVBoxLayout(window)
        detached.addWidget(self.answer)
        self._docked_sizes = self.conversation.sizes()
        self._docked_height = self.height()
        self.floating = window
        window.finished.connect(self.dock_answer)
        window.resize(QtCore.QSize(760, 600).boundedTo(self.screen().availableGeometry().size()
                                                       - QtCore.QSize(45, 80)))
        self.float_button.setText(self.text('dock_window'))
        self.answer.show()
        if not self.isMaximized():
            self.resize(self.width(), min(self.height(), 480 if self.account.isHidden() else 645))
        window.show()

    def dock_answer(self, *_):
        if self.floating is None:
            return
        window, self.floating = self.floating, None
        self.reader.addWidget(self.answer, 1)
        self.answer.show()
        if not self.isMaximized():
            self.resize(self.width(), self._docked_height)
        self.conversation.setSizes(self._docked_sizes)
        self.float_button.setText(self.text('detach_window'))
        window.deleteLater()

    def filter_chats(self, query):
        for index in range(self.chats.count()):
            item = self.chats.item(index)
            item.setHidden(query.casefold().strip() not in item.text().casefold())
        self.update_delete()

    def active_chat(self):
        return (self.chat_id, self.chat_updated) if self.chat_id else None

    def delete_target(self):
        item = self.chats.currentItem()
        if (self.busy or not self.chat_updated or item is None or item.isHidden()
                or (item.data(_CHAT_ID), item.data(_UPDATED)) != self.active_chat()):
            return None
        return self.chat_id, self.chat_updated, item.text().split('\n', 1)[0]

    def update_delete(self):
        self.delete_chat.setEnabled(self.delete_target() is not None)

    def reload_chats(self):
        with QtCore.QSignalBlocker(self.chats):
            self.chats.clear()
            self.update_delete()
            try:
                rows, partial = help_chat_store.list_chats(with_warning=True)
            except help_chat_store.StoreError:
                self.store_status.setText(self.text('history_error'))
                return
            for chat_id, title, date in rows:
                item = QtWidgets.QListWidgetItem(title + '\n' + date[:10])
                item.setData(_CHAT_ID, chat_id)
                item.setData(_UPDATED, date)
                self.chats.addItem(item)
                if chat_id == self.chat_id:
                    self.chats.setCurrentItem(item)
            self.filter_chats(self.filter.text())
            status = 'local' if rows else 'empty_chats'
            self.store_status.setText(self.text('partial_history' if partial else status))

    def choose_chat(self, item, _previous=None):
        if item is None or item.isHidden() or self.busy:
            return
        chat_id, updated = item.data(_CHAT_ID), item.data(_UPDATED)
        if (chat_id, updated) == self.active_chat():
            return
        if not self.needs_choice and (self.question.text() or self.image or self.retry_pending):
            # The highlighted row should not imply a different send destination.
            active = next((i for i in range(self.chats.count())
                           if self.chats.item(i).data(_CHAT_ID) == self.chat_id), -1)
            with QtCore.QSignalBlocker(self.chats):
                self.chats.setCurrentRow(active)
            self.update_delete()
            self.info.setText(self.text('finish_draft'))
            return
        try:
            turns = help_chat_store.load(chat_id, expected=updated)
        except help_chat_store.ChatChanged:
            self.require_choice()
            return
        except help_chat_store.StoreError:
            self.reload_chats()
            self.store_status.setText(self.text('history_error'))
            return
        self.discard(keep_draft=self.needs_choice)
        self.chat_id, self.chat_updated = chat_id, updated
        # Apply current checks before displaying or resending a legacy reply.
        for turn in turns:
            text, steps = review_answer(turn['question'], turn['answer'], turn['steps'],
                                        self.language, self.targets)
            turn.update(answer=text, steps=list(steps))
        self.turns = turns
        self.history = [(turn['question'], turn['answer']) for turn in turns[-CONFIG['history_turns']:]]
        self.remember_parameters(turns[-1])
        self.show_history()
        self.refresh()

    def remove_chat(self):
        target = self.delete_target()
        if target is None:
            return
        chat_id, updated, title = target
        buttons = QtWidgets.QMessageBox.StandardButton
        message = '<p>' + escape(self.text('delete_confirm', title=title)) + '</p>'
        if (QtWidgets.QMessageBox.question(self, self.text('delete_chat'), message,
                                           buttons.Yes | buttons.No, buttons.No) != buttons.Yes
                or target != self.delete_target()):
            return
        try:
            help_chat_store.delete(chat_id, expected=updated)
        except help_chat_store.ChatChanged:
            self.require_choice()
            return
        except help_chat_store.StoreError:
            self.store_status.setText(self.text('history_error'))
            return
        self.reset_chat()

    def open_source(self, index, number):
        if self.busy or not 0 <= index < len(self.turns):
            return
        sources = self.turns[index]['sources']
        if 0 <= number < len(sources):
            self.navigate(*sources[number][:2])

    def open_steps(self, index):
        if self.busy or not 0 <= index < len(self.turns):
            return
        self.pick_steps(index)
        if self.paths.count() > len(_GUIDES) and isinstance(self.main, QtWidgets.QMainWindow):
            self.walk(True)

    def pick_steps(self, index):
        if self.busy or not 0 <= index < len(self.turns):
            return
        self.selected = index
        turn = self.turns[index]
        self.set_sources(turn['sources'])
        self.set_steps([key for key in turn['steps'] if key in self.targets])
        self.update_buttons()

    def text(self, name, **values):
        return label(name, self.language, **values)

    def present(self, kind, key, title):
        self._fit_controls()
        if self.guide is not None:
            self.guide.close()
        if self.previewing and self.current != (kind, key):
            self.show_history()
        self.current = (kind, key)
        self.paths.setCurrentIndex(0)
        for index, group in enumerate(_GUIDES.values()):
            if ('tile_size' if key == 'target_size' else key) in group:
                self.paths.setCurrentIndex(index + self.paths.count() - len(_GUIDES))
                break
        self.context.setText(self.text('context') + ' · ' + title)
        self.refresh()
        self.reload_chats()
        if self.resume_chat:
            chat, account = self.resume_chat
            self.resume_chat = None
            for index in range(self.chats.count()):
                item = self.chats.item(index)
                if account == self.account_id and (item.data(_CHAT_ID), item.data(_UPDATED)) == chat:
                    self.chats.setCurrentRow(index)
                    break
            else:
                self.require_choice()
        self.settings.setChecked(not self.saved)
        self.toggle_account()
        if self.height() < 670:
            self.conversation.setSizes([125, 440])
        self.open()
        (self.question if self.saved else self.key).setFocus()

    def toggle_account(self):
        self.account.setVisible(self.settings.isChecked())
        if self.settings.isChecked():
            self.key.setFocus()
        else:
            self.key.setText('')
            self.question.setFocus()

    def refresh(self):
        try:
            identity = help_openai.fingerprint(help_credentials.read_key())
            self.saved = identity is not None
            self.status.setText(self.text('saved' if self.saved else 'missing'))
        except (OSError, ValueError):
            identity = None
            self.saved = False
            self.status.setText(self.text('vault'))
        if self.account_id != identity and (self.account_id is not None or self.chat_id):
            # A saved chat can also be read offline before another window adds a key.
            if self.image:
                self.prepare_private_retry()
            self.require_choice()
            self.answer.setPlainText(self.text('changed'))
        self.account_id = identity
        try:
            total = help_openai.spent()
            self.meter.setValue(min(self.meter.maximum(), total * 100 // help_openai.USD))
            hold = help_openai.HOLD + (help_openai.IMAGE_HOLD if self.image else 0)
            self.available = total + hold <= help_openai.STOP
            self.budget.setText(self.text('usage', month=help_openai.month(),
                                          amount=f'{total / help_openai.USD:.4f}'))
            if not self.available:
                self.budget.setText(self.budget.text() + ' · ' + self.text('limit'))
            else:
                for threshold in reversed(CONFIG['warn_usd']):
                    if total >= threshold * help_openai.USD:
                        self.budget.setText(self.budget.text() + ' · ' + self.text('warning', threshold=threshold))
                        break
        except Exception:
            self.available = False
            self.meter.reset()
            self.budget.setText(self.text('ledger'))
        self.update_buttons()

    def update_buttons(self):
        pending = bool(self.key.text())
        ready = self.saved and not pending and not self.busy
        length = len(self.question.text().strip())
        question = 0 < length <= CONFIG['question_length']
        for widget in (self.key, self.question, self.attach, self.hybrid, self.private_retry, self.clear_chat,
                       self.live, self.pictures, self.manual, self.settings, self.sources,
                       self.paths, self.filter, self.chats):
            widget.setEnabled(not self.busy)
        self.attach.setText(self.text('detach' if self.image else 'attach'))
        self.private_retry.setVisible(self.retry_pending and self.image is None)
        self.recent.setVisible(self.previewing and not self.busy)
        self.update_delete()
        self.save.setEnabled(pending and not self.busy)
        self.remove.setEnabled(self.saved and not self.busy)
        self.check.setEnabled(ready)
        self.preview.setEnabled(question and not self.busy)
        self.send.setEnabled(question and ready and self.available and not self.needs_choice)
        self.sources.setVisible(self.sources.count() > 1)
        if not self.busy:
            if self.needs_choice:
                self.info.setText(self.text('chat_changed'))
            elif length > CONFIG['question_length']:
                self.info.setText(f"{self.text('large')} {length}/{CONFIG['question_length']}")
            else:
                self.info.setText(self.text('attached' if self.image else 'answer_window'))

    def save_key(self):
        value = self.key.text().strip()
        self.key.setText('')
        try:
            help_credentials.save_key(value)
        except ValueError:
            self.status.setText(self.text('format'))
            return
        except OSError:
            self.status.setText(self.text('vault'))
            return
        self.reset_chat()
        if self.saved:
            self.settings.setChecked(False)
            self.toggle_account()

    def remove_key(self):
        self.key.setText('')
        try:
            help_credentials.delete_key()
        except OSError:
            self.status.setText(self.text('vault'))
            return
        self.reset_chat()

    def require_choice(self):
        self.discard(keep_draft=True)
        self.needs_choice = True
        self.reload_chats()
        self.update_buttons()

    def reset_chat(self):
        self.discard(keep_draft=self.needs_choice)
        self.account_id = None
        self.filter.clear()
        self.refresh()
        self.reload_chats()
        self.question.setFocus()

    def discard(self, *, keep_draft=False):
        self.chat_id = None
        self.chat_updated = None
        self.needs_choice = False
        self.turns = []
        self.previewing = False
        self.selected = -1
        self.history.clear()
        self.previous_parameters = ()
        self.answer.clear()
        if not keep_draft:
            self.question.setText('')
            self.image = None
            self.retry_pending = False
            self.private_retry.setChecked(False)
        self.set_sources([])
        self.set_steps(())

    def show_history(self):
        self.previewing = False
        self.answer.display(self.turns, self.selected)
        if self.turns:
            self.pick_steps(self.selected if self.selected >= 0 else len(self.turns) - 1)
        else:
            self.set_sources([])
            self.set_steps(())
            self.update_buttons()

    def set_sources(self, sources):
        self.sources.clear()
        self.sources.addItem(self.text('sources'))
        for index, (kind, key, title) in enumerate(sources, 1):
            self.sources.addItem(f'[{index}] {title}', (kind, key))

    def set_steps(self, steps):
        if self.paths.count() > len(_GUIDES):
            self.paths.removeItem(0)
        if steps:
            self.paths.insertItem(0, self.text('from_answer'), steps)
            self.paths.setCurrentIndex(0)

    def walk(self, live):
        ids = self.paths.currentData()
        if self.busy or self.guide or not ids:
            return
        self.key.setText('')
        if self.floating:
            self.floating.close()
        self.hide()
        self.center.hide()

        def finished():
            self.guide = None
            if self.center.language == self.language and self.main.isVisible():
                self.center.show()
                self.open()

        if live:
            self.guide = help_tour.start(self.main, ids, self.language, finished)
        else:
            from_answer = self.paths.count() > len(_GUIDES) and self.paths.currentIndex() == 0
            question = self.turns[self.selected]['question'] if from_answer and self.selected >= 0 else ''
            self.guide = help_screens.show_guide(self.main, ids, self.language, finished, question=question)

    def attach_window(self):
        previous = self.image
        if self.image:
            self.image = None
        else:
            try:
                image = help_screens.capture(self.main)
            except (RuntimeError, ValueError):
                self.info.setText(self.text('capture_error'))
                return
            if self.confirm_image(image):
                self.image = image
        if previous != self.image:
            self.request_changed()
        self.refresh()

    def confirm_image(self, image):
        review = QtWidgets.QDialog(self)
        review.setWindowTitle(self.text('attach'))
        layout = QtWidgets.QVBoxLayout(review)
        note = QtWidgets.QLabel(self.text('review'))
        note.setWordWrap(True)
        layout.addWidget(note)
        area = QtWidgets.QScrollArea()
        picture = QtWidgets.QLabel()
        pixmap = QtGui.QPixmap()
        if not pixmap.loadFromData(image, 'PNG'):
            return False
        picture.setPixmap(pixmap)
        area.setWidget(picture)
        layout.addWidget(area, 1)
        buttons = QtWidgets.QDialogButtonBox()
        buttons.addButton(self.text('cancel'), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole).setDefault(True)
        buttons.addButton(self.text('consent'), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(review.accept)
        buttons.rejected.connect(review.reject)
        layout.addWidget(buttons)
        review.resize((pixmap.size() + QtCore.QSize(65, 145)).boundedTo(
            self.screen().availableGeometry().size() - QtCore.QSize(40, 80)))
        accepted = review.exec() == QtWidgets.QDialog.DialogCode.Accepted
        review.deleteLater()
        return accepted

    def remember_parameters(self, turn):
        self.previous_parameters = tuple(help_tour.TARGETS[key].title for key in turn['steps']
                                         if key in help_tour.TARGETS
                                         and help_tour.TARGETS[key].title in PARAMETER_REFERENCE)

    def request(self):
        return Exchange(self.question.text().strip(), self.language, self.current, self.targets,
                        tuple(self.history), self.hybrid.isChecked(), self.image, self.account_id,
                        previous_parameters=self.previous_parameters, chat=self.active_chat(),
                        private_retry=self.retry_pending and self.private_retry.isChecked())

    def request_changed(self):
        if self.previewing:
            self.show_history()
        else:
            self.update_buttons()

    def prepare_private_retry(self):
        self.image = None
        self.retry_pending = True
        self.private_retry.setChecked(True)

    def show_preview(self):
        self.previewing = True
        self.set_sources([])
        self.set_steps(())
        try:
            body, sources = self.request().build()
            self.set_sources(sources)
            header = self.text('offline_preview') + '\n\n' if self.hybrid.isChecked() else ''
            if self.image:
                header += self.text('text_only') + '\n\n'
                if not self.confirm_image(self.image):
                    self.image = None
                    self.refresh()
                    self.answer.setPlainText(self.text('cancelled'))
                    return
            self.answer.setPlainText(header + body.decode('utf-8'))
        except help_openai.HelpError as exc:
            self.answer.setPlainText(self.text(exc.args[0]))
        self.update_buttons()

    def start(self, check):
        if self.busy or (not check and self.needs_choice):
            return
        if self.previewing:
            self.show_history()
        self.exchange = None if check else self.request()
        self.busy = True
        self.update_buttons()
        indexing = self.exchange and self.exchange.hybrid
        self.info.setText(self.text('indexing' if indexing else 'busy'))
        self.results = SimpleQueue()
        Thread(target=worker, args=(self.exchange, self.results), daemon=True).start()
        self.timer.start(80)

    def poll(self):
        try:
            status, data = self.results.get_nowait()
        except Empty:
            return
        if status == 'generating':
            self.info.setText(self.text('busy'))
            return
        self.timer.stop()
        exchange, self.exchange = self.exchange, None
        if exchange and exchange.image and status == 'error':
            self.prepare_private_retry()
        elif exchange:
            self.image = None
        self.busy = False
        self.refresh()
        if exchange is None:
            self.status.setText(self.text(data if status == 'error' else 'ok'))
        elif status == 'answer' and self.account_id == exchange.account:
            self.receive(exchange, *data)
        elif status == 'answer' and exchange.image:
            # A key change discarded the reply. Keep the retained draft private
            # through the required chat selection, just like a failed upload.
            self.prepare_private_retry()
        elif status == 'error' and data == 'chat_changed':
            self.require_choice()
        elif status == 'error':
            self.info.setText(self.text(data))
        self.question.setFocus()

    def receive(self, exchange, answer, steps, sources, fallback):
        mode = 'fallback' if fallback else ('hybrid' if exchange.hybrid else 'lexical')
        turn = dict(question=exchange.question, answer=answer, steps=list(steps),
                    sources=[list(source) for source in sources], mode=mode, language=self.language)
        self.turns.append(turn)
        self.selected = len(self.turns) - 1
        self.retry_pending = False
        self.private_retry.setChecked(False)
        self.question.clear()
        self.show_history()
        if exchange.image or exchange.private_retry:
            return
        self.history.append((exchange.question, answer))
        self.remember_parameters(turn)
        del self.history[:-CONFIG['history_turns']]
        try:
            self.chat_id, self.chat_updated = help_chat_store.append(
                self.chat_id, turn, expected=self.chat_updated, return_version=True)
        except help_chat_store.ChatChanged:
            self.require_choice()
            self.info.setText(self.text('chat_changed_after_send'))
            return
        except help_chat_store.StoreError:
            self.info.setText(self.text('not_saved'))
            return
        self.filter.clear()
        self.reload_chats()
        self.update_buttons()

    def follow(self, index):
        if index > 0:
            self.navigate(*self.sources.itemData(index))

    def navigate(self, kind, key):
        # Return to the saved conversation after reading a source. Do not
        # retain unsent text or an attached window when leaving the assistant.
        self.resume_chat = (self.active_chat(), self.account_id) if self.chat_id else None
        self.close()
        if kind == 'parameter':
            self.center.open_parameter(key)
        else:
            self.center.open_topic(key)

    def done(self, result):
        if self.floating:
            self.floating.close()
        if self.exchange:
            self.exchange.cancelled.set()
        self.timer.stop()
        self.results = SimpleQueue()
        self.exchange = None
        self.busy = False
        self.key.setText('')
        self.discard()
        self.filter.clear()
        self.chats.clear()
        self.account_id = None
        super().done(result)
