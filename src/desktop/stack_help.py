"""Guide to inspecting individual TIFF series and exporting derived planes."""
from src.stack_settings import STACK_DEFAULTS, STACK_DEFAULTS_VERSION


HINT = (
    'Select a TIFF series, channel, depth and time. Export a 2D projection, section or intensity profile.',
    'Выберите серию TIFF, канал, глубину и время. Сохраните 2D-проекцию, сечение или профиль яркости.',
    'בחרו סדרת TIFF, ערוץ, עומק וזמן. ייצאו היטל דו־ממדי, חתך או פרופיל עוצמה.',
)

_SECTIONS = (
    (('Open a stack', 'Открыть стек', 'פתיחת ערימה'), (
        'In SoLoImage choose TIFF stacks for a project TIFF or Open TIFF from disk → Open TIFF… for an external file. This viewer reads the source without importing, editing or preparing it. The Data and Preparation pages still use one plane at a time.',
        'В SoLoImage выберите «Стеки TIFF» для снимка проекта или «Открыть TIFF с диска» → «Открыть TIFF…» для внешнего файла. Просмотрщик читает исходник без импорта, изменения и подготовки. В разделах «Данные» и «Подготовка» по-прежнему используется одна плоскость за раз.',
        'ב־SoLoImage בחרו ערימות TIFF לקובץ הפרויקט או פתיחת TIFF מהדיסק ← פתיחת TIFF… לקובץ חיצוני. המציג קורא את המקור בלי לייבא, לערוך או להכין אותו. במסכי הנתונים וההכנה עדיין משתמשים בכל פעם במישור יחיד.',
    )),
    (('Check the series', 'Проверить серию', 'בדיקת הסדרה'), (
        'All indices start at zero. Check the series, axes, dimensions and data type against the microscope or Bio-Formats export. Use C for a channel or RGB sample S, Z for depth and T for time. An absent dimension has only index 0. Physical sizes and time intervals are source metadata. This viewer uses index coordinates with no alignment or interpolation.',
        'Все индексы начинаются с нуля. Сверьте серию, оси, размеры и тип данных с прибором или экспортом Bio-Formats. C выбирает канал или компоненту S изображения RGB, Z задаёт глубину, T — время. Отсутствующая ось имеет только индекс 0. Физический шаг и интервал времени относятся к метаданным источника. Просмотрщик работает по индексам без совмещения и интерполяции.',
        'כל האינדקסים מתחילים באפס. השוו את הסדרה, הצירים, הממדים וסוג הנתונים למכשיר או לייצוא של Bio-Formats. בחרו ערוץ או רכיב RGB בשם S דרך C, עומק דרך Z וזמן דרך T. בציר חסר קיים רק אינדקס 0. גודל הפיקסלים ומרווח הזמן הם נתוני מקור. המציג משתמש באינדקסים בלי יישור או אינטרפולציה.',
    )),
    (('Compare slices', 'Сравнить срезы', 'השוואת חתכים'), (
        'Choose XY plane to navigate C/Z/T. The display samples up to {max_preview_side} pixels per side with contrast set independently for each view. Compare numeric values, since equal shades in different previews can represent different signals. Show XY returns to the source plane. Use the wheel to zoom and right-click to reset the view.',
        'Выберите «Плоскость XY» для навигации по C/Z/T. Для показа используется до {max_preview_side} пикселей по стороне. Контраст для каждого вида подбирается отдельно. Сравнивайте численные значения, так как одинаковые оттенки в разных видах могут означать разный сигнал. «Показать XY» возвращает к исходной плоскости. Колесо меняет масштаб, правая кнопка мыши возвращает исходный вид.',
        'בחרו מישור XY למעבר בין C/Z/T. התצוגה נדגמת עד {max_preview_side} פיקסלים בכל צלע והניגודיות נקבעת בנפרד בכל תצוגה. השוו ערכים מספריים כי גוונים זהים בתצוגות שונות עשויים לייצג עוצמות שונות. לחצו על הצגת XY כדי לחזור למישור המקור. גללו כדי לשנות את ההגדלה ולחצו בלחצן הימני כדי לאפס את התצוגה.',
    )),
    (('Project in Z', 'Вычислить проекцию по Z', 'יצירת היטל לאורך Z'), (
        'Select Z maximum, Z mean, Z sum or Z median. Set the first and last Z, both included, then choose Show result. For example, values 65534 and 65535 at one pixel in slices 1–2 give 65535, 65534.5, 131069 and 65534.5 respectively. Projected images describe 2D data and cannot establish a 3D volume.',
        'Выберите «Максимум по Z», «Среднее по Z», «Сумма по Z» или «Медиана по Z». Задайте начало и конец по Z включительно и нажмите «Показать результат». Например, для значений 65534 и 65535 в одном пикселе срезов 1–2 получатся соответственно 65535, 65534,5, 131069 и 65534,5. Проекция описывает 2D и сама по себе не даёт объём в 3D.',
        'בחרו מקסימום לאורך Z, ממוצע לאורך Z, סכום לאורך Z או חציון לאורך Z. הגדירו את Z הראשון והאחרון כולל הקצוות ולחצו על הצגת התוצאה. לדוגמה, עבור 65534 ו־65535 באותו פיקסל בחתכים 1–2 מתקבלים בהתאמה 65535, 65534.5, 131069 ו־65534.5. ההיטל מתאר מידע במישור 2D ואינו מאפשר לקבוע נפח ב־3D.',
    )),
    (('Take a section or a profile', 'Получить сечение или профиль', 'חתך או פרופיל'), (
        'Pick X and Y on XY or enter exact pixel indices. XZ section fixes Y and YZ section fixes X. Rows follow increasing Z with no physical aspect correction. Z profile fixes T and T profile fixes Z. For each index in the chosen inclusive range the profile averages every pixel, including zeros, in the rectangle starting at X,Y. A {roi_size} × {roi_size} px region follows one pixel. Verify registration and stage motion before comparing planes.',
        'Нажмите на XY или введите точные индексы X и Y. «Сечение XZ» фиксирует Y, «Сечение YZ» фиксирует X. Строки идут по возрастанию Z без пересчёта физических пропорций. «Профиль по Z» фиксирует T, «Профиль по T» фиксирует Z. Для каждого индекса диапазона, включая обе границы, усредняются все пиксели прямоугольника от X,Y, в том числе нули. Область {roi_size} × {roi_size} px даёт значения одного пикселя. До сравнения проверьте совмещение и смещения столика.',
        'לחצו על תמונת XY או הזינו את האינדקסים של X ו־Y. חתך XZ מקבע את Y וחתך YZ מקבע את X. השורות מסודרות לפי Z עולה ללא תיקון יחס פיזי. פרופיל לאורך Z מקבע את T ופרופיל לאורך T מקבע את Z. בכל אינדקס בטווח כולל הקצוות מחושב ממוצע כל הפיקסלים במלבן שמתחיל ב־X,Y כולל אפסים. אזור בגודל {roi_size} × {roi_size} פיקסלים דוגם פיקסל אחד. לפני ההשוואה בדקו יישור ותנועה של במת הדגימה.',
    )),
    (('Keep the full precision', 'Сохранить полную точность', 'שמירת הדיוק המלא'), (
        'Export result… creates a new Stack_001 folder in your export location outside protected data. Keep manifest.json with image.tif or profile.csv and profile.roi. Planes, sections and maxima retain their type. Integer sums use uint64 or int64. Other reductions use float64. Some viewers cannot open 64-bit TIFF. Import profile.roi in ImageJ on the original series. Positions start at 1, with 0 for the sampled axis or RGB channel. Check the overlay.',
        '«Экспорт результата…» создаёт новую папку вида Stack_001 в выбранном месте вне защищённых данных. Храните manifest.json с image.tif либо profile.csv и profile.roi. Плоскости, сечения и максимумы сохраняют исходный тип. Сумма целых записывается в uint64 или int64. Для остальных вычислений используется float64. Часть просмотрщиков не открывает 64-битный TIFF. В ImageJ импортируйте profile.roi на исходную серию. Позиции начинаются с 1, для изменяемой оси и канала RGB указан 0. Проверьте наложение.',
        'ייצוא התוצאה… יוצר תיקייה חדשה כגון Stack_001 במיקום הייצוא מחוץ לתיקיות המוגנות. שמרו את manifest.json לצד image.tif או לצד profile.csv ו־profile.roi. מישורים, חתכים וערכי מקסימום שומרים על סוג המקור. סכומים של מספרים שלמים נשמרים בתור uint64 או int64 וכל יתר החישובים בתור float64. חלק מהתוכנות לא פותחות TIFF של 64 סיביות. ב־ImageJ ייבאו את profile.roi לסדרה המקורית. המיקומים מתחילים ב־1 וערך 0 מציין את הציר המשתנה או את ערוץ ה־RGB. בדקו את החפיפה.',
    )),
    (('Recover from a limit', 'Если сработало ограничение', 'טיפול במגבלה'), (
        'Use one self-contained TIFF with explicit axes, one XY plane per page, finite 8/16/32-bit integers or float32. For ambiguous axes or unsupported compression, export an uncompressed OME-TIFF and verify the values. Version {version} limits estimated working arrays to {memory_mib} MiB and each profile to {max_profile_samples} samples. Median holds the selected planes. Try a shorter range or smaller image. Cancel stops between pages. If the source changed, reopen it.',
        'Используйте один автономный TIFF с явными осями и одной плоскостью XY на странице. Допустимы целые 8/16/32 бита и конечные float32. При неоднозначных осях или неподдерживаемом сжатии экспортируйте несжатый OME-TIFF и сверьте значения. В версии {version} оценочный предел рабочих массивов равен {memory_mib} МиБ, число отсчётов профиля — до {max_profile_samples}. Для медианы хранятся выбранные плоскости. Сократите диапазон или размер снимка. Отмена останавливает чтение между страницами. При изменении файла откройте его заново.',
        'השתמשו בקובץ TIFF עצמאי עם צירים מפורשים ומישור XY אחד בכל עמוד. נתמכים מספרים שלמים של 8/16/32 סיביות או ערכי float32 סופיים. אם הצירים אינם ברורים או הדחיסה אינה נתמכת ייצאו OME-TIFF ללא דחיסה ובדקו את הערכים. גרסה {version} מגבילה את גודל מערכי העבודה המוערך ל־{memory_mib} MiB וכל פרופיל ל־{max_profile_samples} דגימות. חציון מחזיק בזיכרון את המישורים שנבחרו. נסו טווח קצר או תמונה קטנה יותר. ביטול עוצר בין עמודים. אם קובץ המקור השתנה פתחו אותו שוב.',
    )),
)


def install(topics, guided, related, translate):
    key = 'stack_viewer'
    topics[key] = dict(title=translate('TIFF stacks in SoLoImage', 'Стеки TIFF в SoLoImage',
                                       'ערימות TIFF ב־SoLoImage'), paragraphs=(), parameters=())
    values = dict(STACK_DEFAULTS, version=STACK_DEFAULTS_VERSION)
    guided[key] = tuple((translate(*heading), translate(*(line.format(**values) for line in body)))
                        for heading, body in _SECTIONS)
    related[key] = ('sources', 'channel_composite', 'roi_manager')
    for target in related[key]:
        related[target] = related.get(target, ()) + (key,)
