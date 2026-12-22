"""Localized guidance for checking a projected fiber axis and its sections."""

from src.default_settings import FIBER_DEFAULTS, FIBER_DEFAULTS_VERSION


HINT = (
    'Open Fiber… for one exact mask. Check the proposed axis and excluded sections before confirming the 2D measurement.',
    'Откройте «Волокно…» для одной точной маски. Проверьте предложенную ось и исключённые сечения перед подтверждением измерения в 2D.',
    'פתחו את סיב… עבור מסכה מדויקת אחת. בדקו את הציר המוצע ואת החתכים שנפסלו לפני אישור המדידה במישור התמונה.',
)

_OBJECTS = (
    'For a Manual or SAM mask, choose a class and Confirm mask and class. Reviewed means the draft is ready. Select it and open Features. Choose Yes to publish all reviewed objects in this region and select this mask after measurement, No for existing measurements only, or Cancel to stay in Masks. You can also use Dataset → Publish reviewed objects. Switching to Automatic alone does not measure a draft. '
    'For an already measured object go directly to Objects → Features and select it. Open Features → Fiber… to inspect its exact measurement mask over the original TIFF. Start with an isolated fiber with two clear ends. Length and width describe the 2D projection on the mask channel and plane. A single image cannot give the true 3D length.',
    'Для ручной маски или SAM выберите класс и нажмите «Подтвердить маску и класс». Проверенная маска готова к измерению. Выберите её и откройте «Признаки». «Да» передаст все проверенные объекты области в измерения и выберет эту маску, «Нет» покажет прежние измерения, «Отмена» оставит вас в масках. Можно также выбрать «Набор данных → Передать проверенные объекты». Само переключение в автоматический режим черновик не измеряет. '
    'Уже измеренный объект выберите сразу в разделе «Объекты → Признаки». Откройте «Признаки → Волокно…», чтобы проверить точную измерительную маску на исходном TIFF. Начните с отдельного волокна с двумя различимыми концами. Длина и ширина относятся к проекции 2D в канале и плоскости маски. По одному снимку нельзя определить истинную длину в 3D.',
    'למסכה ידנית או SAM בחרו מחלקה ואשרו מסכה ומחלקה. מסכה שנבדקה מוכנה למדידה. בחרו אותה ופתחו מאפיינים. כן יעביר למדידה את כל העצמים שנבדקו באזור ויבחר את המסכה, לא יציג מדידות קיימות בלבד וביטול ישאיר אתכם במסכות. אפשר גם להעביר עצמים מאושרים מלשונית מערך הנתונים. מעבר לאוטומטי לבדו אינו מודד טיוטה. '
    'לעצם שכבר נמדד עברו ישירות אל עצמים ← מאפיינים ובחרו אותו. פתחו את מאפיינים ← סיב… כדי לבדוק את מסכת המדידה המדויקת על גבי קובץ ה־TIFF המקורי. התחילו בסיב מבודד בעל שני קצוות ברורים. האורך והרוחב מתארים את ההיטל במישור התמונה (2D) בערוץ ובמישור של המסכה. מתמונה אחת אי אפשר להסיק את האורך האמיתי במרחב (3D).',
)

_REGIONS = (
    'In Regions… select one Exact mask row from a current object measurement. To use a hand-drawn axis, also select a line or polyline drawn on the same channel. Click Fiber… to measure on the mask source channel. Drawn polygons and masks made by combining regions lack the required object reference.',
    'В окне «Области…» выделите одну строку типа «Точная маска» из актуальной версии измерений объекта. Для ручной оси дополнительно выделите отрезок или ломаную из того же канала. Нажмите «Волокно…». Расчёт идёт по исходному каналу маски. У произвольных многоугольников и объединений областей нет необходимой привязки к объекту.',
    'באזורים… בחרו שורה אחת מסוג ״מסכה מדויקת״ מגרסת המדידות הנוכחית של העצם. לשימוש בציר ידני בחרו גם קטע או קו שבור ששרטטתם באותו ערוץ. לחצו על סיב… למדידה בערוץ המקור של המסכה. במצולעים שצוירו ובאיחודי אזורים חסר השיוך הדרוש לעצם.',
)

_LENGTH = (
    'The axis length follows the checked path. The chord is the straight distance between its ends. Tortuosity is length divided by a nonzero chord. For example, a 25 px path with a 20 px chord gives 1.25. Aspect_Ratio still describes the equivalent ellipse. Fiber measurements leave the six predictors unchanged.',
    'Длину измеряют вдоль проверенной оси. Хорда — расстояние по прямой между её концами. Извилистость равна отношению длины к ненулевой хорде. Например, при длине 25 px и хорде 20 px она равна 1,25. Признак Aspect_Ratio по-прежнему описывает эквивалентный эллипс. Измерения волокна не меняют шесть предикторов.',
    'אורך הציר נמדד לאורך המסלול שנבדק. המיתר הוא המרחק הישר בין הקצוות. מדד הפתלתלות הוא היחס בין האורך למיתר כאשר המיתר שונה מאפס. למשל, אורך של 25 פיקסלים ומיתר של 20 פיקסלים נותנים יחס של 1.25. התכונה Aspect_Ratio עדיין מתארת את האליפסה השקולה. מדידות הסיב אינן משנות את שש תכונות החיזוי.',
)

