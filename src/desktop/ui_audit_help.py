"""Workflow and recovery notes shared by the multilingual desktop manual."""

NOTES = {
    'tiles': (
        'Select rows or enter tile IDs, for example 4, 12-18. Typing IDs clears the selection. Selecting rows or changing datasets clears the input. Check every ID and use a hyphen for ranges. If any entry is invalid or absent, no tiles are moved.',
        'Выделите строки или введите номера тайлов, например 4, 12-18. Ввод номеров снимает выделение. Выбор строк и смена набора очищают поле. Проверьте каждый номер и используйте дефис для диапазонов. Если в списке есть ошибка или отсутствующий номер, все тайлы останутся на месте.',
        'בחרו שורות או הזינו מספרי אריחים, למשל 4, 12-18. הקלדה מבטלת את הבחירה. בחירת שורות או מעבר למערך אחר מנקים את השדה. בדקו כל מספר והשתמשו במקף לטווחים. אם יש טעות או מספר שאינו במערך, אף אריח לא יועבר.'),
    'recovery': (
        'If preparation stops unexpectedly, the app marks unfinished datasets as interrupted after the worker exits. Check the log and restart the incomplete stage. Completed datasets remain available.',
        'Если подготовка внезапно остановилась, после завершения рабочего процесса приложение пометит незавершённые наборы как прерванные. Проверьте журнал и повторите незавершённый этап. Готовые наборы останутся доступны.',
        'אם ההכנה נעצרה במפתיע, עם סיום תהליך העיבוד היישום יסמן אילו מערכים לא הושלמו. בדקו את היומן והפעילו שוב את השלב שנקטע. המערכים שהושלמו יישארו זמינים.'),
    'settings': (
        'In manual mode, leave the pixel size blank in Settings or enter 0 to measure in source pixels. A positive size in µm/px applies to the batch. In automatic mode, Help shows the selected TIFF’s scale. Each image uses its own metadata.',
        'В ручном режиме оставьте размер пикселя пустым в настройках или введите 0 для измерений в пикселях исходника. Положительный масштаб в мкм/пикс. применяется ко всей партии. В автоматическом режиме справка показывает масштаб выбранного TIFF. Каждый снимок использует собственные метаданные.',
        'במצב ידני השאירו את גודל הפיקסל ריק בהגדרות או הזינו 0 למדידה בפיקסלי המקור. ערך חיובי במיקרומטר לפיקסל חל על כל האצווה. במצב אוטומטי העזרה מציגה את הכיול של קובץ ה־TIFF שנבחר. כל תמונה משתמשת במטא־נתונים שלה.'),
    'results': (
        'The gallery and Results use the same verified table. If the saved CSV fails verification, restore the complete measurement version from a backup or repeat the measurement. Keep the original files for inspection.',
        'Галерея и «Результаты» используют одну проверенную таблицу. Если сохранённый CSV не прошёл проверку, восстановите версию измерений целиком из резервной копии или повторите измерение. Сохраните исходные файлы для проверки.',
        'הגלריה והתוצאות מציגות את אותה טבלה לאחר אימות. אם אימות קובץ ה־CSV נכשל, שחזרו את גרסת המדידה המלאה מגיבוי או מדדו שוב. שמרו את הקבצים המקוריים לבדיקה.'),
}
