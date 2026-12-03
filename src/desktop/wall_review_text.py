"""Localize the working-area review and its help."""
from .i18n import register_translations


TEXT = {
    'Review by working area': ('Отбор по рабочей области', 'בדיקה לפי אזור העבודה'),
    'Wall review requires a dataset prepared from a TIFF in this project.': (
        'Для отбора нужен набор, подготовленный из TIFF в этом проекте.', 'הבדיקה דורשת מערך שהוכן מקובץ TIFF בפרויקט זה.'),
    'The source TIFF changed since preparation. Prepare this source again.': (
        'Исходный TIFF изменился после подготовки. Подготовьте этот исходник заново.', 'קובץ המקור השתנה לאחר ההכנה. הכינו אותו מחדש.'),
    'Close a simple outline before reviewing tiles.': (
        'Перед отбором замкните контур без самопересечений.', 'סגרו מתאר ללא חציות עצמיות לפני הבדיקה.'),
    'The TIFF and prepared tile grids do not match.': (
        'Не удалось сопоставить сетку TIFF с действительными пикселями тайлов.', 'לא ניתן להתאים את רשת ה־TIFF לפיקסלים התקפים של האריחים.'),
    'The review inputs changed. Review the tiles again.': (
        'Данные для отбора изменились. Повторите проверку тайлов.', 'נתוני הבדיקה השתנו. בדקו שוב את האריחים.'),
    'Loading whole TIFF…': ('Загружается обзор TIFF…', 'תצוגת ה־TIFF נטענת…'),
    'Select a proposal to inspect the original pixels.': (
        'Выберите тайл, чтобы посмотреть исходные пиксели.', 'בחרו אריח להצגת פיקסלי המקור.'),
    'Area to outline': ('Что обводим', 'איזה אזור לשרטט'),
    'Working area': ('Рабочая область', 'אזור העבודה'),
    'Noisy area': ('Шумная область', 'אזור רועש'),
    'Keep the working area. All tiles wholly outside the outline are checked automatically.': (
        'Тайлы целиком за рабочим контуром автоматически отмечаются к исключению.',
        'אריחים הנמצאים בשלמותם מחוץ למתאר העבודה מסומנים אוטומטית להחרגה.'),
    'Review tiles wholly inside the noisy area. Keep tiles outside the outline.': (
        'Кандидаты на исключение ищутся целиком внутри шумной области. Тайлы снаружи сохраняются.',
        'מועמדים להחרגה נמצאים בשלמותם בתוך האזור הרועש. אריחים מחוץ למתאר נשמרים.'),
    'New outline': ('Новый контур', 'מתאר חדש'),
    'Close outline': ('Замкнуть', 'סגירת המתאר'),
    'Save outline': ('Сохранить контур', 'שמירת המתאר'),
    'Review tiles': ('Проверить тайлы', 'בדיקת אריחים'),
    'Exclude checked tiles': ('Исключить отмеченные', 'החרגת המסומנים'),
    'Exclude checked tiles ({count})': ('Исключить отмеченные ({count})', 'החרגת המסומנים ({count})'),
    'Whole TIFF overview': ('Обзор целого TIFF', 'סקירת TIFF שלם'),
    'Click the image to add vertices. Save outline closes it and stores it in the project.': (
        'Щёлкайте по снимку, чтобы добавить точки. «Сохранить контур» замкнёт его и сохранит в проекте.',
        'לחצו על התמונה כדי להוסיף קודקודים. שמירת המתאר סוגרת אותו ושומרת אותו בפרויקט.'),
    'Draw at least three vertices without crossing the outline.': (
        'Поставьте не меньше трёх точек. Линии контура должны проходить без самопересечений.',
        'סמנו לפחות שלושה קודקודים כך שקווי המתאר אינם חוצים זה את זה.'),
    'Outline ready. Save edits or review the tiles.': (
        'Контур замкнут. Можно сохранить его или проверить тайлы.', 'המתאר סגור. אפשר לשמור אותו או לבדוק את האריחים.'),
    'Outline saved in the project. Select Review tiles to see proposals.': (
        'Контур сохранён в проекте. Нажмите «Проверить тайлы», чтобы увидеть предложения.',
        'המתאר נשמר בפרויקט. בחרו בדיקת אריחים להצגת המועמדים.'),
    'Could not save the outline: {reason}': ('Не удалось сохранить контур. {reason}', 'שמירת המתאר נכשלה. {reason}'),
    'Reviewing the source pixels and tile ownership…': (
        'Проверяются исходные пиксели и их принадлежность тайлам…', 'נבדקים פיקסלי המקור והשיוך שלהם לאריחים…'),
    'Proposed exclusion': ('Предложение исключить', 'מועמד להחרגה'),
    'Keep · saved edit or annotation': ('Оставить · сохранённая правка или решение', 'שמירה · עריכה או החלטה שמורה'),
    'Inspect · possible structure': ('Проверить · возможный объект', 'בדיקה · עצם אפשרי'),
    'Inspect · close to the outline': ('Проверить · рядом с контуром', 'בדיקה · סמוך למתאר'),
    'Inspect · bright area': ('Проверить · яркая область', 'בדיקה · אזור בהיר'),
    'Outside the outline': ('За контуром', 'מחוץ למתאר'),
    'Outside · possible structure': ('За контуром · возможный объект', 'מחוץ למתאר · עצם אפשרי'),
    'Outside · close to the outline': ('За контуром · рядом с границей', 'מחוץ למתאר · סמוך לגבול'),
    'Outside · bright area': ('За контуром · яркая область', 'מחוץ למתאר · אזור בהיר'),
    'Outside · saved annotation, edit or decision': (
        'За контуром · сохранённая разметка, правка или решение', 'מחוץ למתאר · תיוג, עריכה או החלטה שמורים'),
    'Keep · crosses the outline': ('Оставить · пересекает контур', 'שמירה · חוצה את המתאר'),
    'Keep · bright area': ('Оставить · яркая область', 'שמירה · אזור בהיר'),
    'Tile {id} · {reason}': ('Тайл {id} · {reason}', 'אריח {id} · {reason}'),
    '{inside:.1f}% of owned pixels inside the outline': (
        'Внутри контура {inside:.1f}% принадлежащих тайлу пикселей', '{inside:.1f}% מהפיקסלים ששייכים לאריח נמצאים בתוך המתאר'),
    'Proposals: {candidates}. Manual review: {manual}. Open the original crop before checking a tile.': (
        'Предложено: {candidates} · На ручную проверку: {manual}. Откройте исходник перед отметкой.',
        'מועמדים: {candidates} · לבדיקה ידנית: {manual}. פתחו את חיתוך המקור לפני הסימון.'),
    'Orange marks tiles selected for exclusion. Uncheck any tile you want to keep.': (
        'Оранжевым отмечены тайлы к исключению. Снимите отметку у тайлов, которые нужно оставить.',
        'כתום מציין אריחים שנבחרו להחרגה. בטלו את הסימון של אריחים שתרצו לשמור.'),
    'No eligible exclusions for this outline.': (
        'Для этого контура нет тайлов, предложенных к исключению.', 'אין מועמדים להחרגה עבור מתאר זה.'),
    'Original crop · keep measurable fibers': (
        'Исходник · сохраняйте измеримые волокна', 'חיתוך המקור · שמרו סיבים שאפשר למדוד'),
    'Original crop · check only when there are no measurable objects': (
        'Исходник · отметьте тайл без измеримых объектов', 'חיתוך המקור · סמנו רק אריחים ללא עצמים שאפשר למדוד'),
    'Original crop · uncheck to keep this tile': (
        'Исходник · снимите отметку, чтобы оставить тайл', 'חיתוך המקור · בטלו את הסימון כדי לשמור את האריח'),
    'Confirmed tile exclusions: {count}': ('Подтверждено исключений: {count}', 'החרגות אריחים שאושרו: {count}'),
}
register_translations({key: pair[0] for key, pair in TEXT.items()}, hebrew={key: pair[1] for key, pair in TEXT.items()})