STEPS = (
    ('canvas', (
        'Check the yellow Axis and both tips. The purple Skeleton follows pixel centres and may end inside the mask. The suggested axis smooths and centres the path and adjusts its tips. Drag vertices if needed.',
        'Проверьте жёлтую ось и оба конца. Фиолетовый скелет проходит по центрам пикселей и может закончиться внутри маски. Программа сглаживает ось, уточняет её середину и концы. При необходимости перетащите вершины.',
        'בדקו את הציר הצהוב ואת שני הקצוות. השלד הסגול עובר במרכזי הפיקסלים ועשוי להסתיים בתוך המסכה. הציר המוצע מוחלק וממורכז וקצותיו מותאמים. גררו נקודות לפי הצורך.')),
    ('step', (
        'Step sets the maximum spacing of width sections along the axis. Keep the defaults to read length.',
        'Шаг задаёт максимальное расстояние между сечениями вдоль оси. Для длины можно оставить исходные настройки.',
        'הצעד קובע את המרווח המרבי בין חתכי הרוחב לאורך הציר. למדידת אורך אפשר להשאיר את ברירות המחדל.')),
    ('radius', (
        'Radius sets how far each section extends on either side of the axis, in pixels. It controls the strip width.',
        'Радиус задаёт, на сколько пикселей сечение выходит в каждую сторону от оси. От него зависит ширина развёртки.',
        'הרדיוס קובע כמה פיקסלים נבדקים בכל צד של הציר בכל חתך, וכך נקבע רוחב הרצועה.')),
    ('whole', (
        'Whole plane adds a comparison of image directions across the entire source plane. It does not change length.',
        '«Вся плоскость» добавляет сравнение направлений по яркости на всей плоскости исходника. Длина от этого не меняется.',
        'כל המישור מוסיף השוואת כיווני בהירות בכל מישור המקור. אין לכך השפעה על האורך.')),
    ('calculate', (
        'Click Calculate to preview. If disabled, finish editing or draw one open path inside the mask with New axis.',
        'Нажмите «Рассчитать» для предпросмотра. Если кнопка недоступна, закончите правку или нарисуйте один незамкнутый путь внутри маски инструментом «Новая ось».',
        'לחצו על חישוב לתצוגה מקדימה. אם הכפתור מושבת, סיימו את העריכה או ציירו מסלול פתוח בתוך המסכה עם ציר חדש.')),
    ('length', (
        'Read Fiber length (2D) above the image in px and, with calibration, µm. It follows the axis. Chord is the direct distance between tips. Tortuosity is length divided by chord.',
        'Длина волокна (2D) над изображением идёт вдоль оси. Единицы — px и при калибровке мкм. Хорда соединяет концы по прямой. Извилистость равна длине, делённой на хорду.',
        'אורך הסיב במישור מוצג מעל התמונה בפיקסלים ועם כיול גם במיקרומטרים. המיתר מחבר את הקצוות בקו ישר. הפתלתלות היא האורך חלקי המיתר.')),
    ('tabs', (
        'Width profile shows width along the axis, including on hand-drawn masks. Red sections are excluded from the median. Mean width = area / length. Fiber AR = length / mean width. Graph lists branches, Orientation shows directions and Comparison checks a reference.',
        'Профиль показывает ширину вдоль оси, в том числе для ручных масок. Красные сечения исключены из медианы. Средняя ширина = площадь / длина. AR волокна = длина / средняя ширина. «Граф» показывает ветви, «Ориентация» — направления, «Сравнение» — отклонение от эталона.',
        'פרופיל הרוחב מציג רוחב לאורך הציר גם במסכות ידניות. חתכים אדומים אינם נכללים בחציון. הרוחב הממוצע הוא השטח חלקי האורך. AR הוא האורך חלקי הרוחב הממוצע. גרף מציג ענפים, כיווניות מציגה כיוונים והשוואה מציגה הבדל מערך ייחוס.')),
    ('save_button', (
        'After checking the path, choose Confirm and save… to keep the length in Features. Save graph stores only the skeleton. Close Fiber to return to the object.',
        'После проверки пути нажмите «Подтвердить и сохранить…», чтобы видеть длину в «Признаках». «Сохранить граф» записывает только скелет. Закройте окно волокна, чтобы вернуться к объекту.',
        'לאחר בדיקת המסלול בחרו אישור ושמירה… כדי לראות את האורך במאפיינים. שמירת גרף שומרת רק את השלד. סגרו את חלון הסיב כדי לחזור לעצם.')),
)

_GUIDE = tuple('\n'.join(f'{n}. {step[i]}' for n, (_, step) in enumerate(STEPS, 1)) for i in range(3))
GUIDE_TITLE = ('Show steps in Fiber · 2D', 'Показать шаги в окне «Волокно · 2D»', 'הצגת השלבים בחלון סיב · 2D')

