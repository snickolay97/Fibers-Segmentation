"""Read-only, local assistant conversation with explicit navigation targets."""

from html import escape
import re

from .i18n import register_translations, tr
from .qt import QtCore, QtGui, QtWidgets, Signal


_LABELS = {
    'user': ('You', 'Вы', 'אתם'),
    'assistant': ('SoLoData assistant', 'Помощник SoLoData', 'עוזר SoLoData'),
    'hybrid': ('Hybrid search', 'Гибридный поиск', 'חיפוש משולב'),
    'lexical': ('Keyword search', 'Поиск по словам', 'חיפוש לפי מילים'),
    'fallback': ('Keyword search · semantic search unavailable',
                 'Поиск по словам · поиск по смыслу недоступен',
                 'חיפוש לפי מילים · חיפוש לפי משמעות אינו זמין'),
    'steps': ('Show steps', 'Показать шаги', 'הצגת השלבים'),
}
register_translations({en: ru for en, ru, he in _LABELS.values()},
                      hebrew={en: he for en, ru, he in _LABELS.values()})

_INLINE = re.compile(r'\*\*([^*\n]+)\*\*|`([^`\n]+)`|\[([1-9][0-9]{0,2})\]')


def _style(color, *, bold=False, small=False):
    fmt = QtGui.QTextCharFormat()
    fmt.setForeground(color)
    if bold:
        fmt.setFontWeight(QtGui.QFont.Weight.Bold)
    if small:
        fmt.setProperty(QtGui.QTextFormat.Property.FontSizeAdjustment, -1)
    return fmt


def _paragraph(language, *, top=0, indent=0):
    rtl = language == 'he'
    block = QtGui.QTextBlockFormat()
    block.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if rtl
                             else QtCore.Qt.LayoutDirection.LeftToRight)
    block.setTopMargin(top)
    block.setLeftMargin(indent)
    block.setRightMargin(indent)
    return block


