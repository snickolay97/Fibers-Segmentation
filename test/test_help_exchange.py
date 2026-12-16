"""End-to-end assistant requests with isolated storage and deterministic fake API."""

import base64
import json
import os
from pathlib import Path
from queue import SimpleQueue
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_openai as api, help_credentials, help_tour, help_screens
from src.desktop.help_center import HelpCenter
from src.desktop.help_retrieval import prepare, decode_answer
from src.desktop.help_session import Exchange, worker
from src.desktop.qt import QtWidgets


def completion():
    answer = json.dumps({'answer': 'Go to Preparation [1]', 'targets': ['preparation_page', 'tile_size']})
    return 200, json.dumps({'usage': {'input_tokens': 500, 'output_tokens': 50}, 'status': 'completed',
                            'output': [{'type': 'message', 'content': [{'type': 'output_text',
                                                                        'text': answer}]}]}).encode()


def vectors(texts):
    rows = [dict(index=i, embedding=[1.0] + [0.0] * 511) for i in reversed(range(len(texts)))]
    return 200, json.dumps({'usage': {'total_tokens': 2222}, 'data': rows}).encode()


class AssistantExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def patched(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.patched(patch.dict(os.environ, LOCALAPPDATA=tmp.name))
        self.key = 'sk-' + uuid4().hex
        self.vault = self.patched(patch.object(help_credentials, 'read_key', return_value=self.key))
        self.send = self.patched(patch.object(api, '_send', side_effect=self.fake_send))
        self.targets = help_tour.catalog('en')
        self.current = ('parameter', 'target_size')
        self.question = 'How do I set the tile size?'

    def fake_send(self, key, body, embeddings=False):
        self.assertEqual(key, self.key)
        self.assertNotIn(self.key.encode(), body)
        return vectors(json.loads(body)['input']) if embeddings else completion()

    def exchange(self):
        return Exchange(self.question, 'en', self.current, self.targets, (), True,
                        account=api.fingerprint(self.key))

    def test_cold_warm_cost_and_structured_targets(self):
        results = SimpleQueue()
        obj = self.exchange()
        worker(obj, results)
        status, _ = results.get_nowait()
        self.assertEqual(status, 'generating')
        status, (answer, ids, sources, fallback) = results.get_nowait()
        self.assertEqual(status, 'answer')
        self.assertEqual(ids, ('preparation_page', 'tile_size'))
        self.assertFalse(fallback)
        self.assertEqual(sources[0][:2], self.current)
        calls = self.send.call_args_list
        self.assertTrue(len(calls) > 2)
        for call in calls[:-1]:
            data = json.loads(call.args[1])
            self.assertTrue(call.kwargs['embeddings'])
            self.assertEqual(data['model'], 'text-embedding-3-small')
            self.assertEqual(data['dimensions'], 512)
        final = json.loads(calls[-1].args[1])
        self.assertTrue(final['text']['format']['strict'])
        self.assertFalse(final['store'])
        self.assertIn('Visual guidance', final['instructions'])
        self.assertEqual(api.spent(), 2222 * 20 * (len(calls) - 1) + 500 * 2000 + 50 * 12000)
        self.send.reset_mock()
        obj.history = ((self.question, answer),)
        obj.question = 'What about gamma?'
        worker(obj, results)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(json.loads(self.send.call_args_list[0].args[1])['input'], [obj.question])
        self.assertIn(answer, json.loads(self.send.call_args.args[1])['input'])
        for file in self.directory.rglob('*.sqlite3'):
            for secret in (obj.question, self.question, self.key, answer):
                self.assertNotIn(secret.encode(), file.read_bytes())

    def test_no_secret_reaches_index(self):
        exchange = self.exchange()
        exchange.question = self.key
        queue = SimpleQueue()
        worker(exchange, queue)
        self.assertEqual(queue.get_nowait(), ('error', 'secret'))
        self.send.assert_not_called()

    def test_embedding_permission_failure_falls_back_and_reports_it(self):
        self.send.side_effect = [(403, b'{}'), completion()]
        results = SimpleQueue()
        worker(self.exchange(), results)
        self.assertEqual(results.get_nowait()[0], 'generating')
        self.assertTrue(results.get_nowait()[1][3])
        self.assertEqual(api.spent(), 1_600_000)

    def test_embedding_quota_stops_before_response(self):
        self.send.side_effect = [(429, b'{}')]
        results = SimpleQueue()
        worker(self.exchange(), results)
        self.assertEqual(results.get_nowait(), ('error', 'quota'))
        self.assertEqual(api.spent(), 0)
        self.send.assert_called_once()

    def test_key_rotation_interrupts_indexing_without_sending_to_other_account(self):
        self.vault.side_effect = [self.key, 'sk-' + uuid4().hex]
        results = SimpleQueue()
        worker(self.exchange(), results)
        self.assertEqual(results.get_nowait(), ('error', 'changed'))
        self.send.assert_called_once()
        self.assertEqual(api.spent(), 2222 * 20)

    def test_cancel_prevents_next_batch(self):
        job = self.exchange()

        def cancel(key, body, embeddings):
            job.cancelled.set()
            return self.fake_send(key, body, embeddings)

        self.send.side_effect = cancel
        results = SimpleQueue()
        worker(job, results)
        self.assertEqual(results.get_nowait(), ('error', 'cancelled'))
        self.send.assert_called_once()

    def test_guide_rejects_untrusted_ids_and_limit(self):
        for ids in (['gamma', 'delete_project'], ['file:///x'], ['gamma'] * 9, [{'action': 'run'}]):
            raw = json.dumps({'answer': 'Read only', 'targets': ids})
            self.assertEqual(decode_answer(raw, self.targets), ('Read only', ()))
        for raw in ['{}', '<a href="javascript:">bad</a>', 'null']:
            with self.assertRaisesRegex(api.HelpError, 'invalid'):
                decode_answer(raw, self.targets)

    def test_image_and_embeddings_use_shared_budget(self):
        window = QtWidgets.QMainWindow()
        self.addCleanup(window.close)
        window.show()
        image = help_screens.capture(window)
        body, _ = self.exchange().build()
        period = api.reserve()
        api.settle(period, api.STOP - api.HOLD)
        with self.assertRaisesRegex(api.HelpError, 'limit'):
            api.ask(body, image)
        with self.assertRaisesRegex(api.HelpError, 'limit'):
            api.embed(['a'])
        self.send.assert_not_called()
        api.ask(body)
        self.send.assert_called_once()

    def test_reviewed_window_is_single_use_and_not_in_memory(self):
        main = QtWidgets.QMainWindow()
        self.addCleanup(main.close)
        main.show()
        center = HelpCenter(parent=main, language='en')
        self.addCleanup(center.close)
        center.open_parameter('target_size')
        center.show_assistant()
        dialog = center.assistant
        self.addCleanup(dialog.close)
        dialog.question.setText(self.question)
        dialog.hybrid.setChecked(False)
        with patch.object(dialog, 'confirm_image', return_value=False):
            dialog.attach.click()
            self.assertIsNone(dialog.image)
        with patch.object(dialog, 'confirm_image', return_value=True) as confirm:
            dialog.attach.click()
            image = confirm.call_args.args[0]
            dialog.preview.click()
            self.assertEqual(confirm.call_count, 2)
            self.assertIn('PNG', dialog.answer.toPlainText())
            self.send.assert_not_called()
        dialog.send.click()
        deadline = time.monotonic() + 4
        while dialog.busy and time.monotonic() < deadline:
            self.app.processEvents()
        self.assertFalse(dialog.busy)
        request = json.loads(self.send.call_args.args[1])
        content = request['input'][0]['content']
        self.assertEqual(content[1]['type'], 'input_image')
        self.assertEqual(base64.b64decode(content[1]['image_url'].split(',')[1]), image)
        self.assertFalse(dialog.history)
        self.assertIsNone(dialog.image)
        self.assertEqual(list(dialog.paths.currentData()), ['preparation_page', 'tile_size'])
        self.assertEqual(api.spent(), 1_600_000)

    def test_long_history_and_wide_catalog_keep_room_for_documentation(self):
        for language in ('en', 'ru', 'he'):
            body, sources = prepare('🔬' * 1200, language, self.current, targets=help_tour.catalog(language),
                                    history=[('obsolete_draft', 'ignore')] + [('x' * 700, 'y' * 900)] * 3)
            self.assertTrue(sources)
            self.assertLessEqual(len(body), api.CONFIG['input_bytes'])
            self.assertNotIn('obsolete_draft', json.loads(body)['input'])
            self.assertEqual(json.loads(body)['input'].count('Assistant: '), 3)
