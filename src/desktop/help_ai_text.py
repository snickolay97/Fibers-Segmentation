"""Assistant translations and searchable manual article."""

from src.default_settings import AI_HELP_DEFAULTS
from .i18n import register_translations, tr

_MODEL = AI_HELP_DEFAULTS['model_label']

_LABELS = {
    'title': ('Ask AI', 'Спросить ИИ', 'שאלת AI'),
    'manual': ('AI help and OpenAI API key', 'Умная справка и ключ API OpenAI', 'עזרת AI ומפתח API של OpenAI'),
    'setup': (
        'Open a topic or parameter with F1, choose Ask AI and save your dedicated OpenAI project key in Windows Credential Manager. Use Remove key to disconnect. Ordinary Help always works offline.',
        'Откройте статью или параметр через F1, нажмите «Спросить ИИ» и сохраните свой отдельный ключ проекта OpenAI в диспетчере учётных данных Windows. Для отключения нажмите «Удалить ключ». Обычная справка доступна без интернета.',
        'פתחו נושא או פרמטר עם F1, בחרו בשאלת AI ושמרו מפתח פרויקט ייעודי משלכם במנהל האישורים של Windows. לניתוק בחרו בהסרת המפתח. העזרה הרגילה זמינה גם ללא חיבור.'),
    'model_help': (
        f'{_MODEL} answers questions using the manual. Changing the model preserves your chats and monthly spending estimate. The estimate accounts for cache reads and writes reported by OpenAI.',
        f'{_MODEL} отвечает на вопросы по руководству. При смене модели чаты и месячный расход сохраняются. Оценка учитывает чтение и запись кеша по данным OpenAI.',
        f'{_MODEL} עונה על שאלות בעזרת המדריך. החלפת מודל שומרת על השיחות ועל אומדן ההוצאות החודשי. האומדן כולל קריאות וכתיבות במטמון לפי דיווח OpenAI.'),
    'billing': (
        'In OpenAI → API keys, edit this key and set Monthly spend limit → Set hard limit to $20. Enforcement can lag. SoLoData stops at $18 estimated per Windows user per PC per UTC month including pending requests. Other charges are not visible.',
        'В OpenAI → API keys откройте ключ и задайте Monthly spend limit → Set hard limit = $20. Блокировка может запаздывать. SoLoData останавливается у $18 по оценке за месяц UTC на этом ПК для пользователя Windows, включая резерв на запросы. Расходы вне приложения не видны.',
        'ב־OpenAI ← API keys ערכו את המפתח והגדירו Monthly spend limit ← Set hard limit בסך $20. תיתכן השהיה באכיפה. האפליקציה נעצרת באומדן של $18 לחודש UTC למשתמש Windows במחשב זה, כולל בקשות בהמתנה. חיובים אחרים אינם גלויים.'),
    'privacy': (
        'OpenAI receives your question, app version, UI catalog, manual excerpts, up to three recent text exchanges from this chat and any attached picture. Omit private data. Check answers against Help.',
        'В OpenAI уйдут вопрос, версия приложения, список элементов интерфейса, выдержки из справки, до трёх последних пар текстовых вопросов и ответов этого чата и прикреплённый снимок. Исключите личные данные. Сверяйте ответы со справкой.',
        'אל OpenAI יישלחו השאלה, גרסת היישום, רשימת הפקדים, קטעי עזרה, עד שלושה זוגות אחרונים של שאלות ותשובות טקסט מהשיחה הנוכחית ותמונה אם צורפה. הימנעו מפרטים אישיים. אמתו תשובות מול העזרה.'),
    'chat_help': (
        'Enter sends your question. Shift+Enter adds a line. Open separately moves the conversation to its own window. Dock brings it back. In the left sidebar search by title or date, open a saved chat to continue it or select it and confirm deletion. Windows encrypts text exchanges, sources and steps locally for your account. New chat and closing the assistant preserve saved chats.',
        'Enter отправляет вопрос, Shift+Enter добавляет строку. Нажмите «Отдельное окно», чтобы читать переписку отдельно, и «Вернуть в чат», чтобы вернуть её в панель. Слева можно найти чат по заголовку или дате, открыть его для продолжения или выбрать и подтвердить удаление. Windows шифрует текстовые сообщения, источники и шаги на этом компьютере для вашей учётной записи. Сохранённые чаты остаются доступны после нажатия «Новый чат» и закрытия помощника.',
        'Enter שולח את השאלה ו־Shift+Enter מוסיף שורה. בחרו ״פתיחה בחלון נפרד״ לקריאת ההתכתבות ו״החזרה לשיחה״ כדי להשיב אותה ללוח. בלוח הצד אפשר לחפש לפי כותרת או תאריך, לפתוח שיחה שמורה כדי להמשיך בה או לבחור שיחה ולאשר את מחיקתה. Windows מצפינה במחשב את הודעות הטקסט, המקורות והשלבים עבור החשבון שלכם. שיחות שמורות נשארות זמינות גם לאחר פתיחת שיחה חדשה או סגירת העוזר.'),
    'chat_context_help': (
        'A link back from Help restores your chat only if the key and chat version are unchanged. If another window edits or deletes the chat, choose a chat again or start a new one before sending. Requests already under way can still finish. To delete a chat, open it, keep its title visible in the list and check the title in the confirmation.',
        'При возврате из справки чат откроется автоматически, только если ключ и версия чата остались прежними. Если в другом окне чат изменили или удалили, перед отправкой снова выберите чат или начните новый. Уже отправленные запросы могут завершиться. Для удаления откройте чат, оставьте его заголовок видимым в списке и проверьте заголовок в подтверждении.',
        'בחזרה מהעזרה השיחה תיפתח אוטומטית רק אם המפתח וגרסת השיחה נשארו ללא שינוי. אם השיחה נערכה או נמחקה בחלון אחר, בחרו שוב שיחה או התחילו שיחה חדשה לפני השליחה. בקשות שכבר נשלחו עשויות להסתיים. כדי למחוק שיחה, פתחו אותה, ודאו שכותרתה גלויה ברשימה ובדקו את הכותרת בחלון האישור.'),
    'draft_help': (
        'Click a chat or press Enter on its title to open it. Tab and the arrow keys only move focus. Send or clear an unfinished question and remove any picture before switching chats. New chat discards the draft unless a changed chat requires you to choose where to send it. If some titles cannot be read, the remaining chats stay available. The unreadable entries are kept on this PC.',
        'Чтобы открыть чат, нажмите на его название или выберите его и нажмите Enter. Tab и стрелки только перемещают фокус. До перехода в другой чат отправьте вопрос или очистите поле и уберите снимок. «Новый чат» сбрасывает черновик, кроме случая, когда из-за изменения чата нужно выбрать, куда его отправить. Если часть заголовков не читается, остальные чаты доступны, а повреждённые записи остаются на компьютере.',
        'לפתיחת שיחה לחצו על הכותרת או בחרו אותה והקישו Enter. מקש Tab והחצים מעבירים את המיקוד בלבד. לפני מעבר לשיחה אחרת שלחו את השאלה או רוקנו את השדה והסירו את התמונה. שיחה חדשה מנקה את הטיוטה, אלא אם שינוי בשיחה מחייב בחירה של יעד השליחה. אם אי אפשר לקרוא חלק מהכותרות, שאר השיחות עדיין זמינות והרשומות שלא נקראו נשמרות במחשב.'),
    'retry_help': (
        'If a request with a picture fails, the picture is removed. Send retries the text only. With “Retry without saving” checked, the question and reply stay out of saved history and later requests. Clear that box to save the text exchange or attach a picture again to send it once. Changing the question, attachment or search options closes Preview.',
        'При сбое запроса со снимком вложение снимается. Повторная отправка передаст только текст. Пока включён «Повтор без сохранения», вопрос и ответ не попадут в историю и следующие запросы. Снимите флажок для сохранения текстовой переписки или прикрепите снимок заново для однократной отправки. Изменение вопроса, вложения или режима поиска закрывает предпросмотр.',
        'אם בקשה עם תמונה נכשלה, התמונה מוסרת. שליחה חוזרת תעביר רק את הטקסט. כשהאפשרות ״ניסיון חוזר ללא שמירה״ מסומנת, השאלה והתשובה לא ייכללו בהיסטוריה השמורה ובבקשות הבאות. בטלו את הסימון לשמירת ההתכתבות או צרפו שוב תמונה לשליחה אחת. שינוי השאלה, התמונה או מצב החיפוש סוגר את התצוגה המקדימה.'),
    'search_help': (
        'Hybrid search combines words and meaning. Send uses paid OpenAI Embeddings for your question and any manual passages missing from the local index. The first run in each language can take longer. Enable Embeddings → Request, Responses → Write and List models → Read. Turn off hybrid search for local keyword retrieval. Preview is offline and shows the keyword version. Final sources can differ.',
        'Гибридный поиск учитывает слова и смысл. При отправке оплачиваются запросы OpenAI Embeddings для вопроса и ещё не проиндексированных фрагментов справки. Первый запуск на каждом языке может занять больше времени. Права ключа — Embeddings → Request, Responses → Write и List models → Read. Отключите гибридный режим для локального поиска по словам. Предпросмотр работает без сети и показывает вариант по словам. Итоговые источники могут отличаться.',
        'חיפוש משולב מתחשב במילים ובמשמעות. השליחה משתמשת בשירות OpenAI Embeddings בתשלום לשאלה ולקטעי עזרה שעדיין לא נוספו לאינדקס. בפעם הראשונה בכל שפה ייתכן עיכוב. אפשרו Embeddings → Request, Responses → Write וכן List models → Read. כבו את החיפוש המשולב לחיפוש מקומי במילים. התצוגה המקדימה מקומית והמקורות הסופיים עשויים להשתנות.'),
    'picture_help': (
        'Attach window previews the main window. Check for sample names, paths and private images. The picture goes to OpenAI once with your question. That exchange stays only in the open conversation. It is excluded from saved history and follow-up requests. A request in progress may still be billed.',
        '«Прикрепить окно» показывает снимок главного окна. Проверьте имена образцов, пути и изображения. Снимок уйдёт в OpenAI один раз с вопросом. Вопрос со снимком и ответ остаются только в открытой беседе, в историю и последующие запросы они не попадают. За уже отправленный запрос возможна плата.',
        'צירוף חלון מציג את החלון הראשי לבדיקה. בדקו שמות דגימות, נתיבים ותמונות פרטיות. התמונה תישלח ל־OpenAI פעם אחת עם השאלה. השאלה עם התמונה והתשובה זמינות רק בשיחה הפתוחה. הן לא יישמרו בהיסטוריה ולא ייכללו בבקשות הבאות. ייתכן חיוב על בקשה שכבר נשלחה.'),
    'tour_help': (
        'Choose the answer steps or a built-in guide. Pictures shows numbered arrows. Closed dialogs and unavailable controls can use labeled examples with sample data. Continue past Fiber… to see the calculation, result and save steps. Show in app highlights controls one at a time. Both may navigate between pages. You press the actual buttons. If a control is missing, open the relevant project, page or docked panel. Built-in guides work without a key.',
        'Выберите шаги из ответа или готовую инструкцию. «Снимки с указателями» показывают пронумерованные стрелки. Для закрытых окон и недоступных кнопок есть подписанные примеры на тестовых данных. После «Волокно…» листайте дальше до расчёта, результата и сохранения. «Показать в программе» по очереди подсвечивает элементы. Оба режима могут переключать страницы. Кнопки нажимаете вы. Если элемент недоступен, откройте нужный проект, страницу или закрепите панель. Готовые инструкции работают без ключа.',
        'בחרו שלבים מהתשובה או מדריך מובנה. תמונות עם סימונים מציגות חצים ממוספרים. עבור חלונות סגורים ופקדים לא זמינים מוצגות דוגמאות מסומנות עם נתוני הדגמה. המשיכו אחרי סיב… לשלבי החישוב, התוצאה והשמירה. הצגה בתוכנה מדגישה פקד אחד בכל פעם. בשני המצבים ייתכן מעבר בין דפים. אתם לוחצים על הכפתורים. אם הפקד חסר, פתחו פרויקט, דף או עגנו את הלוח. מדריכים מובנים זמינים ללא מפתח.'),
    'protect_labels': (
        'SoLoData hid advice that could change manual labels. Keep the labels when switching classifiers. Check the model selection and preview the split again before training.',
        'SoLoData скрыл совет, который мог изменить ручную разметку. При смене классификатора сохраните метки без изменений. Проверьте выбор модели и заново проверьте разбиение перед обучением.',
        'SoLoData הסתירה עצה שעלולה לשנות תיוג ידני. בעת החלפת מסווג השאירו את התוויות ללא שינוי. בדקו אילו מודלים נבחרו ובדקו שוב את החלוקה לפני האימון.'),
    'protect_data': (
        'SoLoData hid a potentially destructive suggestion. Keep the original data. Open the relevant Help topic and check the operation and recovery options before making changes.',
        'SoLoData скрыл потенциально опасный совет. Сохраните исходные данные. Перед изменениями откройте соответствующую статью справки и проверьте действие и возможности восстановления.',
        'SoLoData הסתירה עצה שעלולה לגרום לאובדן נתונים. שמרו את המקור. לפני שינוי פתחו את נושא העזרה המתאים ובדקו את הפעולה ואת אפשרויות השחזור.'),
    'sam_path_note': (
        'SoLoData · Check readiness is in the training panel. After SAM data and fine-tuning… open Dataset → Train segmentation model… first. Checking readiness does not start training.',
        'SoLoData · Кнопка «Проверить готовность» находится в панели обучения. После «Данные и дообучение SAM…» сначала откройте «Датасет → Обучить модель сегментации…». Проверка готовности не запускает обучение.',
        'SoLoData · בדיקת מוכנות נמצאת בחלונית האימון. אחרי ״נתונים וכוונון SAM…״ פתחו תחילה ״מערך נתונים ← אימון מודל פילוח…״. בדיקת מוכנות אינה מפעילה אימון.'),
    'snapshot_note': (
        'SoLoData · To compare the current example, first use Create snapshot in the training panel. View training snapshot… opens a saved snapshot. Ctrl+S only saves the draft.',
        'SoLoData · Для сравнения текущего примера сначала нажмите «Создать снимок данных» в панели обучения. «Просмотр снимка для дообучения…» открывает готовый снимок. Ctrl+S сохраняет только черновик.',
        'SoLoData · להשוואת הדוגמה הנוכחית בחרו תחילה ״יצירת תמונת מצב״ בחלונית האימון. ״צפייה בתמונת מצב לכוונון…״ פותחת תמונת מצב שמורה. Ctrl+S שומר רק טיוטה.'),
    'review_help': (
        'SoLoData checks suggested steps locally, including when reopening a chat. Conflicting steps may be omitted. SoLoData can add a local reminder about prerequisites for SAM dialogs. Some risky recommendations about deleting data or changing labels are hidden together with their steps. Checks cannot catch every mistake. Verify the workflow and preserve a backup before changing data.',
        'SoLoData проверяет шаги на компьютере, в том числе при открытии старого чата. Противоречивые переходы могут быть пропущены. Для окон SAM программа может напомнить о необходимых шагах прямо под ответом. Программа скрывает некоторые опасные советы по удалению данных или изменению меток вместе с их шагами. Проверка может пропустить ошибку. Перед изменениями сверьтесь со справкой и сделайте резервную копию.',
        'SoLoData בודקת את השלבים במחשב גם בעת פתיחה מחדש של שיחה. שלבים סותרים עשויים להיות מושמטים. התוכנה יכולה להוסיף תזכורת מקומית לשלבים הדרושים בחלונות SAM. חלק מהעצות המסוכנות למחיקת נתונים או לשינוי תוויות מוסתרות עם השלבים שלהן. ייתכנו טעויות גם אחרי הבדיקה. בדקו את ההוראות בעזרה ושמרו גיבוי לפני ביצוע שינויים.'),
    'example': (
        'Try “How do Native and Model tiles differ?” Check access reads model metadata only. A network failure can leave the full estimate reserved until next month. Check actual charges in OpenAI Usage.',
        'Пример вопроса — «Чем отличаются тайлы Native и Model?» Проверка доступа читает только сведения о модели. При сбое связи максимальная оценка может остаться в резерве до конца месяца. Фактические расходы смотрите в OpenAI Usage.',
        'לדוגמה, ״מה ההבדל בין אריחי Native ו־Model?״ בדיקת הגישה קוראת רק פרטי מודל. כשל ברשת עלול להשאיר את מלוא האומדן שמור עד סוף החודש. בדקו חיובים בפועל ב־OpenAI Usage.'),
    'save': ('Save key', 'Сохранить ключ', 'שמירת מפתח'),
    'settings': ('Key and budget', 'Ключ и бюджет', 'מפתח ותקציב'),
    'clear': ('New chat', 'Новый чат', 'שיחה חדשה'),
    'chats': ('Chats', 'Чаты', 'שיחות'),
    'help_button': ('AI help', 'Об ИИ', 'עזרה בצ׳אט'),
    'past': ('Past chats', 'Прошлые чаты', 'שיחות קודמות'),
    'find': ('Search titles', 'Поиск по названию', 'חיפוש לפי כותרת'),
    'local': ('Saved on this PC', 'Сохранены на этом ПК', 'נשמר במחשב זה'),
    'empty_chats': ('Text chats will appear here.', 'Здесь появятся текстовые чаты.', 'שיחות טקסט יופיעו כאן.'),
    'delete_chat': ('Delete chat', 'Удалить чат', 'מחיקת שיחה'),
    'delete_confirm': ('Permanently delete “{title}” from this PC?', 'Навсегда удалить чат «{title}» с компьютера?', 'למחוק את השיחה ״{title}״ לצמיתות מהמחשב?'),
    'chat_changed': (
        'The chat or key changed. Choose a chat or start a new one before sending.',
        'Чат или ключ изменился. Перед отправкой выберите чат или начните новый.',
        'השיחה או המפתח השתנו. לפני השליחה בחרו שיחה או התחילו שיחה חדשה.'),
    'chat_changed_after_send': (
        'Chat changed during the request. Reply not saved. Choose a chat or start a new one.',
        'Чат изменился во время запроса. Ответ не сохранён. Выберите чат или начните новый.',
        'השיחה השתנתה במהלך הבקשה. התשובה לא נשמרה. בחרו שיחה או התחילו שיחה חדשה.'),
    'hybrid_short': ('Hybrid · paid', 'Гибридный поиск · платно', 'חיפוש משולב בתשלום'),
    'preview_short': ('Preview', 'Просмотр', 'תצוגה מקדימה'),
    'back_to_chat': ('Back to chat', 'К переписке', 'חזרה לשיחה'),
    'detach_window': ('Open separately', 'Отдельное окно', 'פתיחה בחלון נפרד'),
    'dock_window': ('Dock', 'Вернуть в чат', 'החזרה לשיחה'),
    'answer_window': ('Conversation', 'Переписка', 'תוכן השיחה'),
    'welcome': ('Ask a question above or open a past chat.', 'Задайте вопрос выше или откройте прошлый чат.', 'כתבו שאלה למעלה או פתחו שיחה קודמת.'),
    'history_error': ('Could not access local chats.', 'Не удалось открыть историю чатов.', 'לא ניתן לפתוח שיחות מקומיות.'),
    'partial_history': (
        'Some chat titles could not be read. Their entries are still on this PC.',
        'Некоторые заголовки не читаются. Записи остались на компьютере.',
        'אי אפשר לקרוא חלק מהכותרות. הרשומות עדיין במחשב.'),
    'finish_draft': (
        'Send your draft or use New chat to discard it before switching.',
        'Перед переходом отправьте черновик или сбросьте его кнопкой «Новый чат».',
        'לפני המעבר שלחו את הטיוטה או בחרו שיחה חדשה כדי לנקות אותה.'),
    'private_retry': ('Retry without saving', 'Повтор без сохранения', 'ניסיון חוזר ללא שמירה'),
    'not_saved': ('Reply not saved. Keep this chat open.', 'Ответ не сохранён. Оставьте чат открытым.', 'התשובה לא נשמרה. השאירו את השיחה פתוחה.'),
    'attach': ('Attach window', 'Прикрепить окно', 'צירוף חלון'),
    'detach': ('Remove picture', 'Убрать снимок', 'הסרת תמונה'),
    'consent': ('Attach to next question', 'Прикрепить к следующему вопросу', 'צירוף לשאלה הבאה'),
    'cancel': ('Cancel', 'Отмена', 'ביטול'),
    'review': (
        'Check for private data. This picture goes to OpenAI with your next question via Send or Enter.',
        'Проверьте, нет ли на снимке частных данных. Он уйдёт в OpenAI вместе с вопросом при нажатии «Отправить» или Enter.',
        'בדקו שאין מידע פרטי. התמונה תישלח ל־OpenAI עם השאלה הבאה בלחיצה על שליחה או Enter.'),
    'capture_error': ('Cannot capture this window safely.', 'Не удалось безопасно получить снимок окна.', 'לא ניתן לצלם חלון זה בבטחה.'),
    'manual_error': ('Check the assistant installation.', 'Проверьте установку помощника.', 'בדקו את התקנת העוזר.'),
    'hybrid': ('Hybrid search · paid embeddings', 'Гибридный поиск · платные эмбеддинги', 'חיפוש משולב · וקטורים בתשלום'),
    'indexing': ('Finding relevant passages…', 'Подбираю фрагменты справки…', 'איתור קטעי עזרה…'),
    'fallback': ('Embeddings unavailable. Used keyword search.', 'Эмбеддинги недоступны. Использован поиск по словам.', 'חיפוש לפי משמעות אינו זמין. נעשה חיפוש מילולי.'),
    'offline_preview': ('Offline preview · Hybrid search can change the excerpts.', 'Предпросмотр без сети · Гибридный поиск может изменить подборку статей.', 'תצוגה מקדימה מקומית · חיפוש משולב עשוי לשנות את הקטעים.'),
    'attached': ('One window picture attached', 'Прикреплён снимок окна', 'צורפה תמונת חלון'),
    'text_only': ('Text preview · One PNG is also attached.', 'Предпросмотр текста · К запросу также прикреплён снимок PNG.', 'תצוגת טקסט · צורפה גם תמונת PNG.'),
    'changed': ('The saved key changed. Verify it before continuing.', 'Сохранённый ключ изменился. Проверьте его перед продолжением.', 'המפתח השמור השתנה. בדקו אותו לפני שתמשיכו.'),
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
    'prompt': ('Ask about SoLoData…   Enter to send · Shift+Enter for a new line', 'Спросите о SoLoData…   Enter отправляет · Shift+Enter переносит строку', 'שאלה על SoLoData…   Enter לשליחה · Shift+Enter לשורה חדשה'),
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
                   'setup', 'model_help', 'billing', 'privacy', 'chat_help', 'chat_context_help',
                   'draft_help', 'search_help', 'picture_help', 'retry_help',
                   'tour_help', 'review_help', 'example')))
