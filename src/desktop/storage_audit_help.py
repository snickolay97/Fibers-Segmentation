"""Additional guidance for the database, manual labels and recovery topics."""

NOTES = {
    'manual_types': (
        'Saving a mask edit creates a measurement with its own manual label database and storage marker. '
        'Only unchanged objects keep their classes. Check these classes after the edit. A missing database '
        'or a mismatch between objects, classes, counts and audit events stops use of those labels. '
        'Keep the entire measurement folder when backing up.',
        'Сохранение правки масок создаёт версию измерения со своей базой ручных меток и маркером хранилища. '
        'Классы сохраняются только у неизменённых объектов. Проверьте их после правки. Если база исчезла '
        'или объекты, классы, счётчики и события расходятся, программа останавливает использование этих меток. '
        'При резервном копировании сохраняйте папку измерения целиком.',
        'שמירת עריכה של מסכה יוצרת גרסת מדידה עם מסד תוויות ידניות וסמן אחסון משלה. '
        'רק עצמים שלא השתנו שומרים על המחלקות שלהם. בדקו אותן לאחר העריכה. '
        'אם המסד חסר או שיש אי־התאמה בין עצמים, מחלקות, ספירות ואירועים, השימוש בתוויות נעצר. '
        'בעת הגיבוי שמרו את תיקיית המדידה כולה.'),
    'database': (
        'A full catalog check compares every indexed row, its position and its fields with project.json. '
        'For a mismatch, use Rebuild catalog. Check project files also checks pending annotation imports '
        'and active manual labels. Restore missing annotations or import them again before creating a ZIP. '
        'The archive check opens a temporary project copy and reads the label history.',
        'Полная проверка каталога сверяет каждую запись, её позицию и поля с project.json. '
        'При расхождении выберите «Пересоздать каталог». Команда «Проверить файлы проекта» также проверяет '
        'разметку, ожидающую измерения, и активные ручные метки. До создания ZIP восстановите недостающую '
        'разметку или импортируйте её заново. При проверке архива программа открывает временную копию '
        'проекта и читает историю меток.',
        'בדיקה מלאה משווה כל רשומה בקטלוג, את מיקומה ואת השדות שלה אל project.json. '
        'במקרה של אי־התאמה בחרו בבנייה מחדש של הקטלוג. בדיקת קובצי הפרויקט בוחנת גם '
        'תיוגים שיובאו וממתינים למדידה ותוויות ידניות פעילות. לפני יצירת ZIP שחזרו את התיוגים '
        'החסרים או ייבאו אותם מחדש. בזמן הבדיקה התוכנה פותחת עותק זמני של הפרויקט וקוראת את היסטוריית התוויות.'),
    'recovery': (
        'A damaged label database can leave gaps in the project history. Other measurements open independently. '
        'Check Help → Project database for warnings. Restoring a single database from an older backup can mix '
        'incompatible histories. SoLoData retains conflicting events for review and blocks assignments, export, '
        'training and transfer of those labels to a new measurement. Preserve both copies and restore the whole '
        'project from one consistent backup.',
        'При повреждении базы меток в истории проекта возможны пропуски. Другие измерения открываются независимо. '
        'Проверьте предупреждения в меню «Справка → База данных проекта». Если вернуть одну базу из старой '
        'копии, история может разойтись с метками. При конфликте события сохраняются для проверки, '
        'а назначение, экспорт, обучение и перенос этих меток в новую версию блокируются. '
        'Сохраните обе копии и восстановите весь проект '
        'из одной согласованной резервной копии.',
        'מסד תוויות פגום עלול לגרום לפערים בהיסטוריית הפרויקט. מדידות אחרות נפתחות בנפרד. '
        'בדקו את האזהרות בתפריט עזרה ← מסד הנתונים של הפרויקט. שחזור מסד יחיד מגיבוי ישן עלול '
        'לגרום להתנגשות בהיסטוריה. האירועים הסותרים נשמרים לבדיקה. עד לפתרון הסתירה נחסמים שיוך תוויות, '
        'ייצוא, אימון והעברת התוויות למדידה חדשה. '
        'שמרו את שני העותקים ושחזרו את כל הפרויקט מגיבוי מלא אחד.'),
}