class Transcript(QtWidgets.QTextBrowser):
    """Use text runs instead of HTML. Only links created here can emit actions."""

    sourceRequested = Signal(int, int)
    stepsRequested = Signal(int)

    def __init__(self, language, parent=None):
        super().__init__(parent)
        self.language = language
        self._links = {}
        self._turns = ()
        self._selected = -1
        self._pending_scroll = False
        self.setReadOnly(True)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setAcceptDrops(False)
        self.setUndoRedoEnabled(False)
        self.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if language == 'he'
                                else QtCore.Qt.LayoutDirection.LeftToRight)
        self.document().setDocumentMargin(12)
        self.anchorClicked.connect(self._activate)

    def loadResource(self, resource_type, url):
        # No filesystem, Qt resource, data URL or network lookups.
        return None

    def _label(self, key):
        return tr(_LABELS[key][0], language=self.language)

    def _activate(self, url):
        target = self._links.get(url.toString())
        if target is not None:
            turn, source = target
            if source is None:
                self.stepsRequested.emit(turn)
            else:
                self.sourceRequested.emit(turn, source)

    def _link(self, turn, source=None, title=''):
        href = f'steps:{turn}' if source is None else f'passage:{turn}/{source}'
        self._links[href] = (turn, source)
        fmt = _style(self._accent, bold=True)
        fmt.setAnchor(True)
        fmt.setAnchorHref(href)
        fmt.setFontUnderline(True)
        if title:
            fmt.setToolTip(escape(title))
        return fmt

    def _answer(self, cursor, text, index, sources, bold=False):
        normal = _style(self._ink, bold=bold)
        start = 0
        for match in _INLINE.finditer(text):
            cursor.insertText(text[start:match.start()], normal)
            strong, code, citation = match.groups()
            if strong:
                self._answer(cursor, strong, index, sources, bold=True)
            elif code:
                fmt = QtGui.QTextCharFormat(normal)
                fmt.setFontFamilies([self._fixed])
                fmt.setBackground(self._tint)
                cursor.insertText(code, fmt)
            elif int(citation) <= len(sources):
                number = int(citation) - 1
                cursor.insertText(match.group(), self._link(index, number, sources[number][2]))
            else:
                cursor.insertText(match.group(), normal)
            start = match.end()
        cursor.insertText(text[start:], normal)

    def _question(self, cursor, text, language):
        card = QtGui.QTextTableFormat()
        card.setWidth(QtGui.QTextLength(QtGui.QTextLength.Type.PercentageLength, 100))
        card.setBorder(0)
        card.setTopMargin(4)
        card.setBottomMargin(8)
        card.setCellPadding(10)
        card.setCellSpacing(0)
        table = cursor.insertTable(1, 1, card)
        question = table.cellAt(0, 0)
        tint = QtGui.QTextTableCellFormat()
        tint.setBackground(self._tint)
        if self.language == 'he':
            tint.setRightBorder(3)
            tint.setRightBorderBrush(self._accent)
            tint.setRightBorderStyle(QtGui.QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        else:
            tint.setLeftBorder(3)
            tint.setLeftBorderBrush(self._accent)
            tint.setLeftBorderStyle(QtGui.QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        question.setFormat(tint)
        cell = question.firstCursorPosition()
        cell.setBlockFormat(_paragraph(self.language))
        cell.insertText(self._label('user'), _style(self._accent, bold=True))
        cell.insertBlock(_paragraph(language, top=3))
        cell.insertText(text, _style(self._ink))
        cursor.movePosition(QtGui.QTextCursor.MoveOperation.End)

    def display(self, turns, selected=-1):
        """Render all exchanges and put the requested answer in view."""
        self.clear()
        if not turns:
            return
        self._turns = tuple(turns)
        self._selected = selected if 0 <= selected < len(turns) else len(turns) - 1
        dark = self.palette().base().color().lightness() < 128
        self._ink = self.palette().text().color()
        self._accent = QtGui.QColor('#93c9ff' if dark else '#115ca5')
        self._tint = QtGui.QColor('#263d52' if dark else '#eaf3ff')
        muted = QtGui.QColor('#c1cedc' if dark else '#50647b')
        self._fixed = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont).family()

        cursor = QtGui.QTextCursor(self.document())
        cursor.beginEditBlock()
        for index, turn in enumerate(self._turns):
            language = turn.get('language') or self.language
            self._question(cursor, turn['question'], language)
            cursor.setBlockFormat(_paragraph(self.language, top=12, indent=8))
            if index == self._selected:
                position = cursor.position()
            cursor.insertText(self._label('assistant'), _style(self._ink, bold=True))
            mode = turn.get('mode')
            if mode in ('hybrid', 'lexical', 'fallback'):
                cursor.insertText('   ·   ' + self._label(mode), _style(muted, small=True))
            cursor.insertBlock(_paragraph(language, top=5, indent=8))
            self._answer(cursor, turn['answer'], index, turn.get('sources', ()))
            if turn.get('steps'):
                cursor.insertBlock(_paragraph(self.language, top=8, indent=8))
                cursor.insertText(self._label('steps'), self._link(index))
            if index + 1 < len(turns):
                cursor.insertBlock(_paragraph(self.language, top=6))
        cursor.endEditBlock()
        cursor.setPosition(position)
        self.setTextCursor(cursor)
        self._pending_scroll = not self.isVisible()
        if not self._pending_scroll:
            self._align_answer()

    def _align_answer(self):
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() + self.cursorRect().top() - 10)

    def showEvent(self, event):
        super().showEvent(event)
        if self._pending_scroll:
            self._pending_scroll = False
            self._align_answer()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange and getattr(self, '_turns', None):
            offset = self.verticalScrollBar().value()
            self.display(self._turns, self._selected)
            self.verticalScrollBar().setValue(offset)

    def clear(self):
        self._links.clear()
        self._turns = ()
        self._pending_scroll = False
        super().clear()

    def setPlainText(self, text):
        self._links.clear()
        self._turns = ()
        self._pending_scroll = False
        super().setPlainText(text)
