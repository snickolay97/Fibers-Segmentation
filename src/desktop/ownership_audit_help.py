"""Localized guidance for integrity checks and private dataset versions."""

NOTES = {
    'results': (
        'Keep the saved CSV unchanged. Edit an exported copy. When a recorded checksum differs, '
        'the table is unavailable for display, labeling, export and training. Restore the complete measurement '
        'from a backup or measure again. A new measurement needs its own class review.',
        'Оставьте сохранённый CSV без изменений. Для правок экспортируйте копию. Если контрольная сумма '
        'отличается от записанной, таблица недоступна для просмотра, назначения классов, экспорта и обучения. '
        'Восстановите измерение целиком из резервной копии или повторите расчёт. Для новой версии нужно заново проверить классы.',
        'השאירו את קובץ ה־CSV המקורי ללא שינוי. לעריכה ייצאו עותק. אם סכום הביקורת שונה מהערך השמור, '
        'הטבלה אינה זמינה להצגה, לסיווג, לייצוא ולאימון. שחזרו את המדידה כולה מגיבוי או מדדו שוב. '
        'יש לבדוק מחדש את הסיווג בגרסה החדשה.',
    ),
    'segmentation': (
        'Undo checks the previous table, saved masks and labels before switching versions. If a required file '
        'is missing or damaged, the current measurement stays active. Restore the previous version from a full backup.',
        'Перед отменой правки программа проверяет предыдущую таблицу, сохранённые маски и классы. '
        'Если обязательный файл пропал или повреждён, текущее измерение останется активным. '
        'Восстановите предыдущую версию из полной резервной копии.',
        'לפני ביטול עריכה נבדקים הטבלה, המסכות והסיווגים של הגרסה הקודמת. אם קובץ נדרש חסר או פגום, '
        'המדידה הנוכחית נשארת פעילה. שחזרו את הגרסה הקודמת מגיבוי מלא.',
    ),
    'tiles': (
        'When reopening an external dataset, SoLoData compares its active tile IDs with the original import. '
        'If the selection changed or was never recorded, confirm a new version to keep both copies. '
        'Cancel to keep working with the existing copy. Older v3 tiles without a saved revision undergo a pixel '
        'ownership check. If tiles overlap or leave gaps, restore the complete set or prepare it again.',
        'При повторном открытии внешнего набора SoLoData сравнивает номера активных тайлов с исходным импортом. '
        'Если отбор изменился или раньше не записывался, подтвердите создание новой версии, чтобы сохранить обе копии. '
        'При отмене вы продолжите работу с прежней копией. В старых наборах v3 без записи ревизии программа проверяет '
        'принадлежность пикселей. Если тайлы пересекаются или оставляют пропуски, восстановите набор целиком либо подготовьте заново.',
        'בפתיחה חוזרת של מערך חיצוני SoLoData משווה את מזהי האריחים הפעילים לייבוא המקורי. '
        'אם הבחירה השתנתה או לא נשמרה, אשרו יצירת גרסה חדשה כדי לשמור את שני העותקים. ביטול משאיר את העותק הקיים. '
        'במערכי v3 ישנים ללא רשומת גרסה נבדק שיוך הפיקסלים. במקרה של חפיפות או חוסרים שחזרו את המערך במלואו או הכינו אותו שוב.',
    ),
    'tile_editor': (
        'To reactivate the edit that was active on import, choose Use saved edit and select its edit.json '
        'in the project copy. SoLoData checks the local folder and the recorded files. The external folder cannot substitute for this copy.',
        'Чтобы снова применить правку, активную при импорте набора, нажмите «Использовать сохранённую правку» '
        'и выберите её edit.json в копии проекта. Программа проверит локальную папку и контрольные суммы файлов. '
        'Файл из внешней папки для этого не подходит.',
        'כדי להפעיל שוב את העריכה שהייתה פעילה בזמן הייבוא, בחרו בשימוש בעריכה שמורה ובקובץ edit.json '
        'בעותק של הפרויקט. התוכנה בודקת את התיקייה המקומית ואת סכומי הביקורת. אין להשתמש בקובץ מהתיקייה החיצונית.',
    ),
    'workspace': (
        'Save contours and channel composites under a new file name outside protected project data. '
        'If the name already exists, choose another one. A standalone viewer saves outside project folders.',
        'Для контура или наложения каналов выберите новое имя файла вне защищённых данных проекта. '
        'Если имя занято, укажите другое. В отдельном просмотрщике сохраняйте файлы за пределами папок проектов.',
        'שמרו מתארים ותמונות משולבות מערוצים בשם קובץ חדש מחוץ לנתונים המוגנים של הפרויקט. '
        'אם השם תפוס, בחרו שם אחר. במציג עצמאי שמרו מחוץ לתיקיות הפרויקטים.',
    ),
}
