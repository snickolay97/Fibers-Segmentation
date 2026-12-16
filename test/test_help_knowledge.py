"""Check the packaged workflow notes independently of any account or project."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_knowledge as notes
from src.desktop.help_center import TOPICS
from src.desktop.help_retrieval import _rank, _records


class WorkflowKnowledgeTests(unittest.TestCase):
    def test_articles_are_complete_localized_and_link_to_real_topics(self):
        expected = set(notes._TOPICS)
        self.assertEqual({p.stem for p in notes._ROOT.glob('*.md')}, expected)
        self.assertTrue(expected <= set(TOPICS))
        languages = {'en': r'[A-Za-z]', 'ru': r'[А-Яа-я]', 'he': r'[\u0590-\u05ff]'}
        for lang, script in languages.items():
            articles = notes.records(lang)
            self.assertEqual([row[1] for row in articles], list(notes._TOPICS))
            self.assertTrue(set(articles) <= set(_records(lang)))
            for kind, key, title, paragraph in articles:
                with self.subTest(language=lang, key=key):
                    self.assertEqual(kind, 'topic')
                    self.assertRegex(title, script)
                    self.assertRegex(paragraph, script)
                    self.assertLessEqual(len(paragraph), 2600)
                    self.assertNotRegex(title + paragraph,
                                        r'(?i)(?:[a-z]:[\\/]|/users/|/home/|https?://|sk-[\w-]{12,}|@)')

    def test_case_notes_are_searchable_in_each_language(self):
        for language, topic in [('en', 'training_annotations'), ('ru', 'sources'), ('he', 'fiber_analysis')]:
            _, _, title, case = next(row for row in notes.records(language) if row[1] == topic)
            results = list(_rank(title, language, ('topic', 'getting_started')))
            self.assertIn(case, [text for _, text in results[:4]])

    def test_partial_or_unlisted_documents_do_not_enter_the_prompt(self):
        notes.records.cache_clear()
        self.addCleanup(notes.records.cache_clear)
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            valid = (notes._ROOT / 'recovery.md').read_text(encoding='utf-8')
            (base / 'recovery.md').write_text(valid, encoding='utf-8')
            (base / 'extra.md').write_text(valid.replace('recovery', 'extra'), encoding='utf-8')
            (base / 'sources.md').write_text(valid.replace('recovery', 'sources').split('## he')[0],
                                              encoding='utf-8')
            (base / 'preparation.md').write_bytes(b'\xff')
            with patch.object(notes, '_ROOT', base):
                self.assertEqual([row[1] for row in notes.records('en')], ['recovery'])
                self.assertIn('getting_started', [row[1] for row in _records('en')])
