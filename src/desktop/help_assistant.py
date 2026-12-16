"""Opt-in help chat, explicit screenshot review and local guided tours."""

from queue import Empty, SimpleQueue
from threading import Thread

from src.default_settings import AI_HELP_DEFAULTS as CONFIG
from . import help_credentials, help_openai, help_screens, help_tour
from .help_ai_text import label
from .help_session import Exchange, worker
from .qt import QtCore, QtGui, QtWidgets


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


class Assistant(QtWidgets.QDialog):
    def __init__(self, center):
        super().__init__(center)
        self.center = center
        self.main = center.parentWidget()
        self.language = center.language
        self.targets = help_tour.catalog(self.language)
        self.history = []
        self.image = None
        self.account_id = None
        self.exchange = None
        self.guide = None
        self.busy = self.saved = self.available = False
        self.setWindowTitle(self.text('title') + ' · GPT-5.4')
        self.setLayoutDirection(center.layoutDirection())
        self.resize(820, 680)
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
        self.budget = note(header, bold=True)
        header.setStretch(0, 1)
        self.manual = button(header, 'manual', lambda: self.navigate('topic', 'ai_help'))
        self.settings = button(header, 'settings', self.toggle_account)
        self.settings.setCheckable(True)
        self.meter = QtWidgets.QProgressBar()
        self.meter.setRange(0, CONFIG['budget_usd'] * 100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(6)
        layout.addWidget(self.meter)
        self.account = QtWidgets.QGroupBox('OpenAI · GPT-5.4')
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
        self.context = note(layout, 'context', bold=True)
        self.answer = QtWidgets.QPlainTextEdit()
        self.answer.setReadOnly(True)
        self.answer.setPlaceholderText(self.text('example'))
        layout.addWidget(self.answer, 1)
        self.sources = QtWidgets.QComboBox()
        self.sources.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sources.activated.connect(self.follow)
        layout.addWidget(self.sources)
        guides = QtWidgets.QGroupBox(self.text('guides'))
        guide_layout = QtWidgets.QHBoxLayout(guides)
        self.paths = QtWidgets.QComboBox()
        for name, steps in _GUIDES.items():
            self.paths.addItem(self.text(name), steps)
        guide_layout.addWidget(self.paths, 1)
        self.pictures = button(guide_layout, 'pictures', lambda: self.walk(False))
        self.live = button(guide_layout, 'live', lambda: self.walk(True))
        layout.addWidget(guides)
        guides.setVisible(isinstance(self.main, QtWidgets.QMainWindow))
        note(layout, 'privacy')
        options = QtWidgets.QHBoxLayout()
        layout.addLayout(options)
        self.hybrid = QtWidgets.QCheckBox(self.text('hybrid'))
        self.hybrid.setChecked(CONFIG['hybrid'])
        self.hybrid.setToolTip(self.text('search_help'))
        options.addWidget(self.hybrid)
        options.addStretch()
        self.attach = button(options, 'attach', self.attach_window)
        self.attach.setVisible(isinstance(self.main, QtWidgets.QMainWindow))
        self.recent = button(options, 'history', self.show_history)
        self.clear_chat = button(options, 'clear', self.reset_chat)
        self.question = QtWidgets.QLineEdit()
        self.question.setMaxLength(CONFIG['question_length'])
        self.question.setPlaceholderText(self.text('prompt'))
        self.question.setMinimumHeight(32)
        layout.addWidget(self.question)
        actions = QtWidgets.QHBoxLayout()
        layout.addLayout(actions)
        self.info = note(actions)
        actions.setStretch(0, 1)
        self.preview = button(actions, 'preview', self.show_preview)
        self.send = button(actions, 'send', lambda: self.start(check=False))
        self.send.setMinimumWidth(120)
        self.key.textChanged.connect(self.update_buttons)
        self.question.textChanged.connect(self.update_buttons)
        self.hybrid.toggled.connect(self.update_buttons)

    def text(self, name, **values):
        return label(name, self.language, **values)

    def present(self, kind, key, title):
        if self.guide is not None:
            self.guide.close()
        self.current = (kind, key)
        self.paths.setCurrentIndex(0)
        for index, group in enumerate(_GUIDES.values()):
            if ('tile_size' if key == 'target_size' else key) in group:
                self.paths.setCurrentIndex(index + self.paths.count() - len(_GUIDES))
                break
        self.context.setText(self.text('context') + ' · ' + title)
        self.refresh()
        self.settings.setChecked(not self.saved)
        self.toggle_account()
        self.open()
        (self.question if self.saved else self.key).setFocus()

    def toggle_account(self):
        self.account.setVisible(self.settings.isChecked())
        if not self.settings.isChecked():
            self.key.setText('')

    def refresh(self):
        try:
            identity = help_openai.fingerprint(help_credentials.read_key())
            self.saved = identity is not None
            self.status.setText(self.text('saved' if self.saved else 'missing'))
        except (OSError, ValueError):
            identity = None
            self.saved = False
            self.status.setText(self.text('vault'))
        if self.account_id and self.account_id != identity:
            self.discard()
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
        question = bool(self.question.text().strip())
        for widget in (self.key, self.question, self.attach, self.hybrid, self.clear_chat,
                       self.live, self.pictures, self.manual, self.settings, self.sources):
            widget.setEnabled(not self.busy)
        self.attach.setText(self.text('detach' if self.image else 'attach'))
        self.recent.setEnabled(bool(self.history) and not self.busy)
        self.save.setEnabled(pending and not self.busy)
        self.remove.setEnabled(self.saved and not self.busy)
        self.check.setEnabled(ready)
        self.preview.setEnabled(question and not self.busy)
        self.send.setEnabled(question and ready and self.available)
        self.sources.setVisible(self.sources.count() > 1)
        self.info.setText(self.text('attached') if self.image else '')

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

    def remove_key(self):
        self.key.setText('')
        try:
            help_credentials.delete_key()
        except OSError:
            self.status.setText(self.text('vault'))
            return
        self.reset_chat()

    def reset_chat(self):
        self.discard()
        self.account_id = None
        self.refresh()

    def discard(self):
        self.history.clear()
        self.answer.clear()
        self.question.setText('')
        self.image = None
        self.set_sources([])
        self.set_steps(())

    def show_history(self):
        self.answer.setPlainText('\n\n'.join(q + '\n' + a for q, a in self.history))
        self.set_sources([])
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
        self.hide()
        self.center.hide()

        def finished():
            self.guide = None
            if self.center.language == self.language and self.main.isVisible():
                self.center.show()
                self.open()

        launch = help_tour.start if live else help_screens.show_guide
        self.guide = launch(self.main, ids, self.language, finished)

    def attach_window(self):
        if self.image:
            self.image = None
        else:
            try:
                image = help_screens.capture(self.main)
            except (RuntimeError, ValueError):
                self.answer.setPlainText(self.text('capture_error'))
                return
            if self.confirm_image(image):
                self.image = image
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

    def request(self):
        return Exchange(self.question.text().strip(), self.language, self.current, self.targets,
                        tuple(self.history), self.hybrid.isChecked(), self.image, self.account_id)

    def show_preview(self):
        self.set_sources([])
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
        if self.busy:
            return
        self.exchange = None if check else self.request()
        self.set_sources([])
        self.set_steps(())
        self.busy = True
        self.update_buttons()
        indexing = self.exchange and self.exchange.hybrid
        self.answer.setPlainText(self.text('indexing' if indexing else 'busy'))
        self.results = SimpleQueue()
        Thread(target=worker, args=(self.exchange, self.results), daemon=True).start()
        self.timer.start(80)

    def poll(self):
        try:
            status, data = self.results.get_nowait()
        except Empty:
            return
        if status == 'generating':
            self.answer.setPlainText(self.text('busy'))
            return
        self.timer.stop()
        if status == 'answer':
            answer, steps, sources, fallback = data
            if not self.exchange.image:
                self.history.append((self.exchange.question, answer))
                del self.history[:-CONFIG['history_turns']]
            self.set_steps(steps)
            self.set_sources(sources)
            self.answer.setPlainText((self.text('fallback') + '\n\n' if fallback else '') + answer)
            self.question.setText('')
        else:
            self.answer.setPlainText(self.text(data if status == 'error' else 'ok'))
        if self.exchange:
            self.image = None
        self.exchange = None
        self.busy = False
        self.refresh()
        self.question.setFocus()

    def follow(self, index):
        if index > 0:
            self.navigate(*self.sources.itemData(index))

    def navigate(self, kind, key):
        self.close()
        if kind == 'parameter':
            self.center.open_parameter(key)
        else:
            self.center.open_topic(key)

    def done(self, result):
        if self.exchange:
            self.exchange.cancelled.set()
        self.timer.stop()
        self.results = SimpleQueue()
        self.exchange = None
        self.busy = False
        self.key.setText('')
        self.discard()
        self.account_id = None
        super().done(result)
