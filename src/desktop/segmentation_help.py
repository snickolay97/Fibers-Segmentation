"""Equivalent instructions for reviewing masks, union corrections and analysis."""

SEGMENT = (
    'In Segmentation, use the Tile field or arrows to choose a tile. Native shows the source-scale image when available and Model shows the model grid. Objects shows exact measured masks with object IDs.',
    'В «Сегментации» выберите тайл в поле «Тайл» или стрелками. Native показывает изображение в исходном масштабе, если оно доступно. «Модель» показывает сетку модели, а «Объекты» — точные измеренные маски с номерами.',
    'בפילוח בחרו אריח בשדה אריח או בחצים. מקור מציג את התמונה בקנה המידה המקורי אם היא זמינה, ומודל מציג את רשת המודל. אובייקטים מציג מסכות מדידה מדויקות ומספרי עצמים.'
)
SAM_MASKS = (
    'Use SAM masks… on a selected tile to propose masks with a pretrained model. For a project TIFF, use SAM masks… on Sources. In the editor sidebar, choose a model, click Use installed weights and choose a SAM mode. Review the proposals before accepting them as objects.',
    'Чтобы получить предложения масок от готовой модели, выберите тайл и нажмите «Маски с SAM…». Для TIFF проекта откройте «Маски с SAM…» в «Исходниках». В боковой панели редактора выберите модель, нажмите «Выбрать установленные веса» и задайте «Режим SAM». Проверьте предложения перед тем, как принять их как объекты.',
    'השתמשו במסכות עם SAM… באריח הנבחר כדי לקבל הצעות למסכות ממודל מאומן. עבור TIFF בפרויקט השתמשו במסכות עם SAM… בתמונות מקור. בסרגל הצד של העורך בחרו מודל, לחצו על בחירת משקולות מותקנות ובחרו מצב SAM. בדקו את ההצעות לפני אישורן כעצמים.',
)
REVIEW_PANEL = (
    'Check masks in the Measured masks list or click them in Objects. All and Clear work on the active tile. Turn Show object IDs off to inspect the masks without number labels. Scroll the Edit masks section for drawing, merging, connecting, editing separately, deleting and undoing. Trace new object opens Objects so you can draw a contour directly on the tile. Open object labeling at the bottom opens the gallery for manual classification.',
    'Отмечайте маски в списке «Измеренные маски» или щёлкайте по ним во вкладке «Объекты». Команды «Все» и «Сброс» действуют на активном тайле. Снимите флажок «Показать номера объектов», чтобы рассмотреть маски без номеров. Прокрутите раздел «Правка масок» для обводки, объединения, соединения, раздельного редактирования, удаления и отмены. Кнопка «Обвести новый объект» открывает вкладку «Объекты» для рисования контура прямо на снимке тайла. Кнопка «Открыть разметку объектов» внизу открывает галерею для ручного назначения классов.',
    'סמנו מסכות ברשימת מסכות מדידה או לחצו עליהן באובייקטים. הכול וניקוי פועלים באריח הפעיל. בטלו הצגת מספרי אובייקטים כדי לבדוק את המסכות בלי תוויות מספריות. גללו את עריכת מסכות כדי לשרטט, לאחד, לחבר, לערוך בנפרד, למחוק ולבטל. שרטוט עצם חדש פותח את אובייקטים כדי לסמן מתאר ישירות בתמונת האריח. פתיחת תיוג אובייקטים בתחתית פותחת את הגלריה לסיווג ידני.'
)
LABELING = (
    'On Object labeling, inspect the saved object crops and use the six type buttons or keys 1–6. Open the object’s tile to inspect its exact highlighted mask. Model training is the next page. The last Results page contains charts, the feature table, and CSV, Excel and ML exports.',
    'В «Разметке объектов» просмотрите сохранённые фрагменты и назначьте тип одной из шести кнопок или клавишей 1–6. Откройте тайл объекта для проверки точной подсвеченной маски. Далее находится «Обучение модели». Последняя страница «Результаты» содержит графики, таблицу признаков и экспорт CSV, Excel и набора для ML.',
    'בתיוג אובייקטים בדקו את חיתוכי האובייקטים השמורים ושייכו סוג באחד מששת הכפתורים או במקשים 1–6. פתחו את אריח האובייקט לבדיקת המסכה המדויקת המודגשת. אימון מודל הוא הדף הבא. הדף האחרון, תוצאות, מכיל תרשימים, טבלת תכונות וייצוא CSV, Excel וחבילת ML.'
)
LABELING_FILTERS = (
    'In Object gallery, Classified only shows objects with saved manual classes; Unclassified only shows objects without them. The filters are mutually exclusive; clear both to see all objects. Tile and search filters also apply. For example, Classified only plus the search Fiber shows reviewed fibers. Use the visible arrow icons to move through the filtered objects. Below Unclassified, Save mask for model review adds the selected unclassified object to a persistent pool without assigning a class. Choose that pool in Model training → Review new objects. The adjacent question mark explains selection, version limits and previews.',
    'В «Галерее объектов» фильтр «Только с классом» показывает объекты с сохранённой ручной разметкой, «Только без класса» — без неё. Фильтры взаимоисключающие; снимите оба, чтобы видеть всё. Фильтры тайла и поиска действуют одновременно. Например, «Только с классом» и поиск «Волокно» покажут размеченные волокна. Кнопки со стрелками переходят по отфильтрованным объектам. Под кнопкой «Без класса» флажок «Сохранить маску на проверку модели» добавляет выбранный объект без класса в постоянную подборку. Выберите её в «Обучение модели → Проверка новых объектов…». Знак вопроса рядом объясняет отбор, ограничения версий и просмотр.',
    'בגלריית העצמים רק מסווגים מציג עצמים עם מחלקה ידנית שמורה ורק ללא סיווג מציג עצמים בלעדיה. המסננים הדדיים; נקו את שניהם להצגת הכול. מסנני האריח והחיפוש פועלים יחד. לדוגמה, רק מסווגים עם חיפוש סיב מציג סיבים שסווגו. כפתורי החצים עוברים בין העצמים המסוננים. מתחת לללא סיווג שמירת מסכה לבדיקת המודל מוסיפה את העצם לקבוצה קבועה בלי להקצות מחלקה. בחרו בה באימון מודל ← בדיקת עצמים חדשים. סימן השאלה מסביר בחירה, מגבלות גרסה ותצוגות.',
)
FINAL = (
    'On the last Results page, choose Charts or Feature table. Charts use all current measured objects of the selected dataset, including unclassified objects. Export visible rows follows this page’s own table filters; Export full table and Excel export all current rows. The ML bundle includes only objects with reviewed manual types.',
    'На последней странице «Результаты» выберите «Графики» или «Таблица признаков». Графики используют все актуальные измеренные объекты выбранного набора, включая объекты без класса. Экспорт видимых строк учитывает фильтры таблицы этой страницы; вся таблица и Excel содержат все актуальные строки. Набор для ML включает только объекты с проверенными ручными типами.',
    'בדף האחרון, תוצאות, בחרו תרשימים או טבלת תכונות. התרשימים משתמשים בכל האובייקטים שנמדדו ועדכניים במערך הנבחר, גם ללא סיווג. ייצוא שורות גלויות משתמש במסנני הטבלה בדף זה; ייצוא מלא ו־Excel כוללים את כל השורות העדכניות. חבילת ML כוללת רק אובייקטים עם סוגים ידניים שנבדקו.'
)
COMPARE = (
    'Open Compare to see Native on the left and Objects on the right. Drag the divider to resize the views. The position is saved with the workspace layout. Each image has its own zoom and pan. When a mask edit finishes, Objects reloads the measurement overlays while the unchanged tile image stays in place. A saved pixel edit replaces the tile image and requires a fresh measurement before its masks can be shown.',
    'Откройте «Сравнить», чтобы слева видеть Native, а справа — «Объекты». Перетащите разделитель, чтобы изменить размеры панелей. Положение сохраняется вместе с компоновкой. Масштаб и прокрутка настраиваются отдельно. После правки маски обновляются измеренные маски поверх тайла, а само изображение остаётся на месте. Сохранение правки пикселей заменяет изображение тайла и требует нового измерения для просмотра масок.',
    'פתחו השוואה כדי להציג את המקור משמאל ואת האובייקטים מימין. גררו את המחיצה כדי לשנות את גודל החלוניות. המיקום נשמר עם פריסת סביבת העבודה. לכל תמונה יש הגדלה והזזה עצמאיות. לאחר עריכת מסכה שכבות המדידה מתעדכנות ותמונת האריח הקיימת נשארת במקום. שמירת עריכת פיקסלים מחליפה את תמונת האריח ודורשת מדידה חדשה להצגת המסכות.',
)
MERGE = (
    (
        'To correct a split, open Objects, click each part or check its ID in the list, then choose Merge masks. At least two different objects from one active tile are required. The gold preview identifies the selection. Click a part again to deselect it, or choose Clear to remove all checks.',
        'Чтобы исправить разделение, откройте «Объекты», щёлкните по каждой части или отметьте её номер в списке и нажмите «Объединить маски». Нужны минимум два разных объекта одного активного тайла. Выбранные части подсвечены золотым. Щёлкните по части повторно, чтобы снять её выбор, или нажмите «Сброс», чтобы убрать все галочки.',
        'לתיקון פיצול פתחו אובייקטים, לחצו על כל חלק או סמנו את מספרו ברשימה ובחרו איחוד מסכות. נדרשים לפחות שני אובייקטים שונים מאריח פעיל אחד. הבחירה מודגשת בזהב. לחצו שוב על חלק כדי לבטל את בחירתו, או בחרו ניקוי כדי להסיר את כל הסימונים.'
    ),
    (
        'Merging takes the pixelwise union of the exact saved masks. It adds no pixels in gaps and does not change tile intensities or saved annotation files. Overlapping pixels count once: masks of 110 and 90 pixels sharing 20 pixels give Area=180 px². All six predictors are recomputed from the union; calibrated area uses the saved measurement calibration. Disconnected parts can remain one reviewed object with multiple components, so Euler number and skeleton endpoints can reflect those gaps.',
        'Объединение берёт поэлементное объединение точных сохранённых масок. Пиксели в промежутках не добавляются; яркости тайла и сохранённая разметка остаются в проекте. Общие пиксели считаются один раз: маски 110 и 90 пикселей с пересечением 20 пикселей дают Area=180 px². Все шесть признаков пересчитываются по общей маске; физическая площадь использует калибровку сохранённого измерения. Несвязанные части остаются одним проверенным объектом с несколькими компонентами, поэтому число Эйлера и концы скелета могут отражать разрывы.',
        'האיחוד הוא איחוד פיקסלי של המסכות המדויקות השמורות. לא מתווספים פיקסלים ברווחים, ועוצמות האריח וקובצי התיוג אינם משתנים. פיקסלים חופפים נספרים פעם אחת: מסכות של 110 ו־90 פיקסלים עם 20 פיקסלים משותפים נותנות Area=180 px². כל שש התכונות מחושבות מחדש מהאיחוד; השטח המכויל משתמש בכיול המדידה השמורה. חלקים מנותקים נשארים אובייקט אחד שנבדק עם כמה רכיבים, ולכן מספר אוילר וקצות השלד יכולים לשקף את הפערים.'
    ),
    (
        'A merge publishes another Measurement version with masks, crops, CSV and a source-object record. Previous measurements remain intact. Unchanged objects retain their manual types; the new merged ID starts unclassified and needs review on Object labeling. Undo last mask change reactivates the complete parent measurement, including its manual types; the merged version stays on disk. Further full measurement runs start fresh segmentation. Stale measurements or older results without exact binary masks require recalculation before merging.',
        'Объединение создаёт следующую версию Measurement с масками, фрагментами, CSV и записью исходных объектов. Предыдущие измерения сохраняются. Метки неизменённых объектов переносятся; новый номер объединённого объекта остаётся без класса до проверки в «Разметке объектов». «Отменить изменение масок» возвращает родительское измерение целиком, включая его ручные типы; объединённая версия остаётся на диске. Полный новый расчёт начинает сегментацию заново. Для устаревших измерений и старых результатов без точных бинарных масок перед объединением нужен пересчёт.',
        'האיחוד מפרסם גרסת Measurement נוספת עם מסכות, חיתוכים, CSV ורישום אובייקטי המקור. המדידות הקודמות נשמרות. הסוגים הידניים של אובייקטים שלא השתנו מועתקים; המזהה המאוחד החדש מתחיל ללא סיווג ודורש בדיקה בתיוג אובייקטים. ביטול שינוי המסכות האחרון מפעיל מחדש את מדידת האב המלאה, כולל הסוגים הידניים שלה; הגרסה המאוחדת נשארת בדיסק. חישוב מדידה מלא נוסף מתחיל פילוח חדש. מדידות מיושנות או תוצאות ישנות ללא מסכות בינריות מדויקות דורשות חישוב מחדש לפני איחוד.'
    ),
)


