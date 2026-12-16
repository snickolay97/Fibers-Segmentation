"""Offscreen checks for the assistant's local transcript."""

import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.help_transcript import Transcript
from src.desktop.qt import QtCore, QtGui, QtWidgets


def exchange(**overrides):
    turn = dict(question='Which control?', answer='Select **Preparation** then `Gamma` [1].',
                sources=[['parameter', 'gamma', 'Gamma']], steps=['gamma'], mode='hybrid', language='en')
    turn.update(overrides)
    return turn


class TranscriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def make_view(self, language='en'):
        view = Transcript(language)
        self.addCleanup(view.close)
        view.resize(530, 290)
        view.show()
        self.app.processEvents()
        return view

    def test_marks_bold_code_and_local_navigation_by_turn(self):
        view = self.make_view()
        view.display([exchange(), exchange(steps=[], answer='See [2].', sources=[
            ['topic', 'data', 'Data'], ['parameter', 'gamma', 'Gamma']])])
        doc = view.document()
        self.assertNotIn('**', view.toPlainText())
        self.assertNotIn('`', view.toPlainText())
        self.assertEqual(doc.find('Preparation').charFormat().fontWeight(), QtGui.QFont.Weight.Bold)
        self.assertTrue(doc.find('Gamma').charFormat().fontFamilies())
        self.assertEqual(view.toPlainText().count('Show steps'), 1)
        requests = []
        view.sourceRequested.connect(lambda i, s: requests.append((i, s)))
        view.stepsRequested.connect(lambda i: requests.append((i, None)))
        for label in ('[1]', 'Show steps', '[2]'):
            href = doc.find(label).charFormat().anchorHref()
            self.assertTrue(href)
            view.anchorClicked.emit(QtCore.QUrl(href))
        self.assertEqual(requests, [(0, 0), (0, None), (1, 1)])

    def test_html_is_literal_and_urls_cannot_dispatch_or_load(self):
        view = self.make_view()
        html = '<img src="file:///secret"><a href="https://example.invalid/">link</a>'
        view.display([exchange(question=html, answer=html + ' [99] `[1]`', steps=[])])
        self.assertTrue(view.isReadOnly())
        self.assertFalse(view.openLinks())
        self.assertFalse(view.openExternalLinks())
        self.assertFalse(view.acceptDrops())
        self.assertEqual(view.toPlainText().count(html), 2)
        self.assertNotIn('<img', view.toHtml())
        for text in ('link', '[99]', '[1]'):
            self.assertFalse(view.document().find(text).charFormat().isAnchor())
        actions = []
        view.sourceRequested.connect(lambda i, s: actions.append(i))
        view.stepsRequested.connect(actions.append)
        for href in ('https://example.invalid', 'file:///secret', 'steps:0', 'passage:0/0'):
            url = QtCore.QUrl(href)
            self.assertIsNone(view.loadResource(QtGui.QTextDocument.ResourceType.ImageResource, url))
            view.anchorClicked.emit(url)
        self.assertFalse(actions)

    def test_preview_and_clear_forget_old_actions_and_history(self):
        view = self.make_view()
        actions = []
        view.sourceRequested.connect(lambda i, s: actions.append(i))
        for reset in ('preview', 'clear', 'empty'):
            view.display([exchange()])
            url = QtCore.QUrl(view.document().find('[1]').charFormat().anchorHref())
            if reset == 'preview':
                view.setPlainText('Preview **text** [1]')
                self.assertEqual(view.toPlainText(), 'Preview **text** [1]')
            elif reset == 'clear':
                view.clear()
            else:
                view.display([])
            view.anchorClicked.emit(url)
            self.assertNotIn('Preparation', view.toPlainText())
            self.assertFalse(view.document().find('[1]').charFormat().isAnchor())
        self.assertFalse(actions)

    def test_modes_and_rtl_in_all_languages(self):
        labels = {
            'en': ('Hybrid search', 'Keyword search', 'semantic search unavailable'),
            'ru': ('Гибридный поиск', 'Поиск по словам', 'поиск по смыслу недоступен'),
            'he': ('חיפוש משולב', 'חיפוש לפי מילים', 'חיפוש לפי משמעות אינו זמין'),
        }
        for lang, names in labels.items():
            view = self.make_view(lang)
            view.display([exchange(language=lang, mode=mode) for mode in ('hybrid', 'lexical', 'fallback')])
            for name in names:
                self.assertIn(name, view.toPlainText())
            self.assertEqual(view.isRightToLeft(), lang == 'he')

    def test_new_or_selected_answer_starts_in_view_and_theme_can_change(self):
        view = self.make_view()
        turns = [exchange(answer=('Answer %d ' % i) + ('line\n' * 40)) for i in range(3)]
        view.display(turns[:2])
        view.hide()
        view.display(turns)
        view.show()
        self.app.processEvents()
        for selected in (2, 1, 0):
            if selected != 2:
                view.display(turns, selected)
                self.app.processEvents()
            marker = view.document().find('Answer %d' % selected)
            self.assertIn(view.cursorRect(marker).top(), range(0, view.viewport().height() // 2))
        before = view.toPlainText()
        palette = view.palette()
        palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor('#171921'))
        palette.setColor(QtGui.QPalette.ColorRole.Text, QtGui.QColor('#eeeeee'))
        view.setPalette(palette)
        self.app.processEvents()
        self.assertEqual(view.toPlainText(), before)
        self.assertGreater(view.document().find('Answer 0').charFormat().foreground().color().lightness(), 180)
