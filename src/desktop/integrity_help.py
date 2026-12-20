"""Recovery and provenance guidance shared by the manual and its search index."""


NOTES = {
    'sources': (
        'If an OME-TIFF plane is missing, export the complete stack again. A recorded black plane is valid. '
        'Reduced previews use the same area averaging grid across strips and channels.',
        'Если в OME-TIFF отсутствует плоскость, экспортируйте полный стек заново. Записанный чёрный кадр допустим. '
        'При уменьшении обзора для всех полос и каналов используется общая сетка усреднения по площади.',
        'אם חסר מישור בקובץ OME-TIFF, ייצאו שוב את כל הערימה. מישור שחור שנשמר בקובץ תקין. '
        'בהקטנת התצוגה משתמשים באותה רשת למיצוע לפי שטח בכל הרצועות והערוצים.'),
    'tiles': (
        'Excluding or restoring a tile also moves its RAW copy only when both manifests identify the same preparation. '
        'The CLI skips unrelated RAW folders by default. If you set --raw-output-dir, a mismatch stops the move. '
        'In the app, a failed save before project.json is updated reverses tile moves and restores exclusion reasons. '
        'After an interruption, reopen the project and check the tile list before retrying. A saved operation remains in effect.',
        'При исключении или возврате тайла его копия RAW перемещается, только если оба манифеста подтверждают общую подготовку. '
        'Командная строка пропускает постороннюю папку RAW по умолчанию. Если задан --raw-output-dir, несовпадение останавливает перенос. '
        'При ошибке сохранения до обновления project.json приложение возвращает тайлы и прежние причины исключения. '
        'После прерывания заново откройте проект и проверьте список тайлов перед повтором. Сохранённая операция остаётся в силе.',
        'בהחרגה או בהחזרה של אריח עותק RAW יועבר רק אם שני המניפסטים מצביעים על אותה הכנה. '
        'כברירת מחדל כלי הפקודות מדלג על תיקיית RAW זרה. אם הוגדר --raw-output-dir אי התאמה עוצרת את ההעברה. '
        'אם השמירה נכשלה לפני עדכון project.json היישום מחזיר את האריחים ומשחזר את הסיבות להחרגה. '
        'אחרי הפסקה פתחו שוב את הפרויקט ובדקו את הרשימה לפני ניסיון חוזר. פעולה שנשמרה נשארת בתוקף.'),
    'manual_types': (
        'New measurements created by editing masks or publishing annotations record a SHA-256 checksum of the '
        'initial class assignments. SoLoData checks inherited classes against the label history. Older measurements '
        'can only be checked against the records they contain. If the records disagree, restore the entire project from one backup.',
        'В новых измерениях после правки масок или публикации разметки сохраняется контрольная сумма SHA-256 исходных '
        'назначений классов. SoLoData сверяет унаследованные классы с историей меток. Старые измерения можно проверить '
        'лишь по сохранившимся записям. При расхождении восстановите проект целиком из одной резервной копии.',
        'במדידות חדשות שנוצרו מעריכת מסכות או מפרסום תיוג נשמר סכום ביקורת SHA-256 של שיוכי המחלקות הראשוניים. '
        'SoLoData משווה את המחלקות שעברו בירושה להיסטוריית התוויות. במדידות ישנות אפשר לבדוק רק מידע שנשמר. '
        'אם נמצאה סתירה, שחזרו את הפרויקט כולו מגיבוי אחד.'),
    'database': (
        'Check project files also reads legacy labels before migration. The archive checks recorded TIFF hashes and '
        'earlier measurements used by Undo (parent_measurement). If a mask, table or label history is missing, '
        'restore the whole version from one backup. A missing original hash cannot be reconstructed from a ZIP.',
        'Проверка файлов проекта читает и старые метки до переноса в базу. Для архива проверяются записанные хеши TIFF '
        'и предыдущие измерения, нужные для отмены правок (parent_measurement). Если нет маски, таблицы или истории меток, '
        'восстановите версию целиком из одной копии. По ZIP нельзя узнать исходный хеш, если он не был записан.',
        'בדיקת קובצי הפרויקט קוראת גם תוויות ישנות לפני ההעברה למסד הנתונים. בארכיון נבדקים ערכי הגיבוב השמורים של '
        'קובצי TIFF ומדידות קודמות הדרושות לביטול עריכות (parent_measurement). אם חסרה מסכה, טבלה או היסטוריית '
        'תוויות, שחזרו את כל הגרסה מגיבוי אחד. קובץ ZIP לא יוכל לשחזר ערך גיבוב מקורי שלא נשמר.'),
    'mask_correction': (
        'Editing checks the masks carried forward from other tiles too. Older manual layers without checksums '
        'are for reference only. Restore a verified version or measure again and review the edits.',
        'При правке проверяются и маски, которые перейдут в новую версию с других тайлов. Старые карты дорисовки без '
        'контрольной суммы доступны только для просмотра. Восстановите проверенную версию или повторите измерение и проверьте правки.',
        'בעת עריכה נבדקות גם המסכות שמועברות מאריחים אחרים. שכבות ידניות ישנות ללא סכום ביקורת זמינות לעיון בלבד. '
        'שחזרו גרסה מאומתת או מדדו שוב ובדקו את העריכות.'),
    'training_annotations': (
        'Mark an uncertain overlap before export. This clears class and shape approval and excludes the contour from '
        'reference instances and measurements. Resolve the overlap, clear the flag and check both approvals again.',
        'Отметьте спорное пересечение перед экспортом. Подтверждения класса и формы сбросятся, контур не попадёт в '
        'эталонные экземпляры и измерения. Устраните пересечение, снимите отметку и заново проверьте класс и форму.',
        'סמנו חפיפה לא ודאית לפני הייצוא. אישורי המחלקה והצורה יבוטלו וקו המתאר לא ייכלל בדוגמאות הייחוס ובמדידות. '
        'פתרו את החפיפה, הסירו את הסימון ובדקו מחדש את המחלקה ואת הצורה.'),
    'segmentation_feedback_training': (
        'Experiment links apply even through copies omitted from annotation selection. After changing groups, check '
        'the split again. If groups now cross the split, review the assignments and create a new snapshot before validation or normal activation.',
        'Связи экспериментов учитываются и через копии вне выбранной разметки. После смены групп проверьте разделение '
        'ещё раз. Если одна группа попала в разные части, проверьте назначения и создайте новый снимок до оценки или обычной активации.',
        'קישורי ניסויים חלים גם דרך עותקים שלא נבחרו לתיוג. לאחר שינוי קבוצות בדקו שוב את החלוקה. אם קבוצה מופיעה '
        'בכמה חלקים, בדקו את השיוך וצרו תמונת מצב חדשה לפני ההערכה או ההפעלה הרגילה.'),
    'export': (
        'Keep Source_ID, Source_SHA256 and Experiment_Group in exported training tables. They link copies of the same '
        'TIFF and sources in one experiment. Older tables still load. If provenance cannot be verified, check the original project before interpreting a group test.',
        'Сохраните столбцы Source_ID, Source_SHA256 и Experiment_Group в обучающих таблицах. Они связывают копии '
        'одного TIFF и исходники одного эксперимента. Старые таблицы читаются. Если происхождение не подтверждено, '
        'сверьтесь с исходным проектом перед интерпретацией группового теста.',
        'שמרו בטבלאות האימון את העמודות Source_ID, Source_SHA256 ו־Experiment_Group. הן מקשרות בין עותקים של אותו '
        'TIFF ובין מקורות מאותו ניסוי. אפשר לטעון טבלאות ישנות. אם לא ניתן לאמת את המקור בדקו את הפרויקט המקורי לפני פירוש מבחן לפי קבוצות.'),
    'model_evaluation': (
        'When present, Measurement_Space must be source_pixels. Classifiers respect saved experiment groups from SAM. '
        'Manual grouping may join groups. If the model or an exact crop fails verification, restore the matching run '
        'or measurement. A report without a model checksum requires confirmation to save an unverified copy.',
        'Если в таблице есть Measurement_Space, требуется значение source_pixels. Классификаторы учитывают сохранённые '
        'группы экспериментов SAM. Вручную группы можно объединять. Если модель или точный фрагмент не прошли проверку, '
        'восстановите соответствующий запуск или измерение. Без контрольной суммы модели в отчёте для сохранения '
        'непроверенной копии потребуется подтверждение.',
        'אם קיימת עמודת Measurement_Space הערך הנדרש הוא source_pixels. המסווגים מתחשבים בקבוצות הניסוי שנשמרו ב־SAM. '
        'ניתן לאחד קבוצות ידנית. אם אימות המודל או החיתוך המדויק נכשל, שחזרו את ההרצה או המדידה המתאימה. '
        'אם בדוח חסר סכום ביקורת למודל, שמירת עותק לא מאומת דורשת אישור.'),
    'ai_help': (
        'If the API key changes while a picture is being sent, select a chat again or start a new one. The picture '
        'is removed and text retry stays private by default. Replies flagged for key material or embedded image data are discarded before display, storage or reuse.',
        'Если во время отправки снимка сменился ключ API, выберите чат заново или создайте новый. Вложение удаляется из черновика, '
        'повтор текста по умолчанию остаётся приватным. Если фильтр обнаружил в ответе данные ключа или встроенного изображения, '
        'ответ отбрасывается до показа, сохранения и повторного использования.',
        'אם מפתח API השתנה במהלך שליחת תמונה, בחרו שוב שיחה או פתחו שיחה חדשה. התמונה מוסרת והשליחה החוזרת של הטקסט '
        'נשארת פרטית כברירת מחדל. תשובות שבהן זוהו פרטי מפתח או נתוני תמונה מוטמעים נמחקות לפני הצגה, שמירה או שימוש חוזר.'),
}
