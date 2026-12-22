"""On-demand, in-memory pictures of the application and illustrated Help steps."""

import re

from . import help_examples
from .i18n import register_translations, tr
from .qt import QtCore, QtGui, QtWidgets


_TEXT = {
    'title': ('Illustrated steps', 'Шаги на снимках окна', 'שלבים בתמונות'),
    'step': ('Step {number} of {count}', 'Шаг {number} из {count}', 'שלב {number} מתוך {count}'),
    'zoom': ('Enlarge control', 'Увеличить элемент', 'הגדלת הפקד'),
    'back': ('Previous step', 'Предыдущий шаг', 'השלב הקודם'),
    'next': ('Next step', 'Следующий шаг', 'השלב הבא'),
    'close': ('Close guide', 'Закрыть инструкцию', 'סגירת המדריך'),
    'example': (
        'Illustration with sample data. Follow these steps in your own project. No changes have been made.',
        'Пример на тестовых данных. Выполняйте шаги в своём проекте. Программа ничего не изменила.',
        'דוגמה על נתוני הדגמה. בצעו את השלבים בפרויקט שלכם. לא נעשו שינויים.'),
    'local': (
        'These pictures stay on this computer. The guide can change the view. It does not press buttons.',
        'Снимки остаются на этом компьютере. Инструкция может переключать страницы. Кнопки нажимаете вы.',
        'התמונות נשארות במחשב זה. המדריך יכול לעבור בין דפים. הלחיצה על הכפתורים נשארת בידיכם.'),
    'unavailable': (
        'This control is outside the current main window. Open the relevant page or dock the panel and try again.',
        'Элемент не виден в главном окне. Откройте нужную страницу или закрепите панель и попробуйте снова.',
        'הפקד אינו גלוי בחלון הראשי. פתחו את הדף המתאים או עגנו את הלוח ונסו שוב.'),
    'disabled': (
        'The highlighted control is currently disabled.',
        'Выделенный элемент сейчас недоступен.',
        'הפקד המסומן אינו פעיל כרגע.'),
    'first': (
        'Select the highlighted control first. Then follow this instruction. {instruction}',
        'Сначала выберите выделенный элемент. Затем выполните текущий шаг. {instruction}',
        'תחילה בחרו את הפקד המסומן. לאחר מכן בצעו את השלב הנוכחי. {instruction}'),
}
register_translations({en: ru for en, ru, he in _TEXT.values()},
                      hebrew={en: he for en, ru, he in _TEXT.values()})


def _render(window):
    """Render the main widget tree, never a desktop, screen region or floating dialog."""
    if (not isinstance(window, QtWidgets.QMainWindow) or not window.isWindow()
            or not window.isVisible() or window.isMinimized() or window.size().isEmpty()):
        raise ValueError('No visible main window')
    for field in window.findChildren(QtWidgets.QLineEdit):
        if (field.window() is window and field.isVisible()
                and (field.echoMode() != QtWidgets.QLineEdit.EchoMode.Normal
                     or re.search(r'sk-[\w-]{12,}', field.text(), re.I))):
            raise ValueError('A protected field is visible')
    size = window.size()
    if size.width() > 1440 or size.height() > 1000:
        size.scale(1440, 1000, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
    image = QtGui.QImage(size, QtGui.QImage.Format.Format_RGB32)
    if image.isNull():
        raise ValueError('Cannot allocate picture')
    image.fill(QtCore.Qt.GlobalColor.white)
    painter = QtGui.QPainter(image)
    try:
        painter.scale(size.width() / window.width(), size.height() / window.height())
        window.render(painter, QtCore.QPoint())
    finally:
        painter.end()
    return image


def capture(window):
    """Produce exactly the PNG the caller must preview before attaching."""
    image = _render(window)
    buffer = QtCore.QBuffer()
    if not buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, 'PNG'):
        raise ValueError('Cannot encode picture')
    return bytes(buffer.data())


def _visible_rect(window, widget, rect):
    """Map a control or tab into the main window and clip to every scroll viewport."""
    if widget.window() is not window or not widget.isVisibleTo(window):
        return QtCore.QRect()
    rect = rect.intersected(widget.rect())
    while widget is not window:
        rect.translate(widget.pos())
        widget = widget.parentWidget()
        rect = rect.intersected(widget.rect())
    return rect


