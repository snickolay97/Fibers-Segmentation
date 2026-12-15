"""Control labels and diagnostics for single-file stack analysis."""
from .i18n import register_translations


METHOD_LABELS = {
    'plane': 'XY plane', 'max': 'Z maximum', 'mean': 'Z mean', 'sum': 'Z sum',
    'median': 'Z median', 'xz': 'XZ section', 'yz': 'YZ section',
    'profile_z': 'Z profile', 'profile_t': 'T profile',
}
ERRORS = {
    'changed': 'This TIFF changed. Open the file again.',
    'metadata': 'Check the OME dimensions, pixel sizes and file references. Use one self-contained TIFF.',
    'axes': 'Choose a series with explicit XY and optional C or S, Z and T axes.',
    'layout': 'Use a top-left TIFF with one XY plane per page and no missing or external pages.',
    'dtype': 'Use 8-, 16- or 32-bit integer data or float32.',
    'nonfinite': 'A plane contains NaN or infinite values. Check the original data.',
    'selection': 'Check C, Z, T and the region bounds.',
    'range': 'Choose an inclusive range in ascending order.',
    'memory': 'The estimated working arrays exceed {limit} MiB. Use fewer slices or a smaller image.',
    'profile_limit': 'Select at most {limit} samples for one profile.',
    'roi': 'The region cannot be represented as an ImageJ ROI. No files were published.',
}

TEXT = {
    'SoLoImage · TIFF stacks': ('SoLoImage · Стеки TIFF', 'SoLoImage · ערימות TIFF'),
    'Open TIFF…': ('Открыть TIFF…', 'פתיחת TIFF…'),
    'Close stack': ('Закрыть стек', 'סגירת הערימה'),
    'Cancel operation': ('Отменить операцию', 'ביטול הפעולה'),
    'Operation cancelled.': ('Операция отменена.', 'הפעולה בוטלה.'),
    'Select a TIFF file for read-only analysis.': (
        'Выберите файл TIFF для анализа в режиме чтения.', 'בחרו קובץ TIFF לניתוח בקריאה בלבד.'),
    'Series (from 0)': ('Серия (с нуля)', 'סדרה (החל מ־0)'),
    'Stack view': ('Вид стека', 'תצוגת הערימה'),
    'First {axis}': ('Начало по {axis}', '{axis} ראשון'),
    'Last {axis}': ('Конец по {axis}', '{axis} אחרון'),
    'ROI width, px': ('Ширина ROI, px', 'רוחב ROI בפיקסלים'),
    'ROI height, px': ('Высота ROI, px', 'גובה ROI בפיקסלים'),
    'Click the XY image to set the top-left pixel.': (
        'Щёлкните на снимке XY, чтобы задать левый верхний пиксель.',
        'לחצו בתמונת XY לבחירת הפיקסל השמאלי העליון.'),
    'XY plane': ('Плоскость XY', 'מישור XY'),
    'Z maximum': ('Максимум по Z', 'מקסימום לאורך Z'),
    'Z mean': ('Среднее по Z', 'ממוצע לאורך Z'),
    'Z sum': ('Сумма по Z', 'סכום לאורך Z'),
    'Z median': ('Медиана по Z', 'חציון לאורך Z'),
    'XZ section': ('Сечение XZ', 'חתך XZ'),
    'YZ section': ('Сечение YZ', 'חתך YZ'),
    'Z profile': ('Профиль по Z', 'פרופיל לאורך Z'),
    'T profile': ('Профиль по T', 'פרופיל לאורך T'),
    'Show result': ('Показать результат', 'הצגת התוצאה'),
    'Show XY': ('Показать XY', 'הצגת XY'),
    'Export result…': ('Экспорт результата…', 'ייצוא התוצאה…'),
    'Reading TIFF…': ('Чтение TIFF…', 'קריאת TIFF…'),
    'Exporting stack result…': ('Сохранение результата…', 'ייצוא התוצאה…'),
    'Displaying the XY plane. Choose Show result for the selected operation.': (
        'Сейчас показана плоскость XY. Нажмите «Показать результат» для выбранной операции.',
        'מוצג מישור XY. לקבלת הפלט של הפעולה שנבחרה לחצו על הצגת התוצאה.'),
    'Display range': ('Диапазон показа', 'טווח התצוגה'),
    'Mean intensity, DN': ('Средняя яркость, DN', 'עוצמה ממוצעת, DN'),
    'Exported to {folder}': ('Сохранено в {folder}', 'הייצוא נשמר ב־{folder}'),
    'Check the source file, TIFF compression and export folder.': (
        'Проверьте исходный файл, сжатие TIFF и папку экспорта.',
        'בדקו את קובץ המקור, דחיסת ה־TIFF ותיקיית הייצוא.'),
    ERRORS['changed']: ('Файл TIFF изменился. Откройте его заново.', 'קובץ TIFF השתנה. פתחו אותו מחדש.'),
    ERRORS['metadata']: (
        'Проверьте размеры OME, шаг пикселя и ссылки на файлы. Используйте один автономный TIFF.',
        'בדקו את ממדי OME, גודל הפיקסלים והקישורים לקבצים. השתמשו בקובץ TIFF עצמאי אחד.'),
    ERRORS['axes']: (
        'Выберите серию с явно заданными осями XY. Допустимы Z, T и одна из осей C или S.',
        'בחרו סדרה עם צירי XY מפורשים. ניתן לכלול Z ו־T וגם C או S.'),
    ERRORS['layout']: (
        'Нужен TIFF с началом вверху слева, одной плоскостью XY на странице и без внешних или пропущенных страниц.',
        'נדרש TIFF שמתחיל בפינה השמאלית העליונה עם מישור XY אחד לעמוד וללא עמודים חסרים או חיצוניים.'),
    ERRORS['dtype']: ('Нужны целые значения на 8, 16 или 32 бита либо float32.',
                      'נדרשים ערכים שלמים של 8, 16 או 32 סיביות או float32.'),
    ERRORS['nonfinite']: ('На плоскости есть NaN или бесконечность. Проверьте исходные данные.',
                          'במישור נמצאו ערכים של NaN או אינסוף. בדקו את נתוני המקור.'),
    ERRORS['selection']: ('Проверьте C, Z, T и границы области.', 'בדקו את C, Z, T ואת גבולות האזור.'),
    ERRORS['range']: ('Укажите диапазон по возрастанию, включая обе границы.',
                      'בחרו טווח בסדר עולה כולל שתי נקודות הקצה.'),
    ERRORS['memory']: (
        'Оценка размера рабочих массивов превышает {limit} МиБ. Сократите диапазон или размер изображения.',
        'גודל מערכי העבודה המוערך עולה על {limit} MiB. בחרו פחות חתכים או תמונה קטנה יותר.'),
    ERRORS['profile_limit']: ('Укажите до {limit} отсчётов на профиль.', 'בחרו עד {limit} דגימות לפרופיל.'),
    ERRORS['roi']: ('Область не помещается в формат ImageJ ROI. Файлы не сохранены.',
                    'לא ניתן לייצג את האזור בתור ROI של ImageJ. הקבצים לא נשמרו.'),
}
register_translations({k: v[0] for k, v in TEXT.items()}, hebrew={k: v[1] for k, v in TEXT.items()})
