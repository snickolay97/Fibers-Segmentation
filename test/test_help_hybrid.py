"""Offline tests for hybrid manual retrieval. No project, credentials or network."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from src.desktop import help_hybrid as hybrid


def _entry(key, paragraph):
    return (('topic', key, key.upper()), paragraph)


def _vector(text):
    # A synthetic synonym with no matching keywords in the question.
    if 'Brightness' in text or 'dim' in text:
        return [1, 0]
    if 'Contrast' in text:
        return [0.8, 0.6]
    return [0, 1]


class HybridTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / 'SoLoData' / 'AIHelp' / 'manual.sqlite3'
        for change in (patch.dict(os.environ, LOCALAPPDATA=directory.name),
                       patch.object(hybrid, 'CONFIG', dict(hybrid.CONFIG, embedding_dimensions=2))):
            change.start()
            self.addCleanup(change.stop)
        self.embed = Mock(side_effect=lambda values: [_vector(v) for v in values])
        self.records = [_entry('dark', 'Dark border'),
                        _entry('gamma', 'Contrast'),
                        _entry('levels', 'Brightness')]

    def rank(self, question='dim test', records=None, language='en', count=2):
        return hybrid.rerank(question, language, self.records if records is None else records,
                             self.embed, count)

    def test_cosine_ranking_and_keyword_fusion(self):
        self.assertEqual(self.rank(count=0), self.records[::-1])
        # Lexical #2 + semantic #2 can overtake a keyword-only match.
        self.assertEqual(self.rank()[0], self.records[1])
        self.assertEqual(self.rank(count=1)[0], self.records[0])
        self.assertEqual(self.rank(count=1)[1], self.records[2])

    def test_hybrid_can_surface_paragraphs_without_any_shared_words(self):
        lexical = [_entry(str(i), f'Graph marker {i}') for i in range(50)]
        ranked = self.rank(records=lexical + [self.records[-1]], count=len(lexical))
        self.assertIn(self.records[-1], ranked[:8])
        self.assertIn(lexical[0], ranked[:8])

    def test_no_private_data_saved_and_order_independent_cache(self):
        self.rank('Private question 123')
        self.assertEqual(len(self.embed.call_args.args[0]), 4)
        self.rank('Private question 456', records=self.records[::-1])
        self.embed.assert_called_with(['Private question 456'])
        with sqlite3.connect(self.db_path) as db:
            self.addCleanup(db.close)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM embeddings').fetchone()[0], 3)
        data = self.db_path.read_bytes()
        for term in (b'Private question', b'Brightness', b'Contrast'):
            self.assertNotIn(term, data)

    def test_refresh_only_new_content_and_invalid_cache_rows(self):
        self.rank()
        with sqlite3.connect(self.db_path) as db:
            self.addCleanup(db.close)
            db.execute('UPDATE embeddings SET vector=zeroblob(8) WHERE rowid=1')
        self.rank()
        self.assertEqual(len(self.embed.call_args.args[0]), 2)
        self.rank(records=[*self.records, _entry('new', 'New article')])
        self.embed.assert_called_with(['dim test', 'NEW\nNew article'])
        self.rank(language='he')
        self.assertEqual(len(self.embed.call_args.args[0]), 4)
        with patch.dict(hybrid.CONFIG, embedding_model='test-other-model'):
            self.rank()
            self.assertEqual(len(self.embed.call_args.args[0]), 4)

    def test_identical_paragraphs_use_the_best_lexical_link(self):
        duplicate = _entry('different', 'Brightness')
        self.assertEqual(self.rank(records=[duplicate, *self.records], count=1)[0], duplicate)
        self.assertEqual(len(self.embed.call_args.args[0]), 4)
        self.assertEqual(self.rank(records=[*self.records, duplicate], count=0)[0], self.records[-1])
        self.embed.assert_called_with(['dim test'])

    def test_bounded_batches_resume_after_failure_and_ignore_query_order(self):
        records = [_entry(str(i), f'{i} ' + 'ש' * 4_000) for i in range(30)]
        completed = []

        def fail_after_one(values):
            if completed:
                raise TimeoutError
            completed.extend(values[1:])
            return [_vector(value) for value in values]

        self.embed.side_effect = fail_after_one
        with self.assertRaises(TimeoutError):
            self.rank(records=records, count=0)
        self.embed = Mock(side_effect=lambda values: [_vector(v) for v in values])
        self.rank(records=records[::-1], count=0)
        for call in self.embed.call_args_list:
            values = call.args[0]
            self.assertTrue(set(completed).isdisjoint(values))
            self.assertLessEqual(sum(len(v.encode()) for v in values), 90_000)
            self.assertTrue(all(0 < len(v.encode()) <= 7000 for v in values))
        self.rank(records=records)
        self.embed.assert_called_with(['dim test'])

    def test_reject_malformed_embeddings_without_persisting_them(self):
        for bad in ([[1, 0]], [[0, 0]] * 4, [[float('nan'), 1]] * 4,
                    [[1]] * 4, [[{}, 0]] * 4, [['1', '0']] * 4):
            self.embed = Mock(return_value=bad)
            with self.assertRaises(ValueError):
                self.rank()
        with sqlite3.connect(self.db_path) as db:
            self.addCleanup(db.close)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM embeddings').fetchone()[0], 0)

    def test_synchronized_workers_can_index_concurrently(self):
        gate = threading.Barrier(2, timeout=5)

        def embed(values):
            gate.wait()
            return [_vector(v) for v in values]

        records = [_entry(str(i), str(i)) for i in range(99)]
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(hybrid.rerank, 'dim', 'ru', records, embed, 3) for _ in range(2)]
            self.assertEqual(futures[0].result(), futures[1].result())
        self.rank(records=records, language='ru')
        self.embed.assert_called_with(['dim test'])

    def test_no_lookup_if_no_content_or_cache_path(self):
        self.assertEqual(self.rank(records=[]), [])
        with patch.dict(os.environ, LOCALAPPDATA='relative'):
            with self.assertRaises(OSError):
                self.rank()
        self.embed.assert_not_called()
