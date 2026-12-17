"""Check the actual evidence passed to the assistant without network or credentials."""

import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_retrieval as retrieval


class RankingTests(unittest.TestCase):
    current = ('topic', 'getting_started')

    def test_adjacent_inflected_words_beat_scattered_matches(self):
        records = [
            ('topic', 'other', 'Preview', 'Гистограмма яркости. Выбор оригинала.'),
            ('topic', 'layers', 'Layers', 'Откройте гистограмму оригинала.'),
            ('topic', 'another', 'Options', 'Параметры просмотра.'),
        ]
        with patch.object(retrieval, '_records', return_value=records):
            first = next(retrieval._rank('Гистограмма оригинала', 'ru', None))
        self.assertEqual(first[0][1], 'layers')

    def test_specific_article_gets_credit_for_a_shared_paragraph(self):
        shared = 'Use the measurement chart for all objects.'
        records = [
            ('topic', 'getting_started', 'Introduction', shared),
            ('topic', 'getting_started', 'Introduction', 'Start a project.'),
            ('topic', 'results', 'Results', shared),
        ]
        with patch.object(retrieval, '_records', return_value=records):
            body, sources = retrieval.prepare('Measurement chart', 'en', self.current)
        self.assertEqual([src[1] for src in sources], ['getting_started', 'results'])
        self.assertEqual(json.loads(body)['input'].count(shared), 1)

    def test_paraphrases_retrieve_the_action_and_its_consequence(self):
        cases = [
            ('Если объединить две маски с разрывом, что будет с классом объекта?',
             'merge_objects', ('без перемычки', 'новый ID', 'без класса')),
            ('Измерения есть, но программа пропустила объект. Как обвести его вручную и разметить?',
             'manual_object', ('Обвести новый объект', 'Сохранить объект и разметить')),
            ('Где рисовать черновую маску по точкам, а не через SAM?',
             'mask_start', ('Нарисовать контур', 'Применить контур', 'Ctrl+S')),
            ('Сменил алгоритм обучения с дерева на случайный лес. Как проверить план?',
             'models_workspace', ('Проверить разбиение 80/20', 'Обучить и оценить')),
            ('Покажи графики результатов для измеренных объектов без класса',
             'results', ('Графики', 'все измеренные объекты')),
            ('Как выгрузить ZIP для обучения по признакам?',
             'export', ('Сохранить набор для ML', 'X.csv', 'y.csv')),
        ]
        for question, key, facts in cases:
            with self.subTest(key=key):
                body, sources = retrieval.prepare(question, 'ru', self.current)
                self.assertLessEqual(len(body), retrieval.CONFIG['input_bytes'])
                self.assertLessEqual(len(sources), 8)
                excerpts = json.loads(body)['input'].split('\nManual:\n')[1].split('\n\n')
                self.assertTrue(any(f'({key})' in excerpt and all(f in excerpt for f in facts)
                                    for excerpt in excerpts[:4]), [src[1] for src in sources])
