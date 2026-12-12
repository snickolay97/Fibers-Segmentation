"""Equivalent instructions for reviewing masks, union corrections and analysis."""

WORKSPACE = (
    'In Objects, use Masks to change the outline, Classes to name the object and Features to inspect its measurements. These tools share the tile and selection. Gallery shows crops and a table for reviewing many objects.',
    'В разделе «Объекты» меняйте контур в «Масках», назначайте класс в «Классах» и проверяйте измерения в «Признаках». Эти три инструмента работают с одним тайлом и выделением. В «Галерее» есть фрагменты и таблица для проверки серии объектов.',
    'בעצמים אפשר לתקן את קו המתאר במסכות, לשייך מחלקה במחלקות ולבדוק מדידות במאפיינים. שלושת הכלים שומרים על אותו אריח ועל הבחירה. הגלריה מציגה חיתוכים וטבלה לבדיקת עצמים רבים.',
)
SEGMENT = (
    'In Objects → Masks choose a tile. To segment automatically, check Search settings, then click Find and measure objects. Find and measure again runs on every active tile and creates a fresh measurement version. Corrections and manual classes stay in the previous version.',
    'В разделе «Объекты → Маски» выберите тайл. Для автоматической сегментации проверьте «Настройки поиска» и нажмите «Найти и измерить объекты». «Найти и измерить заново» обработает все активные тайлы и создаст новую версию измерений. Исправления и ручные классы остаются в предыдущей версии.',
    'בעצמים ← מסכות בחרו אריח. לפילוח אוטומטי בדקו את הגדרות חיפוש ולחצו על חיפוש ומדידת עצמים. חיפוש ומדידה מחדש חל על כל האריחים הפעילים ויוצר גרסת מדידות חדשה. התיקונים והמחלקות הידניות נשמרים בגרסה הקודמת.',
)
SAM_MASKS = (
    'To draw a mask by hand or use SAM, open Mask editor… on the tile. For SAM, choose a model, installed weights and a prompt mode. Add a proposal to the draft, check the outline, then click Confirm mask for binary training. To include an object in measurements, assign a class, click Confirm mask and class, then Dataset → Publish reviewed objects. For a project TIFF, open the editor in Data to prepare training annotations.',
    'Чтобы нарисовать маску вручную или получить предложение SAM, на тайле откройте «Редактор масок…». Для SAM выберите модель, установленные веса и режим подсказок. Добавьте предложение в черновик, проверьте контур и нажмите «Подтвердить маску» для обучения по бинарным маскам. Для измерений назначьте класс, нажмите «Подтвердить маску и класс», затем «Датасет → Передать проверенные объекты». Для обучающей разметки TIFF проекта откройте редактор в разделе «Данные».',
    'לציור מסכה ידני או לקבלת הצעה של SAM פתחו את עורך המסכות באריח. עבור SAM בחרו מודל, משקולות מותקנות ומצב הנחיה. הוסיפו את ההצעה לטיוטה, בדקו את קו המתאר ולחצו על אישור מסכה לאימון בינארי. למדידות שייכו מחלקה ולחצו על אישור מסכה ומחלקה ואז על מערך נתונים ← העברת עצמים מאושרים. להכנת תיוגי אימון של TIFF בפרויקט פתחו את העורך בנתונים.',
)
REVIEW_PANEL = (
    'Source scale shows the original image when available. Model grid shows the model input. In Masks, click a measured object or check its ID in the list. By class colors masks by manual class. Gray means unclassified. A yellow frame marks the selection and pink hatching marks added pixels. Trace new object draws a contour directly on the tile. Select several masks and open Classes or Features to step through just those objects. All on tile restores the full list.',
    '«Исходный масштаб» показывает исходное изображение, если оно доступно. «Сетка модели» показывает вход модели. В «Масках» нажмите на измеренный объект или отметьте его номер в списке. В режиме «Цвет по классу» цвет показывает ручной класс, серые маски ещё без класса. Жёлтая рамка отмечает выбор, розовая штриховка — добавленные пиксели. Кнопка «Обвести новый объект» позволяет рисовать контур прямо на тайле. Чтобы проверить несколько объектов по очереди, отметьте их и откройте «Классы» или «Признаки». Кнопка «Все на тайле» вернёт полный список.',
    'קנה מידה מקורי מציג את תמונת המקור אם היא זמינה. רשת המודל מציגה את הקלט למודל. במסכות לחצו על עצם שנמדד או סמנו את מספרו ברשימה. במצב לפי מחלקה הצבע מייצג את המחלקה הידנית. אפור מציין עצם ללא סיווג. מסגרת צהובה מסמנת את הבחירה ופסים ורודים מסמנים פיקסלים שנוספו. שרטוט עצם חדש מאפשר לצייר מתאר על האריח. סמנו כמה מסכות ועברו למחלקות או למאפיינים כדי לעבור רק ביניהן. הכול באריח מחזיר את הרשימה המלאה.',
)
LABELING = (
    'In Objects → Classes, assign a class with a quick button or keys 1–6. Clear Open next after assigning to stay on the same object. Next unclassified (U) skips objects with a manual class. Queue for class prediction saves an unclassified object for Class predictions… without assigning a class. Reviewing a prediction leaves the manual class unchanged. Train a decision tree or random forest in Models.',
    'В разделе «Объекты → Классы» назначьте класс быстрой кнопкой или клавишей 1–6. Чтобы остаться на том же объекте, снимите флажок «После выбора открыть следующий». «Следующий без класса (U)» пропускает объекты с ручным классом. Флажок «В очередь прогноза класса» сохраняет объект без класса для команды «Прогноз классов…». Проверка прогноза не меняет ручной класс. Обучить дерево решений или случайный лес можно в «Моделях».',
    'בעצמים ← מחלקות שייכו מחלקה בלחצן מהיר או במקשים 1–6. כדי להישאר באותו עצם בטלו את פתיחת העצם הבא לאחר שיוך. הבא ללא סיווג (U) מדלג על עצמים שסווגו ידנית. הוספה לתור חיזוי מחלקה שומרת עצם ללא סיווג עבור חיזוי מחלקות… בלי לשייך מחלקה. בדיקת חיזוי אינה משנה את המחלקה הידנית. אפשר לאמן עץ החלטה או יער אקראי במודלים.',
)
FEATURES = (
    'Select one measured object in Objects → Features. Area counts mask pixels. Aspect_Ratio compares the major and minor axes of the equivalent ellipse. Solidity divides area by convex hull area. Euler_Number counts components minus holes. Endpoints and Branch_Points count skeleton pixels. A class change leaves the geometry intact.',
    'В разделе «Объекты → Признаки» выберите один измеренный объект. Area — число пикселей маски. Aspect_Ratio — отношение большой и малой осей эквивалентного эллипса. Solidity — доля площади выпуклой оболочки, занятая маской. Euler_Number — число компонент минус число отверстий. Endpoints и Branch_Points считают пиксели концов и ветвлений скелета. Смена класса сохраняет геометрию.',
    'בעצמים ← מאפיינים בחרו עצם מדוד אחד. Area סופר את פיקסלי המסכה. Aspect_Ratio הוא יחס הציר הארוך לציר הקצר באליפסה השקולה. Solidity הוא היחס בין שטח המסכה לשטח המעטפת הקמורה. Euler_Number הוא מספר הרכיבים פחות מספר החורים. Endpoints ו־Branch_Points סופרים פיקסלים בקצות השלד ובהסתעפויות. שינוי מחלקה שומר על הגאומטריה.',
)
LABELING_FILTERS = (
    'In Gallery, Classified only shows objects with saved manual classes. Unclassified only shows objects without them. Clear both filters to see all objects. Tile and search filters also apply. For example, Classified only plus the search Fiber shows reviewed fibers. Use the visible arrow icons to move through the filtered objects.',
    'В «Галерее» фильтр «Только с классом» показывает объекты с сохранённой ручной разметкой, «Только без класса» — без неё. Фильтры взаимоисключающие. Снимите оба, чтобы видеть всё. Фильтры тайла и поиска действуют одновременно. Например, «Только с классом» и поиск «Волокно» покажут размеченные волокна. Кнопки со стрелками переходят по отфильтрованным объектам.',
    'בגלריית העצמים רק מסווגים מציג עצמים עם מחלקה ידנית שמורה ורק ללא סיווג מציג עצמים בלעדיה. אפשר לבחור מסנן אחד בכל פעם. נקו את שניהם להצגת הכול. מסנני האריח והחיפוש פועלים יחד. לדוגמה, רק מסווגים עם חיפוש סיב מציג סיבים שסווגו. כפתורי החצים עוברים בין העצמים המסוננים.',
)
FINAL = (
    'In Results, choose Charts or Feature table. Select a row and click Open object to inspect it in Objects → Features. Charts use all current measured objects of the selected dataset, including unclassified objects. Export visible rows follows the filters on this table. Export full table and Excel include all current rows. The ML bundle includes only objects with reviewed manual types.',
    'В разделе «Результаты» выберите «Графики» или «Таблица признаков». Выберите строку таблицы и нажмите «Открыть объект», чтобы проверить его в разделе «Объекты → Признаки». Графики используют все актуальные измеренные объекты выбранного набора, включая объекты без класса. Экспорт видимых строк учитывает фильтры таблицы этой страницы. Вся таблица и Excel содержат все актуальные строки. Набор для ML включает только объекты с проверенными ручными типами.',
    'בתוצאות בחרו תרשימים או טבלת מאפיינים. בחרו שורה ולחצו על פתיחת עצם כדי לבדוק אותו בעצמים ← מאפיינים. התרשימים משתמשים בכל האובייקטים שנמדדו ועדכניים במערך הנבחר, גם ללא סיווג. ייצוא שורות גלויות משתמש במסנני הטבלה בדף זה; ייצוא מלא ו־Excel כוללים את כל השורות העדכניות. חבילת ML כוללת רק אובייקטים עם סוגים ידניים שנבדקו.'
)
COMPARE = (
    'Open Compare to see Source scale and Masks side by side. Drag the divider to resize the views. The position is saved with the workspace layout. Each image has its own zoom and pan. When a mask edit finishes, Masks reloads the measurement overlays while the unchanged tile image stays in place. A saved pixel edit replaces the tile image and requires a fresh measurement before its masks can be shown.',
    'Откройте «Сравнить», чтобы видеть рядом изображение в исходном масштабе и маски. Перетащите разделитель, чтобы изменить размеры панелей. Положение сохраняется вместе с компоновкой. Масштаб и прокрутка настраиваются отдельно. После правки маски обновляются измеренные маски поверх тайла, а само изображение остаётся на месте. Сохранение правки пикселей заменяет изображение тайла и требует нового измерения для просмотра масок.',
    'פתחו השוואה כדי להציג את תמונת המקור והמסכות זו לצד זו. גררו את המחיצה כדי לשנות את גודל החלוניות. המיקום נשמר עם פריסת סביבת העבודה. לכל תמונה יש הגדלה והזזה עצמאיות. לאחר עריכת מסכה שכבות המדידה מתעדכנות ותמונת האריח הקיימת נשארת במקום. שמירת עריכת פיקסלים מחליפה את תמונת האריח ודורשת מדידה חדשה להצגת המסכות.',
)
MERGE = (
    (
        'To correct a split, open Masks, click each part or check its ID in the list, then choose Merge without a bridge. At least two different objects from one active tile are required. The yellow frame identifies the selection. Click a part again to deselect it, or choose Clear to remove all checks.',
        'Чтобы исправить разделение, откройте «Маски», щёлкните по каждой части или отметьте её номер в списке и нажмите «Объединить без перемычки». Нужны минимум два разных объекта одного активного тайла. Жёлтая рамка отмечает выбор. Щёлкните по части повторно, чтобы снять её выбор, или нажмите «Сброс», чтобы убрать все галочки.',
        'לתיקון פיצול פתחו מסכות, לחצו על כל חלק או סמנו את מספרו ברשימה ובחרו איחוד ללא גשר. נדרשים לפחות שני אובייקטים שונים מאריח פעיל אחד. מסגרת צהובה מסמנת את הבחירה. לחצו שוב על חלק כדי לבטל את בחירתו, או בחרו ניקוי כדי להסיר את כל הסימונים.'
    ),
    (
        'Merging takes the pixelwise union of the exact saved masks. It adds no pixels in gaps and does not change tile intensities or saved annotation files. Overlapping pixels count once: masks of 110 and 90 pixels sharing 20 pixels give Area=180 px². All six predictors are recomputed from the union; calibrated area uses the saved measurement calibration. Disconnected parts can remain one reviewed object with multiple components, so Euler number and skeleton endpoints can reflect those gaps.',
        'Объединение берёт поэлементное объединение точных сохранённых масок. Пиксели в промежутках не добавляются; яркости тайла и сохранённая разметка остаются в проекте. Общие пиксели считаются один раз: маски 110 и 90 пикселей с пересечением 20 пикселей дают Area=180 px². Все шесть признаков пересчитываются по общей маске; физическая площадь использует калибровку сохранённого измерения. Несвязанные части остаются одним проверенным объектом с несколькими компонентами, поэтому число Эйлера и концы скелета могут отражать разрывы.',
        'האיחוד הוא איחוד פיקסלי של המסכות המדויקות השמורות. לא מתווספים פיקסלים ברווחים, ועוצמות האריח וקובצי התיוג אינם משתנים. פיקסלים חופפים נספרים פעם אחת: מסכות של 110 ו־90 פיקסלים עם 20 פיקסלים משותפים נותנות Area=180 px². כל שש התכונות מחושבות מחדש מהאיחוד; השטח המכויל משתמש בכיול המדידה השמורה. חלקים מנותקים נשארים אובייקט אחד שנבדק עם כמה רכיבים, ולכן מספר אוילר וקצות השלד יכולים לשקף את הפערים.'
    ),
    (
        'A merge publishes another Measurement version with masks, crops, CSV and a source-object record. Previous measurements remain intact. Unchanged objects retain their manual types; the new merged ID starts unclassified and needs review in Classes. Undo last mask change reactivates the complete parent measurement, including its manual types; the merged version stays on disk. Further full measurement runs start fresh segmentation. Stale measurements or older results without exact binary masks require recalculation before merging.',
        'Объединение создаёт следующую версию Measurement с масками, фрагментами, CSV и записью исходных объектов. Предыдущие измерения сохраняются. Метки неизменённых объектов переносятся; новый номер объединённого объекта остаётся без класса до проверки в «Классах». «Отменить изменение масок» возвращает родительское измерение целиком, включая его ручные типы; объединённая версия остаётся на диске. Полный новый расчёт начинает сегментацию заново. Для устаревших измерений и старых результатов без точных бинарных масок перед объединением нужен пересчёт.',
        'האיחוד מפרסם גרסת Measurement נוספת עם מסכות, חיתוכים, CSV ורישום אובייקטי המקור. המדידות הקודמות נשמרות. הסוגים הידניים של אובייקטים שלא השתנו מועתקים; המזהה המאוחד החדש מתחיל ללא סיווג ודורש בדיקה במחלקות. ביטול שינוי המסכות האחרון מפעיל מחדש את מדידת האב המלאה, כולל הסוגים הידניים שלה; הגרסה המאוחדת נשארת בדיסק. חישוב מדידה מלא נוסף מתחיל פילוח חדש. מדידות מיושנות או תוצאות ישנות ללא מסכות בינריות מדויקות דורשות חישוב מחדש לפני איחוד.'
    ),
)


