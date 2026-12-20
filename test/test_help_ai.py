"""Offline assistant checks. Never access the production credential or network."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_credentials as vault, help_openai as api
from src.desktop.help_ai_text import _LABELS, label
from src.desktop.help_center import HelpCenter
from src.desktop.help_retrieval import prepare
from src.desktop.qt import QtWidgets


def fake_key():
    return 'sk-' + uuid.uuid4().hex


def response(text='Answer [1]'):
    return 200, json.dumps(dict(status='completed', usage=dict(input_tokens=100, output_tokens=20),
                                output=[dict(type='message', content=[dict(type='output_text', text=text)])])).encode()


class RetrievalTests(unittest.TestCase):
    def test_integrity_guidance_is_localized_in_the_manual_and_search(self):
        from src.desktop.help_center import TOPICS
        from src.desktop.help_retrieval import _records
        from src.desktop.i18n import tr

        for language, alphabet in (('en', '[a-z]'), ('ru', '[а-я]'), ('he', '[א-ת]')):
            records = {(key, body) for kind, key, _, body in _records(language) if kind == 'topic'}
            for topic, token in (('export', 'Source_SHA256'), ('model_evaluation', 'Measurement_Space'),
                                 ('database', 'parent_measurement'), ('tiles', '--raw-output-dir'),
                                 ('tiles', 'project.json'), ('manual_types', 'SHA-256'),
                                 ('ai_help', 'API'), ('sources', 'OME-TIFF')):
                with self.subTest(language=language, topic=topic):
                    bodies = [tr(p, language) for p in TOPICS[topic]['paragraphs'] if token in p]
                    self.assertTrue(bodies)
                    self.assertRegex(bodies[-1], alphabet)
                    self.assertIn(token, bodies[-1])
                    self.assertIn((topic, bodies[-1]), records)

    def test_domain_terms_and_deduplication(self):
        current = ('topic', 'getting_started')
        data, sources = prepare('Что такое Native и Model?', 'ru', current)
        self.assertTrue({'tile_native', 'tile_model'} <= {s[1] for s in sources})
        data, _ = prepare('Как восстановить удалённый датасет?', 'ru', current)
        self.assertEqual(json.loads(data)['input'].count('Откройте «••• → Корзина наборов'), 1)

    def test_transport_fixed_host_no_redirect_or_env_key(self):
        key = fake_key()
        with patch.object(api.http.client, 'HTTPSConnection') as factory:
            client = factory.return_value
            client.getresponse.return_value.status = 307
            api._send(key, b'question')
            factory.assert_called_once()
            self.assertEqual(factory.call_args.args, ('api.openai.com',))
            client.request.assert_called_once()
            method, path, body, headers = client.request.call_args.args
            self.assertEqual((method, path, body), ('POST', '/v1/responses', b'question'))
            self.assertEqual(headers['Authorization'], 'Bearer ' + key)
            client.close.assert_called_once()

    def test_multilingual_ranking_and_request_limits(self):
        for language, question, expected in [('ru', 'Как измерить длину волокна?', 'fiber_analysis'),
                                             ('he', 'איך משנים את הגמא?', 'gamma'),
                                             ('en', 'Compare Native and Model tiles', 'tile_model')]:
            body, sources = prepare(question, language, ('topic', 'getting_started'))
            self.assertEqual(sources[0][1], 'getting_started')
            self.assertIn(expected, [s[1] for s in sources[1:4]])
            self.assertLessEqual(len(body), api.CONFIG['input_bytes'])
            data = json.loads(body)
            self.assertFalse(data['store'])
            self.assertNotIn('tools', data)
            self.assertEqual(data['model'], 'gpt-5.6-terra')
            self.assertEqual(data['max_output_tokens'], 1500)
            self.assertIn(question, data['input'])
        for language in ('ru', 'he'):
            for name in _LABELS:
                self.assertNotEqual(label(name, language), label(name, 'en'))

    def test_ui_limits_and_pilot_defaults_reach_the_assistant_in_all_languages(self):
        for language in ('en', 'ru', 'he'):
            for key, values in [('target_size', ('64', '6000', '1500', '1024')),
                                ('gamma', ('0,05' if language == 'ru' else '0.05', '10'))]:
                body, sources = prepare(key, language, ('parameter', key))
                self.assertEqual(sources[0][1], key)
                first = json.loads(body)['input'].split('[2]')[0]
                self.assertIn('ui_location', first)
                if key == 'gamma' and language == 'ru':
                    self.assertIn('Подготовка → Выбор фильтров', first)
                    self.assertNotIn('Фильтры серого изображения', first)
                for value in values:
                    self.assertIn(value, first)

    def test_reject_secrets_and_oversize_questions(self):
        for question in (fake_key(), 'x' * 1201, ''):
            with self.assertRaises(api.HelpError):
                prepare(question, 'en', ('parameter', 'gamma'))

    def test_history_rejects_entire_unsafe_pairs_before_truncating(self):
        secret = fake_key()
        history = [('Earlier safe question', 'Earlier safe answer'),
                   (secret, 'Rejected answer'),
                   ('Rejected question', 'x' * 760 + secret)]
        body, _ = prepare('What is gamma?', 'en', ('parameter', 'gamma'), history=history)
        prompt = json.loads(body)['input']
        self.assertFalse(secret in prompt)
        self.assertNotIn('Rejected answer', prompt)
        self.assertNotIn('Rejected question', prompt)
        self.assertIn('Earlier safe question', prompt)
        self.assertIn('Earlier safe answer', prompt)

    def test_invalid_credentials_never_written(self):
        with patch.object(vault, '_api') as native:
            for value in ('', 'sk-admin-' + 'x' * 40, fake_key() + '\r\n'):
                with self.assertRaises(ValueError):
                    vault.save_key(value)
            native.assert_not_called()


class LocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.key = fake_key()
        self.enable(patch.dict(os.environ, LOCALAPPDATA=self.home.name))
        self.read = self.enable(patch.object(vault, 'read_key', return_value=self.key))
        self.send = self.enable(patch.object(api, '_send', return_value=response()))

    def enable(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def test_usage_no_content_and_month_reset(self):
        self.assertEqual(api.ask(b'private question'), 'Answer [1]')
        self.assertEqual(api.spent(), 440000)
        with patch.object(api, 'month', return_value='2199-02'):
            self.assertEqual(api.spent(), 0)
        self.assertEqual(api.spent(), 440000)
        for file in Path(self.home.name).rglob('*'):
            if file.is_file():
                data = file.read_bytes()
                self.assertNotIn(self.key.encode(), data)
                self.assertNotIn(b'private question', data)

    def test_terra_read_write_and_ordinary_input_rates(self):
        status, body = response()
        payload = json.loads(body)
        payload['usage']['input_tokens_details'] = dict(cached_tokens=40, cache_write_tokens=10)
        self.send.return_value = (status, json.dumps(payload).encode())
        api.ask(b'question')
        self.assertEqual(api.spent(), 50 * 2000 + 40 * 200 + 10 * 2500 + 20 * 12000)
        self.assertEqual(api.CONFIG['budget_usd'], 20)
        self.assertEqual(api.HOLD, (40000 + 1024) * 2500 + 1500 * 12000)
        self.assertEqual(api.IMAGE_HOLD, 8192 * 2500)

    def test_invalid_cache_breakdown_keeps_reservation(self):
        for details in (dict(cached_tokens=51, cache_write_tokens=50), dict(cache_write_tokens=-1),
                        dict(cached_tokens=True), dict(cache_write_tokens=2.5), []):
            status, body = response()
            payload = json.loads(body)
            payload['usage']['input_tokens_details'] = details
            self.send.return_value = (status, json.dumps(payload).encode())
            before = api.spent()
            with self.assertRaisesRegex(api.HelpError, 'invalid'):
                api.ask(b'question')
            self.assertEqual(api.spent() - before, api.HOLD)

    def test_atomic_reserve_at_limit(self):
        period = api.reserve()
        api.settle(period, api.STOP - api.HOLD)

        def reserve_one(_):
            try:
                api.reserve()
                return True
            except api.HelpError as exc:
                self.assertEqual(str(exc), 'limit')
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(reserve_one, range(2))), 1)
        with self.assertRaisesRegex(api.HelpError, 'limit'):
            api.ask(b'q')
        self.send.assert_not_called()
        self.assertEqual(api.spent(), 18 * api.USD)
        self.read.return_value = fake_key()
        with self.assertRaisesRegex(api.HelpError, 'limit'):
            api.ask(b'q')

    def test_failure_accounting_and_redaction(self):
        self.send.return_value = (401, self.key.encode())
        with self.assertRaisesRegex(api.HelpError, '^denied$'):
            api.ask(b'q')
        self.send.return_value = (429, self.key.encode())
        with self.assertRaisesRegex(api.HelpError, '^quota$'):
            api.ask(b'q')
        self.assertEqual(api.spent(), 0)
        self.send.return_value = (200, b'{}')
        with self.assertRaisesRegex(api.HelpError, 'invalid'):
            api.ask(b'q')
        self.assertEqual(api.spent(), api.HOLD)
        self.send.side_effect = TimeoutError(self.key)
        with self.assertRaisesRegex(api.HelpError, '^network$'):
            api.ask(b'q')
        self.assertEqual(api.spent(), 2 * api.HOLD)

    def test_no_charge_for_model_lookup_and_missing_key(self):
        self.assertIsNone(api.ask(None))
        self.assertEqual(api.spent(), 0)
        self.read.return_value = None
        with self.assertRaisesRegex(api.HelpError, 'missing'):
            api.ask(b'q')
        self.send.assert_called_once_with(self.key, None)

    def test_offline_ui_preview_send_and_internal_links(self):
        center = HelpCenter(current_settings={'gamma': 9.87654321, 'path': 'private.tif'}, language='ru')
        self.addCleanup(center.close)
        center.open_parameter('gamma')
        self.read.assert_not_called()
        center.ai_button.click()
        dialog = center.assistant
        self.addCleanup(dialog.close)
        self.assertIn('GPT-5.6 Terra', dialog.windowTitle())
        self.assertIn('GPT-5.6 Terra', dialog.account.title())
        dialog.hybrid.setChecked(False)
        dialog.question.setText('Как применять гамму?')
        dialog.preview.click()
        preview = dialog.answer.toPlainText()
        self.assertNotIn(self.key, preview)
        self.assertNotIn('private.tif', preview)
        self.assertNotIn('9.87654321', preview)
        self.assertIn('factory_default', preview)
        self.send.assert_not_called()
        self.send.return_value = response(json.dumps(dict(answer='<img src="file:///local"> [1]', targets=['gamma'])))
        dialog.send.click()
        deadline = time.monotonic() + 3
        while dialog.busy and time.monotonic() < deadline:
            self.app.processEvents()
        self.assertFalse(dialog.busy)
        self.send.assert_called_once_with(self.key, preview.encode())
        self.assertIn('<img', dialog.answer.toPlainText())
        dialog.follow(1)
        self.assertEqual(center._current_parameter, 'gamma')
        center.open_topic('ai_help')
        self.assertIn('$20', center.browser.toPlainText())

    def test_password_controls(self):
        center = HelpCenter(language='he')
        self.addCleanup(center.close)
        self.read.return_value = None
        center.show_assistant()
        dialog = center.assistant
        self.addCleanup(dialog.close)
        dialog.question.setText('test')
        self.assertFalse(dialog.send.isEnabled())
        self.assertEqual(dialog.key.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)
        with patch.object(vault, 'save_key') as write, patch.object(vault, 'delete_key') as remove:
            dialog.key.setText(self.key)
            self.read.return_value = self.key
            dialog.save.click()
            write.assert_called_once_with(self.key)
            self.assertFalse(dialog.key.text())
            dialog.question.setText('test')
            self.assertTrue(dialog.send.isEnabled())
            self.read.return_value = None
            dialog.remove.click()
            remove.assert_called_once_with()
            self.assertFalse(dialog.send.isEnabled())
        self.send.assert_not_called()
