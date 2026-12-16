"""Labels for the batch recipe editor, review stop and file status report."""
from .classic_text import ERRORS
from .i18n import register_translations, tr

_TITLE = 'SoLoImage · Recipes'
_TEXT = {
    _TITLE: ('SoLoImage · Рецепты', 'SoLoImage · מתכונים'),
    'Recipe actions': ('Действия рецепта', 'פעולות המתכון'),
    'Select original plane': ('Выбрать исходную плоскость', 'בחירת מישור המקור'),
    'Channel index': ('Индекс канала', 'אינדקס ערוץ'),
    'Plane index': ('Индекс плоскости', 'אינדקס מישור'),
    'Rectangle, px (X1, Y1 excluded)': (
        'Прямоугольник, px (без X1 и Y1)', 'מלבן בפיקסלים (ללא X1 ו־Y1)'),
    'Subtract background': ('Вычесть фон', 'החסרת רקע'),
    'Filter signal': ('Сгладить сигнал', 'סינון עוצמה'),
    'Apply threshold': ('Применить порог', 'הפעלת סף'),
    'Edit binary mask': ('Изменить бинарную маску', 'עריכת מסכה בינארית'),
    'Find components': ('Найти компоненты', 'איתור רכיבים'),
    'Stop to approve objects': ('Остановиться для проверки объектов', 'עצירה לאישור עצמים'),
    'Measure original signal and geometry': ('Измерить исходную яркость и геометрию', 'מדידת עוצמת המקור והגאומטריה'),
    'Export CSV, TIFF and manifest': ('Выгрузить CSV, TIFF и манифест', 'ייצוא CSV,‏ TIFF ומניפסט'),
    'Open recipe…': ('Открыть рецепт…', 'פתיחת מתכון…'),
    'Save recipe…': ('Сохранить рецепт…', 'שמירת מתכון…'),
    'Check files': ('Проверить файлы', 'בדיקת קבצים'),
    'Run checked…': ('Обработать отмеченные…', 'עיבוד הקבצים המסומנים…'),
    'File report…': ('Отчёт по файлам…', 'דוח קבצים…'),
    'Project source': ('Исходник проекта', 'מקור בפרויקט'),
    'Native plane': ('Исходная плоскость', 'מישור מקור'),
    'Scale X × Y': ('Масштаб X × Y', 'כיול X × Y'),
    'Result or reason': ('Результат или причина', 'תוצאה או סיבה'),
    'Check files before running. This reads the original files without writing results.': (
        'Сначала проверьте файлы. Программа прочитает исходники без записи результатов.',
        'בדקו את הקבצים לפני ההפעלה. קובצי המקור ייקראו בלי לשמור תוצאות.'),
    'Add images to the project first.': ('Сначала добавьте изображения в проект.', 'תחילה הוסיפו תמונות לפרויקט.'),
    'Checking original files…': ('Проверка исходных файлов…', 'בדיקת קובצי המקור…'),
    'Ready to run': ('Можно обработать', 'מוכן לעיבוד'),
    '{ready} / {total} files ready. Choose the same export folder to resume.': (
        'Готово к обработке {ready} из {total}. Для продолжения выберите ту же папку экспорта.',
        'קבצים מוכנים לעיבוד {ready} מתוך {total}. להמשך בחרו באותה תיקיית ייצוא.'),
    'New or previous export folder': ('Новая или прежняя папка экспорта', 'תיקיית ייצוא חדשה או קודמת'),
    'Export folder · {path}': ('Папка экспорта · {path}', 'תיקיית ייצוא · {path}'),
    'Reused · {name}': ('Уже готово · {name}', 'שימוש חוזר · {name}'),
    'Saved · {name}': ('Записано · {name}', 'נשמר · {name}'),
    'Review skipped': ('Проверка пропущена', 'דילוג בבדיקה'),
    'Batch stopped': ('Обработка остановлена', 'העיבוד נעצר'),
    'Review file · {name}': ('Проверка файла · {name}', 'בדיקת קובץ · {name}'),
    'Approve the objects to measure. Select a row or click a mask to locate it.': (
        'Отметьте объекты для измерения. Выберите строку или щёлкните по маске, чтобы найти объект.',
        'סמנו את העצמים למדידה. בחרו שורה או לחצו על המסכה לאיתור עצם.'),
    'No objects passed the filters. Continue to save an empty table.': (
        'Нет объектов, прошедших фильтры. Продолжите, чтобы сохранить пустую таблицу.',
        'אין עצמים שעברו את הסינון. המשיכו לשמירת טבלה ריקה.'),
    'Candidate masks': ('Маски кандидатов', 'מסכות מועמדים'),
    'Approve all': ('Отметить все объекты', 'אישור הכול'),
    'Clear approvals': ('Снять все отметки', 'ביטול כל האישורים'),
    'Measure approved': ('Измерить отмеченные', 'מדידת המסומנים'),
    'Save empty table': ('Сохранить пустую таблицу', 'שמירת טבלה ריקה'),
    'Skip file': ('Пропустить файл', 'דילוג על הקובץ'),
    'Stop batch': ('Остановить серию', 'עצירת סדרת העיבוד'),
}

