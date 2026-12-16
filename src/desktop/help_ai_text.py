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
        'OpenAI receives the question, app version, manual excerpts, up to three recent text exchanges and any attached picture. Omit private data. Check answers against Help.',
        'В OpenAI уйдут вопрос, версия, выдержки из справки, до трёх последних пар вопросов и ответов и прикреплённый снимок. Исключите личные данные. Сверяйте ответы со справкой.',
        'אל OpenAI יישלחו השאלה, הגרסה, קטעי עזרה, עד שלושה זוגות של שאלות ותשובות ותמונה שצורפה. הימנעו מפרטים אישיים. אמתו תשובות מול העזרה.'),
    'search_help': (
        'Hybrid search combines words and meaning. Send uses paid OpenAI Embeddings for your question and any manual passages missing from the local index. The first run in each language can take longer. Enable Embeddings → Request, Responses → Write and List models → Read. Turn off hybrid search for local keyword retrieval. Preview is offline and shows the keyword version. Final sources can differ.',
        'Гибридный поиск учитывает слова и смысл. При отправке оплачиваются запросы OpenAI Embeddings для вопроса и ещё не проиндексированных фрагментов справки. Первый запуск на каждом языке может занять больше времени. Права ключа — Embeddings → Request, Responses → Write и List models → Read. Отключите гибридный режим для локального поиска по словам. Предпросмотр работает без сети и показывает вариант по словам. Итоговые источники могут отличаться.',
        'חיפוש משולב מתחשב במילים ובמשמעות. השליחה משתמשת בשירות OpenAI Embeddings בתשלום לשאלה ולקטעי עזרה שעדיין לא נוספו לאינדקס. בפעם הראשונה בכל שפה ייתכן עיכוב. אפשרו Embeddings → Request, Responses → Write וכן List models → Read. כבו את החיפוש המשולב לחיפוש מקומי במילים. התצוגה המקדימה מקומית והמקורות הסופיים עשויים להשתנות.'),
    'picture_help': (
        'Attach window shows the main window for review. Check for sample names, paths and images before attaching. Send shares that one picture once. The picture and that exchange are excluded from follow-up context. New chat clears local conversation memory. Closing the assistant also clears it. A request in progress may still be billed.',
        'Кнопка «Прикрепить окно» показывает главное окно для проверки. Проверьте имена образцов, пути и изображения. При отправке снимок уйдёт один раз. Этот вопрос, снимок и ответ исключаются из контекста следующих запросов. «Новый чат» и закрытие помощника очищают память беседы. Запрос в работе может быть оплачен.',
        'צירוף חלון מציג את החלון הראשי לבדיקה. בדקו שמות דגימות, נתיבים ותמונות. התמונה תישלח פעם אחת. השאלה, התמונה והתשובה לא ישמשו כהקשר בהמשך. שיחה חדשה או סגירת העוזר מנקות את זיכרון השיחה. בקשה שכבר נשלחה עשויה להיות מחויבת.'),
    'tour_help': (
        'Choose the answer steps or a built-in guide. Pictures draws numbered pointers locally. Show in app highlights controls one at a time. Both may navigate between pages. You press the actual buttons. If a control is missing, open the relevant project, page or docked panel. Built-in guides work without a key.',
        'Выберите шаги из ответа или готовую инструкцию. «Снимки с указателями» рисуют номера на локальных снимках. «Показать в программе» по очереди подсвечивает элементы. Оба режима могут переключать страницы. Кнопки нажимаете вы. Если элемент недоступен, откройте нужный проект, страницу или закрепите панель. Готовые инструкции работают без ключа.',
        'בחרו שלבים מהתשובה או מדריך מובנה. תמונות עם סימונים מציגות מספרים על תמונות מקומיות. הצגה בתוכנה מדגישה פקד אחד בכל פעם. בשני המצבים ייתכן מעבר בין דפים. אתם לוחצים על הכפתורים. אם הפקד חסר, פתחו פרויקט, דף או עגנו את הלוח. מדריכים מובנים זמינים ללא מפתח.'),
    'example': (
        'Try “How do Native and Model tiles differ?” Check access reads model metadata only. A network failure can leave the full estimate reserved until next month. Check actual charges in OpenAI Usage.',
        'Пример вопроса — «Чем отличаются тайлы Native и Model?» Проверка доступа читает только сведения о модели. При сбое связи максимальная оценка может остаться в резерве до конца месяца. Фактические расходы смотрите в OpenAI Usage.',
        'לדוגמה, ״מה ההבדל בין אריחי Native ו־Model?״ בדיקת הגישה קוראת רק פרטי מודל. כשל ברשת עלול להשאיר את מלוא האומדן שמור עד סוף החודש. בדקו חיובים בפועל ב־OpenAI Usage.'),
    'save': ('Save key', 'Сохранить ключ', 'שמירת מפתח'),
    'settings': ('Key and budget', 'Ключ и бюджет', 'מפתח ותקציב'),
    'clear': ('New chat', 'Новый чат', 'שיחה חדשה'),
    'attach': ('Attach window', 'Прикрепить окно', 'צירוף חלון'),
    'detach': ('Remove picture', 'Убрать снимок', 'הסרת תמונה'),
    'consent': ('Attach to next question', 'Прикрепить к следующему вопросу', 'צירוף לשאלה הבאה'),
    'cancel': ('Cancel', 'Отмена', 'ביטול'),
    'review': (
        'Check for private data. This exact picture will go to OpenAI only when you press Send.',
        'Проверьте, нет ли на снимке частных данных. Именно этот снимок уйдёт в OpenAI только после нажатия «Отправить».',
        'בדקו שאין מידע פרטי. תמונה זו תועבר ל־OpenAI רק בלחיצה על שליחה.'),
    'capture_error': ('Cannot capture this window safely.', 'Не удалось безопасно получить снимок окна.', 'לא ניתן לצלם חלון זה בבטחה.'),
    'manual_error': ('Check the assistant installation.', 'Проверьте установку помощника.', 'בדקו את התקנת העוזר.'),
    'hybrid': ('Hybrid search · paid embeddings', 'Гибридный поиск · платные эмбеддинги', 'חיפוש משולב · וקטורים בתשלום'),
    'indexing': ('Finding relevant passages…', 'Подбираю фрагменты справки…', 'איתור קטעי עזרה…'),
    'fallback': ('Embeddings unavailable. Used keyword search.', 'Эмбеддинги недоступны. Использован поиск по словам.', 'חיפוש לפי משמעות אינו זמין. נעשה חיפוש מילולי.'),
    'offline_preview': ('Offline preview · Hybrid search can change the excerpts.', 'Предпросмотр без сети · Гибридный поиск может изменить подборку статей.', 'תצוגה מקדימה מקומית · חיפוש משולב עשוי לשנות את הקטעים.'),
    'attached': ('One window picture attached', 'Прикреплён снимок окна', 'צורפה תמונת חלון'),
    'text_only': ('Text preview · One PNG is also attached.', 'Предпросмотр текста · К запросу также прикреплён снимок PNG.', 'תצוגת טקסט · צורפה גם תמונת PNG.'),
    'changed': ('The saved key changed. Chat cleared. Verify the key.', 'Сохранённый ключ изменился. Чат очищен. Проверьте ключ.', 'המפתח השמור השתנה. השיחה נמחקה. בדקו את המפתח.'),
    'live': ('Show in app', 'Показать в программе', 'הצגה בתוכנה'),
    'pictures': ('Pictures', 'Снимки с указателями', 'תמונות עם סימונים'),
    'from_answer': ('Steps from answer', 'Шаги из ответа', 'שלבים מהתשובה'),
    'import_guide': ('Add images', 'Добавление снимков', 'הוספת תמונות'),
    'size_guide': ('Choose tile size', 'Размер тайла', 'גודל אריח'),
    'gamma_guide': ('Check gamma', 'Проверка гаммы', 'בדיקת גאמה'),
    'tiles_guide': ('Compare tile views', 'Сравнение видов тайла', 'השוואת תצוגות אריח'),
    'sam_guide': ('Find SAM', 'Где находится SAM', 'איתור SAM'),
    'table_guide': ('Export results', 'Экспорт результатов', 'ייצוא תוצאות'),
    'model_guide': ('Review the data split', 'Проверка разбивки данных', 'בדיקת חלוקת נתונים'),
    'solo_guide': ('Find a SoLoImage tool', 'Поиск инструмента SoLoImage', 'חיפוש כלי של SoLoImage'),
    'history': ('Recent exchanges', 'Последние вопросы и ответы', 'שאלות ותשובות אחרונות'),
    'guides': ('Step-by-step guides', 'Пошаговые инструкции', 'מדריכים שלב אחר שלב'),
    'cancelled': ('Request cancelled', 'Запрос отменён', 'הבקשה בוטלה'),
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
               paragraphs=tuple(_LABELS[k][0] for k in (
                   'setup', 'billing', 'privacy', 'search_help', 'picture_help', 'tour_help', 'example')))
