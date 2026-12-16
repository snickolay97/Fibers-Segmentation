"""A searchable, trilingual recipe workflow, including cancellation and recovery."""
from src.image_io import REGION_DECODE_BYTES
from .recipe_defaults import RECIPE_DEFAULTS, RECIPE_VERSION

HINT = (
    'Check files before running a recipe. Reuse the same folder to continue a batch.',
    'Проверьте файлы перед запуском рецепта. Для продолжения серии укажите прежнюю папку.',
    'בדקו את הקבצים לפני הפעלת המתכון. להמשך עיבוד הסדרה בחרו באותה תיקייה.',
)

_SECTIONS = (
    (('Record or edit a recipe', 'Записать или изменить рецепт', 'הקלטת מתכון או עריכתו'), (
        'Open SoLoImage → Batch recipes. After a source preview in Classic layers and particles, Record recipe… saves your steps. Open recipe… reads a JSON recipe or the action log in a previous Recipe_###/manifest.json. Pick a channel and plane, then set the filter and threshold. In Recipe actions, uncheck any unwanted background, filter or morphology step. Save recipe… writes the actions in processing order. Version {version} rejects unknown steps, different versions and executable macros. Binary imports and two-layer calculations cannot be recorded.',
        'Откройте SoLoImage → Пакетные рецепты. После расчёта по исходнику в окне «Слои и анализ частиц» нажмите «Записать рецепт…». Кнопка «Открыть рецепт…» читает рецепт JSON или журнал действий из прежнего Recipe_###/manifest.json. Задайте канал, плоскость, фильтр и порог. В блоке «Действия рецепта» можно исключить вычитание фона, фильтрацию или морфологию. «Сохранить рецепт…» записывает действия в порядке обработки. Версия {version} отклоняет неизвестные действия, другие версии и исполняемые макросы. Импорт бинарной маски и операции над парой слоёв не записываются.',
        'פתחו את SoLoImage ובחרו מתכונים לעיבוד באצווה. אחרי חישוב על תמונת מקור בחלון שכבות וניתוח חלקיקים לחצו על הקלטת מתכון… . פתיחת מתכון… קוראת מתכון JSON או את יומן הפעולות מקובץ Recipe_###/manifest.json קודם. בחרו ערוץ ומישור והגדירו מסנן וסף. בפעולות המתכון אפשר להסיר החסרת רקע, סינון או מורפולוגיה. שמירת מתכון… כותבת את הפעולות לפי סדר העיבוד. גרסה {version} דוחה פעולות לא מוכרות, גרסאות אחרות ופקודות מאקרו להרצה. אין הקלטה של ייבוא מסכה או שילוב שתי שכבות.',
    )),
    (('Check each source', 'Проверить каждый исходник', 'בדיקת כל מקור'), (
        'Channel and plane are zero-based. The initial values follow the current selection, otherwise both are 0. The default region is the full plane. To use a rectangle, set X0 and Y0 at the upper left. X1 and Y1 are excluded. For example (10, 20, 30, 25) spans 20 × 5 px. Check files verifies the registered sources, hashes, dimensions, limits and indices without exporting. If the decoded image or TIFF series exceeds {decode_mib} MiB, even a small rectangle requires a TIFF that supports memory mapping. Check the intended rows, then choose Run checked… and an export folder. A later decode or filter error stops only that file.',
        'Нумерация каналов и плоскостей начинается с нуля. Начальные значения — текущий выбор, при его отсутствии оба индекса равны 0. По умолчанию берётся вся плоскость. Для прямоугольника укажите X0 и Y0 левого верхнего угла. Координаты X1 и Y1 исключаются. Например, (10, 20, 30, 25) охватывает 20 × 5 px. Команда «Проверить файлы» сверяет исходники проекта, контрольные суммы, размеры, ограничения и индексы без экспорта. Если после распаковки снимок или серия TIFF занимает более {decode_mib} МиБ, даже для маленькой области нужен TIFF с прямым доступом к пикселям. Отметьте строки, нажмите «Обработать отмеченные…» и выберите папку. Ошибка чтения пикселей или фильтра останавливает только один файл.',
        'אינדקסי הערוץ והמישור מתחילים באפס. ערכי הפתיחה נלקחים מהבחירה הנוכחית או שניהם 0. כברירת מחדל מעבדים את המישור כולו. במלבן X0 ו־Y0 מציינים את הפינה השמאלית העליונה. X1 ו־Y1 אינם כלולים. לדוגמה (10, 20, 30, 25) מכסה 20 × 5 פיקסלים. בדיקת קבצים מאמתת את מקורות הפרויקט, סכומי הביקורת, הממדים, המגבלות והאינדקסים ללא ייצוא. אם התמונה או סדרת ה־TIFF לאחר הפענוח גדולה מ־{decode_mib} MiB, גם עבור מלבן קטן נדרש קובץ TIFF התומך במיפוי לזיכרון. סמנו שורות, בחרו עיבוד הקבצים המסומנים… ותיקיית ייצוא. שגיאת פענוח או סינון עוצרת רק את הקובץ הנוכחי.',
    )),
    (('Review the candidates', 'Проверить кандидатов', 'בדיקת מועמדים'), (
        'Stop to approve objects is on by default. Review up to {max_components} filtered objects per file. Select a row to highlight its exact mask or click a mask to locate its row. Check the objects to retain and choose Measure approved. Skip file writes nothing for this source. Stop batch preserves completed files. With review off all retained components are measured automatically. The recipe never changes project labels or masks.',
        'По умолчанию включено «Остановиться для проверки объектов». Допускается до {max_components} объектов после отбора в одном файле. Выберите строку для подсветки точной маски или нажмите на маску для перехода к строке. Отметьте нужные объекты и нажмите «Измерить отмеченные». «Пропустить файл» оставляет источник без результата. «Остановить серию» сохраняет уже готовые файлы. Без остановки измеряются все прошедшие отбор компоненты. Метки и маски проекта остаются прежними.',
        'עצירה לאישור עצמים פעילה כברירת מחדל. ניתן לבדוק עד {max_components} עצמים אחרי הסינון בכל קובץ. בחירת שורה מדגישה את המסכה המדויקת ולחיצה על מסכה מאתרת את השורה. סמנו עצמים ובחרו מדידת המסומנים. דילוג על הקובץ אינו כותב תוצאה למקור זה. עצירת סדרת העיבוד שומרת על הקבצים שהושלמו. ללא עצירה נמדדים אוטומטית כל הרכיבים שעברו סינון. התוויות והמסכות בפרויקט נשמרות ללא שינוי.',
    )),
    (('Read and resume the export', 'Прочитать и продолжить экспорт', 'קריאת הייצוא והמשך עיבוד'), (
        'Each Recipe_### folder contains measurements.csv with original intensities, instances.tif with accepted IDs in the rectangle and manifest.json with its origin, recipe, approval and checksums. X/Y pixel sizes come from each source separately. A 100 px² mask with 0.4 × 0.5 µm pixels covers 20 µm². Missing calibration leaves physical columns blank. File report… saves the status for each file as JSON. To resume, check files again and select the same folder. Matching intact outputs are reused, including past approvals. Choose another folder to review afresh.',
        'В каждой папке Recipe_### находятся measurements.csv с исходной яркостью, instances.tif с принятыми ID в пределах прямоугольника и manifest.json с его началом, рецептом, решением проверки и контрольными суммами. Шаги X/Y берутся отдельно из каждого источника. Для маски 100 px² с шагами 0,4 × 0,5 мкм площадь равна 20 мкм². Без калибровки физические столбцы пусты. «Отчёт по файлам…» записывает статусы в JSON. Для продолжения повторите проверку и выберите ту же папку. Совпавшие целые результаты используются повторно вместе с прежними решениями. Для новой проверки объектов выберите другую папку.',
        'בכל תיקיית Recipe_### נמצאים measurements.csv עם עוצמות המקור, instances.tif עם מזהי העצמים שאושרו במלבן ו־manifest.json עם נקודת ההתחלה, המתכון, האישורים וסכומי הביקורת. גודל הפיקסל בצירי X/Y נלקח מכל מקור בנפרד. שטח מסכה בת 100 פיקסלים בגודל 0.4 × 0.5 מיקרומטר הוא 20 מיקרומטר רבוע. ללא כיול השדות הפיזיים ריקים. דוח קבצים… שומר סטטוסים בקובץ JSON. להמשך בדקו שוב את הקבצים ובחרו באותה תיקייה. תוצאות תואמות ושלמות משמשות שוב עם האישורים הקודמים. לבדיקה חדשה בחרו בתיקייה אחרת.',
    )),
)


def install(topics, guided, related, translate):
    key = 'recipes'
    topics[key] = dict(title=translate('SoLoImage · Recipes', 'SoLoImage · Рецепты', 'SoLoImage · מתכונים'),
                       paragraphs=(), parameters=())
    options = dict(RECIPE_DEFAULTS, version=RECIPE_VERSION, decode_mib=REGION_DECODE_BYTES // 1024**2)
    guided[key] = tuple((translate(*heading), translate(*(line.format(**options) for line in body)))
                        for heading, body in _SECTIONS)
    related[key] = ('classic_layers', 'mask_measurements')
    related['classic_layers'] += (key,)
