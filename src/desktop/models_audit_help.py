"""Traceability and recovery guidance for the model and annotation workspaces."""

from src.default_settings import MODEL_DEFAULTS, PIXEL_SEGMENTATION_DEFAULTS


NOTES = {
    'model_evaluation': (
        f"The default random seed is {MODEL_DEFAULTS['seed']}. For a CSV, experiment groups include information from rows outside the selected classes. If a TIFF changed since preparation, restore the original or prepare and measure it again. A legacy TIFF without a recorded checksum has unverified origin. Confirm its group before combining it with other sources.",
        f"Начальное значение генератора случайных чисел по умолчанию — {MODEL_DEFAULTS['seed']}. Для CSV учитываются группы экспериментов из всех строк, включая исключённые классы. Если TIFF изменился после подготовки, восстановите исходник или повторите подготовку и измерения. Для старого TIFF без сохранённой контрольной суммы происхождение не проверено. Подтвердите его группу перед объединением с другими источниками.",
        f"ערך ההתחלה של מחולל המספרים האקראיים הוא {MODEL_DEFAULTS['seed']} כברירת מחדל. בקובץ CSV שיוך לניסוי נקבע גם משורות של מחלקות שלא נבחרו. אם קובץ TIFF השתנה לאחר ההכנה, שחזרו את המקור או חזרו על ההכנה והמדידה. כשאין סכום ביקורת שמור, מקור התמונה לא אומת. אשרו את הקבוצה לפני שילוב עם מקורות נוספים.",
    ),
    'model_fit': (
        'For imported tiles, confirm the source or experiment group before fitting. Copies with the same recorded TIFF checksum remain linked in annotation exports. Choose one measurement dataset per TIFF for classification, even if copies have different group names.',
        'Для импортированных тайлов перед обучением подтвердите группу источника или эксперимента. В экспорте разметки копии с одинаковой сохранённой контрольной суммой TIFF остаются в одной группе. Для классификации выбирайте один набор измерений на TIFF, даже если у копий разные названия групп.',
        'לפני אימון עם אריחים מיובאים אשרו את קבוצת המקור או הניסוי. בייצוא תיוגים, עותקים בעלי אותו סכום ביקורת שמור של קובץ TIFF נשארים באותה קבוצה. לסיווג בחרו מערך מדידות אחד לכל TIFF, גם אם לעותקים יש שמות קבוצה שונים.',
    ),
    'evaluation_gallery': (
        'Open object tile uses the native tile version recorded for that measurement. If it cannot be verified, restore the original dataset, measurement folder and saved edits from backup.',
        'Команда «Открыть тайл объекта» использует версию тайла в исходном разрешении на момент измерения. Если её нельзя проверить, восстановите набор данных, папку измерения и сохранённые правки из резервной копии.',
        'פתיחת אריח האובייקט מציגה את גרסת האריח ברזולוציה המקורית בזמן המדידה. אם אי אפשר לאמת אותה, שחזרו מהגיבוי את מערך הנתונים, תיקיית המדידה והעריכות השמורות.',
    ),
    'training_annotations': (
        'Exports and SAM snapshots keep byte-identical TIFF copies and members of the same experiment together. Check the split groups in manifest.json before training. If the latest annotation is missing, restore that version from backup before exporting or creating a snapshot.',
        'При экспорте и создании снимка данных для SAM точные копии TIFF и материалы одного эксперимента попадают в общую группу. Перед обучением проверьте группы в manifest.json. Если последняя версия разметки отсутствует, восстановите её из резервной копии перед экспортом или созданием снимка.',
        'בייצוא ובתמונת מצב לאימון SAM, עותקי TIFF זהים וקבצים מאותו ניסוי נשמרים יחד. בדקו את קבוצות החלוקה בקובץ manifest.json לפני האימון. אם חסרה גרסת התיוג האחרונה, שחזרו אותה מהגיבוי לפני ייצוא או יצירת תמונת מצב.',
    ),
    'segmentation_feedback_training': (
        'For normal activation, compare the candidate with the original baseline on validation groups, check the results and confirm your review. If the report is incomplete or inconsistent, repeat the comparison. Experimental activation is a separate choice.',
        'Для обычной активации сравните кандидата с исходной базовой моделью на валидационных группах, проверьте результаты и подтвердите просмотр. Если отчёт неполный или противоречивый, повторите сравнение. Экспериментальная активация выбирается отдельно.',
        'להפעלה רגילה השוו את המודל המועמד למודל הבסיס המקורי בקבוצות התיקוף, בדקו את התוצאות ואשרו את הבדיקה. אם הדוח חלקי או מכיל סתירות, חזרו על ההשוואה. הפעלה ניסיונית דורשת בחירה נפרדת.',
    ),
    'pixel_segmentation': (
        f"The default random seed is {PIXEL_SEGMENTATION_DEFAULTS['seed']}. If a verification mask or its location index differs from the saved checksum, restore the measurement folder or repeat measurement and review the labels again before training.",
        f"Начальное значение генератора случайных чисел по умолчанию — {PIXEL_SEGMENTATION_DEFAULTS['seed']}. Если контрольная сумма проверочной маски или индекса координат изменилась, восстановите папку измерения или повторите измерение и проверку меток перед обучением.",
        f"ערך ההתחלה של מחולל המספרים האקראיים הוא {PIXEL_SEGMENTATION_DEFAULTS['seed']} כברירת מחדל. אם סכום הביקורת של מסכת אימות או של אינדקס המיקומים השתנה, שחזרו את תיקיית המדידה או חזרו על המדידה ובדיקת התוויות לפני האימון.",
    ),
}
