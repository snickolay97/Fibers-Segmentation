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
    'Draw a new outline': ('Обвести заново', 'שרטוט מתאר חדש'),
    'Save outline and review tiles': ('Сохранить контур и проверить тайлы', 'שמירת המתאר ובדיקת האריחים'),
    'Confirm checked exclusions': ('Подтвердить отмеченные исключения', 'אישור החרגת האריחים המסומנים'),
    'Whole TIFF · click vertices around the working area.': (
        'Целый TIFF · поставьте точки вокруг рабочей области.', 'TIFF שלם · סמנו קודקודים סביב אזור העבודה.'),
    'Click vertices around the working area. Double-click or press Enter to close the outline.': (
        'Поставьте точки вокруг рабочей области. Замкните контур двойным щелчком или клавишей Enter.',
        'סמנו קודקודים סביב אזור העבודה. סגרו את המתאר בלחיצה כפולה או באמצעות Enter.'),
    'Reviewing the source pixels and tile ownership…': (
        'Проверяются исходные пиксели и их принадлежность тайлам…', 'נבדקים פיקסלי המקור והשיוך שלהם לאריחים…'),
    'Proposed exclusion': ('Предложение исключить', 'מועמד להחרגה'),
    'Keep · saved edit or annotation': ('Оставить · сохранённая правка или решение', 'שמירה · עריכה או החלטה שמורה'),
    'Keep · possible structure': ('Оставить · возможный объект', 'שמירה · עצם אפשרי'),
    'Keep · near or across the outline': ('Оставить · возле контура или на пересечении', 'שמירה · סמוך למתאר או חוצה אותו'),
    'Keep · bright area': ('Оставить · яркая область', 'שמירה · אזור בהיר'),
    'Tile {id} · {reason} · {inside:.1f}% inside': (
        'Тайл {id} · {reason} · {inside:.1f}% внутри', 'אריח {id} · {reason} · {inside:.1f}% בפנים'),
    '{count} proposed exclusions. Inspect each original crop before checking it.': (
        'Предложено исключений: {count}. Перед отметкой каждого тайла проверьте исходный фрагмент.',
        '{count} מועמדים להחרגה. בדקו את תמונת המקור של כל אריח לפני הסימון.'),
    'Original crop · leave unchecked if a measurable object is visible.': (
        'Исходный фрагмент · оставьте тайл без отметки, если виден измеримый объект.',
        'חיתוך המקור · השאירו את האריח ללא סימון אם נראה עצם שאפשר למדוד.'),
    'Confirmed tile exclusions: {count}': ('Подтверждено исключений: {count}', 'החרגות אריחים שאושרו: {count}'),
}
register_translations({key: pair[0] for key, pair in TEXT.items()}, hebrew={key: pair[1] for key, pair in TEXT.items()})

HELP = (
    'In Tiles, open Review by working area. Draw a closed outline on the whole source TIFF and save it. Select each proposed exclusion to inspect its original crop before checking it, then confirm the checked exclusions. Keep every fully visible measurable fiber, wherever it lies relative to the outline. Restore returns excluded tiles to measurements.',
    'На странице «Тайлы» откройте «Отбор по рабочей области». Замкните контур на целом исходном TIFF и сохраните его. Для каждого предложенного исключения откройте исходный фрагмент, отметьте тайл после проверки и подтвердите выбранные исключения. Сохраняйте каждое целиком видимое и измеримое волокно по обе стороны контура. Кнопка «Вернуть» возвращает тайлы в измерения.',
    'במסך האריחים פתחו בדיקה לפי אזור העבודה. סגרו מתאר על ה־TIFF השלם ושמרו אותו. פתחו את חיתוך המקור של כל מועמד, סמנו אותו לאחר הבדיקה ואשרו את ההחרגות המסומנות. שמרו כל סיב שלם שאפשר למדוד, משני צדי המתאר. שחזור מחזיר אריחים שהוחרגו למדידות.',
)