def _pointer(painter, target, bounds, number):
    """Put the numbered arrow on the side with the most room at display scale."""
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    blue = QtGui.QColor('#005acc')
    white = QtGui.QColor('white')
    ring = target.adjusted(-3, -3, 3, 3)
    shade = QtGui.QPainterPath()
    shade.addRect(bounds)
    shade.addRoundedRect(ring, 5, 5)
    painter.fillPath(shade, QtGui.QColor(8, 21, 42, 62))
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    for color, width in ((white, 6), (blue, 3)):
        painter.setPen(QtGui.QPen(color, width))
        painter.drawRoundedRect(ring, 5, 5)
    center = ring.center()
    choices = []
    if bounds.top() + 20 <= center.y() <= bounds.bottom() - 20:
        choices.extend([(ring.left() - bounds.left(), 180), (bounds.right() - ring.right(), 0)])
    if bounds.left() + 20 <= center.x() <= bounds.right() - 20:
        choices.extend([(ring.top() - bounds.top(), -90), (bounds.bottom() - ring.bottom(), 90)])
    space, side = max(choices or [(bounds.right() - ring.right(), 0),
                                  (ring.left() - bounds.left(), 180)])
    painter.save()
    painter.translate(center)
    painter.rotate(side)
    width = ring.height() if abs(side) == 90 else ring.width()
    if space < 62:
        # A large table may fill the viewport. Keep its badge inside the frame.
        painter.translate(width / 2 - 3, 0)
        side += 180
        painter.rotate(180)
        distance = min(88, width / 2)
    else:
        painter.translate(width / 2 + 2, 0)
        distance = min(88, space - 24)
    point = QtCore.QPointF
    painter.setBrush(blue)
    painter.setPen(QtGui.QPen(white, 2))
    painter.drawPolygon(QtGui.QPolygonF([
        point(0, 0), point(17, -10), point(17, -4), point(distance, -4),
        point(distance, 4), point(17, 4), point(17, 10),
    ]))
    painter.translate(distance, 0)
    painter.rotate(-side)
    painter.drawEllipse(point(0, 0), 17, 17)
    font = painter.font()
    font.setPixelSize(18)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(QtCore.QRect(-17, -17, 34, 34), QtCore.Qt.AlignmentFlag.AlignCenter, str(number))
    painter.restore()


class _Picture(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 180)
        self.image = None
        self.enlarged = False

    def zoom(self, enabled):
        self.enlarged = enabled
        self.update()

    def paintEvent(self, event):
        if self.image is None:
            return
        source = QtCore.QRectF(self.image.rect())
        if self.enlarged:
            source = source.intersected(self.target.adjusted(-145, -95, 145, 95))
        scale = min(self.width() / source.width(), self.height() / source.height())
        frame = QtCore.QRectF(0, 0, source.width() * scale, source.height() * scale)
        frame.moveCenter(QtCore.QRectF(self.rect()).center())
        target = QtCore.QRectF(frame.topLeft() + (self.target.topLeft() - source.topLeft()) * scale,
                               self.target.size() * scale)
        painter = QtGui.QPainter(self)
        try:
            painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(frame, self.image, source)
            _pointer(painter, target, frame, self.number)
        finally:
            painter.end()


