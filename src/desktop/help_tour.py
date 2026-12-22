"""Modeless, local walkthrough for allowlisted MainWindow controls."""

from .help_targets import PAGES, TARGETS, catalog, resolve, reveal, scroll_to, target_rect
from .help_screens import _pointer, _visible_rect
from .i18n import register_translations, tr
from .qt import QtCore, QtGui, QtWidgets


_TEXT = {
    'title': ('SoLoData walkthrough', 'Пошаговая подсказка SoLoData', 'הדרכה של SoLoData'),
    'step': ('Step {number} of {count}', 'Шаг {number} из {count}', 'שלב {number} מתוך {count}'),
    'ready': ('Only you press the controls. Next moves the highlight.',
              'Кнопки нажимаете вы. «Далее» перемещает подсветку.',
              'רק אתם מפעילים את הפקדים. ״הבא״ מעביר את ההדגשה.'),
    'missing': ('Control out of view. Check the selected mode and visible panels.',
                'Элемент не виден. Проверьте выбранный режим и видимость панелей.',
                'הפקד אינו גלוי. בדקו את המצב שנבחר ואת הלוחות הגלויים.'),
    'blocked': ('The highlighted control is currently disabled.',
                'Выделенный элемент сейчас недоступен.', 'הפקד המסומן אינו פעיל כרגע.'),
    'first': ('First follow the highlight. Next step — {action}',
              'Сначала выполните выделенный шаг. Следующая подсказка — {action}',
              'בצעו תחילה את השלב המודגש. ההנחיה הבאה היא {action}'),
    'back': ('Back', 'Назад', 'חזרה'),
    'next': ('Next', 'Далее', 'הבא'),
    'stop': ('End walkthrough', 'Завершить подсказку', 'סיום ההדרכה'),
}
register_translations({en: ru for en, ru, he in _TEXT.values()},
                      hebrew={en: he for en, ru, he in _TEXT.values()})


class _Highlight(QtWidgets.QWidget):
    """Paint over the controls without intercepting mouse, keyboard or wheel events."""

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName('helpTourHighlight')
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.target = QtCore.QRect()
        self.number = 0

    def paintEvent(self, event):
        if not self.target.isEmpty():
            painter = QtGui.QPainter(self)
            try:
                _pointer(painter, QtCore.QRectF(self.target), QtCore.QRectF(self.rect()), self.number)
            finally:
                painter.end()


def prerequisite(window, key):
    """Indicate the intervening UI state, never confirm transitions on the user's behalf."""
    if key not in TARGETS or not hasattr(window, 'sidebar'):
        return None
    page = TARGETS[key].page
    if page is not None and window.pages.currentIndex() != page:
        return PAGES[page]
    if key in ('mask_sam', 'mask_manual', 'mask_auto', 'measure_objects', 'mask_ruler',
               'mask_draw', 'mask_class', 'mask_confirm'):
        if window.object_modes.currentIndex() != 0:
            return 'objects_masks'
        if key in ('mask_draw', 'mask_class', 'mask_confirm') and window.objects_page.masks.mode != 'manual':
            return 'mask_manual'
        if key == 'mask_ruler' and window.objects_page.masks.mode == 'auto':
            return 'mask_manual'
        if key in ('mask_ruler', 'mask_draw', 'mask_class', 'mask_confirm') and window.objects_page.masks.editor is None:
            return 'tiles_page' if window.selected_dataset() else 'preparation_page'
        if key == 'measure_objects' and window.objects_page.masks.mode != 'auto':
            return 'mask_auto'
    if key == 'fiber' and window.object_modes.currentIndex() != 2:
        return 'objects_features'
    if key in ('model_split', 'model_train') and window.model_evaluation.workspace.task != 'classes':
        return 'model_classes'
    return None


