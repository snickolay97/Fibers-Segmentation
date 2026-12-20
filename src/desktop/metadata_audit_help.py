"""Localized notes for OME metadata and linked TIFF planes."""

NOTES = {
    'sources': (
        'OME-XML must fit within 16 MiB in UTF-8, 64 nested levels, 200,000 elements and 1,000,000 attributes. Namespace URIs are limited to 1,024 bytes and expanded names to 64 MiB in total. DTDs and custom entities are unsupported. For linked planes, use relative paths to files in the source folder or its subfolders. If metadata is rejected or the project needs a portable copy, export a single TIFF with all planes and check the axes and physical scale again.',
        'Ограничения OME-XML составляют 16 МиБ в UTF-8, 64 уровня вложенности, 200 000 элементов и 1 000 000 атрибутов. Для URI пространства имён предел равен 1024 байтам, для всех развёрнутых имён вместе — 64 МиБ. DTD и пользовательские сущности не поддерживаются. Для связанных плоскостей используйте относительные пути внутри папки исходника и её подпапок. Если метаданные отклонены или нужна переносимая копия, экспортируйте все плоскости в один TIFF и заново проверьте оси и масштаб.',
        'מגבלות OME-XML הן 16 MiB בקידוד UTF-8, עומק של 64 רמות, 200,000 רכיבים ו־1,000,000 מאפיינים. האורך המרבי של URI למרחב שמות הוא 1,024 בתים ושל כל השמות המורחבים יחד הוא 64 MiB. אין תמיכה ב־DTD או בישויות מותאמות אישית. למישורים מקושרים השתמשו בנתיבים יחסיים בתוך תיקיית המקור ותיקיות המשנה שלה. אם המטא־נתונים נדחו או שנדרש עותק נייד, ייצאו את כל המישורים לקובץ TIFF יחיד ובדקו שוב את הצירים וקנה המידה.'),
    'stack_viewer': (
        'The stack viewer reads planes in one file. An OME reference to the same file is valid. For a stack split across files, export all planes to one TIFF before opening it. The OME-XML limits are listed under Sources.',
        'Просмотр стеков читает плоскости одного файла. Допустимы ссылки OME на этот же файл. Если стек разделён между файлами, сначала экспортируйте все плоскости в один TIFF. Ограничения OME-XML указаны в разделе «Исходники».',
        'מציג הערימות קורא מישורים מקובץ יחיד. הפניית OME לאותו קובץ תקינה. אם הערימה מחולקת בין קבצים, ייצאו תחילה את כל המישורים לקובץ TIFF אחד. מגבלות OME-XML מופיעות בפרק המקורות.'),
    'roi_manager': (
        'For measurements across channels, keep the planes in one TIFF. Confirming alignment cannot override invalid OME-XML or links to planes in other files.',
        'Для измерений по нескольким каналам храните плоскости в одном TIFF. Подтверждение совмещения не отменяет проверку OME-XML и запрет на ссылки на плоскости из других файлов.',
        'למדידות בין ערוצים שמרו את כל המישורים בקובץ TIFF אחד. אישור היישור אינו עוקף את בדיקת OME-XML או את האיסור על הפניות למישורים בקבצים אחרים.'),
}