class _Guide(QtWidgets.QDialog):
    def __init__(self, window, ids, language, question):
        from . import help_tour

        super().__init__(window)
        self.language = language
        self.catalog = help_tour.catalog(language)
        anchors = [key for key in ids if isinstance(key, str) and key in self.catalog]
        self.ids = help_examples.sequence(anchors, question)
        self.examples = help_examples.captions(language)
        self.catalog.update(self.examples)
        self.index = 0
        self.setWindowTitle(self.text('title'))
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if language == 'he'
                                else QtCore.Qt.LayoutDirection.LeftToRight)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(QtCore.QSize(980, 690).boundedTo(window.screen().availableGeometry().size()
                                                   - QtCore.QSize(40, 80)))
        layout = QtWidgets.QVBoxLayout(self)
        self.progress = QtWidgets.QLabel()
        self.instruction = QtWidgets.QLabel()
        self.instruction.setWordWrap(True)
        font = self.instruction.font()
        font.setBold(True)
        self.instruction.setFont(font)
        self.picture = _Picture()
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.progress)
        layout.addWidget(self.instruction)
        layout.addWidget(self.picture, 1)
        layout.addWidget(self.status)
        row = QtWidgets.QHBoxLayout()
        self.zoom = QtWidgets.QCheckBox(self.text('zoom'))
        self.zoom.toggled.connect(self.picture.zoom)
        self.back = QtWidgets.QPushButton(self.text('back'))
        self.next = QtWidgets.QPushButton(self.text('next'))
        close = QtWidgets.QPushButton(self.text('close'))
        self.back.clicked.connect(lambda: self.step(self.index - 1))
        self.next.clicked.connect(lambda: self.step(self.index + 1))
        close.clicked.connect(self.accept)
        row.addWidget(self.zoom)
        row.addStretch()
        for button in (self.back, self.next, close):
            button.setAutoDefault(False)
            row.addWidget(button)
        layout.addLayout(row)
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.draw)

    def text(self, key, **values):
        return tr(_TEXT[key][0], language=self.language, **values)

    def step(self, index):
        from . import help_tour

        self.timer.stop()
        self.picture.image = None
        self.picture.update()
        self.zoom.setEnabled(False)
        self.back.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.ids))
        self.status.setText(self.text('unavailable'))
        if not 0 <= index < len(self.ids):
            return
        self.index = index
        key = self.ids[index]
        self.progress.setText(self.text('step', number=index + 1, count=len(self.ids)))
        window = self.parentWidget()
        self.destination = key
        self.target = None
        self.instruction.setText(self.catalog[key])
        if key in self.examples:
            self.show_example(key)
            return
        self.target = help_tour.reveal(window, key)
        first = help_tour.prerequisite(window, key) if hasattr(window, 'sidebar') else None
        if first or self.target is None or not self.target.isEnabled():
            if self.show_example(key):
                return
        if first:
            self.target = help_tour.resolve(window, first)
        self.destination = first or key
        self.instruction.setText(self.catalog[self.destination])
        if self.target is not None:
            self.status.setText(self.text('first', instruction=self.catalog[key]) if first else self.text('local'))
            self.layout_retries = 5
            self.timer.start(80)

    def show_example(self, key):
        example = help_examples.example(self.language, key)
        if not example:
            return False
        self.target = None
        self.picture.image, self.picture.target = example
        self.picture.number = self.index + 1
        self.status.setText(self.text('example'))
        self.picture.update()
        self.zoom.setEnabled(True)
        return True

    def draw(self):
        from . import help_tour

        window = self.parentWidget()
        # The asynchronous dimensions card moves the Fiber button after selection.
        if self.destination == 'fiber' and self.layout_retries:
            panel = window.objects_page.features
            if panel.delay.isActive() or panel._task is not None:
                self.layout_retries -= 1
                self.timer.start(80)
                return
        try:
            help_tour.scroll_to(self.target)
            rect = help_tour.target_rect(self.target, self.destination)
            visible = _visible_rect(window, self.target, rect)
            if visible.isEmpty():
                raise ValueError('Control not visible')
            image = _render(window)
            if not self.target.isEnabled():
                self.status.setText(self.text('disabled'))
        except (RuntimeError, ValueError):
            if not self.show_example(self.ids[self.index]):
                self.status.setText(self.text('unavailable'))
            return
        transform = QtGui.QTransform.fromScale(image.width() / window.width(), image.height() / window.height())
        self.picture.target = transform.mapRect(QtCore.QRectF(visible))
        self.picture.number = self.index + 1
        self.picture.image = image
        self.picture.update()
        self.zoom.setEnabled(True)

    def done(self, result):
        self.timer.stop()
        self.picture.image = None
        callback, self.on_finish = self.on_finish, None
        window = self.parentWidget()
        super().done(result)
        if callback and window.isVisible() and not getattr(window, '_close_requested', False):
            callback()


def show_guide(window, ids, language, on_finish, *, question=""):
    """Open a local walkthrough. Only the user's explicit step changes reveal controls."""
    if not isinstance(window, QtWidgets.QMainWindow) or not window.isVisible():
        on_finish()
        return None
    guide = _Guide(window, ids, language, question)
    guide.on_finish = on_finish
    guide.open()
    guide.step(0)
    return guide
