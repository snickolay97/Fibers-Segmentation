"""Shared labels for the mask editor, its settings and paired draft validation."""
from .i18n import register_translations


TILE_SETTINGS = {
    'export_native_dataset': ('Export dataset at native size',
                              'Keep original region sizes instead of a common square for training images and masks.'),
    'annotate_native_tiles': ('Annotate at native tile size',
                              'Open full tiles without model padding or reduction. Masks always keep native coordinates.'),
    'compare_tile_pixels': ('Compare before and after filtering',
                            'Show the other pixel variant and its saved masks alongside the editable tile.'),
    'confirm_on_both_tiles': ('Save on both tiles when confirming',
                              'Confirm mask and class saves the selected object on both pixel variants.'),
}

_TEXT = {
    'Export dataset at native size': ('Экспортировать датасет в исходном размере', 'ייצוא מערך הנתונים בגודל המקורי'),
    'Keep original region sizes instead of a common square for training images and masks.': (
        'Сохранить размеры каждой области без приведения изображений и масок к общему квадрату.',
        'שמירת גודל כל אזור ללא התאמת התמונות והמסכות לריבוע אחיד לאימון.'),
    'Annotate at native tile size': ('Размечать тайлы в исходном размере', 'סימון אריחים בגודל המקורי'),
    'Open full tiles without model padding or reduction. Masks always keep native coordinates.': (
        'Открывать целые тайлы без полей и уменьшения до сетки модели. Маски всегда сохраняются в исходных координатах.',
        'פתיחת אריחים שלמים ללא ריפוד או הקטנה לרשת המודל. המסכות תמיד נשמרות בקואורדינטות המקוריות.'),
    'Compare before and after filtering': ('Сравнить до и после фильтров', 'השוואה לפני ואחרי סינון'),
    'Show the other pixel variant and its saved masks alongside the editable tile.': (
        'Показать рядом с рабочим тайлом второй вариант и его сохранённые маски.',
        'הצגת הגרסה האחרת והמסכות השמורות שלה לצד האריח שבעריכה.'),
    'Save on both tiles when confirming': ('При подтверждении сохранять на обоих тайлах',
                                           'שמירה בשני האריחים בעת אישור'),
    'Confirm mask and class saves the selected object on both pixel variants.': (
        'Кнопка «Подтвердить маску и класс» сохраняет выбранный объект на обоих вариантах тайла.',
        'אישור מסכה ומחלקה שומר את העצם שנבחר בשתי הגרסאות של האריח.'),
    'Edit the other tile': ('Размечать другой вариант', 'עריכת הגרסה האחרת'),
    'Save the current draft and switch the image used for SAM and drawing.': (
        'Сохранить текущий черновик и сменить изображение для SAM и рисования.',
        'שמירת הטיוטה הנוכחית והחלפת התמונה עבור SAM וציור.'),
    'Editing · {variant}': ('Разметка · {variant}', 'עריכה · {variant}'),
    'View only · {variant}': ('Просмотр · {variant}', 'תצוגה בלבד · {variant}'),
    'Before · masks {shown}/{total}': ('До · маски {shown}/{total}', 'לפני · מסכות {shown}/{total}'),
    'After · masks {shown}/{total}': ('После · маски {shown}/{total}', 'אחרי · מסכות {shown}/{total}'),
    'Show all masks': ('Показать все маски', 'הצגת כל המסכות'),
    'Hide all masks': ('Скрыть все маски', 'הסתרת כל המסכות'),
    'Show or hide individual object masks in this view. Saved annotations stay unchanged.': (
        'Показать или скрыть отдельные маски объектов в этом окне. Сохранённая разметка не изменится.',
        'הצגה או הסתרה של מסכות עצמים בודדות בתצוגה זו. התיוגים השמורים נשארים ללא שינוי.'),
    'The two variants do not share the same native grid and valid pixels. Reopen the tile.': (
        'У вариантов тайла различаются координаты или допустимые пиксели. Откройте тайл заново.',
        'הקואורדינטות או הפיקסלים התקפים של שתי הגרסאות שונים. פתחו שוב את האריח.'),
    'This mask overlaps another object on the other tile. Check both drafts.': (
        'На втором тайле маска пересекается с другим объектом. Проверьте оба черновика.',
        'המסכה חופפת לעצם אחר באריח השני. בדקו את שתי הטיוטות.'),
    'The other mask was edited separately. Check both drafts before replacing it.': (
        'Маску на втором тайле изменили отдельно. Проверьте оба черновика перед заменой.',
        'המסכה השנייה נערכה בנפרד. בדקו את שתי הטיוטות לפני החלפתה.'),
    'A draft is already on disk. Choose Save changes to complete the project history.': (
        'Черновик уже на диске. Нажмите «Сохранить изменения», чтобы завершить запись в историю проекта.',
        'הטיוטה כבר נשמרה בדיסק. בחרו ״שמירת השינויים״ כדי להשלים את הרישום בהיסטוריית הפרויקט.'),
    'Selected mask saved on both tiles.': ('Выбранная маска сохранена на обоих тайлах.',
                                            'המסכה שנבחרה נשמרה בשני האריחים.'),
    'Could not save on both tiles. {reason}': ('Не удалось сохранить на обоих тайлах. {reason}',
                                                'השמירה בשני האריחים נכשלה. {reason}'),
    'Editing draft saved. Check the other tile and retry. {reason}': (
        'Рабочий черновик сохранён. Проверьте второй тайл и повторите перенос. {reason}',
        'הטיוטה שבעריכה נשמרה. בדקו את הגרסה האחרת ונסו שוב. {reason}'),
    'Finish or cancel the SAM request first.': ('Сначала завершите или отмените запрос SAM.',
                                                'תחילה סיימו או בטלו את בקשת SAM.'),
}
register_translations({key: pair[0] for key, pair in _TEXT.items()},
                      hebrew={key: pair[1] for key, pair in _TEXT.items()})
