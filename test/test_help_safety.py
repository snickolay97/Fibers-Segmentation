"""Protect the answer boundary without touching real chats, credentials or projects."""

import json
import os
from queue import SimpleQueue
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop import help_openai, help_chat_store
from src.desktop.help_ai_text import label
from src.desktop.help_center import HelpCenter
from src.desktop.help_safety import review_answer
from src.desktop.help_session import Exchange, worker
from src.desktop.help_targets import catalog
from src.desktop.qt import QtWidgets


class SafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_switching_classifiers_cannot_recommend_relabeling(self):
        for lang, question, suggestion in [
            ('ru', 'Как обучить только лес?', 'У остальных объектов **снимите класс** и сохраните.'),
            ('ru', 'Сменил классификатор', 'Выберите «Дополнительные действия → Без класса».'),
            ('en', 'Switch to a decision tree', 'Clear all manual labels and train.'),
            ('he', 'איך מחליפים מסווג?', 'מחקו את התוויות ובחרו מודל.'),
        ]:
            with self.subTest(lang=lang, advice=suggestion):
                reply, steps = review_answer(question, suggestion, ('objects_classes',), lang, catalog(lang))
                self.assertEqual(reply, label('protect_labels', lang))
                self.assertFalse(steps)

    def test_unrequested_data_loss(self):
        for lang, advice in [('en', 'To fix this, delete the project folder.'),
                             ('ru', 'Сначала удалите исходные файлы.'),
                             ('he', 'מחקו את הפרויקט.')]:
            self.assertEqual(review_answer('?', advice, ('data_page',), lang, catalog(lang)),
                             (label('protect_data', lang), ()))

    def test_allow_safe_guidance(self):
        for q, answer in [
            ('Проверить лес', 'Не снимайте метки. Снимите галочку с дерева в «Классах объектов».'),
            ('Как убрать версию и вернуть?', '«Удалить набор» → «В корзину».'),
            ('Как разметить данные для обучения?', 'Назначьте метку каждому проверенному объекту.'),
            ('How do I choose the classifier?', 'Do not delete labels. Check the split.'),
            ('How do I reset image settings?', 'Reset the settings. Your images remain unchanged.'),
            ('איך מחליפים מסווג?', 'אל תמחקו את התוויות. בדקו שוב את החלוקה.'),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(review_answer(q, answer, (), 'en', catalog('en')), (answer, ()))

    def test_avoid_expanding_the_scope_of_a_removal(self):
        for q, answer in [
            ('Delete a dataset', 'Delete the project folder.'),
            ('Где найти обучение?', 'Для начала снимите все метки.'),
            ('Убрать версию в корзину', 'Удалить набор → В корзину. Затем удалите файлы проекта.'),
        ]:
            self.assertEqual(review_answer(q, answer, ('dataset',), 'ru', catalog('ru')),
                             (label('protect_data', 'ru'), ()))

    def test_missing_dialog_prerequisites_are_explicit_and_idempotent(self):
        for lang, text, expected in [
            ('ru', 'Данные и дообучение SAM… → Проверить готовность', 'sam_path_note'),
            ('en', 'SAM data and fine-tuning… → Check readiness', 'sam_path_note'),
            ('he', 'נתונים וכוונון SAM… ← בדיקת מוכנות', 'sam_path_note'),
            ('ru', 'Ctrl+S → Просмотр снимка для дообучения', 'snapshot_note'),
            ('en', 'Ctrl+S, then View training snapshot…', 'snapshot_note'),
            ('he', 'Ctrl+S ← צפייה בתמונת מצב לכוונון', 'snapshot_note'),
        ]:
            reply, steps = review_answer('?', text, (), lang, catalog(lang))
            self.assertIn(label(expected, lang), reply)
            self.assertEqual(review_answer('?', reply, steps, lang, catalog(lang)), (reply, ()))
        complete = 'SAM data and fine-tuning → Train segmentation model → Check readiness'
        self.assertEqual(review_answer('?', complete, (), 'en', catalog('en')), (complete, ()))

    def test_filtered_before_worker_returns(self):
        ex = Exchange('Train a random forest', 'en', ('topic', 'model_evaluation'), catalog('en'), (), False)
        q = SimpleQueue()
        with patch.object(help_openai, 'ask', return_value=json.dumps({
                'answer': 'Remove all the labels [1]', 'targets': ['objects_classes', 'model_train']})):
            worker(ex, q)
        self.assertEqual(q.get_nowait()[0], 'generating')
        kind, response = q.get_nowait()
        self.assertEqual(kind, 'answer')
        self.assertEqual(response[:2], (label('protect_labels', 'en'), ()))

    def test_old_chat_is_screened_before_display_and_context(self):
        from src.desktop.help_assistant import Assistant
        from src.desktop import help_credentials

        chat_id = 'a' * 32
        saved = dict(language='ru', mode='hybrid', question='Обучить лес',
                     answer='Снимите все ручные метки.', steps=['objects_classes'], sources=[])
        center = HelpCenter(language='ru')
        self.addCleanup(center.close)
        with (patch.object(help_credentials, 'read_key', return_value=None),
              patch.object(help_openai, 'spent', return_value=0),
              patch.object(help_chat_store, 'list_chats', return_value=[]),
              patch.object(help_chat_store, 'load', return_value=[dict(saved)]),
              patch.object(help_chat_store, 'append') as append):
            d = Assistant(center)
            self.addCleanup(d.close)
            item = QtWidgets.QListWidgetItem('old')
            from src.desktop.qt import QtCore
            item.setData(QtCore.Qt.ItemDataRole.UserRole, chat_id)
            d.choose_chat(item)
            self.assertEqual(d.turns[0]['steps'], [])
            self.assertEqual(d.history, [(saved['question'], label('protect_labels', 'ru'))])
            self.assertNotIn(saved['answer'], d.answer.toPlainText())
            append.assert_not_called()
