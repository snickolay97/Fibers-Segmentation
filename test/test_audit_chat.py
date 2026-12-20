"""Offline regressions for chat identity, local versions and private retries."""

from contextlib import ExitStack
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_chat_store as store, help_credentials, help_openai as api, help_screens
from src.desktop.help_ai_text import label
from src.desktop.help_center import HelpCenter
from src.desktop.qt import QtCore, QtGui, QtWidgets


def reply(key, body, *, answer='Read the manual [1]'):
    text = json.dumps(dict(answer=answer, targets=[]))
    message = dict(type='message', content=[dict(type='output_text', text=text)])
    return 200, json.dumps(dict(status='completed', output=[message],
                                usage=dict(input_tokens=100, output_tokens=25))).encode()


class ChatAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        home = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=home))
        stack.enter_context(patch.object(help_credentials, '_api', side_effect=AssertionError))
        stack.enter_context(patch.object(api.http.client, 'HTTPSConnection', side_effect=AssertionError))
        self.key = stack.enter_context(patch.object(help_credentials, 'read_key', return_value='offline-A'))
        self.send = stack.enter_context(patch.object(api, '_send', side_effect=reply))
        self.codec = stack.enter_context(patch.object(store, '_crypt',
                                                       side_effect=lambda data, *args, **kwargs: data))
        self.confirm = stack.enter_context(patch.object(QtWidgets.QMessageBox, 'question',
                                                        return_value=QtWidgets.QMessageBox.StandardButton.Yes))
        self.center = HelpCenter(language='en')
        self.addCleanup(self.center.close)
        self.center.open_topic('getting_started')
        self.center.show_assistant()
        self.d = self.center.assistant
        self.addCleanup(self.d.close)
        self.d.hybrid.setChecked(False)
        self.app.processEvents()

    def ask(self, question):
        self.send.reset_mock()
        self.d.question.setText(question)
        self.d.send.click()
        deadline = time.monotonic() + 8
        while self.d.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.01)
        self.assertFalse(self.d.busy)
        return json.loads(self.send.call_args.args[1])['input'] if self.send.called else ''

    def test_source_return_does_not_cross_key_change(self):
        self.ask('Old account text')
        self.d.answer.sourceRequested.emit(0, 0)
        self.key.return_value = 'offline-B'
        self.center.show_assistant()
        self.assertIsNone(self.d.chat_id)
        self.assertFalse(self.d.history)
        self.assertFalse(self.d.send.isEnabled())
        self.d.clear_chat.click()
        self.assertNotIn('Old account text', self.ask('New account'))
        self.send.assert_called_once()

    def test_source_return_does_not_auto_resume_a_changed_chat(self):
        self.ask('Original')
        chat = self.d.chat_id
        self.d.answer.sourceRequested.emit(0, 0)
        store.append(chat, dict(store.load(chat)[0], question='Other window'))
        self.center.show_assistant()
        self.assertIsNone(self.d.chat_id)
        self.assertFalse(self.d.history)

    def test_offline_chat_is_not_automatically_associated_with_a_new_key(self):
        self.ask('Offline reading')
        self.key.return_value = None
        self.d.clear_chat.click()
        self.d.chats.setCurrentRow(0)
        self.assertTrue(self.d.history)
        self.d.question.setText('Draft')
        self.key.return_value = 'offline-B'
        self.d.refresh()
        self.assertFalse(self.d.history)
        self.assertFalse(self.d.send.isEnabled())
        self.assertEqual(self.d.question.text(), 'Draft')

    def test_external_delete_stops_before_embeddings_or_response(self):
        self.ask('Deleted text')
        spent = api.spent()
        store.delete(self.d.chat_id)
        self.d.hybrid.setChecked(True)
        self.ask('Next')
        self.send.assert_not_called()
        self.assertEqual(api.spent(), spent)
        self.assertFalse(self.d.send.isEnabled())
        self.assertFalse(self.d.history)
        self.assertEqual(self.d.question.text(), 'Next')
        self.d.clear_chat.click()
        self.assertNotIn('Deleted text', self.ask('New chat'))

    def test_external_append_needs_a_fresh_selection(self):
        self.ask('Original')
        chat = self.d.chat_id
        store.append(chat, dict(store.load(chat)[0], question='Other window'))
        self.ask('Pending')
        self.send.assert_not_called()
        self.assertFalse(self.d.send.isEnabled())
        self.d.chats.setCurrentRow(0)
        self.assertEqual(self.d.question.text(), 'Pending')
        self.assertIn('Other window', self.ask('Pending'))

    def test_removal_during_indexing_stops_all_further_requests(self):
        self.ask('Original')
        chat = self.d.chat_id
        self.d.hybrid.setChecked(True)

        def remove_during_embedding(key, body, *, embeddings):
            store.delete(chat)
            inputs = json.loads(body)['input']
            vector = [1] + [0] * (api.CONFIG['embedding_dimensions'] - 1)
            data = [dict(index=i, embedding=vector) for i in range(len(inputs))]
            return 200, json.dumps(dict(usage=dict(total_tokens=42), data=data)).encode()

        self.send.side_effect = remove_during_embedding
        self.ask('Next')
        self.send.assert_called_once()
        self.assertTrue(self.send.call_args.kwargs['embeddings'])
        self.assertFalse(self.d.history)
        self.assertFalse(self.d.send.isEnabled())

    def test_change_during_response_does_not_append_to_the_new_version(self):
        self.ask('Original')
        chat = self.d.chat_id

        def concurrent_reply(key, body):
            store.append(chat, dict(store.load(chat)[0], question='Concurrent'))
            return reply(key, body)

        self.send.side_effect = concurrent_reply
        self.ask('Pending')
        self.assertEqual([t['question'] for t in store.load(chat)], ['Original', 'Concurrent'])
        self.assertFalse(self.d.send.isEnabled())

    def test_filter_hides_delete_target_and_confirmation_names_the_visible_chat(self):
        self.ask('Alpha')
        self.d.clear_chat.click()
        self.ask('Beta <img>')
        self.d.filter.setText('Alpha')
        self.assertFalse(self.d.delete_chat.isEnabled())
        self.d.remove_chat()
        self.confirm.assert_not_called()
        self.assertEqual(len(store.list_chats()), 2)
        self.d.filter.clear()
        self.assertTrue(self.d.delete_chat.isEnabled())
        self.d.delete_chat.click()
        self.assertIn('Beta &lt;img&gt;', self.confirm.call_args.args[2])
        self.assertEqual([t[1] for t in store.list_chats()], ['Alpha'])

    def test_changed_while_confirming_does_not_delete(self):
        self.ask('Original')
        chat = self.d.chat_id

        def concurrent_edit(*args):
            store.append(chat, dict(store.load(chat)[0], question='Other window'))
            return QtWidgets.QMessageBox.StandardButton.Yes

        self.confirm.side_effect = concurrent_edit
        self.d.delete_chat.click()
        self.assertEqual(len(store.load(chat)), 2)

    def test_focus_and_arrows_do_not_open_chats_or_discard_drafts(self):
        self.ask('First')
        chat = self.d.chat_id
        self.d.clear_chat.click()
        self.ask('Second')
        self.d.clear_chat.click()
        self.d.question.setText('Unsent draft')
        self.d.image = self.picture()
        self.d.activateWindow()
        self.d.question.setFocus()
        self.app.processEvents()
        for key, mods in [(QtCore.Qt.Key.Key_Backtab, QtCore.Qt.KeyboardModifier.ShiftModifier),
                          (QtCore.Qt.Key.Key_Down, QtCore.Qt.KeyboardModifier.NoModifier)]:
            event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, mods)
            target = self.d.question if key == QtCore.Qt.Key.Key_Backtab else self.d.chats
            self.app.sendEvent(target, event)
            self.app.processEvents()
            self.assertTrue(self.d.chats.hasFocus())
            self.assertIsNone(self.d.chat_id)
            self.assertEqual(self.d.question.text(), 'Unsent draft')
            self.assertTrue(self.d.image)
        self.d.chats.itemClicked.emit(self.d.chats.item(1))
        self.assertIsNone(self.d.chat_id)
        self.assertEqual(self.d.question.text(), 'Unsent draft')
        self.d.clear_chat.click()
        self.d.chats.itemActivated.emit(self.d.chats.item(1))
        self.assertEqual(self.d.chat_id, chat)

    def test_unreadable_title_is_isolated_in_the_sidebar(self):
        self.ask('First')
        first = self.d.chat_id
        self.d.clear_chat.click()
        self.ask('Other')

        def unreadable(data, scope, *, decrypt=False):
            if decrypt and scope == 'title:' + first:
                raise store.StoreError()
            return data

        self.codec.side_effect = unreadable
        self.d.clear_chat.click()
        self.assertEqual(self.d.chats.count(), 1)
        self.assertEqual(self.d.store_status.text(), self.d.text('partial_history'))
        self.d.chats.setCurrentRow(0)
        self.assertEqual(self.d.history[0][0], 'Other')
        self.codec.side_effect = lambda data, *args, **kwargs: data
        self.assertEqual(len(store.list_chats()), 2)

    def picture(self):
        window = QtWidgets.QMainWindow()
        self.addCleanup(window.close)
        window.show()
        picture = help_screens.capture(window)
        window.close()
        return picture

    def fail_picture(self):
        self.d.image = self.picture()
        self.send.side_effect = TimeoutError()
        self.ask('Private draft')
        self.send.assert_called_once()
        self.assertIsNone(self.d.image)
        self.assertEqual(self.d.question.text(), 'Private draft')
        self.assertTrue(self.d.private_retry.isChecked())
        self.assertTrue(self.d.private_retry.isVisible())

    def test_failed_picture_retry_remains_private_without_resending_image(self):
        self.ask('Before')
        self.fail_picture()
        self.ask('Edited draft')
        self.assertTrue(self.d.private_retry.isChecked())
        self.send.side_effect = reply
        payload = self.ask('Edited draft')
        self.assertIsInstance(payload, str)
        self.assertIn('Edited draft', payload)
        self.assertTrue(self.d.private_retry.isHidden())
        self.assertNotIn('Edited draft', self.ask('After'))
        self.assertEqual([t['question'] for t in store.load(self.d.chat_id)], ['Before', 'After'])

    def test_explicit_opt_in_can_save_a_text_retry(self):
        self.fail_picture()
        self.d.preview.click()
        self.d.private_retry.click()
        self.assertFalse(self.d.previewing)
        self.send.side_effect = reply
        self.ask('Ordinary text')
        self.assertEqual(store.load(self.d.chat_id)[0]['question'], 'Ordinary text')

    def check_picture_retry_after_key_change(self, *, new_chat):
        self.ask('Saved topic')

        def rotate_during_response(key, body):
            self.key.return_value = 'offline-B'
            return reply(key, body)

        with patch.object(help_screens, 'capture', return_value=self.picture()), \
                patch.object(self.d, 'confirm_image', return_value=True):
            self.d.attach.click()
        self.send.side_effect = rotate_during_response
        self.assertIsInstance(self.ask('Picture draft'), list)
        self.assertFalse(self.d.send.isEnabled())
        self.assertNotIn('Picture draft', self.d.answer.toPlainText())
        if new_chat:
            self.d.clear_chat.click()
        else:
            self.d.chats.setCurrentRow(0)
        self.assertEqual(self.d.question.text(), 'Picture draft')
        self.assertTrue(self.d.private_retry.isVisible())
        self.assertTrue(self.d.private_retry.isChecked())
        self.send.side_effect = reply
        retry = self.ask(self.d.question.text())
        self.assertIsInstance(retry, str)
        self.assertIn('Picture draft', retry)
        self.assertEqual('Saved topic' in retry, not new_chat)
        self.assertNotIn('Picture draft', self.ask('After retry'))
        self.d.close()
        self.center.show_assistant()
        self.d.chats.setCurrentRow(0)
        self.assertIn('After retry', self.d.answer.toPlainText())
        self.assertNotIn('Picture draft', self.d.answer.toPlainText())

    def test_key_change_during_picture_preserves_private_retry_in_new_chat(self):
        self.check_picture_retry_after_key_change(new_chat=True)

    def test_key_change_during_picture_preserves_private_retry_in_reselected_chat(self):
        self.check_picture_retry_after_key_change(new_chat=False)

    def test_rejected_reply_stays_out_of_display_storage_and_next_request(self):
        self.ask('Earlier safe exchange')
        for unsafe in ('sk-' + uuid4().hex, 'data:image/png;base64,AAAA'):
            self.send.side_effect = None
            self.send.return_value = reply(None, None, answer=unsafe)
            self.ask('Rejected exchange')
            shown = unsafe in self.d.answer.toPlainText()
            status = self.d.info.text()
            self.send.side_effect = reply
            next_request = self.ask('Continue safely')
            self.assertFalse(unsafe in next_request)
            self.assertNotIn('Rejected exchange', next_request)
            self.assertIn('Earlier safe exchange', next_request)
            self.assertFalse(shown)
            self.assertEqual(status, self.d.text('invalid'))
        self.d.close()
        self.center.show_assistant()
        self.d.chats.setCurrentRow(0)
        self.assertIn('Earlier safe exchange', self.d.answer.toPlainText())
        self.assertNotIn('Rejected exchange', self.d.answer.toPlainText())

    def test_changing_question_search_or_picture_closes_preview(self):
        self.d.question.setText('Old draft')
        self.d.preview.click()
        self.assertIn('Old draft', self.d.answer.toPlainText())
        self.d.question.setText('New draft')
        self.assertFalse(self.d.previewing)
        self.assertNotIn('Old draft', self.d.answer.toPlainText())
        self.d.preview.click()
        self.d.hybrid.click()
        self.assertFalse(self.d.previewing)
        self.d.preview.click()
        with patch.object(help_screens, 'capture', return_value=self.picture()), \
                patch.object(self.d, 'confirm_image', return_value=True):
            self.d.attach_window()
            self.assertFalse(self.d.previewing)
            self.d.preview.click()
            self.d.attach_window()
            self.assertFalse(self.d.previewing)
        self.send.assert_not_called()

    def test_new_help_is_localized(self):
        for key in ('chat_context_help', 'draft_help', 'retry_help', 'partial_history',
                    'finish_draft', 'private_retry', 'chat_changed', 'chat_changed_after_send'):
            self.assertEqual(len({label(key, language) for language in ('en', 'ru', 'he')}), 3)