class _Tour(QtWidgets.QDialog):
    def __init__(self, window, keys, language, on_finish, *, local=None):
        super().__init__(window, QtCore.Qt.WindowType.Tool)
        self.language = language
        self.on_finish = on_finish
        self.local = local
        self.names = {k: v[1] for k, v in local.items()} if local else catalog(language)
        self.keys = keys
        self.index = 0
        self.highlight = _Highlight(window)
        self.highlight.destroyed.connect(self._lost_highlight)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if language == 'he'
                                else QtCore.Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(self.text('title'))
        box = QtWidgets.QVBoxLayout(self)
        self.progress = QtWidgets.QLabel()
        self.instruction = QtWidgets.QLabel()
        font = self.instruction.font()
        font.setBold(True)
        self.instruction.setFont(font)
        self.status = QtWidgets.QLabel()
        for label in (self.progress, self.instruction, self.status):
            label.setWordWrap(True)
            label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            box.addWidget(label)
        controls = QtWidgets.QHBoxLayout()
        box.addLayout(controls)
        self.back = QtWidgets.QPushButton(self.text('back'))
        self.next = QtWidgets.QPushButton(self.text('next'))
        stop = QtWidgets.QPushButton(self.text('stop'))
        for button in (self.back, self.next, stop):
            button.setAutoDefault(False)
            controls.addWidget(button)
        self.back.clicked.connect(lambda: self.step(self.index - 1))
        self.next.clicked.connect(lambda: self.step(self.index + 1))
        stop.clicked.connect(self.accept)
        # Tab changes, dock moves, scrolling, layout reflows and app scaling all
        # affect the target. Track geometry without taking focus or forcing scroll.
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.track)
        self.timer.start(100)
        self.last_position = None
        self.destination = None

    def text(self, name, **values):
        return tr(_TEXT[name][0], language=self.language, **values)

    def _lost_highlight(self):
        # A floating dock may be deleted by a language/layout rebuild.
        self.highlight = None

    def step(self, index):
        if not 0 <= index < len(self.keys):
            return
        self.index = index
        self.back.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.keys))
        self.progress.setText(self.text('step', number=index + 1, count=len(self.keys)))
        self.last_position = None
        self.destination = None
        if not self.local:
            reveal(self.parentWidget(), self.keys[index])
        self.track()

    def track(self):
        window = self.parentWidget()
        if self.highlight is None or not window.isVisible() or window.language != self.language:
            self.reject()
            return
        key = self.keys[self.index]
        first = None if self.local else prerequisite(window, key)
        destination = first or key
        widget = self.local[key][0] if self.local else resolve(window, destination)
        if self.destination != destination:
            self.destination = destination
            self.layout_passes = 3
        rect = QtCore.QRect()
        if widget is not None:
            if self.layout_passes:
                scroll_to(widget)
                self.layout_passes -= 1
            root = widget.window()
            area = widget.rect() if self.local else target_rect(widget, destination)
            rect = _visible_rect(root, widget, area)
        self.instruction.setText(self.names[destination])
        if rect.isEmpty():
            self.highlight.hide()
            self.status.setText(self.text('missing'))
            return
        status = self.text('first', action=self.names[key]) if first else self.text('ready')
        self.status.setText(status if widget.isEnabled() else self.text('blocked'))
        if self.highlight.parentWidget() is not root:
            self.highlight.setParent(root)
        self.highlight.setGeometry(root.rect())
        if rect != self.highlight.target or self.index + 1 != self.highlight.number:
            self.highlight.target = rect
            self.highlight.number = self.index + 1
            self.highlight.update()
        self.highlight.show()
        self.highlight.raise_()
        target = root.mapToGlobal(rect.center())
        if self.last_position != target:
            self.last_position = target
            self.adjustSize()
            area = root.screen().availableGeometry()
            bounds = root.frameGeometry().intersected(area)
            x = bounds.right() - self.width() - 25 if target.x() < bounds.center().x() else bounds.left() + 25
            y = bounds.bottom() - self.height() - 50 if target.y() < bounds.center().y() else bounds.top() + 45
            self.move(max(area.left(), min(x, area.right() - self.width() - 10)),
                      max(area.top(), min(y, area.bottom() - self.height() - 50)))

    def done(self, result):
        self.timer.stop()
        if self.highlight is not None:
            self.highlight.hide()
            self.highlight.deleteLater()
        callback, self.on_finish = self.on_finish, None
        window = self.parentWidget()
        super().done(result)
        if callback and window.isVisible() and not window._close_requested:
            callback()


def start(window, ids, language, on_finish):
    """Start only a user-requested walkthrough of known controls in the main application."""
    keys = [key for key in ids if isinstance(key, str) and key in TARGETS]
    if not keys or not hasattr(window, 'sidebar') or not window.isVisible():
        on_finish()
        return None
    for previous in window.findChildren(_Tour):
        if previous.isVisible():
            previous.on_finish = None
            previous.reject()
    guide = _Tour(window, keys, language, on_finish)
    guide.show()
    guide.step(0)
    return guide
