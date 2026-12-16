"""Offline interaction tests with isolated chats, credentials and monthly usage."""
from contextlib import ExitStack
import json
import os
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_chat_store as store, help_credentials, help_openai as api, help_screens
from src.desktop.help_center import HelpCenter
from src.desktop.help_retrieval import prepare
from src.desktop.qt import QtCore, QtGui, QtWidgets


def reply(key, body):
    result = json.dumps(dict(answer='Use **Gamma** [1]', targets=['preparation_page', 'enable_gamma', 'gamma']))
    message = dict(type='message', content=[dict(type='output_text', text=result)])
    return 200, json.dumps(dict(status='completed', output=[message],
                                usage=dict(input_tokens=500, output_tokens=20))).encode()


class ChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        home = ctx.enter_context(TemporaryDirectory())
        ctx.enter_context(patch.dict(os.environ, LOCALAPPDATA=home))
        ctx.enter_context(patch.object(help_credentials, 'read_key', return_value='offline-test'))
        self.send = ctx.enter_context(patch.object(api, '_send', side_effect=reply))
        if os.name != 'nt':
            ctx.enter_context(patch.object(store, '_crypt', side_effect=lambda data, *a, **kw: data))
        self.center = HelpCenter(language='ru')
        self.addCleanup(self.center.close)
        self.center.open_topic('getting_started')
        self.center.show_assistant()
        self.chat = self.center.assistant
        self.addCleanup(self.chat.close)
        self.chat.hybrid.setChecked(False)
        self.app.processEvents()

    def enter(self, shift=False):
        mods = QtCore.Qt.KeyboardModifier
        event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Return,
                                mods.ShiftModifier if shift else mods.NoModifier, '\r')
        self.app.sendEvent(self.chat.question, event)

    def ask(self, question):
        self.chat.question.setText(question)
        self.enter()
        self.assertTrue(self.chat.busy)
        self.assertFalse(self.chat.chats.isEnabled())
        deadline = time.monotonic() + 5
        while self.chat.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.01)
        self.assertFalse(self.chat.busy)
        self.assertTrue(self.chat.chats.isEnabled())

    def test_composer_preview_and_movable_transcript(self):
        d = self.chat
        self.assertLess(d.question.mapTo(d, d.question.rect().bottomLeft()).y(),
                        d.answer.mapTo(d, d.answer.rect().topLeft()).y())
        d.question.setText('Line one')
        self.enter(shift=True)
        self.assertEqual(d.question.document().blockCount(), 2)
        d.question.setText('Q' * (api.CONFIG['question_length'] + 1))
        self.enter()
        self.send.assert_not_called()
        d.float_button.click()
        win = d.floating
        win.resize(650, 450)
        win.move(50, 60)
        self.app.processEvents()
        self.assertEqual(d.answer.window(), win)
        self.assertEqual(win.size(), QtCore.QSize(650, 450))
        self.ask('First question')
        self.assertIn('Use Gamma', d.answer.toPlainText())
        self.assertNotIn('**', d.answer.toPlainText())
        d.question.setText('Follow up')
        d.preview.click()
        self.assertIn('First question', json.loads(d.answer.toPlainText())['input'])
        d.recent.click()
        self.assertIn('Use Gamma', d.answer.toPlainText())
        self.assertEqual(d.question.text(), 'Follow up')
        win.close()
        self.app.processEvents()
        self.assertIsNone(d.floating)
        self.assertEqual(d.answer.window(), d)
        self.assertTrue(d.answer.isVisible())
        self.assertEqual(self.send.call_count, 1)

    def test_reopen_select_and_continue_with_only_recent_text_and_current_manual(self):
        d = self.chat
        for n in range(4):
            self.ask(f'Apple {n}')
        original = d.chat_id
        d.clear_chat.click()
        self.ask('Banana')
        self.assertNotIn('Apple', json.loads(self.send.call_args.args[1])['input'])
        d.close()
        self.center.show_assistant()
        self.assertFalse(d.history)
        self.assertEqual(d.chats.count(), 2)
        d.filter.setText('apple')
        self.assertTrue(d.chats.item(0).isHidden())
        d.chats.setCurrentRow(1)
        self.assertEqual(d.chat_id, original)
        self.assertEqual(len(d.turns), 4)
        self.assertEqual(list(d.paths.currentData()), ['preparation_page', 'enable_gamma', 'gamma'])
        self.assertIn('Apple 0', d.answer.toPlainText())
        d.question.setText('What value resets it?')
        payload, sources = d.request().build()
        prompt = json.loads(payload)['input']
        self.assertIn('Apple 1', prompt)
        self.assertNotIn('Apple 0', prompt)
        self.assertNotIn('Banana', prompt)
        self.assertIn('gamma', [s[1] for s in sources])
        self.ask('Continue')
        self.assertEqual(len(store.load(original)), 5)
        self.assertEqual(d.chats.currentRow(), 0)
        buttons = QtWidgets.QMessageBox.StandardButton
        with patch.object(QtWidgets.QMessageBox, 'question', side_effect=[buttons.No, buttons.Yes]):
            d.delete_chat.click()
            self.assertEqual(len(d.turns), 5)
            d.delete_chat.click()
        self.assertFalse(d.turns)
        self.assertFalse(d.history)
        self.assertEqual(d.chats.count(), 1)
        self.assertIn('Banana', d.chats.item(0).text())

    def test_private_image_exchange_excluded_from_storage_and_context(self):
        d = self.chat
        self.ask('Before')
        main = QtWidgets.QMainWindow()
        self.addCleanup(main.close)
        main.show()
        d.image = help_screens.capture(main)
        self.ask('With attachment')
        self.assertEqual(len(d.turns), 2)
        self.assertEqual(len(store.load(d.chat_id)), 1)
        self.ask('After')
        self.assertNotIn('With attachment', json.loads(self.send.call_args.args[1])['input'])
        self.assertEqual([t['question'] for t in store.load(d.chat_id)], ['Before', 'After'])

    def test_source_round_trip_restores_only_saved_chat(self):
        d = self.chat
        self.ask('Open a source')
        d.question.setText('Unsent')
        d.answer.sourceRequested.emit(0, 0)
        self.assertFalse(d.isVisible())
        self.center.show_assistant()
        self.assertEqual(len(d.turns), 1)
        self.assertIn('Open a source', d.answer.toPlainText())
        self.assertFalse(d.question.text())
        self.assertEqual(self.send.call_count, 1)
        d.close()
        self.center.show_assistant()
        self.assertFalse(d.turns)

    def test_storage_failure_and_request_error_preserve_chat(self):
        d = self.chat
        with patch.object(store, 'append', side_effect=store.StoreError()):
            self.ask('Unsaved')
        self.assertEqual(d.info.text(), d.text('not_saved'))
        self.send.side_effect = TimeoutError()
        self.ask('Try later')
        self.assertEqual(d.info.text(), d.text('network'))
        self.assertIn('Unsaved', d.answer.toPlainText())
        self.assertEqual(d.question.text(), 'Try later')
        self.assertEqual(d.chats.count(), 0)

    def test_gamma_workflows_have_distinct_evidence(self):
        for language, question in [('ru', 'Как включить степенное осветление?'),
                                   ('he', 'איפה מפעילים תיקון גאמה?'),
                                   ('en', 'Where is power-law brightening?')]:
            _, sources = prepare(question, language, ('topic', 'getting_started'))
            self.assertTrue({'gamma', 'enable_gamma'} <= {s[1] for s in sources})
        _, sources = prepare('Гамма в редакторе тайла', 'ru', ('topic', 'getting_started'))
        self.assertIn('tile_editor', [s[1] for s in sources[:3]])
