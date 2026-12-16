"""Guide to optional measurements calculated from saved object masks."""


HINT = (
    'Choose which measurements to calculate from saved masks. Review geometry and original intensities in Results → Measurements.',
    'Выберите величины для расчёта по сохранённым маскам. Геометрию и исходную яркость можно проверить в разделе «Результаты → Измерения».',
    'בחרו אילו מדדים לחשב מהמסכות השמורות. את הגאומטריה ועוצמות המקור אפשר לבדוק בתוצאות ← מדידות.',
)

_SELECTION = (
    'In Objects → Masks → Automatic, select one or more objects on the same tile. Switch to Features and click Measure selected… to measure the current object or the entire selection. The calculation uses the saved masks and leaves manual classes and the six classifier features unchanged.',
    'В разделе «Объекты → Маски → Автоматический» выберите один или несколько объектов на одном тайле. Перейдите в «Признаки» и нажмите «Измерить выбранные…» для текущего объекта или всей очереди выбранных объектов. Расчёт по сохранённым маскам оставляет ручные классы и шесть признаков классификатора без изменений.',
    'בעצמים ← מסכות ← אוטומטי בחרו עצם אחד או כמה עצמים באותו אריח. עברו למאפיינים ולחצו על מדידת העצמים שנבחרו… כדי למדוד את העצם הנוכחי או את כל העצמים בתור הבחירה. החישוב משתמש במסכות השמורות ומשאיר את הסיווג הידני ואת ששת מאפייני המסווג ללא שינוי.',
)

_ALL = (
    'To measure every object in the current dataset, click “Measure all…” in Results → Measurements. In Select measurements, keep at least one field and click Measure. Select a report in Measurements to review an earlier calculation.',
    'Для всех объектов текущего набора откройте «Результаты → Измерения» и нажмите «Измерить все…». В окне «Выбор измерений» оставьте хотя бы одно поле и нажмите «Измерить». Чтобы просмотреть предыдущий расчёт, выберите его на вкладке «Измерения».',
    'כדי למדוד את כל העצמים במערך הנוכחי עברו לתוצאות ← מדידות ולחצו על מדידת הכול… בחלון בחירת מדידות השאירו לפחות שדה אחד מסומן ולחצו על מדידה. כדי לעיין בחישוב קודם בחרו אותו בלשונית מדידות.',
)

_EXPORT = (
    'In Results → Measurements, click Export CSV and Excel… and choose an existing folder outside the project data directories. A new folder contains measurements.csv and measurements.xlsx with the visible rows, a Methods sheet in the workbook and manifest.json with the methods and filters. Reset the filters before exporting if you need every row, including skipped objects.',
    'На вкладке «Результаты → Измерения» нажмите «Экспорт CSV и Excel…» и выберите существующую папку вне рабочих каталогов данных проекта. В новой папке появятся measurements.csv и measurements.xlsx с видимыми строками и manifest.json с методами расчёта и фильтрами. В книге Excel есть отдельный лист Methods. Для выгрузки всех строк, включая пропущенные объекты, сначала сбросьте фильтры.',
    'בתוצאות ← מדידות לחצו על ייצוא CSV ו־Excel… ובחרו תיקייה קיימת מחוץ לתיקיות הנתונים של הפרויקט. בתיקייה חדשה יישמרו השורות הגלויות בקבצים measurements.csv ו־measurements.xlsx ושיטות החישוב והמסננים בקובץ manifest.json. בחוברת Excel יש גיליון נפרד בשם Methods. כדי לייצא את כל השורות, גם עבור עצמים שדולגו, אפסו תחילה את המסננים.',
)

