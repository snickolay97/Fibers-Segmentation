"""Assistant translations and searchable manual article."""

from .i18n import register_translations, tr

_LABELS = {
    'title': ('Ask AI', 'Спросить ИИ', 'שאלת AI'),
    'manual': ('AI help and OpenAI API key', 'Умная справка и ключ API OpenAI', 'עזרת AI ומפתח API של OpenAI'),
    'setup': (
        'Open a topic or parameter with F1, choose Ask AI and save your dedicated OpenAI project key in Windows Credential Manager. Use Remove key to disconnect. Ordinary Help always works offline.',
        'Откройте статью или параметр через F1, нажмите «Спросить ИИ» и сохраните свой отдельный ключ проекта OpenAI в диспетчере учётных данных Windows. Для отключения нажмите «Удалить ключ». Обычная справка доступна без интернета.',
        'פתחו נושא או פרמטר עם F1, בחרו בשאלת AI ושמרו מפתח פרויקט ייעודי משלכם במנהל האישורים של Windows. לניתוק בחרו בהסרת המפתח. העזרה הרגילה זמינה גם ללא חיבור.'),
    'billing': (
        'In OpenAI → API keys, edit this key and set Monthly spend limit → Set hard limit to $20. Enforcement can lag. SoLoData stops at $18 estimated per Windows user per PC per UTC month including pending requests. Other charges are not visible.',
        'В OpenAI → API keys откройте ключ и задайте Monthly spend limit → Set hard limit = $20. Блокировка может запаздывать. SoLoData останавливается у $18 по оценке за месяц UTC на этом ПК для пользователя Windows, включая резерв на запросы. Расходы вне приложения не видны.',
        'ב־OpenAI ← API keys ערכו את המפתח והגדירו Monthly spend limit ← Set hard limit בסך $20. תיתכן השהיה באכיפה. האפליקציה נעצרת באומדן של $18 לחודש UTC למשתמש Windows במחשב זה, כולל בקשות בהמתנה. חיובים אחרים אינם גלויים.'),
    'privacy': (
        'Send shares your question, app version and manual excerpts with OpenAI. No project files or current values are attached. Omit private data. Each question stands alone. Verify answers against the linked articles.',
        'По кнопке «Отправить» OpenAI получит вопрос, версию и выдержки из справки. Файлы проекта и текущие значения не прикладываются. Не вводите личные данные. Каждый вопрос независим. Сверяйте ответы со статьями по ссылкам.',
        'שליחה מעבירה ל־OpenAI את השאלה, גרסת היישום וקטעי עזרה. קבצי הפרויקט והערכים הנוכחיים אינם מצורפים. הימנעו מפרטים אישיים. כל שאלה עצמאית. בדקו את התשובות מול המאמרים המקושרים.'),
    'example': (
        'Try “How do Native and Model tiles differ?” Preview shows the request body. Check access reads model metadata only. A network failure can leave the full estimate reserved until next month. Check actual charges in OpenAI Usage.',
        'Пример вопроса — «Чем отличаются тайлы Native и Model?» Предпросмотр показывает тело запроса. Проверка доступа читает только сведения о модели. При сбое связи максимальная оценка может остаться в резерве до конца месяца. Фактические расходы смотрите в OpenAI Usage.',
        'לדוגמה, ״מה ההבדל בין אריחי Native ו־Model?״ בתצוגה מקדימה מופיע גוף הבקשה. בדיקת הגישה קוראת רק פרטי מודל. כשל ברשת עלול להשאיר את מלוא האומדן שמור עד סוף החודש. בדקו חיובים בפועל ב־OpenAI Usage.'),
    'save': ('Save key', 'Сохранить ключ', 'שמירת מפתח'),
    'remove': ('Remove key', 'Удалить ключ', 'הסרת מפתח'),
    'test': ('Check access', 'Проверить доступ', 'בדיקת גישה'),
    'preview': ('Preview request', 'Предпросмотр запроса', 'תצוגה מקדימה של הבקשה'),
    'send': ('Send', 'Отправить', 'שליחה'),
    'prompt': ('Ask about SoLoData…', 'Задайте вопрос о SoLoData…', 'שאלה על SoLoData…'),
    'key': ('Personal OpenAI API key', 'Личный ключ API OpenAI', 'מפתח API אישי של OpenAI'),
    'saved': ('Key saved in Windows', 'Ключ сохранён в Windows', 'המפתח שמור ב־Windows'),
    'missing': ('No key saved', 'Ключ не сохранён', 'לא נשמר מפתח'),
    'busy': ('Waiting for OpenAI…', 'Ожидание ответа OpenAI…', 'בהמתנה ל־OpenAI…'),
    'ok': ('Model metadata accessible. No question sent.', 'Сведения о модели доступны. Вопрос не отправлялся.', 'פרטי המודל זמינים. לא נשלחה שאלה.'),
    'usage': ('{month} UTC · Estimated and reserved ${amount} / $20', '{month} UTC · Оценка с резервом ${amount} из $20', '{month} UTC · אומדן כולל שריון ${amount} מתוך $20'),
    'context': ('Open in Help', 'Открыто в справке', 'פתוח בעזרה'),
    'warning': ('Budget warning · ${threshold} reached', 'Расходы достигли порога ${threshold}', 'אזהרת תקציב · הגעתם לסף של ${threshold}'),
    'sources': ('Manual excerpts', 'Выдержки из руководства', 'קטעים מהמדריך'),
    'vault': ('Windows Credential Manager unavailable.', 'Диспетчер учётных данных Windows недоступен.', 'מנהל האישורים של Windows אינו זמין.'),
    'format': ('Enter a valid project key.', 'Введите корректный ключ проекта.', 'הזינו מפתח פרויקט תקין.'),
    'ledger': ('Local usage unavailable. Sending blocked.', 'Локальный учёт недоступен. Отправка заблокирована.', 'נתוני שימוש מקומיים אינם זמינים. השליחה חסומה.'),
    'limit': ('Insufficient monthly budget for another request.', 'В месячном бюджете не хватает средств на новый запрос.', 'אין די תקציב חודשי לבקשה נוספת.'),
    'large': ('Check question length.', 'Проверьте длину вопроса.', 'בדקו את אורך השאלה.'),
    'secret': ('Remove the API key from your question.', 'Уберите ключ API из вопроса.', 'הסירו את מפתח ה־API מהשאלה.'),
    'no_source': ('Open a related article first.', 'Сначала откройте подходящую статью.', 'פתחו תחילה מאמר מתאים.'),
    'network': ('No confirmed response. Check your connection.', 'Ответ не подтверждён. Проверьте подключение.', 'אין תשובה מאושרת. בדקו את החיבור.'),
    'denied': ('Check the key and model permissions.', 'Проверьте ключ и права доступа к модели.', 'בדקו את המפתח ואת הרשאות המודל.'),
    'quota': ('OpenAI limit reached. Check billing and request rate.', 'Лимит OpenAI. Проверьте баланс, бюджет и частоту запросов.', 'הגעתם למגבלת OpenAI. בדקו חיוב וקצב בקשות.'),
    'rejected': ('Request rejected by OpenAI.', 'OpenAI отклонил запрос.', 'הבקשה נדחתה על ידי OpenAI.'),
    'incomplete': ('Incomplete answer. Narrow the question.', 'Ответ неполный. Задайте более узкий вопрос.', 'תשובה חלקית. צמצמו את השאלה.'),
    'invalid': ('Could not read the answer.', 'Не удалось прочитать ответ.', 'לא ניתן לקרוא את התשובה.'),
}
register_translations({en: ru for en, ru, he in _LABELS.values()},
                      hebrew={en: he for en, ru, he in _LABELS.values()})


def label(name, language, **values):
    return tr(_LABELS[name][0], language=language, **values)


ARTICLE = dict(title=_LABELS['manual'][0], parameters=(),
               paragraphs=tuple(_LABELS[k][0] for k in ('setup', 'billing', 'privacy', 'example')))
