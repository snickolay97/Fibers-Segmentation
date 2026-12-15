"""Localized help for source-bound regions, profiles and ImageJ exchange."""

from src.default_settings import ROI_DEFAULTS, ROI_DEFAULTS_VERSION


HINT = (
    'Use Regions… to measure the same areas on several TIFF channels, plot a line profile or save an ROI set.',
    'В окне «Области…» можно измерить одни и те же участки в нескольких каналах TIFF, построить профиль по линии и сохранить набор ROI.',
    'באזורים… אפשר למדוד את אותם אזורים בכמה ערוצי TIFF, להציג פרופיל לאורך קו ולשמור קבוצת אזורי עניין (ROI).',
)

_VIEWER = (
    'In Preparation, select the source TIFF, channel and plane. Open View whole image… and click Regions… to work with regions of interest (ROI) on that plane. Channel and plane indices start at 0.',
    'В «Подготовке» выберите исходный TIFF, канал и плоскость. Откройте «Просмотр всего снимка…» и нажмите «Области…», чтобы работать с областями интереса (ROI) на этой плоскости. Нумерация каналов и плоскостей начинается с 0.',
    'בהכנה בחרו את קובץ ה־TIFF המקורי, את הערוץ ואת המישור. פתחו את תצוגת התמונה המלאה… ולחצו על אזורים… כדי לעבוד עם אזורי עניין (ROI) במישור הזה. מספור הערוצים והמישורים מתחיל ב־0.',
)

_OBJECTS = (
    'To start from masks, select objects on a tile in Objects → Masks → Automatic and click Regions… in Features. The set captures the exact masks, including holes, with their measurement version. A matching project TIFF is required even if raw tiles exist. If any mask fails verification, check the selection and the current version before retrying.',
    'Чтобы взять готовые маски, выберите объекты на тайле в разделе «Объекты → Маски → Автоматический», перейдите в «Признаки» и нажмите «Области…». В набор попадут точные копии масок с отверстиями и ссылкой на версию измерений. Даже при наличии необработанных тайлов нужен соответствующий исходный TIFF проекта. Если проверку не прошла хотя бы одна маска, проверьте выбранные объекты и актуальность версии и повторите попытку.',
    'כדי להתחיל ממסכות בחרו עצמים באותו אריח בעצמים ← מסכות ← אוטומטי, עברו למאפיינים ולחצו על אזורים… הקבוצה מכילה עותקים מדויקים של המסכות כולל החורים ופרטי גרסת המדידות. נדרש קובץ TIFF תואם בפרויקט גם אם יש אריחים גולמיים. אם אחת המסכות לא עברה אימות, בדקו את הבחירה ואת גרסת המדידות הנוכחית ונסו שוב.',
)

_VERSIONS = (
    'You can measure before saving. Click Save set to keep a new version in the project with its regions, scale, channels and profile settings. Use Open version… to return to a saved set for the same source and plane. Save changes before switching versions or closing. A single contour JSON stores one drawing separately.',
    'Измерять можно и до сохранения. Нажмите «Сохранить набор», чтобы записать в проект новую версию с областями, масштабом, каналами и настройками профиля. Команда «Открыть версию…» вернёт сохранённый набор для того же исходника и плоскости. Сохраните изменения перед сменой версии или закрытием. Файл JSON одиночного контура хранит один рисунок отдельно.',
    'אפשר למדוד גם לפני השמירה. לחצו על שמירת קבוצה כדי לשמור בפרויקט גרסה חדשה עם האזורים, קנה המידה, הערוצים והגדרות הפרופיל. בפתיחת גרסה… אפשר לחזור לקבוצה שנשמרה עבור אותו מקור ואותו מישור. שמרו שינויים לפני מעבר לגרסה אחרת או סגירה. קובץ JSON של מתאר יחיד שומר שרטוט אחד בנפרד.',
)