_WIDTH = (
    'Select the measured object in Objects → Features. The card shows an automatic estimate for a unique suggested axis, or the latest matching confirmed axis, without opening Fiber. Read px or calibrated µm. Only the median depends on accepted sections. Features shows the median of accepted cross-sections, mean width A/L and Fiber AR = L²/A for one complete fiber. A is total mask area, L is 2D axis length. For 200 µm² and 40 µm, mean width is 5 µm and AR is 8. The ellipse axis ratio uses second moments and does not imply equal area. manual_added flags mask pixels. Older reports may reject all sections (0/48) of a fully manual mask. Recalculate the same mask. A fully hand-drawn mask defines the boundaries. Local repairs still exclude affected sections. Whole-mask area includes repairs. In older versions use Calculate and Confirm and save… to save updated widths.',
    'Выберите измеренный объект в «Объекты → Признаки». В карточке сразу видна оценка по однозначной оси или последний подтверждённый результат для этой маски и масштаба (px, при калибровке также мкм). От принятых сечений зависит только медиана. «Признаки» показывают медиану по принятым сечениям, среднюю ширину A/L и AR волокна = L²/A. Для одного целого волокна A — полная площадь маски, L — длина оси в 2D. При 200 мкм² и 40 мкм средняя ширина равна 5 мкм, AR равен 8. Оси эллипса определяют по вторым моментам, равенство площадей не требуется. manual_added относится к пикселям маски. В старом отчёте по целиком ручной маске могли отклоняться все сечения (0/48). Пересчитайте ту же маску. У целиком нарисованной маски границы задаёт контур. Сечения через локальные достройки исключаются, а в площадь маски достройки входят. Для старой версии измерения нажмите «Рассчитать», затем «Подтвердить и сохранить…».',
    'בחרו עצם שנמדד בעצמים ← מאפיינים. בכרטיס מופיע אומדן אוטומטי לציר חד משמעי או המדידה המאושרת האחרונה לאותה מסכה וקנה מידה, בפיקסלים ובכיול גם במיקרומטרים. רק החציון תלוי בחתכים התקינים. במאפיינים מופיעים חציון החתכים התקינים, רוחב ממוצע A/L ויחס AR = L²/A. עבור סיב שלם אחד A הוא שטח המסכה כולה ו־L הוא אורך הציר במישור. עבור 200 מיקרומטרים רבועים ו־40 מיקרומטרים הרוחב הממוצע הוא 5 מיקרומטרים והיחס הוא 8. צירי האליפסה נקבעים לפי מומנטים מסדר שני ללא דרישה לשטח זהה. manual_added מסמן פיקסלים במסכה. בגרסאות קודמות ייתכן שכל החתכים במסכה ידנית נפסלו (0/48). חשבו מחדש באותה מסכה. במסכה שצוירה ביד קו המתאר קובע את הגבול. חתכים דרך תיקונים מקומיים נפסלים אך התיקונים נכללים בשטח. לגרסה ישנה בחרו חישוב ואחר כך אישור ושמירה….',
)