def install(topics, register):
    """Add workflow instructions alongside the measurement reference."""
    topics['object_workspace'] = dict(
        title=register('Objects', 'Объекты', 'עצמים'),
        paragraphs=tuple(register(*p) for p in (WORKSPACE, SEGMENT, SAM_MASKS, LABELING)), parameters=())
    topics['object_features'] = dict(
        title=register('Object features', 'Признаки объекта', 'מאפייני העצם'),
        paragraphs=(register(*FEATURES), register(*FINAL)), parameters=())
    manual = topics['manual_types']
    manual['paragraphs'] = (register(*LABELING), register(*LABELING_FILTERS)) + manual['paragraphs']
    segment = topics['segmentation']
    segment['paragraphs'] = tuple(register(*p) for p in (SEGMENT, SAM_MASKS, REVIEW_PANEL, COMPARE)) + segment['paragraphs'] + tuple(register(*p) for p in MERGE)
    topics['results']['paragraphs'] = (register(*FINAL),) + topics['results']['paragraphs']
    topics['segmentation_review'] = dict(title=register('Tile images and measured masks','Изображения тайлов и измеренные маски','תמונות אריחים ומסכות מדידה'),
        paragraphs=(register(*SEGMENT), register(*REVIEW_PANEL), register(*COMPARE)) + tuple(register(*p) for p in MERGE),parameters=())
    topics['merge_objects'] = dict(title=register('Merge split objects','Объединение разделённых объектов','איחוד אובייקטים שפוצלו'),
        paragraphs=tuple(register(*p) for p in MERGE),parameters=())


FIRST_STEPS = (SEGMENT, LABELING, FINAL)
