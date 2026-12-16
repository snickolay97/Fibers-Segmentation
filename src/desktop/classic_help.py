"""Localized manual for native image layers and particle analysis."""
from src.classic_settings import CLASSIC_VERSION, DEFAULTS, MARGIN, MAX_CROP_SIDE, MAX_PARTICLES, MAX_PIXELS


HINT = (
    'Compare filters and binary masks on the original grid. Preview particles and export a new draft.',
    'Сравните фильтры и маски на исходной сетке. Проверьте частицы и выгрузите новый черновик.',
    'השוו מסננים ומסכות ברשת המקורית. בדקו את החלקיקים וייצאו טיוטה חדשה.',
)

_SECTIONS = (
    (('Choose a field', 'Выбрать участок', 'בחירת שדה'), (
        'Open the original image or an active tile. Hold Shift and drag a rectangle, or set X, Y, width and height in local pixels from zero. The wheel zooms, dragging pans. Check the original histogram over valid ROI samples including zeros. The display rescales brightness separately for each view. Numeric thresholds use the actual counts.',
        'Откройте исходник или активный тайл. Удерживая Shift, протяните прямоугольник или задайте X, Y, ширину и высоту в локальных пикселях с нуля. Колесо меняет масштаб, перетаскивание сдвигает снимок. Проверьте гистограмму оригинала по допустимым пикселям ROI с учётом нулей. Контраст каждого вида подбирается для показа. Порог задан в отсчётах сигнала.',
        'פתחו תמונת מקור או אריח פעיל. לחצו על Shift וגררו מלבן, או הזינו X, Y, רוחב וגובה בפיקסלים מקומיים מאפס. הגלגל משנה את ההגדלה וגרירה מזיזה את התמונה. ההיסטוגרמה מציגה דגימות מקור תקפות באזור כולל אפסים. הניגודיות מותאמת לכל תצוגה בנפרד. הסף נקבע ביחידות העוצמה המקוריות.',
    )),
    (('Larger images', 'Крупные снимки', 'תמונות גדולות'), (
        'Above {pixels} pixels, drag a rectangle on the full image overview or click to move its center. Zoom with the wheel and pan with Ctrl + drag. Refine the source coordinates and choose Open area. The calculation uses original pixels. Each side can reach {side} px. The loaded grid includes up to {margin} px of extra filter context on each side. ROI controls use that grid. X₀ and Y₀ give its source origin. The orange rectangle is the analysis region. Hover to check source coordinates and original counts. Use an uncompressed TIFF or prepared raw tile if full decoding would exceed 64 MiB.',
        'На снимке свыше {pixels} пикселей протяните рамку на обзоре всего снимка или щёлкните в нужном центре. Колесо меняет масштаб, Ctrl и перетаскивание сдвигают снимок. Уточните координаты в исходных пикселях и нажмите «Открыть область». Длина каждой стороны ограничена {side} px. Для расчёта используются исходные пиксели. Вокруг загрузится запас до {margin} px с каждой стороны для фильтров. Поля ROI задают координаты в этом кадре. X₀ и Y₀ показывают его начало в исходнике. Оранжевая рамка обозначает область анализа. Наведите курсор для проверки исходных координат и яркости. Если полная распаковка требует свыше 64 МиБ, используйте несжатый TIFF или готовый исходный тайл.',
        'מעל {pixels} פיקסלים גררו מלבן בסקירה או לחצו להזזת המרכז. גלגלו להגדלה וגררו עם Ctrl להזזת התמונה. דייקו את הקואורדינטות ובחרו בפתיחת אזור. החישוב מבוסס על פיקסלי המקור, עד {side} פיקסלים בכל צלע. לתמונה הנטענת מתווספים עד {margin} פיקסלים בכל צד לצורך סינון. שדות האזור מתייחסים לרשת זו. X₀ ו־Y₀ מציינים את ראשיתה במקור. המסגרת הכתומה מסמנת את אזור הניתוח. העבירו את הסמן לבדיקת מיקום ועוצמה במקור. אם פענוח מלא דורש יותר מ־64 MiB השתמשו ב־TIFF לא דחוס או באריח מקור מוכן.',
    )),
    (('Compare backgrounds', 'Сравнить фон', 'השוואת רקע'), (
        'Preparation on the full source shows its 8-bit signal before the protective mask. Check the label for current or factory settings. The draft uses original 8/16-bit counts. Subtract a rolling ball, a finite separable sliding paraboloid or a disk opening (white top-hat without normalization). Radius 1–64 px, initially {radius}. The vertical scale is one count per pixel. These methods can differ from ImageJ.',
        'На целом исходнике можно посмотреть 8-битный сигнал подготовки до построения защитной маски. Подпись указывает текущие или заводские настройки. Для черновика берутся исходные 8 или 16 бит. Вычтите фон катящимся шаром, конечным разделимым скользящим параболоидом или размыканием диском (белый top-hat без нормировки). Радиус от 1 до 64 px, исходно {radius}. По вертикали один отсчёт равен одному пикселю. Числа могут отличаться от ImageJ.',
        'בתצוגת ההכנה של מקור שלם מוצגת העוצמה ב־8 סיביות לפני מסכת ההגנה. התווית מציינת הגדרות נוכחיות או ברירת מחדל. הטיוטה משתמשת ב־8 או 16 סיביות מקוריות. חסרו רקע בכדור מתגלגל, בפרבולואיד מחליק סופי ונפרד בצירים או בפתיחה בדיסק ללא נרמול. רדיוס 1–64 פיקסלים, תחילה {radius}. בציר האנכי יחידת עוצמה אחת לכל פיקסל. תיתכן סטייה מערכי ImageJ.',
    )),
    (('Control local filtering', 'Настроить локальный фильтр', 'מסנן מקומי'), (
        'Median uses a square neighborhood. Replace outliers uses its median only where the absolute difference exceeds 0–65535 counts (initially {outlier_delta}). Radius or Gaussian σ is 1–5 px, initially {filter_radius}. Gaussian support extends to 4σ. Filtering includes neighbors outside the ROI. Invalid tile samples use their nearest valid neighbor during filtering only. Edges reflect, except for the truncated rolling ball. The result rounds to the nearest integer, ties to even.',
        'Медиана берётся в квадратном окне. Замена выбросов подставляет её при абсолютном отклонении больше заданного, от 0 до 65535 отсчётов (исходно {outlier_delta}). Радиус или σ Гаусса от 1 до 5 px, исходно {filter_radius}. Ядро Гаусса доходит до 4σ. Учитываются соседи вне ROI. Недопустимые пиксели тайла получают ближайшее допустимое значение только для фильтра. На краях применяется отражение, у шара обрезается окно. Дробные значения округляются до ближайшего целого, половины к чётному.',
        'החציון מחושב בחלון ריבועי. החלפת חריגים מציבה אותו רק כשההפרש המוחלט עולה על ערך בין 0 ל־65535 (תחילה {outlier_delta}). הרדיוס או σ גאוסי הם 1–5 פיקסלים, תחילה {filter_radius}. המסנן הגאוסי מגיע עד 4σ. שכנים מחוץ לאזור נכללים בסינון. דגימות פסולות באריח מקבלות את ערך השכן התקף הקרוב ביותר לסינון בלבד. בגבולות מופעל שיקוף, למעט חיתוך הכדור. התוצאה מעוגלת למספר השלם הקרוב, במחצית לזוגי.',
    )),
    (('Check the threshold', 'Проверить порог', 'בדיקת סף'), (
        'Calculate applies Otsu (initial), Li, Triangle or Yen to all valid filtered samples in the ROI. Bright selects values above the cutoff. Dark selects the complement. A constant field gives an empty automatic mask. For a manual range, both bounds 0–65535 are inclusive, initially {low}–{high}. With 16-bit values 256 and 511, a bright range of 300–600 keeps only 511.',
        'Нажмите «Рассчитать». Порог Оцу (исходный), Ли, Треугольник или Йен использует все допустимые отфильтрованные пиксели ROI. Светлое соответствует значениям выше порога, тёмное берёт дополнение. Однородное поле даёт пустую автоматическую маску. Границы ручного диапазона включены, от 0 до 65535, исходно {low}–{high}. Для 16-битных значений 256 и 511 светлый диапазон 300–600 оставит только 511.',
        'לחצו על חישוב. אוטסו (תחילה), לי, משולש או ין פועלים על כל הדגימות המסוננות התקפות באזור. בחירה בהירה שומרת ערכים מעל הסף וכהה בוחרת את המשלים. שדה אחיד נותן מסכה אוטומטית ריקה. טווח ידני כולל שני גבולות בין 0 ל־65535, תחילה {low}–{high}. בדגימות 16 סיביות של 256 ו־511, טווח בהיר 300–600 שומר רק 511.',
    )),
    (('Combine draft layers', 'Сопоставить черновики', 'שילוב טיוטות'), (
        'Pin the current result as A, change settings and calculate B on the same ROI. Choose A AND B, OR, XOR or A minus B before morphology. Changing the rectangle clears A. Alternatively load a binary YX TIFF (zero plus one foreground value) and confirm registration. Its grid must match the whole view, with zero outside tile ownership. This input bypasses signal processing and thresholding.',
        'Закрепите результат как A, измените настройки и рассчитайте B на той же ROI. Перед морфологией доступны пересечение, объединение, XOR и разность A минус B. Изменение прямоугольника снимает A. Можно загрузить бинарный TIFF YX с нулём и одним значением переднего плана. Подтвердите совмещение сеток. Размер должен совпадать со всем кадром, за пределами тайла требуются нули. Для такой маски обработка сигнала и порог пропускаются.',
        'קבעו את התוצאה בתור A, שנו הגדרות וחשבו את B באותו אזור. בחרו חיתוך, איחוד, XOR או A פחות B לפני מורפולוגיה. שינוי המלבן מסיר את A. אפשר לטעון TIFF בינארי YX עם אפס וערך עצם יחיד ולאשר יישור. הרשת חייבת להתאים לכל התמונה עם אפסים מחוץ לשטח האריח. במסכה זו מדלגים על סינון וסף.',
    )),
    (('Count particles', 'Подсчитать частицы', 'ספירת חלקיקים'), (
        'Erode, dilate, open or close with a disk of radius 1–16 px, initially {morph_radius}. Outside the valid ROI the mask is false. Fill holes retains cavities open to an edge or invalid area (4-neighbor background). Particles use 8 neighbors. Set minimum area 1–{pixels} px² and maximum 0–{pixels} px² (0 unlimited). Circularity is 4π area divided by squared exposed pixel perimeter, including holes. The minimum is 0–100%. Only source and ROI edge flags can exclude particles. Tile seams are reported separately.',
        'Для эрозии, дилатации, размыкания и замыкания радиус диска от 1 до 16 px, исходно {morph_radius}. За допустимой ROI маска пуста. При заполнении остаются открытые к краю или недопустимой области полости (4-связный фон). Частицы 8-связные. Минимальная площадь от 1 до {pixels} px², максимальная от 0 до {pixels} px² (0 без ограничения). Круглость равна 4π площади, делённым на квадрат периметра по сторонам пикселей с учётом отверстий. Минимум от 0 до 100%. Исключить можно касания края снимка и ROI. Швы тайлов отмечаются отдельно.',
        'בשחיקה, הרחבה, פתיחה וסגירה משתמשים בדיסק ברדיוס 1–16 פיקסלים, תחילה {morph_radius}. המסכה ריקה מחוץ לאזור התקף. מילוי חורים משאיר חללים הפתוחים לשוליים או לאזור פסול (רקע בארבעה שכנים). חלקיקים מוגדרים בשמונה שכנים. שטח מזערי 1–{pixels} פיקסלים² ומרבי 0–{pixels} פיקסלים² (0 ללא גבול). המעגליות היא 4π כפול השטח חלקי ריבוע ההיקף לפי צדי פיקסלים כולל חורים. מינימום 0–100%. אפשר לסנן בגבול המקור או האזור. תפרי אריחים מדווחים בנפרד.',
    )),
    (('Review and export copies', 'Проверить и выгрузить копии', 'בדיקה וייצוא עותקים'), (
        'Version {version} supports up to {pixels} pixels and {particles} components. Reduce the ROI or radius for costly filters. Use a tile or a recipe with a bounded ROI for larger images. Export creates Classic_### with layers, a uint32 instance map, particles.csv (instance_id 0 for excluded rows) and manifest.json. Original classes, measurements and the protective mask stay unchanged. Record a recipe for source previews without a second layer or binary import.',
        'Версия {version} допускает до {pixels} пикселей и {particles} компонент. Для затратных фильтров уменьшите ROI или радиус. На крупных снимках используйте тайл или рецепт с ограниченной ROI. Экспорт создаёт Classic_### со слоями, картой экземпляров uint32, particles.csv (instance_id 0 у исключённых строк) и manifest.json. Классы, измерения и защитная маска сохраняются. Для исходника без второй маски и импорта можно записать рецепт.',
        'גרסה {version} תומכת בעד {pixels} פיקסלים ו־{particles} רכיבים. למסננים כבדים הקטינו את האזור או הרדיוס. לתמונות גדולות בחרו אריח או מתכון באזור מוגבל. הייצוא יוצר Classic_### עם שכבות, מפת מופעים uint32, טבלת particles.csv עם instance_id אפס לשורות שנפסלו וקובץ manifest.json. הסיווגים, המדידות ומסכת ההגנה נשמרים. ניתן להקליט מתכון במקור ללא שילוב שכבה שנייה או ייבוא מסכה.',
    )),
)


def install(topics, guided, related, translate):
    key = 'classic_layers'
    topics[key] = dict(title=translate('Classic layers and particles', 'Слои и анализ частиц',
                                       'שכבות וניתוח חלקיקים'), paragraphs=(), parameters=())
    values = dict(DEFAULTS, version=CLASSIC_VERSION, pixels=MAX_PIXELS, particles=MAX_PARTICLES,
                  side=MAX_CROP_SIDE, margin=MARGIN)
    guided[key] = tuple((translate(*heading), translate(*(line.format(**values) for line in body)))
                        for heading, body in _SECTIONS)
    related[key] = ('roi_manager', 'mask_measurements')