_SECTIONS = (
    (GUIDE_TITLE, _GUIDE),
    (('Start with a single fiber', 'Выбрать одно волокно', 'בחירת סיב יחיד'), _OBJECTS),
    (('Mean width and Fiber AR', 'Средняя ширина и AR волокна', 'רוחב ממוצע ויחס AR'), _WIDTH),
    (('Use a mask and a line', 'Использовать маску и линию', 'שימוש במסכה ובקו'), _REGIONS),
    (('Check the proposed axis', 'Проверить предложенную ось', 'בדיקת הציר המוצע'), (
        'One open skeleton with two ends can provide an initial axis. If smoothing crosses the background, the path can follow diagonal contacts or the skeleton itself. Check both tips and bends against the image. Review compact shapes, rings, forks, crossings and gaps manually. Adding all branch lengths cannot establish the length of one fiber.',
        'По единственной незамкнутой цепочке скелета с двумя концами можно предложить начальную ось. Если сглаженный путь выходит на фон, трасса может пройти через углы соседних пикселей или по самому скелету. Сверьте с изображением оба конца и изгибы. Компактную форму, кольцо, развилку, пересечение или разрыв проверьте вручную. Сумма длин всех ветвей не определяет длину одного волокна.',
        'שלד בצורת שרשרת פתוחה יחידה בעלת שני קצוות יכול לספק ציר ראשוני. אם החלקת המסלול חוצה את הרקע, המסלול עשוי לעבור דרך נקודות מגע אלכסוניות או לאורך השלד עצמו. בדקו בתמונה את שני הקצוות ואת העיקולים. צורה קומפקטית, טבעת, הסתעפות, הצטלבות או נתק דורשים בדיקה ידנית. סכום אורכי הענפים אינו קובע את אורכו של סיב יחיד.',
    )),
    (('When no axis is suggested', 'Если ось не предложена', 'כשאין ציר מוצע'), (
        'Check the mask shape and object class. Ambiguous crossings, a non-fiber class, synthetic signal or an unreviewed shape can block the automatic proposal. Inspect any supplied trace against the original image. A manual continuation records an interpretation. Use only a path you can justify from the image.',
        'Проверьте форму маски и класс объекта. Неоднозначное пересечение, класс, отличный от волокна, искусственно добавленный сигнал или непроверенная форма могут помешать автоматическому построению оси. Сверьте готовую трассу с исходным снимком. Ручная достройка отражает решение оператора. Используйте только обоснованный по снимку путь.',
        'בדקו את צורת המסכה ואת סיווג העצם. הצטלבות לא ברורה, סיווג שאינו סיב, אות מלאכותי או צורה שטרם נבדקה עלולים למנוע הצעה אוטומטית. השוו מסלול קיים לתמונת המקור. המשך ידני משקף פרשנות של הבודק. השתמשו רק במסלול שאפשר לבסס על התמונה.',
    )),
    (('Read the skeleton', 'Прочитать граф скелета', 'קריאת גרף השלד'), (
        'Adjacent branching pixels form one junction. A branch length follows pixel centres and excludes steps inside a merged junction. Branch_Points still counts branching pixels. A junction in the projection cannot tell which strands continue across it. On thin diagonal curves, pixel spacing can affect the traced length.',
        'Соседние пиксели ветвления образуют один узел. Длину ветви считают по центрам пикселей, исключая шаги внутри объединённого узла. Признак Branch_Points по-прежнему считает пиксели ветвления. По узлу в проекции нельзя установить, какие участки принадлежат одному волокну. На тонких диагональных дугах шаг пиксельной сетки может повлиять на оценку длины.',
        'פיקסלים סמוכים של הסתעפות יוצרים צומת אחד. אורך ענף נמדד בין מרכזי הפיקסלים ללא הצעדים בתוך צומת מאוחד. התכונה Branch_Points עדיין סופרת פיקסלים של הסתעפות. מצומת בהיטל אי אפשר להסיק אילו קטעים שייכים לאותו סיב. בקשתות אלכסוניות דקות המרווח בין הפיקסלים עשוי להשפיע על אומדן האורך.',
    )),
    (('Edit the axis', 'Изменить ось', 'עריכת הציר'), (
        'Show the Axis layer. Use Move vertex to drag a point, Insert vertex to add a point to the nearest segment or Delete vertex to remove a point. Ctrl+Z undoes one edit. Suggested axis retrieves the proposal when available. Click Calculate after editing to update the sections.',
        'Включите слой «Ось». В режиме «Переместить вершину» перетащите точку. В режиме «Добавить вершину» щёлкните у ближайшего звена, в режиме «Удалить вершину» — по ненужной точке. Ctrl+Z отменяет одну правку. Кнопка «Предложенная ось» возвращает начальный вариант, если он доступен. После правки нажмите «Рассчитать», чтобы обновить сечения.',
        'הציגו את שכבת הציר. במצב הזזת קודקוד גררו נקודה. במצב הוספת קודקוד לחצו ליד הקטע הקרוב ובמצב מחיקת קודקוד לחצו על הנקודה להסרה. Ctrl+Z מבטל עריכה אחת. הכפתור ציר מוצע משחזר את ההצעה הראשונית אם היא זמינה. לחצו על חישוב לאחר עריכה כדי לעדכן את החתכים.',
    )),
    (('Draw a manual path', 'Провести ось вручную', 'שרטוט ציר ידני'), (
        'Choose New axis and click the start, bends and end in order. Backspace removes the last draft vertex. Esc or Discard draft keeps the previous path. Enter, a double-click or Accept axis replaces it with the draft. This finishes drawing. Saving requires separate confirmation. Closed paths, self-intersections and segments across background are rejected.',
        'Нажмите «Новая ось» и по порядку отметьте начало, изгибы и конец. Backspace убирает последнюю вершину черновика. Esc или «Отбросить черновик» оставляет прежнюю ось. Enter, двойной щелчок или «Принять ось» заменяет её нарисованной. На этом построение завершено. Сохранение подтверждается отдельно. Замкнутые пути, самопересечения и звенья через фон отклоняются.',
        'בחרו ציר חדש וסמנו לפי הסדר את ההתחלה, העיקולים והסוף. Backspace מסיר את הקודקוד האחרון בטיוטה. Esc או ביטול הטיוטה משאירים את הציר הקודם. Enter, לחיצה כפולה או אישור הציר מחליפים אותו בטיוטה ומסיימים את השרטוט. השמירה דורשת אישור נפרד. מסלולים סגורים, חיתוכים עצמיים וקטעים החוצים את הרקע נדחים.',
    )),
    (('Inspect the overlay', 'Проверить наложение', 'בדיקת השכבות'), (
        'Zoom with the wheel. Drag with the middle mouse button even while drawing. Use Fit image to see the entire crop. Toggle the contour, pink manual additions, skeleton, junctions and gold axis as needed. Accepted sections appear in green. Red lines and crosses indicate exclusions. The white ring marks the selected position.',
        'Меняйте масштаб колесом. Перетаскивать снимок средней кнопкой мыши можно и во время рисования. «Вписать изображение» показывает весь фрагмент. При необходимости включите контур, розовые ручные достройки, скелет, узлы и золотистую ось. Принятые сечения показаны зелёным. Красные отрезки и крестики отмечают исключённые сечения. Белое кольцо указывает выбранную позицию.',
        'שנו את התקריב בגלגלת. אפשר לגרור את התמונה בלחצן האמצעי גם בזמן השרטוט. בחרו התאמת התמונה כדי להציג את הקטע כולו. הציגו לפי הצורך את המתאר, התוספות הידניות בוורוד, השלד, הצמתים והציר בזהב. חתכים שהתקבלו מוצגים בירוק. קטעים וסימני חצייה באדום מציינים חתכים שנפסלו. טבעת לבנה מסמנת את המיקום שנבחר.',
    )),
    (('Length and tortuosity', 'Длина и извилистость', 'אורך ופתלתלות'), _LENGTH),
    (('Check the calibration', 'Сверить калибровку', 'בדיקת הכיול'), (
        'From Objects, a recorded measurement scale takes priority. From Regions…, check the scale set for that region set. Otherwise the tool uses valid X and Y pixel sizes in the TIFF. Without a valid scale only pixel units are available. Compare results using the same calibration.',
        'При запуске из «Объектов» приоритет имеет масштаб сохранённого измерения. При запуске из окна «Области…» проверьте масштаб набора областей. Если масштаб не задан, используются достоверные размеры пикселя по X и Y из TIFF. Без калибровки доступны только пиксельные единицы. Сравнивайте результаты при одинаковой калибровке.',
        'בפתיחה דרך עצמים יש עדיפות לכיול שנשמר במדידה. בפתיחה דרך אזורים… בדקו את קנה המידה של קבוצת האזורים. אחרת נעשה שימוש בגדלי פיקסל תקינים בצירי X ו־Y מקובץ ה־TIFF. ללא כיול תקף זמינות רק יחידות פיקסלים. השוו תוצאות באותו כיול.',
    )),
    (('Step and radius (strip half-width)', 'Шаг и радиус (полуширина полосы)', 'צעד ורדיוס (מחצית רוחב הרצועה)'), (
        'Factory settings v{version} use a maximum step of {step} px (1–{max_step}) and a strip half-width of {radius} px (1–{max_radius}). Positions are evenly spaced along the axis in pixels, including both ends. A 10 px path with a 2 px step gives 6 sections. The strip extends to both sides, so a half-width of 32 px gives 65 samples per section including the centre.',
        'В заводских настройках версии {version} максимальный шаг равен {step} px (1–{max_step}), полуширина полосы — {radius} px (1–{max_radius}). Позиции равномерно распределены вдоль оси в пикселях, включая оба конца. При длине 10 px и шаге 2 px получится 6 сечений. Полоса идёт в обе стороны, поэтому при полуширине 32 px на сечение приходится 65 отсчётов вместе с центром.',
        'בהגדרות היצרן בגרסה {version} הצעד המרבי הוא {step} פיקסלים (1–{max_step}) ומחצית רוחב הרצועה היא {radius} פיקסלים (1–{max_radius}). המיקומים מפוזרים במרווחים שווים לאורך הציר בפיקסלים וכוללים את שני הקצוות. ציר באורך 10 פיקסלים וצעד של 2 פיקסלים נותנים 6 חתכים. רצועה של 32 פיקסלים מכל צד נותנת 65 דגימות בכל חתך כולל המרכז.',
    )),
    (('Compare two width estimates', 'Сравнить две оценки ширины', 'השוואת שני אומדני רוחב'), (
        'Normal width is the length of the continuous mask interval through the axis, measured between pixel cell boundaries. At a bend the tangent averages the two segment directions. With unequal X and Y pixel sizes the normal is perpendicular in physical space. The values in px and µm describe the same section.',
        'Ширина по нормали — длина непрерывного интервала маски через ось между границами пиксельных ячеек. На изломе касательная усредняет направления соседних звеньев. При разных размерах пикселя по X и Y перпендикуляр строится в физических координатах. Значения в px и мкм относятся к одному и тому же сечению.',
        'הרוחב לפי הנורמל הוא אורך הקטע הרציף של המסכה העובר דרך הציר בין גבולות תאי הפיקסלים. בעיקול כיוון המשיק הוא ממוצע כיווני הקטעים הסמוכים. כאשר גודל הפיקסל שונה בצירי X ו־Y, הניצב מחושב במרחב הפיזי. הערכים בפיקסלים ובמיקרומטרים מתארים את אותו חתך.',
    )),
    (('Distance to background (2 × EDT)', 'Расстояние до фона (2 × EDT)', 'מרחק מהרקע (2 × EDT)'), (
        '2×EDT doubles the distance to the nearest background pixel centre, interpolated at the axis. For example, at the centre of a long horizontal strip 5 px wide, the nearest background centre is 3 px away. The normal width is 5 px and 2×EDT is 6 px. Compare the curves separately.',
        '2×EDT — удвоенное расстояние до центра ближайшего пикселя фона с интерполяцией на ось. Например, в середине длинной горизонтальной полосы шириной 5 px до ближайшего центра фонового пикселя 3 px. Ширина по нормали равна 5 px, а 2×EDT равна 6 px. Сравнивайте кривые по отдельности.',
        'הערך 2×EDT הוא כפל המרחק למרכז פיקסל הרקע הקרוב ביותר לאחר אינטרפולציה לציר. לדוגמה, במרכז פס אופקי ארוך ברוחב 5 פיקסלים המרחק למרכז פיקסל הרקע הקרוב הוא 3 פיקסלים. הרוחב בכיוון הניצב הוא 5 פיקסלים וערך 2×EDT הוא 6 פיקסלים. השוו בין העקומות בנפרד.',
    )),
    (('Check excluded sections', 'Разобрать исключённые сечения', 'בדיקת חתכים שנפסלו'), (
        'Check the axis if there is no mask interval at the sample (outside_mask) or several intervals cross the strip (multiple_intervals). If the boundary reaches the strip limit (strip_edge), try increasing its half-width. An image edge (image_edge), an uncertain or clipped boundary (clipped) or a manual addition (manual_added) can also exclude a section.',
        'Проверьте ось, если в точке нет интервала маски (outside_mask) или в полосу попало несколько интервалов (multiple_intervals). Если граница упёрлась в край полосы (strip_edge), попробуйте увеличить полуширину. Другие причины исключения — край снимка (image_edge), обрезанная или неопределённая граница (clipped) и ручная достройка (manual_added).',
        'בדקו את הציר אם אין קטע של המסכה בנקודה (outside_mask) או אם כמה קטעים חוצים את הרצועה (multiple_intervals). אם הגבול מגיע לקצה הרצועה (strip_edge), נסו להגדיל את מחצית רוחבה. סיבות נוספות לפסילה הן קצה התמונה (image_edge), גבול קטוע או לא ודאי (clipped) ותוספת ידנית (manual_added).',
    )),
    (('Read the width statistics', 'Прочитать сводку ширины', 'קריאת סיכום הרוחב'), (
        'The median and interquartile range (IQR = Q3 − Q1) use normal widths from accepted sections. Without valid sections these remain empty. Mean width and Fiber AR are still available for a valid axis.',
        'Для медианы и межквартильного размаха (IQR = Q3 − Q1) берутся только измерения ширины по нормали в принятых сечениях. Если их нет, медиана и IQR пусты. Для корректной оси средняя ширина и AR доступны.',
        'החציון והטווח הבין־רבעוני (IQR = Q3 − Q1) מחושבים לפי הרוחב בניצב לציר בחתכים תקינים בלבד. ללא חתכים תקינים הם ריקים. הרוחב הממוצע ויחס AR זמינים לציר תקין.',
    )),
    (('Read the width profile', 'Прочитать профиль ширины', 'קריאת פרופיל הרוחב'), (
        'Width profile plots each estimate against distance along the axis. Toggle curves separately. With calibration, switch both axes from px to µm. Each column in the straightened strip samples original intensity along one normal at 1 px intervals using bilinear interpolation. The middle row follows the axis. Contrast changes affect the display only. NaN marks positions beyond the crop.',
        'Профиль ширины показывает обе оценки в зависимости от расстояния вдоль оси. Кривые можно включать по отдельности. При наличии калибровки обе шкалы переключаются с px на мкм. В каждом столбце развёртки отсчёты исходной яркости идут вдоль одной нормали с шагом 1 px и билинейной интерполяцией. Средняя строка соответствует оси. Контраст меняется только для показа. Значение NaN отмечает позиции за пределами фрагмента.',
        'פרופיל רוחב מציג את שני האומדנים לפי המרחק לאורך הציר. אפשר להציג כל עקומה בנפרד. כשיש כיול, אפשר להעביר את שני הצירים מפיקסלים למיקרומטרים. בכל עמודה ברצועה הפרושה עוצמת המקור נדגמת לאורך ניצב אחד במרווחי פיקסל באינטרפולציה דו־ליניארית. השורה האמצעית עוקבת אחר הציר. שינוי הניגודיות משפיע רק על התצוגה. ערך NaN מסמן מיקומים מחוץ לתמונה החתוכה.',
    )),
    (('Inspect the straightened image', 'Изучить развёртку', 'בדיקת התמונה הפרושה'), (
        'Click the width plot to locate the corresponding point on the axis. Click the straightened strip to locate a point along the normal. Left and right arrows step between sections. Up and down arrows move along the normal. Home and End jump to the endpoints. Outside the image there is no source point.',
        'Щёлкните на графике ширины, чтобы найти соответствующую точку оси на снимке. Щелчок на развёртке укажет точку вдоль нормали. Стрелки влево и вправо переключают сечения, вверх и вниз перемещают точку по нормали. Home и End переходят к концам оси. За границей снимка исходной точки нет.',
        'לחצו על גרף הרוחב כדי לאתר את הנקודה המתאימה על הציר בתמונת המקור. לחצו על הרצועה הפרושה כדי לאתר נקודה לאורך הניצב. החצים ימינה ושמאלה עוברים בין חתכים, והחצים למעלה ולמטה מזיזים את הנקודה לאורך הניצב. Home ו־End עוברים לקצוות הציר. מחוץ לתמונה אין נקודת מקור.',
    )),
    (('Interpret orientation', 'Оценить ориентацию', 'פירוש הכיווניות'), (
        'Angle increases counterclockwise from X with Y pointing up. Opposite directions share one orientation in [0°, 180°). Each segment contributes its length to one of {orientation_bins} bins of {bin_width}°. Check the pixel and calibrated distributions separately when pixel sizes differ.',
        'Угол отсчитывается от X против часовой стрелки при Y вверх. Противоположные направления имеют одну ориентацию в диапазоне [0°, 180°). Длина каждого звена служит его весом в одном из {orientation_bins} интервалов по {bin_width}°. При неодинаковом масштабе осей отдельно проверьте распределения в пиксельных и физических координатах.',
        'הזווית נמדדת נגד כיוון השעון מציר X, כאשר ציר Y פונה מעלה. כיוונים מנוגדים שייכים לאותה זווית בין 0° ל־180° ללא הגבול העליון. כל קטע תורם את אורכו לאחת מ־{orientation_bins} מחלקות ברוחב {bin_width}°. כאשר גודל הפיקסל שונה בין הצירים בדקו בנפרד את ההתפלגות בפיקסלים ואת ההתפלגות ביחידות פיזיות.',
    )),
    (('Compare image structure', 'Сравнить со структурой изображения', 'השוואה למבנה התמונה'), (
        'The intensity comparison covers the rectangular TIFF crop including background. Choose Whole plane to include the entire source plane for this channel. Directions are perpendicular to the local 5×5 gradient in pixel coordinates and weighted by squared gradient magnitude. Each distribution is normalized separately. The local gradient calculation was checked against isolated Fiji Directionality code on synthetic images. The full plugin was not run.',
        'Для сравнения по яркости берётся прямоугольный фрагмент TIFF вместе с фоном. Команда «Вся плоскость» добавляет расчёт по всей исходной плоскости этого канала. В пиксельных координатах вычисляется направление, перпендикулярное градиенту в окне 5×5. Вес равен квадрату модуля градиента. Каждое распределение нормируется отдельно. Градиентный расчёт сверили на синтетических изображениях с вычислительным кодом Fiji Directionality. Плагин целиком не запускали.',
        'השוואת העוצמות כוללת את כל המלבן שנחתך מקובץ ה־TIFF כולל הרקע. בחרו כל המישור כדי להוסיף חישוב עבור מישור המקור כולו בערוץ זה. הכיוון ניצב לגרדיאנט המקומי בחלון 5×5 בקואורדינטות פיקסלים. המשקל הוא ריבוע גודל הגרדיאנט. כל התפלגות מנורמלת בנפרד. חישוב הגרדיאנט נבדק בתמונות סינתטיות מול קוד החישוב המבודד של Fiji Directionality. התוסף המלא לא הופעל.',
    )),
    (('Compare manual measurements', 'Сравнить с ручными измерениями', 'השוואה למדידות ידניות'), (
        'Enter a reference path length or median width from the same image in px or, with calibration, µm. Use matching endpoints and sections. Values up to 1,000,000,000 are allowed. Zero means no reference. Each difference is the current measurement minus the reference. The proposed axis, when available, gives a separate length comparison.',
        'Введите эталонную длину пути или медианную ширину на том же снимке в px либо при наличии калибровки в мкм. Сверьте концы пути и выбор сечений. Допустимы значения до 1 000 000 000. Ноль означает отсутствие эталона. Разность — текущее измерение минус эталон. Если есть автоматическое предложение, длина оси отдельно сравнивается с предложенной.',
        'הזינו אורך מסלול או חציון רוחב שנמדדו ידנית באותה תמונה בפיקסלים או, כשיש כיול, במיקרומטרים. ודאו שהקצוות והחתכים תואמים. אפשר להזין ערכים עד 1,000,000,000. אפס מציין שאין ערך ייחוס. ההפרש הוא המדידה הנוכחית פחות ערך הייחוס. אם קיים ציר מוצע, אורכו משמש להשוואה נפרדת.',
    )),
    (('Confirm one path or save the graph', 'Подтвердить одну ось или сохранить граф', 'אישור מסלול אחד או שמירת הגרף'), (
        'Calculate produces a draft. Review both ends, excluded sections and manual additions before choosing Confirm and save… to create a version. If the path is ambiguous, use Save graph to retain individual branches without reporting a single fiber length. Open version… lists versions matching the mask and calibration. After a mask change, start from the current object and check the axis again.',
        'Команда «Рассчитать» даёт предварительный результат. Проверьте оба конца, исключённые сечения и ручные достройки. Для записи версии нажмите «Подтвердить и сохранить…». Если трасса неоднозначна, выберите «Сохранить граф» для записи отдельных ветвей без длины одного волокна. Команда «Открыть версию…» показывает версии с той же маской и калибровкой. После изменения маски откройте текущий объект и заново проверьте ось.',
        'הכפתור חישוב מציג טיוטה. בדקו את שני הקצוות, החתכים שנפסלו והתוספות הידניות. ליצירת גרסה בחרו אישור ושמירה… אם המסלול אינו חד־משמעי, בחרו שמירת גרף לשמירת ענפים בודדים ללא קביעת אורך של סיב יחיד. פתיחת גרסה… מציגה גרסאות בעלות אותה מסכה ואותו כיול. אחרי שינוי המסכה פתחו את העצם הנוכחי ובדקו שוב את הציר.',
    )),
    (('Export a version', 'Экспортировать версию', 'ייצוא גרסה'), (
        'In Fiber… use Open version… to reopen the confirmed axis. Comparison takes a reference in matching units. Changing it requires confirming and saving a new version before export. Use Export… inside Fiber for this report. The Results table is separate. Export… copies a saved version from measurements/Fibers/Fiber_### to a new folder. Keep manifest.json and branches.csv together. A confirmed axis also includes summary.csv, axis.csv, sections.csv, orientation.csv and the straightened image strip.tif. CSV fields source_x and source_y use original pixel centres with Y pointing down.',
        'В «Волокно…» нажмите «Открыть версию…» и выберите подтверждённую ось. На вкладке «Сравнение» укажите эталон в тех же единицах. После правки эталона подтвердите и сохраните новую версию перед экспортом. Экспорт отчёта находится в самом окне волокна. Таблица результатов выгружается отдельно. Кнопка «Экспорт…» копирует сохранённую версию из measurements/Fibers/Fiber_### в новую папку. Храните manifest.json и branches.csv вместе. Для подтверждённой оси добавляются summary.csv, axis.csv, sections.csv, orientation.csv и развёртка strip.tif. Поля CSV source_x и source_y задаются относительно центров пикселей исходного снимка при Y вниз.',
        'בחלון סיב… בחרו פתיחת גרסה… ופתחו ציר מאושר. בהשוואה הזינו ערך ייחוס באותן יחידות. לאחר שינויו אשרו ושמרו גרסה חדשה לפני הייצוא. ייצוא דוח הסיב נמצא בחלון הסיב עצמו. טבלת התוצאות מיוצאת בנפרד. הכפתור ייצוא… מעתיק גרסה שמורה מתוך measurements/Fibers/Fiber_### לתיקייה חדשה. שמרו יחד את manifest.json ואת branches.csv. עבור ציר מאושר נשמרים גם summary.csv, axis.csv, sections.csv, orientation.csv והתמונה הפרושה strip.tif. השדות source_x ו־source_y בקובצי CSV מתייחסים למרכזי הפיקסלים בתמונת המקור כאשר ציר Y פונה מטה.',
    )),
    (('When a limit is reached', 'Если превышено ограничение', 'חריגה ממגבלה'), (
        'Check the crop ({max_crop_pixels:,} px), skeleton ({max_skeleton_pixels:,} px) and axis ({max_vertices:,} vertices). At most {max_sections:,} sections and {max_strip_pixels:,} strip samples are allowed. Increase the step to reduce the number of sections. A narrower strip uses less memory but must still reach beyond both mask boundaries.',
        'Проверьте размер фрагмента (до {max_crop_pixels} пикселей), число пикселей скелета (до {max_skeleton_pixels}) и число вершин оси (до {max_vertices}). Допускается до {max_sections} сечений и до {max_strip_pixels} отсчётов развёртки. Увеличьте шаг, чтобы сократить число сечений. Более узкая полоса экономит память, но должна выходить за обе границы маски.',
        'בדקו את גודל התמונה החתוכה (עד {max_crop_pixels:,} פיקסלים), את השלד (עד {max_skeleton_pixels:,} פיקסלים) ואת הציר (עד {max_vertices:,} קודקודים). אפשר לחשב עד {max_sections:,} חתכים ועד {max_strip_pixels:,} דגימות ברצועה. הגדילו את הצעד כדי להפחית את מספר החתכים. רצועה צרה חוסכת בזיכרון אך עליה לחרוג משני גבולות המסכה.',
    )),
)


