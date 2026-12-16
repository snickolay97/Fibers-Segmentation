"""Optional AI help. Only explicit button clicks can start a network job."""

from queue import Empty, SimpleQueue
from threading import Thread

from src.default_settings import AI_HELP_DEFAULTS
from . import help_credentials, help_openai
from .help_ai_text import label
from .help_retrieval import prepare
from .qt import QtCore, QtWidgets


def _worker(body, results):
    try:
        results.put((help_openai.ask(body), None))
    except help_openai.HelpError as exc:
        results.put((None, exc.args[0]))
    except Exception:
        # Never forward raw exceptions, HTTP bodies or local paths to the UI.
        results.put((None, 'ledger'))


class Assistant(QtWidgets.QDialog):
    def __init__(self, center):
        super().__init__(center)
        self.center = center
        self.language = center.language
        self.setWindowTitle(self.text('title') + ' · GPT-5.4')
        self.setLayoutDirection(center.layoutDirection())
        self.resize(760, 620)
        self.results = SimpleQueue()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.poll)
        layout = QtWidgets.QVBoxLayout(self)

        def note(name):
            widget = QtWidgets.QLabel(self.text(name))
            widget.setWordWrap(True)
            layout.addWidget(widget)
            return widget

        def button(row, name, action):
            widget = QtWidgets.QPushButton(self.text(name))
            widget.setAutoDefault(False)
            widget.clicked.connect(action)
            row.addWidget(widget)
            return widget

        self.budget = QtWidgets.QLabel()
        self.budget.setWordWrap(True)
        font = self.budget.font()
        font.setBold(True)
        self.budget.setFont(font)
        layout.addWidget(self.budget)
        self.meter = QtWidgets.QProgressBar()
        self.meter.setRange(0, AI_HELP_DEFAULTS['budget_usd'] * 100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(6)
        layout.addWidget(self.meter)
        account = QtWidgets.QGroupBox('OpenAI · GPT-5.4')
        account_layout = QtWidgets.QVBoxLayout(account)
        layout.addWidget(account)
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
        self.status = QtWidgets.QLabel()
        account_layout.addWidget(self.status)
        billing = QtWidgets.QLabel(self.text('billing'))
        billing.setWordWrap(True)
        account_layout.addWidget(billing)
        note('privacy')
        self.context = note('context')
        self.context.setFont(font)
        self.question = QtWidgets.QLineEdit()
        self.question.setMaxLength(AI_HELP_DEFAULTS['question_length'])
        self.question.setPlaceholderText(self.text('prompt'))
        layout.addWidget(self.question)
        actions = QtWidgets.QHBoxLayout()
        layout.addLayout(actions)
        self.manual = button(actions, 'manual', lambda: self.navigate('topic', 'ai_help'))
        actions.addStretch()
        self.preview = button(actions, 'preview', self.show_preview)
        self.send = button(actions, 'send', lambda: self.start(check=False))
        self.answer = QtWidgets.QPlainTextEdit()
        self.answer.setReadOnly(True)
        self.answer.setPlaceholderText(self.text('example'))
        layout.addWidget(self.answer, 1)
        self.sources = QtWidgets.QComboBox()
        self.sources.activated.connect(self.follow)
        layout.addWidget(self.sources)
        self.key.textChanged.connect(self.update_buttons)
        self.question.textChanged.connect(self.update_buttons)
        self.saved = False
        self.available = False
        self.busy = False

    def text(self, name, **values):
        return label(name, self.language, **values)

    def present(self, kind, key, title):
        self.current = (kind, key)
        self.context.setText(self.text('context') + ' · ' + title)
        self.refresh()
        self.open()
        (self.question if self.saved else self.key).setFocus()

    def refresh(self):
        try:
            self.saved = bool(help_credentials.read_key(presence_only=True))
            self.status.setText(self.text('saved' if self.saved else 'missing'))
        except (OSError, ValueError):
            self.saved = False
            self.status.setText(self.text('vault'))
        try:
            total = help_openai.spent()
            self.meter.setValue(min(self.meter.maximum(), total * 100 // help_openai.USD))
            self.available = total + help_openai.HOLD <= help_openai.STOP
            self.budget.setText(self.text('usage', month=help_openai.month(),
                                          amount=f'{total / help_openai.USD:.4f}'))
            if not self.available:
                self.budget.setText(self.budget.text() + ' · ' + self.text('limit'))
            else:
                for threshold in reversed(AI_HELP_DEFAULTS['warn_usd']):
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
        self.key.setEnabled(not self.busy)
        self.question.setEnabled(not self.busy)
        self.save.setEnabled(pending and not self.busy)
        self.remove.setEnabled(self.saved and not self.busy)
        self.check.setEnabled(ready)
        self.preview.setEnabled(question and not self.busy)
        self.send.setEnabled(question and ready and self.available)
        self.sources.setVisible(self.sources.count() > 1)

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
        self.refresh()

    def remove_key(self):
        self.key.setText('')
        try:
            help_credentials.delete_key()
        except OSError:
            self.status.setText(self.text('vault'))
            return
        self.refresh()

    def request(self):
        self.sources.clear()
        try:
            body, sources = prepare(self.question.text(), self.language, self.current)
        except help_openai.HelpError as exc:
            self.answer.setPlainText(self.text(exc.args[0]))
            self.update_buttons()
            return None
        self.sources.addItem(self.text('sources'))
        for index, (kind, key, title) in enumerate(sources, 1):
            self.sources.addItem(f'[{index}] {title}', (kind, key))
        self.update_buttons()
        return body

    def show_preview(self):
        body = self.request()
        if body:
            self.answer.setPlainText(body.decode('utf-8'))

    def start(self, check):
        if self.busy:
            return
        if check:
            self.sources.clear()
            body = None
        else:
            body = self.request()
            if not body:
                return
        self.busy = True
        self.update_buttons()
        self.answer.setPlainText(self.text('busy'))
        Thread(target=_worker, args=(body, self.results), daemon=True).start()
        self.timer.start(100)

    def poll(self):
        try:
            answer, error = self.results.get_nowait()
        except Empty:
            return
        self.timer.stop()
        self.busy = False
        self.answer.setPlainText(self.text(error) if error else answer or self.text('ok'))
        self.refresh()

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
        self.key.setText('')
        super().done(result)
