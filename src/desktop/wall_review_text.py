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
    'Keep the working area. Review tiles wholly outside the outline.': (
        'Сохраняем рабочую область. Кандидаты на исключение ищутся целиком за контуром.',
        'אזור העבודה נשמר. מועמדים להחרגה נמצאים בשלמותם מחוץ למתאר.'),
    'Review tiles wholly inside the noisy area. Keep tiles outside the outline.': (
        'Кандидаты на исключение ищутся целиком внутри шумной области. Тайлы снаружи сохраняются.',
        'מועמדים להחרגה נמצאים בשלמותם בתוך האזור הרועש. אריחים מחוץ למתאר נשמרים.'),
    'New outline': ('Новый контур', 'מתאר חדש'),
    'Close outline': ('Замкнуть', 'סגירת המתאר'),
    'Save outline': ('Сохранить контур', 'שמירת המתאר'),
    'Review tiles': ('Проверить тайлы', 'בדיקת אריחים'),
    'Exclude checked tiles': ('Исключить отмеченные', 'החרגת המסומנים'),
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
    'Keep · crosses the outline': ('Оставить · пересекает контур', 'שמירה · חוצה את המתאר'),
    'Keep · bright area': ('Оставить · яркая область', 'שמירה · אזור בהיר'),
    'Tile {id} · {reason}': ('Тайл {id} · {reason}', 'אריח {id} · {reason}'),
    '{inside:.1f}% of owned pixels inside the outline': (
        'Внутри контура {inside:.1f}% принадлежащих тайлу пикселей', '{inside:.1f}% מהפיקסלים ששייכים לאריח נמצאים בתוך המתאר'),
    'Proposals: {candidates}. Manual review: {manual}. Open the original crop before checking a tile.': (
        'Предложено: {candidates} · На ручную проверку: {manual}. Откройте исходник перед отметкой.',
        'מועמדים: {candidates} · לבדיקה ידנית: {manual}. פתחו את חיתוך המקור לפני הסימון.'),
    'No eligible exclusions for this outline.': (
        'Для этого контура нет тайлов, предложенных к исключению.', 'אין מועמדים להחרגה עבור מתאר זה.'),
    'Original crop · keep measurable fibers': (
        'Исходник · сохраняйте измеримые волокна', 'חיתוך המקור · שמרו סיבים שאפשר למדוד'),
    'Original crop · check only when there are no measurable objects': (
        'Исходник · отметьте тайл без измеримых объектов', 'חיתוך המקור · סמנו רק אריחים ללא עצמים שאפשר למדוד'),
    'Confirmed tile exclusions: {count}': ('Подтверждено исключений: {count}', 'החרגות אריחים שאושרו: {count}'),
}
register_translations({key: pair[0] for key, pair in TEXT.items()}, hebrew={key: pair[1] for key, pair in TEXT.items()})

HELP = (
    'In Tiles, open Review by working area. Choose Working area for tiles wholly outside the outline, or Noisy area for tiles wholly inside it. Add at least three vertices on the whole TIFF. Save outline closes the shape and stores each mode separately for the source channel and plane. Review tiles shows proposals and tiles for manual review. Open an original crop to enable its checkbox. Check a tile only if it contains no measurable object. Tiles crossing the outline and tiles with saved protection stay active. Exclude checked tiles applies the decisions. Restore returns excluded tiles to measurements.',
    'На странице «Тайлы» откройте «Отбор по рабочей области». Выберите «Рабочая область» для тайлов целиком снаружи контура или «Шумная область» для тайлов целиком внутри. Поставьте не меньше трёх точек на обзоре целого TIFF. Кнопка «Сохранить контур» замыкает его и записывает в проект отдельно для каждого режима, канала и плоскости TIFF. «Проверить тайлы» показывает предложения и тайлы для ручной проверки. Откройте исходный фрагмент, чтобы появилась отметка. Отмечайте тайл только при отсутствии измеримых объектов. Тайлы, пересекающие контур, и тайлы с сохранённой защитой остаются активными. «Исключить отмеченные» применяет выбранные решения. «Вернуть» снова включает исключённые тайлы в измерения.',
    'במסך האריחים פתחו בדיקה לפי אזור העבודה. בחרו אזור העבודה לאריחים שנמצאים בשלמותם מחוץ למתאר, או אזור רועש לאריחים שנמצאים בשלמותם בתוכו. סמנו לפחות שלושה קודקודים על ה־TIFF השלם. שמירת המתאר סוגרת אותו ושומרת כל מצב בנפרד לערוץ ולמישור המקור. בדיקת אריחים מציגה מועמדים ואריחים לבדיקה ידנית. פתחו את חיתוך המקור כדי לאפשר סימון. סמנו רק אריח ללא עצם שאפשר למדוד. אריחים החוצים את המתאר ואריחים עם הגנה שמורה נשארים פעילים. החרגת המסומנים מחילה את ההחלטות שסומנו. שחזור מחזיר אריחים שהוחרגו למדידות.',
)