_MICROSCOPY = (
    'Export microscopy measurements… also writes extended_measurements.csv for confirmed nuclei or cells. Match rows to objects.csv by instance_id in the same folder. The methods and original pixel format are in manifest.json. For example, intensity = unprocessed_source_jpeg_digital_values identifies a JPEG source even though the crop is saved as image.tif. Compare touches_region_edge for the selected region with touches_source_edge for the full image. The manual_added_px column is blank because this export has no separate mask of manual additions.',
    'Команда «Экспорт измерений микроскопии…» также создаёт extended_measurements.csv для подтверждённых ядер или клеток. Сопоставляйте строки с objects.csv по instance_id в той же папке. В manifest.json записаны методы расчёта и формат источника. Например, intensity = unprocessed_source_jpeg_digital_values означает, что исходный снимок был в формате JPEG, хотя фрагмент сохранён как image.tif. Сравните касание края выбранной области (touches_region_edge) и края всего снимка (touches_source_edge). Поле manual_added_px остаётся пустым, поскольку отдельной маски ручных добавлений в этом режиме нет.',
    'הפקודה ייצוא מדידות מיקרוסקופיה… יוצרת גם את extended_measurements.csv עבור גרעינים או תאים שאושרו. התאימו את השורות לקובץ objects.csv לפי instance_id באותה תיקייה. שיטות החישוב ופורמט המקור מתועדים בקובץ manifest.json. לדוגמה, intensity = unprocessed_source_jpeg_digital_values מציין שמקור הפיקסלים הוא קובץ JPEG גם כשהאזור נשמר בשם image.tif. השוו בין נגיעה בגבול האזור שנבחר (touches_region_edge) לבין נגיעה בגבול התמונה כולה (touches_source_edge). השדה manual_added_px נשאר ריק כי במצב זה אין מסכה נפרדת של תוספות ידניות.',
)

