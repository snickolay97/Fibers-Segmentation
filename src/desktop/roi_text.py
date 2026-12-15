"""Localized controls and recovery messages for the shared region manager."""
from .i18n import register_translations

_TEXT = {
    'Regions…': ('Области…', 'אזורים…'),
    'Close regions': ('Закрыть области', 'סגירת אזורים'),
    'Regions of interest': ('Области интереса', 'אזורי עניין'),
    'Source grid': ('Исходная сетка', 'רשת המקור'),
    'Preview channel': ('Канал просмотра', 'ערוץ תצוגה'),
    'Show C {channel}': ('Показать C {channel}', 'הצגת C {channel}'),
    'Intensity histogram…': ('Гистограмма яркости…', 'היסטוגרמת עוצמה…'),
    'Close histogram': ('Закрыть гистограмму', 'סגירת היסטוגרמה'),
    'Point to a bar or use the arrow keys. Export this row and exact DN counts.': (
        'Наведите курсор на столбец или используйте стрелки. Экспорт сохранит эту строку и точные частоты значений DN.',
        'הצביעו על עמודה או השתמשו בחצים. הייצוא שומר את השורה הזו ואת השכיחויות המדויקות של ערכי DN.'),
    'Scale bar PNG…': ('PNG с масштабной линейкой…', 'PNG עם סרגל קנה מידה…'),
    'Save a preview copy with a horizontal scale bar.': (
        'Сохранить копию обзора с горизонтальной масштабной линейкой.',
        'שמירת עותק של התצוגה המקדימה עם סרגל קנה מידה אופקי.'),
    'Set a scale to export an illustrated preview.': (
        'Для экспорта иллюстрации задайте масштаб.', 'כדי לייצא תמונה עם סרגל יש להגדיר קנה מידה.'),
    'The image is too narrow or its scale is out of range.': (
        'Изображение слишком узкое или масштаб вне рабочего диапазона.',
        'התמונה צרה מדי או שקנה המידה מחוץ לטווח.'),
    'Could not save the PNG illustration.': ('Не удалось сохранить иллюстрацию PNG.', 'שמירת תמונת PNG נכשלה.'),
    'This row does not belong to the measured region set.': (
        'Строка не принадлежит измеренному набору областей.', 'השורה אינה שייכת לקבוצת האזורים שנמדדה.'),
    'Region set': ('Набор областей', 'קבוצת אזורים'),
    'Open version…': ('Открыть версию…', 'פתיחת גרסה…'),
    'Save set': ('Сохранить набор', 'שמירת קבוצה'),
    'Import…': ('Импорт…', 'ייבוא…'),
    'Combine': ('Объединить', 'איחוד'),
    'Intersect': ('Пересечь', 'חיתוך'),
    'Edit region…': ('Свойства…', 'מאפייני אזור…'),
    'Remove from set': ('Убрать из набора', 'הסרה מהקבוצה'),
    'Region name': ('Название области', 'שם האזור'),
    'Region group': ('Группа областей', 'קבוצת אזורים'),
    'Outline color…': ('Цвет контура…', 'צבע המתאר…'),
    'Exact mask': ('Точная маска', 'מסכה מדויקת'),
    'Select all regions': ('Выбрать все области', 'בחירת כל האזורים'),
    'Selected {n} of {total}': ('Выбрано {n} из {total}', 'נבחרו {n} מתוך {total}'),
    'Select rows to measure. Checkboxes show or hide outlines.': (
        'Выделите строки для измерения. Флажки управляют видимостью контуров.',
        'בחרו שורות למדידה. תיבות הסימון שולטות בהצגת המתאר.'),
    'Channels to measure': ('Каналы измерения', 'ערוצים למדידה'),
    'Strip width, px': ('Ширина полосы, px', 'רוחב רצועה, px'),
    'Bilinear': ('Билинейная', 'דו־ליניארית'),
    'Nearest pixel': ('Ближайший пиксель', 'פיקסל קרוב'),
    'Profile interpolation': ('Интерполяция профиля', 'אינטרפולציה של הפרופיל'),
    'Set scale…': ('Задать масштаб…', 'הגדרת קנה מידה…'),
    'Restore the TIFF pixel sizes': ('Вернуть масштаб TIFF', 'שחזור גודל הפיקסל מה־TIFF'),
    'Known length, µm': ('Известная длина, мкм', 'אורך ידוע, מיקרומטר'),
    'Pixel units only': ('Только пиксели', 'פיקסלים בלבד'),
    'Reference line': ('По отрезку', 'לפי קטע'),
    'Apply {value} µm/px to both axes for this set?': (
        'Применить {value} мкм/px к обеим осям этого набора?',
        'להחיל {value} מיקרומטר לפיקסל בשני הצירים בקבוצה זו?'),
    'Measure': ('Измерить', 'מדידה'),
    'Select regions and channels. Use an odd strip width from 1 to 101 px.': (
        'Выберите области и каналы. Ширина полосы должна быть нечётной, от 1 до 101 px.',
        'בחרו אזורים וערוצים. רוחב הרצועה צריך להיות אי־זוגי בין 1 ל־101 פיקסלים.'),
    'Bind these regions to {file}, preview channel {c}, plane {p}? Check the overlay before measuring.': (
        'Привязать области к {file} на плоскости {p}? Канал просмотра {c}. Перед измерением проверьте наложение.',
        'לשייך אזורים אל {file}, ערוץ תצוגה {c}, מישור {p}? בדקו את המיקום לפני המדידה.'),
    'I verified spatial alignment. Continue?': (
        'Подтверждаете, что проверили совмещение каналов?', 'האם בדקתם שהערוצים חופפים ורוצים להמשיך?'),
    'Discard unsaved changes to this set?': (
        'Отказаться от несохранённых изменений набора?', 'לוותר על שינויים שלא נשמרו בקבוצה?'),
    'Working with regions…': ('Обработка областей…', 'עיבוד אזורים…'),
    'Close the running task or reopen the source in the active project.': (
        'Дождитесь окончания задачи или заново откройте исходник в текущем проекте.',
        'המתינו לסיום הפעולה או פתחו שוב את המקור במיזם הפעיל.'),
    'Check the image, selection and region parameters.': (
        'Проверьте снимок, выделение и параметры областей.', 'בדקו את התמונה, הבחירה והגדרות האזורים.'),
    'Choose regions from one creation channel.': (
        'Выберите области, созданные в одном канале.', 'בחרו אזורים שנוצרו באותו ערוץ.'),
    'Skipped regions ({n})': ('Пропущено областей ({n})', 'אזורים שדולגו ({n})'),
    'Saved {name}': ('Сохранено · {name}', 'נשמר · {name}'),
    'Choose a new file. Existing files are preserved.': (
        'Укажите новое имя файла. Существующие файлы сохраняются.', 'בחרו שם קובץ חדש. קבצים קיימים נשמרים.'),
    'Region measurements': ('Измерения областей', 'מדידות אזורים'),
    'Draw a region or import a set.': ('Нарисуйте область или импортируйте набор.', 'ציירו אזור או ייבאו קבוצה.'),
    'This measurement uses the selected rows, including hidden outlines.': (
        'Измеряются выделенные строки, включая скрытые контуры.',
        'המדידה כוללת את כל השורות שנבחרו, גם כשהמתאר מוסתר.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})