def install(topics, register, russian, hebrew):
    """Replace the former combined-page route and retain the scientific reference."""
    def relabel(text):
        return register(text.replace('Results','Object labeling'),
                        russian.get(text,text).replace('Результаты','Разметка объектов').replace('Результатах','Разметке объектов'),
                        hebrew.get(text,text).replace('תוצאות','תיוג אובייקטים'))
    manual = topics['manual_types']
    manual['title'] = register('Object labeling', 'Разметка объектов', 'תיוג אובייקטים')
    manual['paragraphs'] = (register(*LABELING), register(*LABELING_FILTERS)) + tuple(relabel(p) for p in manual['paragraphs'])
    segment = topics['segmentation']
    segment['paragraphs'] = (register(*SEGMENT), register(*SAM_MASKS), register(*REVIEW_PANEL), register(*COMPARE)) + tuple(
        relabel(p) if 'Results gallery' in p else p for p in segment['paragraphs'][1:]) + tuple(register(*p) for p in MERGE)
    topics['results']['paragraphs'] = (register(*FINAL),) + tuple(
        relabel(p) if "Open object's tile" in p or 'Results → Open' in p else p for p in topics['results']['paragraphs'])
    topics['segmentation_review'] = dict(title=register('Tile images and measured masks','Изображения тайлов и измеренные маски','תמונות אריחים ומסכות מדידה'),
        paragraphs=(register(*SEGMENT), register(*REVIEW_PANEL), register(*COMPARE)) + tuple(register(*p) for p in MERGE),parameters=())
    topics['merge_objects'] = dict(title=register('Merge split objects','Объединение разделённых объектов','איחוד אובייקטים שפוצלו'),
        paragraphs=tuple(register(*p) for p in MERGE),parameters=())


FIRST_STEPS = (
    ('In Segmentation, click Measure objects. Inspect Objects on the selected native tile. Merge any parts you have verified belong to one object.',
     'В «Сегментации» нажмите «Измерить объекты». Проверьте вкладку «Объекты» на выбранном native-тайле. Объедините части, которые после проверки относятся к одному объекту.',
     'בפילוח לחצו על מדידת עצמים. בדקו אובייקטים על אריח המקור הנבחר. אחדו את החלקים שבדקתם ושייכים לאותו אובייקט.'),
    LABELING, FINAL,
)