_SECTIONS = (
    (('Measure selected objects', 'Измерить выбранные объекты', 'מדידת עצמים שנבחרו'), _SELECTION),
    (('Measure the dataset', 'Измерить весь набор', 'מדידת כל המערך'), _ALL),
    (('Size and position', 'Размеры и положение', 'גודל ומיקום'), (
        'Area counts the occupied pixel cells. The bounding box records the leftmost X, topmost Y, width and height in source pixels. The centroid averages the pixel centres with equal weights. The first centre is (0, 0). ImageJ area centroids normally use a half-pixel offset on each axis. Physical lengths and areas in µm and µm² require a valid scale.',
        'Площадь равна числу пиксельных ячеек маски. Для ограничивающего прямоугольника указаны левый X, верхний Y, ширина и высота в исходных пикселях. Центроид — среднее координат центров пикселей с одинаковыми весами. У первого центра координаты (0, 0). В ImageJ координаты центроида площадной области обычно смещены на полпикселя по каждой оси. Для длин в мкм и площадей в мкм² нужен достоверный масштаб.',
        'השטח שווה למספר תאי הפיקסלים במסכה. המלבן התוחם מתואר על ידי ערך X השמאלי, ערך Y העליון, הרוחב והגובה בפיקסלים של המקור. המרכז הגאומטרי הוא ממוצע מרכזי הפיקסלים במשקל שווה. מרכז הפיקסל הראשון הוא בראשית הצירים. ב־ImageJ יש בדרך כלל היסט של חצי פיקסל בכל ציר במרכז הגאומטרי של אזור. אורכים במיקרומטר ושטחים במיקרומטר רבוע דורשים כיול תקף.',
    )),
    (('Shape and edges', 'Форма и границы', 'צורה וגבולות'), (
        'Components include diagonal neighbours (8). Holes are enclosed background regions connected by shared sides (4). The source edge is the image boundary. Check objects there for truncation. manual_added_px counts manually added mask pixels when recorded.',
        'У пикселя объекта учитываются 8 соседей, включая диагонали. Отверстия — замкнутые области фона, где учитываются только 4 соседа по сторонам. У края исходного изображения проверьте, не обрезан ли объект. В manual_added_px указано число добавленных вручную пикселей маски, если оно известно.',
        'בחישוב הרכיבים סופרים גם שכנים באלכסון (8 שכנים). חורים הם אזורי רקע סגורים המחוברים דרך צלעות משותפות (4 שכנים). בגבול תמונת המקור בדקו אם העצם נחתך. השדה manual_added_px מציין כמה פיקסלים נוספו למסכה ידנית, אם המידע קיים.',
    )),
    (('Why circularity depends on orientation', 'Почему круглость зависит от ориентации', 'מדוע המעגליות תלויה בכיוון'), (
        'Perimeter P sums exposed pixel sides, including hole boundaries. Circularity is 4πA/P² using area A in px² and P in px. Diagonal edges form steps, so rotating a shape can change P. For a large raster disk of radius R, P approaches 8R in relative terms and circularity approaches π²/16 ≈ 0.617. A smoothed contour in ImageJ can give a different value. Check the method before reusing a filter limit.',
        'Периметр P — сумма длин открытых сторон пиксельных ячеек, включая границы отверстий. Коэффициент круглости равен 4πA/P², где A — площадь в px², P — периметр в px. На диагоналях образуются ступеньки, поэтому поворот фигуры может изменить P. У большого растрового диска радиуса R периметр примерно равен 8R, а коэффициент круглости приближается к π²/16 ≈ 0,617. Сглаженный контур в ImageJ может дать другое значение. Перед переносом порога фильтра сравните методы.',
        'ההיקף P הוא סכום אורכי הצלעות החשופות של תאי הפיקסלים, כולל גבולות החורים. המעגליות מחושבת לפי 4πA/P² כאשר A הוא השטח בפיקסלים רבועים ו־P הוא ההיקף בפיקסלים. קצוות אלכסוניים יוצרים מדרגות ולכן סיבוב הצורה יכול לשנות את ההיקף. בדיסקה גדולה ברדיוס R על רשת הפיקסלים ההיקף הוא בקירוב 8R והמעגליות שואפת ל־π²/16 ≈ 0.617. מתאר מוחלק ב־ImageJ עשוי לתת ערך אחר. בדקו את שיטת החישוב לפני העתקת סף הסינון.',
    )),
    (('Feret diameters', 'Диаметры Фере', 'קוטרי פרה (Feret)'), (
        'The maximum Feret diameter spans the two farthest points on the convex hull of the pixel cells. The minimum is the smallest distance between parallel lines enclosing that hull. A solid 3 × 4 rectangle has area 12 px², perimeter 14 px and diameters 5 px and 3 px. The angle of the maximum runs counterclockwise from +X with Y up, from 0° up to but excluding 180°. Both diagonals tie here, so the angle is blank. Feret does not measure curved fibre length.',
        'Максимальный диаметр Фере — расстояние между двумя самыми удалёнными точками выпуклой оболочки пиксельных ячеек. Минимальный — наименьшее расстояние между параллельными прямыми, охватывающими оболочку. У сплошного прямоугольника 3 × 4 площадь 12 px², периметр 14 px, диаметры 5 px и 3 px. Угол максимального диаметра отсчитывается от +X против часовой стрелки при Y вверх, от 0° до 180° без верхней границы. У прямоугольника диагонали равны, поэтому угол пуст. Длину изогнутого волокна по Фере определить нельзя.',
        'קוטר פרה המרבי הוא המרחק בין שתי הנקודות הרחוקות ביותר במעטפת הקמורה של תאי הפיקסלים. הקוטר המזערי הוא המרחק הקטן ביותר בין שני ישרים מקבילים התוחמים אותה. למלבן מלא בגודל 3 × 4 יש שטח 12 px², היקף 14 px וקטרים 5 px ו־3 px. זווית הקוטר המרבי נמדדת נגד כיוון השעון מציר X החיובי כאשר ציר Y פונה מעלה, מאפס ועד 180 מעלות ללא הגבול העליון. שני האלכסונים שווים כאן ולכן הזווית נשארת ריקה. אי אפשר להסיק מקוטר פרה את אורכו של סיב מעוקל.',
    )),
    (('Show Feret…', 'Показать Фере…', 'הצגת קוטרי פרה…'), (
        'Include at least one Feret field in a new calculation. Select a measured row and click Show Feret… to inspect the saved diameters on the exact mask in pixels. Cyan shows a maximum span. Yellow shows the minimum width between the dashed support lines. For a tie, one maximum is displayed. An old report without saved lines stays readable. Run a new calculation to add the preview.',
        'Включите хотя бы одно поле Фере в новый расчёт. Выберите измеренную строку и нажмите «Показать Фере…». Поверх точной маски показаны сохранённые диаметры в пикселях. Голубым отмечен максимальный размах, жёлтым — минимальная ширина между штриховыми опорными линиями. При равных максимумах виден один из них. Старый отчёт без сохранённых линий можно читать. Для просмотра диаметров создайте новый расчёт.',
        'הוסיפו לפחות שדה פרה אחד לחישוב חדש. בחרו שורה שנמדדה ולחצו על הצגת קוטרי פרה… כדי לראות את הקטרים השמורים על גבי המסכה המדויקת בפיקסלים. בתכלת מוצג קוטר מרבי ובצהוב הרוחב המזערי בין קווי התמיכה המקווקווים. בשוויון מוצג קוטר מרבי אחד. דוח ישן ללא קווים שמורים נשאר זמין לקריאה. לתצוגה זו בצעו חישוב חדש.',
    )),
    (('Equivalent ellipse', 'Эквивалентный эллипс', 'אליפסה שקולה'), (
        'The ellipse has the same area as the mask. Its axis ratio and direction follow the second moments of filled cells, including variance 1/12 per pixel axis. The axes are full diameters. With calibration, the moments are also calculated in physical coordinates. Angles follow the Feret convention and are blank for equal axes. Roundness is the minor axis divided by the major axis in pixels. A 3 × 4 rectangle gives 0.75 and a single pixel gives 1. This measure is separate from perimeter-based circularity and the model predictor Aspect_Ratio. The manually added fraction is manual_added_px divided by area_px2 and stays blank without a known count.',
        'Площадь эллипса равна площади маски. Отношение осей и направление заданы вторыми моментами заполненных ячеек с учётом дисперсии 1/12 по каждой оси пикселя. В таблице указаны полные диаметры. При калибровке моменты также рассчитываются в физических координатах. Углы отсчитываются как для Фере и остаются пустыми при равных осях. Округлость по эллипсу равна отношению малой оси к большой в пикселях. Для прямоугольника 3 × 4 получается 0,75, для одного пикселя 1. Круглость по периметру и признак модели Aspect_Ratio определены отдельно. Доля ручных добавлений равна manual_added_px / area_px2 и пуста при неизвестном числе добавлений.',
        'שטח האליפסה שווה לשטח המסכה. יחס הצירים וכיוונם נקבעים לפי המומנטים מסדר שני של תאים מלאים, כולל שונות של 1/12 בכל ציר פיקסל. אורכי הצירים הם קטרים מלאים. בכיול תקף מחושבים מומנטים גם במידות פיזיות. הזווית נמדדת כמו בקוטרי פרה ונשארת ריקה בצירים שווים. עגלגלות לפי אליפסה היא היחס בין הציר המשני לראשי בפיקסלים. עבור מלבן 3 × 4 מתקבל 0.75 ועבור פיקסל בודד 1. המדד נפרד מהמעגליות לפי היקף ומהמאפיין Aspect_Ratio של המודל. שיעור התוספות הידניות הוא manual_added_px / area_px2 ונשאר ריק כאשר מספר התוספות אינו ידוע.',
    )),
    (('Source intensity', 'Исходная яркость', 'עוצמת המקור'), (
        'Intensity uses the original uint8 or uint16 values for the recorded channel and plane. In manifest.json, storage identifies the pixel source. For example, prepared_raw means a saved raw tile and source_png means the original PNG. Every valid mask pixel counts, including zero. The table gives the count n, minimum, maximum, sum, mean and median. For even n the median averages the two middle values in sorted order. The sample standard deviation uses n − 1 and stays blank for a single value. Changing display contrast has no effect on these numbers.',
        'Для яркости используются исходные значения uint8 или uint16 выбранного канала и плоскости. Поле storage в manifest.json указывает источник пикселей. Например, prepared_raw означает сохранённый необработанный тайл, а source_png — исходный снимок PNG. Учитываются все допустимые пиксели маски, включая нулевые значения. В таблице доступны число отсчётов n, минимум, максимум, сумма, среднее и медиана. При чётном n медиана равна среднему двух центральных значений упорядоченного ряда. Выборочное стандартное отклонение вычисляется с делителем n − 1. Для одного отсчёта поле остаётся пустым. Контраст просмотра на расчёт не влияет.',
        'העוצמה מחושבת מערכי המקור מסוג uint8 או uint16 בערוץ ובמישור המתועדים. השדה storage בקובץ manifest.json מציין את מקור הפיקסלים. לדוגמה, prepared_raw מציין אריח גולמי שנשמר ואילו source_png מציין את קובץ ה־PNG המקורי. כל פיקסל תקף במסכה נספר, כולל ערכי אפס. בטבלה מוצגים מספר הדגימות n, המינימום, המקסימום, הסכום, הממוצע והחציון. כשמספר הדגימות זוגי, החציון הוא ממוצע שני הערכים האמצעיים בסדרה הממוינת. סטיית התקן המדגמית מחושבת עם המכנה n − 1 ונשארת ריקה כשיש דגימה אחת בלבד. שינוי הניגודיות בתצוגה אינו משפיע על הערכים.',
    )),
    (('Intensity distribution', 'Распределение яркости', 'התפלגות העוצמה'), (
        'The center of mass weights source pixel centers by their original intensity in DN. A zero sum leaves both coordinates blank. The mode is the lowest value among the most frequent intensities. Skewness and excess kurtosis use population central moments with divisor n, m₃/m₂^1.5 and m₄/m₂² − 3. Both are blank for constant intensity. For two values 0 and 2 the mode is 0, skewness is 0, excess is −2 and the center of mass lies at the second pixel.',
        'Центр масс вычисляется по центрам пикселей исходника с весами, равными их исходной яркости в DN. При нулевой сумме обе координаты пусты. Мода — наименьшая из наиболее частых яркостей. Асимметрия m₃/m₂^1,5 и эксцесс m₄/m₂² − 3 используют центральные моменты с делителем n. При постоянной яркости оба поля пусты. Для значений 0 и 2 мода равна 0, асимметрия 0, эксцесс −2, центр масс совпадает со вторым пикселем.',
        'מרכז המסה משקלל את מרכזי פיקסלי המקור לפי העוצמה המקורית ביחידות DN. אם הסכום אפס שתי הקואורדינטות ריקות. השכיח הוא הערך הקטן מבין הערכים בעלי התדירות הגבוהה ביותר. הצידוד m₃/m₂^1.5 ועודף הגבנוניות m₄/m₂² − 3 משתמשים במומנטים מרכזיים עם מחלק n. בעוצמה קבועה שניהם נותרים ריקים. עבור הערכים 0 ו־2 השכיח הוא 0, הצידוד 0, העודף −2 ומרכז המסה בפיקסל השני.',
    )),
    (('Check missing values', 'Проверить пропуски', 'בדיקת ערכים חסרים'), (
        'Measured (ok) indicates a completed calculation. Geometry only (geometry_only) means the original intensities could not be verified. Restore the matching source or raw tiles. For Skipped (rejected), read the reason and check the exact mask and its version. For a stale report, repeat the calculation on current masks before opening objects or exporting.',
        '«Измерено» (ok) означает, что расчёт выполнен. «Только геометрия» (geometry_only) указывает, что не удалось проверить исходную яркость. Восстановите соответствующий исходник или необработанные тайлы. Для статуса «Пропущено» (rejected) прочитайте причину и проверьте точную маску и её версию. Если отчёт устарел, повторите расчёт по актуальным маскам, чтобы снова открывать объекты и экспортировать данные.',
        'המצב נמדד (ok) מציין שהחישוב הושלם. גאומטריה בלבד (geometry_only) מציין שלא ניתן לאמת את עוצמות המקור. שחזרו את קובץ המקור המתאים או את האריחים הגולמיים. כשהמצב הוא דולג (rejected), קראו את הסיבה ובדקו את המסכה המדויקת ואת גרסתה. אם הדוח אינו עדכני, חזרו על החישוב עם המסכות העדכניות כדי לפתוח עצמים או לייצא נתונים.',
    )),
    (('Find and inspect a mask', 'Найти и проверить маску', 'איתור מסכה ובדיקתה'), (
        'Search by tile, object ID or reason. Filter by status or contact with the source edge. Area accepts whole numbers from zero in px². Circularity accepts values from 0 to 1 with a decimal point or comma. Both limits are inclusive. Select a row and click Open object to check its mask.',
        'Ищите по тайлу, ID объекта или причине. Можно отобрать строки по статусу или касанию края исходника. Для площади задайте целые числа от нуля в px², для коэффициента круглости — значения от 0 до 1 с десятичной точкой или запятой. Обе границы включены. Выберите строку и нажмите «Открыть объект», чтобы проверить маску.',
        'חפשו לפי אריח, מזהה עצם או סיבה. אפשר לסנן לפי מצב או נגיעה בגבול תמונת המקור. לשטח הזינו מספרים שלמים מאפס ומעלה בפיקסלים רבועים. למעגליות הזינו ערכים בין 0 ל־1 עם נקודה או פסיק עשרוני. שני הגבולות נכללים בטווח. בחרו שורה ולחצו על פתיחת עצם כדי לבדוק את המסכה.',
    )),
    (('Export the visible measurements', 'Экспорт видимых измерений', 'ייצוא המדידות הגלויות'), _EXPORT),
    (('Filter audit', 'Проверка фильтров', 'בדיקת הסינון'), (
        'The excluded list in manifest.json contains the tile and ID of every hidden object and all reasons for hiding it. For example, area_px2_below_min means the area is below the lower bound. No masks or measurement values are removed from the project.',
        'В списке excluded файла manifest.json указаны тайл и ID каждого скрытого объекта и все причины исключения. Например, area_px2_below_min означает площадь меньше нижней границы. В проекте сохраняются все маски и результаты.',
        'ברשימה excluded בקובץ manifest.json מופיעים האריח והמזהה של כל עצם מוסתר וכל הסיבות להסתרה. למשל, area_px2_below_min פירושו שהשטח קטן מהגבול התחתון. כל המסכות והמדידות נשמרות בפרויקט.',
    )),
    (('Nuclei and cells', 'Ядра и клетки', 'גרעינים ותאים'), _MICROSCOPY),
)


def install(topics, guided, related, translate):
    """Link the report to both entry points and to the separate microscopy export."""
    key = 'mask_measurements'
    topics[key] = dict(title=translate('Measurements from saved masks', 'Измерения по сохранённым маскам',
                                       'מדידות ממסכות שמורות'), paragraphs=(), parameters=())
    guided[key] = tuple((translate(*heading), translate(*body)) for heading, body in _SECTIONS)
    entries = {'object_features': _SELECTION, 'results': _ALL, 'export': _EXPORT, 'microscopy_2d': _MICROSCOPY}
    related[key] = tuple(entries)
    for destination, summary in entries.items():
        related[destination] += (key,)
        topics[destination]['paragraphs'] += (translate(*summary),)