def tab_tips(language):
    """Reuse the manual's descriptions in the four analysis tabs."""
    index = ('en', 'ru', 'he').index(language)
    sections = {title[0]: body[index] for title, body in _SECTIONS}
    for title in ('Read the width profile', 'Read the skeleton', 'Interpret orientation',
                  'Compare manual measurements'):
        yield sections[title].format(**FIBER_DEFAULTS, bin_width=f'{180 / FIBER_DEFAULTS["orientation_bins"]:g}').strip()


def install(topics, guided, related, translate):
    """Connect the fiber workflow to the exact mask and region guides."""
    key = 'fiber_analysis'
    topics[key] = dict(title=translate('Fiber axis, length and width', 'Ось, длина и ширина волокна',
                                       'ציר הסיב, אורכו ורוחבו'), paragraphs=(), parameters=())
    values = dict(FIBER_DEFAULTS, version=FIBER_DEFAULTS_VERSION,
                  bin_width=f'{180 / FIBER_DEFAULTS["orientation_bins"]:g}')
    guided[key] = tuple((translate(*heading), translate(*(line.format(**values) for line in body)))
                        for heading, body in _SECTIONS)
    entries = {'object_features': _OBJECTS, 'roi_manager': _REGIONS, 'mask_measurements': _LENGTH}
    related[key] = tuple(entries)
    for destination, summary in entries.items():
        related[destination] += (key,)
        topics[destination]['paragraphs'] += (translate(*summary),)
    topics['object_features']['paragraphs'] += (translate(*_WIDTH), translate(
        'Fiber length (2D) displays an estimate for a proposed path. Verify the yellow axis in Fiber… → Show steps. Calculate previews the length. Confirm and save… then close the window to see the latest confirmed length for this mask and scale. Without a unique path, inspect the mask and draw the axis if justified.',
        '«Длина волокна (2D)» показывает оценку по предложенному пути. Проверьте жёлтую ось в «Волокно… → Показать шаги». «Рассчитать» даёт предпросмотр. Нажмите «Подтвердить и сохранить…» и закройте окно, чтобы увидеть последнюю подтверждённую длину для этой маски и масштаба. Если однозначного пути нет, проверьте маску и при возможности проведите ось вручную.',
        'אורך סיב במישור מציג אומדן לאורך המסלול המוצע. בדקו את הציר הצהוב בסיב… ← הצגת השלבים. חישוב מציג תצוגה מקדימה. בחרו אישור ושמירה… וסגרו את החלון כדי לראות את האורך המאושר האחרון למסכה ולקנה המידה. אם אין מסלול חד משמעי, בדקו את המסכה ושרטטו ציר אם ניתן.'),)
