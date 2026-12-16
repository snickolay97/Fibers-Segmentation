"""Offline tests for the local text-only history. No saved account is accessed."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.desktop import help_chat_store as store


def sample(**changes):
    turn = dict(question='Как настроить фильтры?', answer='בדקו את הערוץ ואז את המסכה.',
                sources=[['topic', 'preparation', 'Подготовка и фильтры'],
                         ['parameter', 'gamma', 'Гамма']],
                steps=['preparation', 'gamma'], mode='hybrid', language='ru')
    turn.update(changes)
    return turn


class ChatStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        local = patch.dict(os.environ, LOCALAPPDATA=directory.name)
        local.start()
        self.addCleanup(local.stop)
        self.path = Path(directory.name) / 'SoLoData' / 'AIHelp' / 'chats.sqlite3'

    def test_rejects_extra_fields_images_secrets_and_invalid_metadata(self):
        key = 'sk-' + uuid4().hex
        for turn in (sample(key=key), sample(question=key), sample(answer='answer ' + key),
                     sample(sources=[['topic', 'tiles', key]]), sample(steps=[key]),
                     sample(image=b'pixels'), sample(answer='data:image/png;base64,AAAA'),
                     sample(answer=b'bytes'), sample(question=' '), sample(language='xx'),
                     sample(mode='unsafe'), sample(sources=[['topic', '../x', 'Label']]),
                     sample(steps=['x'] * 500), sample(answer='x' * 50000), {}):
            with self.assertRaises(store.StoreError) as raised:
                store.append(None, turn)
            self.assertEqual(str(raised.exception), '')
        self.assertFalse(self.path.exists())

    def test_storage_path_and_crypto_fail_closed(self):
        with patch.dict(os.environ, LOCALAPPDATA='relative'):
            with self.assertRaises(store.StoreError):
                store.append(None, sample())
        with patch.object(store, '_crypt', side_effect=OSError('private failure')):
            with self.assertRaises(store.StoreError) as raised:
                store.append(None, sample())
            self.assertEqual(str(raised.exception), '')
        self.assertEqual(store.list_chats(), [])

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI required')
    def test_history_updated_order_and_deletion(self):
        self.assertEqual(store.list_chats(), [])
        first = store.append(None, sample())
        second = store.append(None, sample(question='  Other\n chat  ', language='en', mode='lexical'))
        self.assertEqual([row[:2] for row in store.list_chats()],
                         [(second, 'Other chat'), (first, sample()['question'])])
        follow = sample(question='И что потом?', sources=[], steps=[], mode='fallback')
        self.assertEqual(store.append(first, follow), first)
        recent = store.list_chats()[0]
        self.assertEqual(recent[:2], (first, sample()['question']))
        self.assertIsNotNone(datetime.fromisoformat(recent[2]).tzinfo)
        self.assertEqual(store.load(first), [sample(), follow])
        store.delete(first)
        self.assertEqual([row[0] for row in store.list_chats()], [second])
        with self.assertRaises(store.StoreError):
            store.load(first)
        with self.assertRaises(store.StoreError):
            store.append(first, sample())
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM turns').fetchone(), (1,))

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI required')
    def test_dpapi_encrypts_titles_and_turns_and_detects_tampering(self):
        chat_id = store.append(None, sample())
        self.assertEqual(store.load(chat_id), [sample()])
        for file in self.path.parent.iterdir():
            data = file.read_bytes()
            for value in (sample()['question'], sample()['answer'], sample()['sources'][0][2]):
                self.assertNotIn(value.encode('utf-8'), data)
                self.assertNotIn(value.encode('utf-16le'), data)
        with closing(sqlite3.connect(self.path)) as db, db:
            blob = db.execute('SELECT payload FROM turns').fetchone()[0]
            self.assertIsInstance(blob, bytes)
            with self.assertRaises(store.StoreError):
                store._crypt(blob, 'turn:' + uuid4().hex, decrypt=True)
            db.execute('UPDATE turns SET payload=?', (blob[:20],))
        with self.assertRaises(store.StoreError):
            store.load(chat_id)

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI required')
    def test_independent_appends_are_atomic(self):
        first = store.append(None, sample())
        turns = [sample(question='Turn ' + str(index)) for index in range(4)]
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda turn: store.append(first, turn), turns))
        self.assertEqual(result, [first] * 4)
        self.assertCountEqual(store.load(first), [sample(), *turns])