_REASONS = {
    'recipe_invalid': ('Invalid recipe, action order or version.', 'Проверьте рецепт, порядок действий и версию.',
                       'בדקו את המתכון, סדר הפעולות והגרסה.'),
    'recipe_bounds': ('Check the rectangle against the source dimensions.', 'Проверьте границы прямоугольника на исходнике.',
                      'בדקו את גבולות המלבן בתמונת המקור.'),
    'recipe_changed': ('Source changed. Check the original and repeat the file check.',
                       'Исходник изменился. Проверьте оригинал и повторите проверку файлов.',
                       'המקור השתנה. בדקו את המקור וחזרו על בדיקת הקבצים.'),
    'recipe_missing': ('Source file missing.', 'Файл исходника отсутствует.', 'קובץ המקור חסר.'),
    'recipe_channel': ('Channel unavailable.', 'Канал отсутствует.', 'הערוץ אינו זמין.'),
    'recipe_plane': ('Plane unavailable.', 'Плоскость отсутствует.', 'המישור אינו זמין.'),
    'recipe_decode': ('Full decoding exceeds 64 MiB. Use an uncompressed TIFF with memory mapping.',
                      'Для распаковки нужно более 64 МиБ. Используйте несжатый TIFF с прямым доступом к пикселям.',
                      'פענוח מלא דורש יותר מ־64 MiB. השתמשו בקובץ TIFF לא דחוס התומך במיפוי לזיכרון.'),
    'recipe_read': ('Check the source, recipe and output folder.', 'Проверьте исходник, рецепт и папку экспорта.',
                    'בדקו את המקור, המתכון ותיקיית הייצוא.'),
    'recipe_destination': ('Choose an existing export folder.', 'Выберите существующую папку экспорта.',
                           'בחרו תיקיית ייצוא קיימת.'),
    'recipe_count': ('Too many objects. Reduce the region or tighten the filters.',
                     'Слишком много объектов. Уменьшите область или уточните отбор.',
                     'עצמים רבים מדי. הקטינו את האזור או הקשיחו את הסינון.'),
    'recipe_review': ('Check the approved IDs.', 'Проверьте номера отмеченных объектов.', 'בדקו את מספרי העצמים שאושרו.'),
    'classic_limit': ('Reduce the rectangle or filter radius.', 'Уменьшите прямоугольник или радиус фильтра.',
                      'הקטינו את המלבן או את רדיוס המסנן.'),
}
_TEXT.update({en: (ru, he) for en, ru, he in _REASONS.values()})
register_translations({en: pair[0] for en, pair in _TEXT.items()},
                      hebrew={en: pair[1] for en, pair in _TEXT.items()})


def reason(error):
    code = str(error)
    if code in _REASONS:
        return tr(_REASONS[code][0])
    if code in ERRORS:
        return tr(ERRORS[code])
    return tr(_REASONS['recipe_read'][0]) + ' ' + code[:350]