_MEASURE = (
    'Select the regions, check the channels to measure and click Measure. Each row pairs one ROI with one measurement channel. Three regions on two channels give 3 × 2 = 6 rows. The channel used to create the region may differ from the channel supplying the original intensity values. Repeated rows for one ROI still represent one region.',
    'Выделите области, отметьте нужные каналы и нажмите «Измерить». Одна строка соответствует одной области и одному каналу измерения. Для трёх областей и двух каналов получится 3 × 2 = 6 строк. Исходную яркость можно брать из другого канала, чем тот, где создана маска. При подсчёте объектов учитывайте каждую область один раз.',
    'בחרו אזורים, סמנו את הערוצים הרצויים ולחצו על מדידה. כל שורה מייצגת שילוב של אזור אחד וערוץ מדידה אחד. עבור שלושה אזורים ושני ערוצים מתקבלות 3 × 2 = 6 שורות. ערוץ המקור שממנו נמדדת העוצמה יכול להיות שונה מהערוץ שבו נוצרה המסכה. בספירת העצמים יש לספור כל אזור פעם אחת.',
)

_SECTIONS = (
    (('Start from an image', 'Начать с изображения', 'התחלה מתמונה'), _VIEWER),
    (('Use existing masks', 'Использовать готовые маски', 'שימוש במסכות קיימות'), _OBJECTS),
    (('Draw on the source grid', 'Нарисовать область в координатах исходника', 'שרטוט ברשת המקור'), (
        'Click once for a point. Drag for a line, rectangle or oval. For a polyline or polygon, click at each vertex and finish with Enter or a double-click. Backspace removes the last vertex. Esc clears only the draft. Zoom with the wheel and drag in Pan image mode.',
        'Для точки щёлкните один раз. Отрезок, прямоугольник и овал рисуйте перетаскиванием. Для ломаной или многоугольника щёлкните по очереди в вершинах и завершите построение клавишей Enter или двойным щелчком. Backspace убирает последнюю вершину, Esc сбрасывает только черновик. Колесо меняет масштаб, в режиме «Перемещение» перетаскивайте снимок.',
        'לנקודה לחצו פעם אחת. לקטע, מלבן או אליפסה גררו את העכבר. לקו שבור או למצולע לחצו בכל קודקוד וסיימו עם Enter או בלחיצה כפולה. Backspace מסיר את הקודקוד האחרון. Esc מנקה רק את הטיוטה. שנו את התקריב בגלגלת וגררו את התמונה במצב הזזה.',
    )),
    (('Check fine detail', 'Проверить мелкие детали', 'בדיקת פרטים קטנים'), (
        'Zoom to 100% or more. When available, the full-resolution crop replaces the preview after loading. If the reduced preview label remains, fine detail may be missing. Coordinates and measurements always refer to the original TIFF. Changing the preview channel does not select the channels to measure.',
        'Увеличьте масштаб до 100% или больше. При наличии доступа к исходным пикселям после загрузки появится фрагмент в полном разрешении. Если осталась надпись «Уменьшенный обзор», мелкие детали могут быть не видны. Для координат и измерений всегда используется исходный TIFF. Смена канала просмотра не меняет выбор каналов для измерения.',
        'הגדילו ל־100% או יותר. אם הפיקסלים המקוריים זמינים, בתום הטעינה יוצג הקטע ברזולוציה מלאה. אם נשאר הכיתוב ״תצוגה מוקטנת״, ייתכן שפרטים קטנים אינם נראים. הקואורדינטות והמדידות מתייחסות תמיד לקובץ ה־TIFF המקורי. שינוי ערוץ התצוגה אינו משנה את בחירת הערוצים למדידה.',
    )),
    (('Select rows and show outlines', 'Выделить строки и показать контуры', 'בחירת שורות והצגת מתארים'), (
        'The selected rows determine which regions you measure. Checkboxes in the region list control outline visibility. Even a hidden region is measured if its row is selected. Selected outlines appear in amber. Use Edit region… to change the name, group or colour.',
        'Для измерения выделяйте строки. Флажки в списке областей управляют видимостью контуров. Скрытая область тоже попадёт в измерение, если её строка выделена. Выбранные контуры подсвечены янтарным цветом. Через «Свойства…» можно изменить название, группу и цвет.',
        'השורות שנבחרו קובעות אילו אזורים יימדדו. תיבות הסימון ברשימת האזורים שולטות בהצגת המתארים. גם אזור מוסתר יימדד אם השורה שלו נבחרה. המתארים שנבחרו מודגשים בצבע ענבר. דרך מאפייני אזור… אפשר לשנות את השם, הקבוצה והצבע.',
    )),
    (('Combine areas', 'Объединить области или найти пересечение', 'איחוד וחיתוך של אזורים'), (
        'Select at least two regions created on the same channel. Combine counts each pixel once. Intersect keeps only pixels common to all selected regions and requires some overlap. Both produce masks. A point represents one pixel. Lines and polylines use profiles and cannot participate in a mask operation.',
        'Выделите не менее двух областей, созданных в одном канале. Команда «Объединить» учитывает каждый пиксель один раз. Команда «Пересечь» оставляет только общие для всех областей пиксели, поэтому нужно хотя бы частичное перекрытие. Результат обеих операций — маска. Точка представляет один пиксель. Для отрезков и ломаных строятся профили, операции над масками для них недоступны.',
        'בחרו לפחות שני אזורים שנוצרו באותו ערוץ. באיחוד כל פיקסל נספר פעם אחת. בחיתוך נשמרים רק הפיקסלים המשותפים לכל האזורים שנבחרו ולכן דרושה חפיפה כלשהי. שתי הפעולות יוצרות מסכות. נקודה מייצגת פיקסל יחיד. לקטעים ולקווים שבורים מחשבים פרופילים ואי אפשר לכלול אותם בפעולות על מסכות.',
    )),
    (('Set a local scale', 'Задать масштаб для набора', 'כיול מקומי של קנה המידה'), (
        'Select a straight line of known length and use Set scale… to enter a positive length in µm. For example, 10 µm across 20 px gives 0.5 µm/px on both axes. Check the TIFF metadata before confirming a difference. One line cannot establish two different pixel sizes. The TIFF button restores the available X and Y scales or pixel units. This override applies only to this region set and leaves the project calibration unchanged.',
        'Выберите отрезок известной длины и нажмите «Задать масштаб…». Введите положительную длину в мкм. Например, 10 мкм на 20 px дают 0,5 мкм/px по обеим осям. При расхождении проверьте метаданные TIFF перед подтверждением. По одному отрезку нельзя установить два разных размера пикселя. Кнопка TIFF возвращает доступные масштабы X и Y либо пиксельные единицы. Ручная калибровка действует только в этом наборе областей и сохраняет калибровку проекта без изменений.',
        'בחרו קטע שאורכו ידוע ולחצו על הגדרת קנה מידה… הזינו אורך חיובי במיקרומטרים. לדוגמה, 10 מיקרומטרים לאורך 20 פיקסלים נותנים 0.5 מיקרומטר לפיקסל בשני הצירים. במקרה של אי־התאמה בדקו את נתוני ה־TIFF לפני האישור. מקטע יחיד אי אפשר להסיק שני גדלי פיקסל שונים. כפתור TIFF משחזר את קני המידה הזמינים בצירי X ו־Y או את יחידות הפיקסלים. הכיול הידני חל רק על קבוצת האזורים הזאת ומשאיר את כיול הפרויקט ללא שינוי.',
    )),
    (('Save a scale bar', 'Сохранить масштабную линейку', 'שמירת סרגל קנה מידה'), (
        'Scale bar PNG… saves a new copy of the full grayscale overview for the preview channel. The bar below the image uses the horizontal pixel size X, including when Y differs. A 100 px field at 0.5 µm/px spans 50 µm. Without calibration, first use Set scale… on a known line. The PNG uses display contrast and 8-bit levels. Measure the original for quantitative results. Choose a new file outside protected data.',
        'Команда «PNG с масштабной линейкой…» сохраняет в новый файл обзор всего снимка в канале просмотра. Линейка под снимком использует горизонтальный размер пикселя X, в том числе при другом Y. Поле шириной 100 px при 0,5 мкм/px охватывает 50 мкм. Если калибровки нет, сначала нажмите «Задать масштаб…» для известного отрезка. В PNG используется контраст обзора и 8-битная яркость. Для измерений берите исходник. Выберите новый файл за пределами защищённых данных.',
        'הפקודה ״PNG עם סרגל קנה מידה…״ שומרת עותק חדש של התצוגה המלאה בגוני אפור בערוץ התצוגה. הסרגל מתחת לתמונה משתמש בגודל הפיקסל האופקי X גם כאשר Y שונה. שדה ברוחב 100 פיקסלים בקנה מידה של 0.5 מיקרומטר לפיקסל משתרע על 50 מיקרומטר. ללא כיול השתמשו תחילה בהגדרת קנה מידה… על קטע באורך ידוע. קובץ PNG משתמש בניגודיות התצוגה ובעומק 8 סיביות. למדידות השתמשו במקור. בחרו קובץ חדש מחוץ לנתונים המוגנים.',
    )),
    (('Save and reopen a set', 'Сохранить и открыть набор', 'שמירה ופתיחה של קבוצה'), _VERSIONS),
    (('Import a saved contour', 'Импортировать сохранённый контур', 'ייבוא מתאר שמור'), (
        'Use Import… for a SoLoData contour JSON from the same unchanged image. Check and confirm the active TIFF and plane. A closed contour becomes a polygon. An open path becomes a line or polyline. An older oval saved as vertices remains a polygon. A newly drawn oval keeps its defining rectangle. If a saved set or contour is rejected, check the source, frame and file version.',
        'Через «Импорт…» можно открыть JSON контура SoLoData с того же неизменённого изображения. Проверьте и подтвердите текущий TIFF и плоскость. Замкнутый контур становится многоугольником, открытый — отрезком или ломаной. Старый овал, сохранённый как набор вершин, останется многоугольником. У нового овала сохраняется задающий его прямоугольник. Если набор или контур не открывается, проверьте исходник, кадр и версию файла.',
        'דרך ייבוא… אפשר לפתוח קובץ JSON של מתאר SoLoData מאותה תמונה שלא השתנתה. בדקו ואשרו את קובץ ה־TIFF ואת המישור הפעיל. מתאר סגור הופך למצולע, ומתאר פתוח לקטע או לקו שבור. אליפסה ישנה שנשמרה כקודקודים נשארת מצולע. אליפסה חדשה נשמרת עם המלבן שמגדיר אותה. אם הקבוצה או המתאר אינם נטענים, בדקו את תמונת המקור, המסגרת וגרסת הקובץ.',
    )),
    (('Verify channel alignment', 'Проверить совмещение каналов', 'בדיקת חפיפה בין ערוצים'), (
        'Check that the same physical point appears at the same pixel across the creation and measurement channels. Missing OME position data require explicit confirmation when several channels are involved. A known position mismatch blocks the calculation. Use an aligned source or a single matching channel. Equal stage coordinates alone cannot establish optical alignment.',
        'Убедитесь, что одна и та же точка образца находится в одном и том же пикселе в канале создания области и каналах измерения. При неполных координатах OME для нескольких каналов потребуется подтвердить совмещение. Известное несовпадение положения блокирует расчёт. Используйте совмещённый исходник или один совпадающий канал. Даже одинаковые координаты столика не гарантируют оптического совмещения.',
        'ודאו שאותה נקודה בדגימה מופיעה באותו פיקסל בערוץ שבו נוצר האזור ובערוצי המדידה. אם נתוני המיקום של OME חלקיים ונכללים כמה ערוצים, נדרש אישור מפורש של החפיפה. הבדל ידוע במיקום חוסם את החישוב. השתמשו בתמונת מקור מיושרת או בערוץ תואם יחיד. קואורדינטות זהות של במת המיקרוסקופ לבדן אינן מבטיחות חפיפה אופטית.',
    )),
    (('Measure across channels', 'Измерить по каналам', 'מדידה בכמה ערוצים'), _MEASURE),
    (('Read a histogram', 'Прочитать гистограмму', 'קריאת היסטוגרמה'), (
        'Select a point, area or exact mask in the results and click Intensity histogram… to reread the verified original. Move over a bar or use arrow keys. The graph groups native intensity levels into at most 256 bars, labelled in DN. Each height counts pixels. Holes are excluded and zero intensity counts. Export CSV… here saves just this row, its manifest and histogram.csv with one count per occupied DN. Even if 256 and 257 share a bar, their exported counts are separate.',
        'В результатах выберите точку, площадную область или точную маску и нажмите «Гистограмма яркости…». Программа заново проверит и прочитает исходник. Наведите курсор на столбец или используйте стрелки. График объединяет уровни исходной яркости в группы, до 256 столбцов. Подпись показывает диапазон DN, высота — число пикселей. Отверстия исключаются, нулевая яркость учитывается. В этом окне «Экспорт CSV…» сохраняет одну строку, манифест и histogram.csv с частотой каждого встреченного значения DN. Даже если 256 и 257 попали в один столбец, в CSV их частоты записаны раздельно.',
        'בתוצאות בחרו נקודה, שטח או מסכה מדויקת ולחצו על ״היסטוגרמת עוצמה…״ לקריאה חוזרת של המקור לאחר אימות. הצביעו על עמודה או השתמשו בחצים. הגרף מקבץ את רמות העוצמה המקוריות לעד 256 עמודות המסומנות ביחידות DN. הגובה מציין את מספר הפיקסלים. חורים אינם נכללים ועוצמה אפס נכללת. ״ייצוא CSV…״ כאן שומר רק את השורה הזו, את המניפסט ואת histogram.csv עם שכיחות לכל ערך DN שהופיע. גם אם 256 ו־257 באותה עמודה, השכיחויות מיוצאות בנפרד.',
    )),
    (('Read a line profile', 'Прочитать профиль яркости', 'קריאת פרופיל עוצמה'), (
        'Select a line or polyline. The profile follows the path from start to end at equal intervals of at most 1 px. Choose an odd strip width of 1–101 px. Each value averages samples spaced 1 px apart across the strip, perpendicular to the path in pixel coordinates. At a vertex, the next segment sets the direction. Zeros count. Samples beyond the outermost pixel centres are omitted, so count can drop near an edge. Each position has equal weight in the mean for the line.',
        'Выберите отрезок или ломаную. Профиль строится вдоль линии от начала до конца с равномерным шагом не более 1 px. Задайте нечётную ширину полосы 1–101 px. В каждой позиции усредняются отсчёты, взятые через 1 px поперёк полосы по нормали к линии в сетке пикселей. На изломе направление задаёт следующий сегмент. Нули учитываются. Отсчёты за пределами центров крайних пикселей исключаются, поэтому число отсчётов count у края может уменьшиться. В среднем по линии все позиции профиля имеют одинаковый вес.',
        'בחרו קטע או קו שבור. הפרופיל עוקב אחר הקו מתחילתו ועד סופו במרווחים שווים של פיקסל אחד לכל היותר. בחרו רוחב פס אי־זוגי בטווח 1–101 פיקסלים. בכל מיקום מחשבים ממוצע של דגימות במרווח של פיקסל אחד בניצב לקו ברשת הפיקסלים. בקודקוד הכיוון נקבע לפי הקטע הבא. ערכי אפס נכללים. דגימות מעבר למרכזי הפיקסלים הקיצוניים מושמטות, לכן מספר הדגימות count עשוי לרדת ליד השוליים. בממוצע העוצמה לאורך הקו לכל מיקום בפרופיל משקל שווה.',
    )),
    (('Choose the interpolation', 'Выбрать интерполяцию', 'בחירת שיטת אינטרפולציה'), (
        'Nearest uses the nearest pixel centre. Bilinear interpolation weights neighbouring intensities by position and can produce fractional values. For a 10 px line at width 1, the profile has 11 positions including both endpoints. Keep the same width and interpolation when comparing profiles.',
        'Метод ближайшего соседа берёт яркость ближайшего центра пикселя. Билинейная интерполяция взвешивает яркость соседних пикселей по положению точки и может давать дробные значения. На отрезке длиной 10 px при ширине 1 px получается 11 позиций вместе с обоими концами. Сравнивайте профили при одинаковой ширине и интерполяции.',
        'בשיטת השכן הקרוב משתמשים בעוצמה במרכז הפיקסל הקרוב ביותר. אינטרפולציה ביליניארית משקללת את עוצמות הפיקסלים השכנים לפי המיקום ועשויה לתת ערכים שאינם שלמים. לאורך קטע באורך 10 פיקסלים וברוחב פיקסל אחד מתקבלות 11 עמדות כולל שני הקצוות. השוו פרופילים באותו רוחב ובאותה שיטת אינטרפולציה.',
    )),
    (('Inspect a sample', 'Проверить отдельный отсчёт', 'בדיקת דגימה בודדת'), (
        'In the results, select a row for a line and channel and enable Intensity profile. Move over the plot to read a sample. With the plot in focus, use the left and right arrow keys to step between samples or Home and End to reach the endpoints.',
        'В результатах выделите строку нужной линии и канала и включите «Профиль яркости». Наведите курсор на график, чтобы прочитать отсчёт. Когда график в фокусе, стрелки влево и вправо переключают отсчёты, а клавиши Home и End переходят к началу и концу профиля.',
        'בתוצאות בחרו את השורה של הקו והערוץ הרצויים וסמנו את האפשרות ״פרופיל עוצמה״. הצביעו על הגרף לקריאת דגימה. כשהמיקוד בגרף, השתמשו בחצים ימינה ושמאלה למעבר בין דגימות ובמקשים Home ו־End למעבר לקצוות.',
    )),
    (('Locate a sample on the image', 'Найти отсчёт на снимке', 'איתור דגימה בתמונה'), (
        'Follow the marker beside the graph. It tracks the centre of the sampled strip on an enlarged part of the overview. If the preview channel differs from the profile, click Show C 1 for channel 1 or the corresponding button for another channel. The measured values and the channel selection for future measurements stay unchanged.',
        'Следите за меткой рядом с графиком. Она показывает середину измеряемой полосы на увеличенном фрагменте обзора. Если канал просмотра отличается от канала профиля, нажмите «Показать C 1» для канала 1 или соответствующую кнопку для другого канала. Результаты и выбор каналов для следующих измерений сохраняются.',
        'עקבו אחרי הסמן ליד הגרף. הוא מציג את מרכז רצועת הדגימה על קטע מוגדל מהתצוגה המקדימה. אם ערוץ התצוגה שונה מערוץ הפרופיל, לחצו על ״הצגת C 1״ לערוץ 1 או על הכפתור המתאים לערוץ אחר. התוצאות ובחירת הערוצים למדידות הבאות נשמרות.',
    )),
    (('Settings and limits', 'Настройки и ограничения', 'הגדרות ומגבלות'), (
        f'Factory settings v{ROI_DEFAULTS_VERSION} use a width of {ROI_DEFAULTS["width"]} px and {ROI_DEFAULTS["interpolation"]} interpolation. A set can contain up to 10,000 regions and use up to 64 MiB on disk. A raster region can span up to 32 million pixels in its bounding box. If a shape fails, check for self-intersections, repeated adjacent vertices and coordinates outside the image.',
        f'В заводских настройках версии {ROI_DEFAULTS_VERSION} ширина полосы равна {ROI_DEFAULTS["width"]} px, метод интерполяции — {ROI_DEFAULTS["interpolation"]}. В наборе допускается до 10 000 областей, размер файла — до 64 МиБ. В рамке растровой области может быть до 32 млн пикселей. При ошибке построения проверьте самопересечения, совпадающие соседние вершины и выход за пределы изображения.',
        f'בהגדרות היצרן בגרסה {ROI_DEFAULTS_VERSION} רוחב הפס הוא {ROI_DEFAULTS["width"]} פיקסלים ושיטת האינטרפולציה היא {ROI_DEFAULTS["interpolation"]}. קבוצה יכולה להכיל עד 10,000 אזורים וגודל הקובץ מוגבל ל־64 MiB. במלבן התוחם של אזור ברשת יכולים להיות עד 32 מיליון פיקסלים. אם השרטוט נדחה, בדקו חיתוכים עצמיים, קודקודים סמוכים זהים ונקודות מחוץ לתמונה.',
    )),
    (('If a measurement exceeds a limit', 'Если превышен предел измерения', 'חריגה ממגבלות המדידה'), (
        'Measure fewer regions or channels at a time. Each run allows up to 10,000 region and channel pairs and 250,000 profile positions across all channels. For TIFFs requiring full decoding, the overview and detail views allow 64 MiB decoded, the measurement engine allows 512 MiB. To open a larger series in this window, use a memory-mappable uncompressed TIFF.',
        'Выберите меньше областей или каналов за один раз. За один запуск обрабатывается до 10 000 пар «область и канал» и до 250 000 позиций профилей суммарно по всем каналам. При полной распаковке TIFF в память предел составляет 64 МиБ для открытия и просмотра, 512 МиБ для самого расчёта. Для просмотра более крупных серий используйте несжатый TIFF с поддержкой прямого доступа к пикселям.',
        'בחרו פחות אזורים או ערוצים בכל פעם. בכל הפעלה אפשר למדוד עד 10,000 שילובים של אזור וערוץ ועד 250,000 מיקומים בפרופילים בכל הערוצים יחד. אם נדרש פענוח מלא של הסדרה בזיכרון, המגבלה היא 64 MiB לפתיחה ולתצוגה ו־512 MiB לחישוב עצמו. לסדרות גדולות יותר השתמשו בקובץ TIFF לא דחוס התומך במיפוי לזיכרון.',
    )),
    (('Export measurements and samples', 'Экспортировать измерения и отсчёты', 'ייצוא מדידות ודגימות'), (
        'After changing the selection or settings, measure again. Export CSV… saves the results of the last calculation. Keep measurements.csv with manifest.json. For lines, profiles.csv records individual samples and their positions. Distances in µm require a valid scale. Save the set separately to reopen the regions in the project.',
        'После изменения выделения или настроек повторите измерение. Кнопка «Экспорт CSV…» сохраняет результаты последнего расчёта. Храните measurements.csv вместе с manifest.json. Для линий в profiles.csv записываются отдельные отсчёты и их положения. Для расстояний в мкм нужен достоверный масштаб. Чтобы вернуться к областям в проекте, отдельно сохраните набор.',
        'אחרי שינוי הבחירה או ההגדרות מדדו שוב. הכפתור ייצוא CSV… שומר את תוצאות החישוב האחרון. שמרו את measurements.csv יחד עם manifest.json. עבור קווים הקובץ profiles.csv מתעד את הדגימות ואת מיקומן. מרחקים במיקרומטרים דורשים כיול תקף. כדי לחזור לאזורים בפרויקט שמרו גם את הקבוצה בנפרד.',
    )),
    (('Exchange regions with ImageJ', 'Обмен областями с ImageJ', 'העברת אזורים מול ImageJ'), (
        'Use Import… to read one .roi or a .zip collection. Confirm the source image yourself. An ROI file alone cannot identify it reliably. Check the overlay before measuring. Use ImageJ… to export supported regions to a new file. Exchange preserves geometry, name and position. Keep the project set for styles, exact masks, polylines and parametric ovals.',
        'Через «Импорт…» откройте одну область .roi или коллекцию .zip. Подтвердите соответствие исходному изображению. По одному файлу ROI надёжно определить исходник нельзя. Перед измерением проверьте наложение. Через «ImageJ…» экспортируйте поддерживаемые области в новый файл. При обмене сохраняются геометрия, имя и положение. Оформление, точные маски, ломаные и параметрические овалы сохраняйте в наборе проекта.',
        'דרך ייבוא… פתחו אזור יחיד בקובץ .roi או אוסף בקובץ .zip. אשרו שהאזורים שייכים לתמונת המקור. קובץ ROI לבדו אינו מזהה אותה בוודאות. בדקו את החפיפה לפני המדידה. דרך ImageJ… ייצאו את האזורים הנתמכים לקובץ חדש. בהעברה נשמרים הגאומטריה, השם והמיקום. שמרו את העיצוב, המסכות המדויקות, הקווים השבורים והאליפסות הפרמטריות בקבוצת הפרויקט.',
    )),
    (('Check coordinates and file sizes', 'Проверить координаты и размеры файлов', 'בדיקת קואורדינטות וגודל הקבצים'), (
        'Single points and straight lines use pixel centres. Axis-aligned rectangles and simple polygons use integer pixel boundaries. The right and bottom rectangle boundaries are exclusive. A .roi file can be up to 512 KiB. A .zip can hold up to 2,048 entries and must fit within 16 MiB both before and after decompression.',
        'Одиночные точки и отрезки задаются относительно центров пикселей. Для прямоугольников без поворота и простых многоугольников используются целочисленные координаты границ пикселей. Правая и нижняя границы прямоугольника не включаются. Предельный размер файла .roi — 512 КиБ. В архиве .zip допускается до 2048 записей, размер архива до и после распаковки не должен превышать 16 МиБ.',
        'נקודות יחידות וקטעים מוגדרים ביחס למרכזי הפיקסלים. מלבנים המקבילים לצירים ומצולעים פשוטים משתמשים בקואורדינטות שלמות בגבולות הפיקסלים. הגבול הימני והגבול התחתון של המלבן אינם נכללים. גודל קובץ .roi מוגבל ל־512 KiB. קובץ .zip יכול להכיל עד 2,048 רשומות וגודלו מוגבל ל־16 MiB לפני החילוץ ואחריו.',
    )),
    (('Match the ImageJ plane', 'Проверить плоскость ImageJ', 'בדיקת המישור ב־ImageJ'), (
        'ImageJ C/Z/T indices start at 1. Zero leaves that axis unrestricted. An unassigned region uses the active plane and preview channel. An older file may give a single stack position with channels varying fastest. Regions with conflicting position types, a different plane or an unsupported shape are skipped with a reason. Check the list before continuing.',
        'В ImageJ индексы C/Z/T начинаются с 1, а 0 означает отсутствие привязки по этой оси. Для области без привязки используются текущая плоскость и канал просмотра. В старом формате возможен один номер позиции в стеке, где первыми меняются каналы. При конфликте привязок, несовпадении плоскости или неподдерживаемой форме область пропускается с указанием причины. Проверьте список перед продолжением.',
        'ב־ImageJ מספור C/Z/T מתחיל ב־1 והערך 0 מציין שאין שיוך לציר הזה. לאזור ללא שיוך משמשים המישור הפעיל וערוץ התצוגה. בקובץ ישן ייתכן מספר מיקום יחיד במחסנית שבה הערוצים משתנים תחילה. אם יש סתירה בין השיוכים, המישור שונה או הצורה אינה נתמכת, האזור מדולג והסיבה מוצגת. בדקו את הרשימה לפני שתמשיכו.',
    )),
)


def install(topics, guided, related, translate):
    """Index the guide and link both launch paths and related measurement tools."""
    key = 'roi_manager'
    topics[key] = dict(title=translate('Regions of interest (ROI) and profiles', 'Области интереса (ROI) и профили',
                                       'אזורי עניין (ROI) ופרופילים'), paragraphs=(), parameters=('channel', 'plane'))
    guided[key] = tuple((translate(*heading), translate(*body)) for heading, body in _SECTIONS)
    entries = {'source_viewer': _VIEWER, 'object_features': _OBJECTS, 'mask_measurements': _MEASURE,
               'image_contour': _VERSIONS}
    related[key] = tuple(entries)
    for destination, summary in entries.items():
        related[destination] = (*related.get(destination, ()), key)
        topics[destination]['paragraphs'] += (translate(*summary),)