HELP = (
    'In Tiles, open Review by working area. Add at least three vertices on the whole TIFF. Save outline stores it for the source channel, plane and mode. In Working area, Review tiles checks all active tiles wholly outside the outline and highlights their owned pixels in orange on the overview and original crop. Signal and saved annotations are flagged in the list. Uncheck a tile to keep it and clear its highlight. Keep tiles containing measurable fibers. In Noisy area, inspect and check proposals wholly inside the outline individually. Tiles crossing the outline stay active. Exclude checked tiles applies the selection. Restore returns excluded tiles to measurements.',
    'На странице «Тайлы» откройте «Отбор по рабочей области» и поставьте не меньше трёх точек на обзоре целого TIFF. «Сохранить контур» записывает его для выбранного канала, плоскости и режима. В режиме «Рабочая область» кнопка «Проверить тайлы» отмечает все активные тайлы целиком за контуром. Их пиксели подсвечены оранжевым на обзоре и исходном фрагменте. Возможные объекты и сохранённая разметка указаны в списке. Снимите отметку у тайла, чтобы оставить его и убрать подсветку. Сохраняйте тайлы с измеримыми волокнами. В режиме «Шумная область» предложения целиком внутри контура отмечаются по одному после просмотра. Тайлы, пересекающие контур, остаются активными. «Исключить отмеченные» применяет выбор. «Вернуть» возвращает тайлы в измерения.',
    'במסך האריחים פתחו בדיקה לפי אזור העבודה וסמנו לפחות שלושה קודקודים על ה־TIFF השלם. שמירת המתאר שומרת אותו לערוץ, למישור ולמצב שנבחרו. במצב אזור העבודה, בדיקת אריחים מסמנת את כל האריחים הפעילים שמחוץ למתאר בשלמותם ומדגישה את הפיקסלים שלהם בכתום בסקירה ובחיתוך המקור. עצמים אפשריים ותיוגים שמורים מצוינים ברשימה. בטלו סימון כדי לשמור אריח ולהסיר את ההדגשה. שמרו אריחים שמכילים סיבים שאפשר למדוד. במצב אזור רועש, בדקו וסמנו כל מועמד שנמצא בשלמותו בתוך המתאר. אריחים שחוצים את המתאר נשארים פעילים. החרגת המסומנים מחילה את הבחירה. שחזור מחזיר אריחים למדידות.',
)
