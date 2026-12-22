"""Scientific parameter explanations and compact hover-help controls."""

from .i18n import get_language, tr
from .hebrew import HELP_HEBREW
from .qt import QtCore, QtGui, QtWidgets
from .view_help_topics import TOPIC_TEXT
from .training_help import TOPIC_TEXT as TRAINING_HELP_TEXT


_HELP = {
    "auto_protection": (
        "Check faint connections at tile boundaries using local Otsu factors from 0.25 to 0.20. Recalculate the preview and check nearby structures.",
        "Проверять слабые соединения у границ тайлов с локальным снижением доли Otsu от 0,25 до 0,20. Пересчитайте предпросмотр и проверьте соседние структуры."),
    "enable_bilateral": (
        "Enable or bypass bilateral denoising. When enabled, diameter and intensity/spatial sigmas control smoothing before the next stage. Disabling does not alter saved raw pixels.",
        "Включить или пропустить bilateral-сглаживание. Диаметр и сигмы интенсивности/пространства управляют сглаживанием перед следующей стадией. Отключение не меняет сохраняемые raw-пиксели."),
    "enable_tophat": (
        "Enable or bypass white top-hat background subtraction. The enabled stage includes min–max normalization. Disabling also skips this normalization and sends the previous stage's image onward. Its effect on segmentation needs validation.",
        "Включить или пропустить вычитание фона white top-hat. Включённая стадия также выполняет min–max нормализацию. При отключении нормализация тоже пропускается и дальше передаётся изображение предыдущей стадии. Влияние на сегментацию требует проверки."),
    "enable_gamma": (
        "Enable or bypass the reciprocal-gamma LUT. When enabled, the transform is x^(1/gamma): gamma > 1 brightens faint background as well as faint signal. A brighter preview does not establish better detection accuracy.",
        "Включить или пропустить гамма-преобразование LUT с показателем 1/gamma. При gamma > 1 осветляется и слабый фон, и слабый сигнал. Более яркий предпросмотр не доказывает улучшение точности выделения объектов."),
    "enable_closing": (
        "Enable or bypass morphological closing of the binary protective mask. Closing can bridge gaps and merge nearby protected components. It changes the routing mask, not the grayscale measurement image or a physical diameter mask.",
        "Включить или пропустить морфологическое замыкание бинарной защитной маски. Может соединять разрывы и соседние компоненты. Меняет маску для нарезки, а не серое изображение измерений или маску физического диаметра."),
    "enable_dilation": (
        "Enable or bypass dilation of the protective mask. Dilation adds a buffer around protected pixels and may join nearby components. Disabling removes this buffer; it does not change the thresholded object measurement mask.",
        "Включить или пропустить расширение защитной маски. Добавляет буфер вокруг защищённых пикселей и может соединять компоненты. Отключение убирает этот буфер и не меняет пороговую маску измеряемого объекта."),
    "language": (
        "Interface language. English is the default; your choice is remembered for the next launch. It changes labels and help text without changing scientific settings, saved measurements or class keys.",
        "Язык интерфейса. По умолчанию английский; выбор сохраняется для следующего запуска. Меняет подписи и пояснения, не меняя научные параметры, сохранённые измерения или ключи классов."),
    "target_size": (
        "Width and height of the square model PNG, in pixels. Large protected objects stay whole and may be reduced to fit; native crops and scale metadata remain available for measurement.",
        "Ширина и высота квадратного модельного PNG в пикселях. Крупные защищённые объекты сохраняются целиком и могут уменьшаться; native-фрагменты и масштаб остаются для измерений."),
    "search_window_end": (
        "Exclusive end of the initial search window in source pixels. Automatic uses floor(0.975 × tile size). For a 1500 px tile, 1400 leaves up to 100 px for right/down shifts.",
        "Правая или нижняя граница первого окна в исходных пикселях, не включая саму границу. В автоматическом режиме это floor(0,975 × размер тайла). При тайле 1500 и границе 1400 возможен сдвиг вправо или вниз до 100 px."),
    "straight_shift_left": (
        "Maximum left/up shift of the straight-corridor window, in source pixels. Automatic uses the original search. Zero disables shifts on this side.",
        "Предел сдвига окна прямого коридора влево или вверх в исходных пикселях. Автоматический режим использует прежний поиск. Ноль отключает сдвиги в эту сторону."),
    "straight_shift_right": (
        "Maximum right/down shift of the straight-corridor window, in source pixels. Zero disables shifts on this side. Dijkstra runs in the first window.",
        "Предел сдвига окна прямого коридора вправо или вниз в исходных пикселях. Ноль отключает сдвиги в эту сторону. Дейкстра работает в первом окне."),
    "overview_size": (
        "Maximum side of the overview image. It affects display resolution, not tile ownership or measurement scale. Larger overviews require more disk space and preview memory.",
        "Максимальная сторона обзорной карты. Влияет на её разрешение, а не на принадлежность пикселей или масштаб измерений. Большая карта требует больше места и памяти."),
    "channel": (
        "Zero-based channel index from TIFF metadata. For RGB: 0=red, 1=green, 2=blue. A grayscale TIFF has channel 0. The index must exist in every selected source.",
        "Индекс канала по метаданным TIFF, начиная с 0. Для RGB: 0=красный, 1=зелёный, 2=синий. У серого TIFF канал 0. Канал должен существовать во всех выбранных исходниках."),
    "plane": (
        "Zero-based plane index along the TIFF Z, I or T axis. A 2D image uses 0. This selects one plane; planes are not projected or combined. Ambiguous multi-axis stacks are rejected.",
        "Индекс плоскости оси Z, I или T TIFF, начиная с 0. Для 2D изображения — 0. Выбирается одна плоскость, без проекции и объединения. Неоднозначные многомерные стеки не принимаются."),
    "pixel_size_um": (
        "Micrometers per original source pixel. Not set means pixel units. Physical area = native pixel area × calibration². AR is dimensionless and does not change under uniform scaling. Calibration must describe the original TIFF.",
        "Микрометры на исходный пиксель. Без калибровки остаются пиксельные единицы. Физическая площадь = native-площадь × калибровка². AR безразмерен и не меняется при одинаковом масштабе осей. Калибровка относится к исходному TIFF."),
    "save_raw_tiles": (
        "Also save the selected unfiltered channel using the same pixel ownership. Native raw data keeps uint8/uint16 depth. Filtering uses uint8; uint16 processing uses the high byte (value >> 8). Increases disk use.",
        "Дополнительно сохранить выбранный нефильтрованный канал с той же принадлежностью пикселей. Native raw сохраняет uint8/uint16. Фильтрация использует uint8; для uint16 берётся старший байт (value >> 8). Требует дополнительного места."),
    "enable_animations": (
        "Save GIFs of search-window trials and accepted routes for diagnosing slicing. This is optional and increases execution time and disk use; it does not change the partition.",
        "Сохранить GIF пробных поисковых окон и принятых маршрутов для анализа нарезки. Увеличивает время и объём файлов; на распределение пикселей не влияет."),
    "save_coverage_masks": (
        "Save reduced model-canvas coverage maps. Gray levels describe fractional coverage after resizing. These are neither object segmentation masks nor exact native ownership masks.",
        "Сохранить уменьшенные карты покрытия модельного поля. Яркость показывает долю покрытия после уменьшения. Это не сегментация объектов и не точные native-маски принадлежности."),
    "bilateral_d": (
        "Diameter of the bilateral filter neighborhood in source pixels. Larger neighborhoods smooth more but cost more time. The filter also uses intensity and spatial sigmas.",
        "Диаметр окрестности bilateral-фильтра в исходных пикселях. Большая окрестность сильнее сглаживает и медленнее работает. Также учитываются сигмы интенсивности и пространства."),
    "bilateral_sigma_color": (
        "Intensity similarity range for bilateral smoothing on the uint8 processing image. Larger values mix more different intensities and may soften weak boundaries.",
        "Диапазон сходства яркости для bilateral-сглаживания uint8 изображения. Большое значение смешивает сильнее различающиеся интенсивности и может смягчать слабые границы."),
    "bilateral_sigma_space": (
        "Spatial sigma of bilateral smoothing in source pixels. Larger values admit more distant neighbors within the selected diameter.",
        "Пространственная сигма bilateral-сглаживания в исходных пикселях. Большое значение сильнее учитывает удалённых соседей в пределах выбранного диаметра."),
    "tophat_radius": (
        "Radius r of the elliptical white top-hat kernel; its size is (2r+1) × (2r+1) source pixels. It removes broad background structures. Changes can affect bright thick objects as well as background.",
        "Радиус r эллиптического ядра white top-hat; размер (2r+1) × (2r+1) исходных пикселей. Удаляет широкие фоновые структуры. Может влиять и на яркие толстые объекты."),
    "gamma": (
        "Brightness transformation x^(1/gamma) on the current uint8 image. gamma > 1 brightens faint background as well as faint signal; gamma < 1 darkens them and gamma = 1 is the identity control. Min–max normalization occurs only when white top-hat is enabled. Changes can affect masks and measurements; brightness alone does not establish accuracy.",
        "Преобразование яркости x^(1/gamma) текущего uint8 изображения. gamma > 1 осветляет и слабый фон, и слабый сигнал; gamma < 1 затемняет их, gamma = 1 не меняет яркость. Min–max нормализация выполняется только при включённом white top-hat. Изменения влияют на маски и измерения; яркость сама по себе не доказывает точность."),
    "otsu_safety_factor": (
        "Factor multiplying the Otsu threshold when building the protective mask: threshold = max(10, int(Otsu × factor)). Lower values include fainter structures but may connect background into large components.",
        "Множитель порога Otsu для защитной маски: порог = max(10, int(Otsu × factor)). Меньшее значение включает слабые структуры, но может объединять фон в крупные компоненты."),
    "bridge_kernel_size": (
        "Positive odd size of the elliptical closing kernel in source pixels. It bridges gaps in the protective mask before slicing; nearby objects may become one protected component. It does not separate touching fibers.",
        "Положительный нечётный размер эллиптического ядра замыкания в исходных пикселях. Соединяет разрывы защитной маски перед нарезкой; соседние объекты могут стать одной компонентой. Не разделяет соприкасающиеся волокна."),
    "buffer_kernel_size": (
        "Positive odd size of the elliptical dilation kernel. Adds a safety margin around the protected components. Larger values can merge neighboring components and create larger native crops.",
        "Положительный нечётный размер эллиптического ядра расширения. Добавляет защитный отступ вокруг компонент. Большое значение может объединить соседние компоненты и увеличить native-фрагменты."),
    "min_clean_threshold": (
        "Minimum uint8 intensity threshold inside each object crop. If local Otsu > 10, use max(minimum, int(local Otsu × factor)); otherwise use this minimum alone. Removes dim pixels before measuring shape and skeleton.",
        "Минимальный порог яркости uint8 внутри объекта. Если локальный Otsu > 10, используется max(минимум, int(Otsu × коэффициент)); иначе только минимум. Удаляет слабые пиксели до измерения формы и скелета."),
    "tier2_threshold_factor": (
        "Local Otsu uses only pixels belonging to this tile inside the contour, including zeros. Lowering the factor can preserve dim pixels. The cleanup minimum still applies.",
        "Внутри контура Otsu учитывает только пиксели этого тайла, включая нули. Уменьшение коэффициента может сохранить слабые пиксели. Минимальный порог очистки действует всегда."),
    "min_sub_object_area": (
        "Minimum area of each 8-connected cleaned component before it becomes a measured object. Units are native source pixels squared for v3 datasets. Small components below the threshold are discarded.",
        "Минимальная площадь каждой очищенной 8-связной компоненты перед измерением. Для v3 единицы — квадрат исходного native-пикселя. Компоненты меньше порога отбрасываются."),
    "min_corridor_width": (
        "Minimum width in source pixels for an obstacle-free straight slicing corridor. Protected components are kept whole after boundary proposals are assigned. It is not a minimum fiber width.",
        "Минимальная ширина свободного прямого коридора нарезки в исходных пикселях. Защищённые компоненты сохраняются целиком после распределения предложенных границ. Это не минимальная толщина волокна."),
    "dataset": (
        "Choose a prepared version for review, annotation and measurement. One image can have several versions. Hover for the path. Use ••• to open the folder or move a dataset to trash. Dataset trash lets you restore a version or permanently delete its tile files.",
        "Выберите версию нарезки для проверки, разметки и измерений. У одного снимка может быть несколько версий. Наведите указатель на название, чтобы увидеть путь. В меню ••• можно открыть папку или убрать набор в корзину. В «Корзине наборов» можно восстановить версию или навсегда удалить файлы её тайлов."),
    "open_tiles": (
        "The picker starts in the selected dataset folder or falls back to the project folder. Choose a single dataset with model PNGs, native/, valid_masks/ and overview/*.json to reuse prepared tiles. To browse files directly, choose ••• → Open dataset folder.",
        "Окно выбора откроется в папке выбранного набора. Если она недоступна, откроется папка проекта. Для подключения тайлов выберите один набор с модельными PNG, native/, valid_masks/ и overview/*.json. Для просмотра файлов нажмите ••• → Открыть папку набора."),
    "source_selection": (
        "Checked TIFF rows form the processing batch. Selecting a row only chooses the preview image; it does not change the checkboxes. Multiple TIFFs must support the selected channel and plane.",
        "TIFF с галочками составляют пакет обработки. Выделение строки выбирает только изображение для предпросмотра и не меняет галочки. Выбранный канал и плоскость должны существовать во всех TIFF пакета."),
    "tile_search": (
        "Filter the visible tile list by ID or filename. This does not exclude tiles from measurements. Clear the search to see all tiles.",
        "Фильтрует список по ID или имени файла. Поиск не исключает тайлы из измерений. Очистите запрос, чтобы увидеть все тайлы."),
    "tile_filter": (
        "Display active, excluded or bright-region tiles. Bright-region flags are review hints, not biological class predictions. Only explicit exclusion changes the active measurement set.",
        "Показать активные, исключённые тайлы или яркие области. Флаг яркой области — подсказка для проверки, а не биологический класс. Только явное исключение меняет набор измерений."),
    "tile_ids": (
        "Enter comma-separated IDs and ranges, such as 4,12-18, or select rows. Exclude moves only model PNGs to excluded_tiles; Restore returns them. Native crops, ownership masks and metadata remain. IDs belong to this slicing run. The map updates automatically. Check restored tiles in Active.",
        "Введите ID и диапазоны через запятую, например 4,12-18, или выделите строки. Исключение переносит модельные PNG в excluded_tiles, возврат возвращает их. Native, маски принадлежности и метаданные сохраняются. ID относятся к этому запуску нарезки. Карта обновляется автоматически. Возвращённые тайлы видны в списке «Активные»."),
    "image_viewer": ("Press the mouse wheel and drag to pan. Scroll the wheel or use +/− to zoom. Double-click opens a resizable window. F11 opens full screen.",
                     "Зажмите колёсико и перетаскивайте изображение. Прокрутка колёсика и +/− меняют масштаб. Двойной щелчок открывает отдельное окно с изменяемым размером, F11 разворачивает на весь экран."),
    "image_zoom": ("Zoom the preview without changing image files or measurement scale.", "Изменяет масштаб просмотра, не меняя файлы и масштаб измерений."),
    "image_fit": ("Fit the entire preview into the available window.", "Показывает предпросмотр целиком в доступном окне."),
    "result_search": ("Search displayed feature rows by tile or object. Filtered export includes only visible rows; training export follows its own classification selection.",
                      "Поиск строк признаков по тайлу или объекту. Экспорт видимых строк включает только текущие строки; обучающий экспорт использует собственный выбор классификации."),
    "result_class_filter": ("Filter by original segmentation class or separately assigned manual class. Unclassified means no manual class has been saved. Filtering does not change measurements.",
                            "Фильтрует по исходному классу сегментации или отдельному ручному классу. «Без класса» означает отсутствие сохранённого ручного класса. Не меняет измерения."),
    "manual_class": ("Assign a reviewed class to an object. IDs 0–5 are Particle, Fiber, Self-crossed tube, Crossed tubes, Agglomeration and Adhered objects. Manual labels are saved separately from segmentation and measurements.",
                     "Назначьте проверенный класс объекта. ID 0–5 соответствуют частице, волокну, пересечению трубочки самой собой, перекрещенным трубочкам, агломерации и слипшимся объектам. Ручные метки сохраняются отдельно от сегментации и измерений."),
    "manual_navigation": ("Click a visible card without losing the scroll position. The full tile name and Object_ID above the type buttons identify the selection together. Previous/Next brings the neighboring object into view. Next unclassified searches within the current filters. Save and next saves first, then advances.",
                          "Щелчок по видимой карточке сохраняет положение прокрутки. Полное имя тайла и Object_ID над кнопками типов вместе определяют выбранный объект. Переход назад/вперёд показывает соседний объект. «Следующий без класса» ищет в текущем фильтре. «Сохранить и дальше» сначала сохраняет класс, затем переходит."),
    "manual_export": ("Export scientific predictors with Manual_Class_ID as the reviewed training target. Only classified objects are included by default. Original Class_ID, Class_Name and source identifiers remain available as metadata.",
                      "Экспортирует научные признаки и проверенную целевую метку Manual_Class_ID. По умолчанию включаются только классифицированные объекты. Исходные Class_ID, Class_Name и идентификаторы источников сохраняются как метаданные."),
}


_HELP.update({
    'image_original': (
        'Open the saved image in a separate original-resolution window. Actual pixels 1:1 displays saved pixels without preview downscaling. Images over 32 MP open in the system viewer. A reduced saved map cannot recover detail; use Detailed boundary map for a source-resolution map.',
        'Открыть сохранённый файл отдельно в исходном разрешении. Режим исходных пикселей 1:1 не уменьшает предпросмотр. Изображения больше 32 Мп открываются системным просмотрщиком. Уменьшенная карта не вернёт детали; используйте «Подробная карта границ».'),
    'detailed_map': (
        'Reconstruct and save a separate PNG with source image dimensions and the current active-tile boundaries, then open it at original resolution. Requires additional time, memory and disk space. Measurements and slicing are unchanged; excluded tiles remain excluded.',
        'Восстановить и сохранить отдельный PNG с размерами исходника и границами активных тайлов, затем открыть в исходном разрешении. Требует времени, памяти и места. Измерения и нарезка не меняются; исключённые тайлы остаются исключёнными.'),
    'result_tile': (
        'Open the full tile belonging to the selected gallery object or feature-table row. Prefer native source pixels; missing native falls back to a clearly labelled model canvas. The current CSV has no object coordinates, so the object position is not highlighted. This only changes the view.',
        'Открыть весь тайл объекта, выбранного в галерее или таблице. Предпочтителен native-фрагмент; при его отсутствии используется подписанный модельный тайл. В текущем CSV нет координат объекта, поэтому его позиция не подсвечивается. Меняется только просмотр.'),
})


_HELP.update({
    'plane': (
        'Zero-based slice/frame in a Z-depth, time T or image I stack, separate from channel. For example, 3 chooses the fourth slice. A plain 2D or RGB TIFF has one plane: 0 is read-only. No projection or stack merging is performed.',
        'Срез/кадр в стеке глубины Z, времени T или изображений I, начиная с 0, отдельно от канала. Например, 3 выбирает четвёртый срез. Для обычного 2D или RGB TIFF плоскость одна: 0 доступен только для чтения. Проекция и объединение не выполняются.'),
    'pixel_size_um': (
        'From TIFF metadata reads supported equal X/Y physical pixel sizes separately for each source and displays the selected value read-only. Manual/source pixels uses one entered µm/px scale for the batch; 0 keeps pixels. Missing units, unequal X/Y, print DPI and magnification are not automatic calibration. Area_um2 = native Area × scale²; AR stays dimensionless.',
        'Из TIFF читается поддерживаемый одинаковый физический размер X/Y каждого исходника; значение выбранного файла доступно только для чтения. Ручной режим задаёт один масштаб мкм/px пакету; 0 оставляет пиксели. Неизвестные единицы, разные X/Y, DPI печати и увеличение не служат автоматической калибровкой. Area_um2 = native Area × масштаб²; AR безразмерен.'),
    'source_selection': (
        'Checked TIFF rows choose the processing batch. The Preparation TIFF selector or row selected in Data chooses the whole image for preview, without changing the checkboxes. Check that every source supports the selected channel and slice/frame. Delete image moves only the highlighted row to trash. Restore image brings it back.',
        'Галочки TIFF выбирают пакет обработки. Список TIFF в «Подготовке» или выделенная строка в разделе «Данные» выбирает всё изображение предпросмотра, не меняя галочки. Канал и срез/кадр должны существовать в каждом исходнике. В корзину попадает только выделенная строка. Вернуть снимок можно кнопкой «Восстановить изображение…».'),
})
HELP_HEBREW.update({
    'plane': 'חתך/פריים מ־0 בערימת עומק Z, זמן T או תמונות I, בנפרד מהערוץ. לדוגמה, 3 בוחר את החתך הרביעי. ב־TIFF רגיל דו־ממדי או RGB יש מישור אחד: 0 לקריאה בלבד. אין הטלה או מיזוג ערימה.',
    'pixel_size_um': 'מטא־נתוני TIFF מספקים גודל פיקסל פיזי נתמך וזהה ב־X/Y לכל מקור בנפרד; הערך הנבחר לקריאה בלבד. מצב ידני משתמש בכיול מיקרומטר לפיקסל אחד לאצווה; 0 שומר פיקסלים. יחידות חסרות, X/Y שונים, DPI הדפסה והגדלת עדשה אינם כיול אוטומטי. Area_um2 שווה לשטח המקורי כפול הכיול בריבוע; AR חסר ממד.',
    'source_selection': 'שורות TIFF מסומנות בוחרות את אצוות העיבוד. בורר TIFF בהכנה או השורה הנבחרת בנתונים בוחרים את כל התמונה לתצוגה ללא שינוי תיבות הסימון. הערוץ והחתך/פריים הנבחרים חייבים להתקיים בכל מקור. רק השורה הנבחרת עוברת לסל המחזור. לחצו על ״שחזור תמונה…״ להחזרה.',
})


for key, english, russian, hebrew in (
    ('model_evaluation', 'Choose classes and models, then compare predictions with reference labels. Check which samples were used for training and testing.',
     'Выберите классы и модели, затем сравните прогнозы с эталонными метками. Проверьте, какие образцы попали в обучение и в проверку.',
     'בחרו מחלקות ומודלים והשוו את התחזיות לתוויות הייחוס. בדקו אילו דגימות שימשו לאימון ואילו לבדיקה.'),
    ('training_charts', 'Use the charts to compare model performance and see which classes the models confuse. Check the number of examples per class.',
     'Сравните показатели моделей на графиках и посмотрите, какие классы модели путают. Учитывайте число примеров каждого класса.',
     'השוו את ביצועי המודלים בתרשימים ובדקו בין אילו מחלקות המודלים מתבלבלים. שימו לב למספר הדוגמאות בכל מחלקה.'),
    ('source_viewer', 'View the whole TIFF and zoom in to inspect details at source resolution.',
     'Откройте снимок TIFF целиком и увеличьте нужную область для проверки деталей в исходном разрешении.',
     'פתחו את תמונת ה־TIFF המלאה והגדילו את האזור הרצוי לבדיקת פרטים ברזולוציה המקורית.'),
    ('manual_object', 'Close a contour in Objects → Masks → Automatic, then Create object from contour. Refine the draft with Brush/Eraser and Save object and label. Cancel discards the draft.',
     'Замкните контур в разделе «Объекты → Маски → Автоматический» и нажмите «Создать объект из контура». Подправьте черновик кистью и ластиком, затем «Сохранить объект и разметить». Отмена удаляет черновик.',
     'סגרו מתאר בעצמים ← מסכות ← אוטומטי ובחרו יצירת עצם ממתאר. תקנו את הטיוטה במברשת ובמחק ואז שמרו ועברו לתיוג. ביטול משליך את הטיוטה.'),
    ('models_workspace', 'Choose what to predict or open instance segmentation reports to compare mask quality.',
     'Выберите, что нужно предсказать, или откройте отчёты сегментации экземпляров для сравнения качества масок.',
     'בחרו מה לחזות או פתחו דוחות פילוח מופעים להשוואת איכות המסכות.'),
    ('evaluation_gallery', 'Inspect masks and labels in training, validation folds and the held-out test.',
     'Посмотрите маски и классы в обучении, проверочных фолдах и отложенном тесте.',
     'עיינו במסכות ובמחלקות באימון, בקפלי התיקוף ובבדיקה השמורה.'),
    ('object_prediction_review', 'Queue individual objects for class prediction, or select whole tiles. Resize/maximize the selection window and preview tiles and masks before predicting with a saved tree or forest.',
     'Добавьте объекты без класса в очередь прогноза класса или выберите тайлы. Измените размер или разверните окно выбора; просмотрите тайлы и маски перед прогнозом сохранённого дерева или леса.',
     'הוסיפו עצמים ללא סיווג לתור חיזוי מחלקה או בחרו אריחים. שנו את גודל חלון הבחירה או הגדילו אותו והציגו אריחים ומסכות לפני חיזוי בעץ או יער שמור.'),
    ('confusion_matrix', 'Read test counts by reviewed class in the rows and by prediction in the columns.',
     'Читайте тестовые числа по ручным классам в строках и по прогнозам в столбцах.',
     'קראו את ספירות הבדיקה לפי המחלקה הידנית בשורות ולפי התחזית בעמודות.'),
    ('model_fit', 'See how depth limits are selected and check fitted depth, tree count and time.',
     'Узнайте, как выбирается предел глубины, и проверьте фактическую глубину, число деревьев и время.',
     'ראו איך נבחרת מגבלת העומק ובדקו עומק בפועל, מספר עצים וזמן אימון.'),
    ('tree_impurity', 'See how a tree uses Gini or entropy to separate the classes.',
     'Посмотрите, как дерево использует Gini или энтропию для разделения классов.',
     'ראו איך העץ משתמש בג׳יני או באנטרופיה כדי להפריד מחלקות.'),
    ('image_ruler', 'Measure a straight or polyline length. The ruler menu sets the cursor shape, color and width. Double-click or Enter finishes a polyline; right-click colors a segment.',
     'Измеряет длину прямой или ломаной. В меню линейки задаются форма курсора, цвет и толщина. Двойной щелчок или Enter завершает ломаную; правый щелчок меняет цвет отрезка.',
     'מדידת אורך ישר או קו שבור. תפריט הסרגל קובע צורת סמן, צבע ועובי. לחיצה כפולה או Enter מסיימים קו שבור; לחיצה ימנית צובעת מקטע.'),
    ('image_contour', 'Measure length, perimeter and area manually. Enter closes and fills a simple contour. Its menu offers cursor shape, fill, and editable JSON save/load. Ctrl+Z undoes an edit.',
     'Ручное измерение длины, периметра и площади. Enter замыкает контур и подсвечивает площадь без самопересечений. В меню: форма курсора, заливка, сохранение и загрузка редактируемого JSON. Ctrl+Z отменяет правку.',
     'מדידה ידנית של אורך, היקף ושטח. Enter סוגר וממלא מתאר פשוט. התפריט מציע צורת סמן, מילוי ושמירה וטעינה של JSON ניתן לעריכה. Ctrl+Z מבטל עריכה.'),
    ('image_comparison', 'Open a large comparison or choose a file. Matching image dimensions enable an overlay with adjustable opacity.',
     'Откройте большое окно сравнения или выберите файл. При совпадающих размерах доступно наложение с регулируемой непрозрачностью.',
     'פתחו חלון השוואה גדול או בחרו קובץ. מידות זהות מאפשרות חפיפה עם אטימות מתכווננת.'),
    ('image_levels', 'Set brightness, contrast and black/white levels for the display. Reset restores the initial view.',
     'Настройте яркость, контраст и уровни чёрного и белого для просмотра. Сброс вернёт исходный вид.',
     'כוונו בהירות, ניגודיות ורמות שחור ולבן לתצוגה. איפוס מחזיר את התצוגה ההתחלתית.'),
    ('image_export', 'Save displayed pixels or export the saved file as TIFF, PNG or JPEG.',
     'Сохраните изображение с настройками просмотра или экспортируйте сохранённый файл в TIFF, PNG или JPEG.',
     'שמרו את הפיקסלים המוצגים או ייצאו את הקובץ השמור כ־TIFF, PNG או JPEG.'),
    ('editor_cursor', 'Choose a crosshair, dot, arrow or precision target for the drawing tools.',
     'Выберите крест, точку, стрелку или прицел для инструментов рисования.',
     'בחרו צלב, נקודה, חץ או כוונת לכלי הציור.'),
    ('pixel_segmentation', 'Train a pixel forest from exact reviewed masks or apply a saved model to an active native tile.',
     'Обучите пиксельный лес на точных проверенных масках или примените сохранённую модель к активному native-тайлу.',
     'אמנו יער פיקסלים ממסכות מדויקות שנסקרו או החילו מודל שמור על אריח מקור פעיל.'),
    ("result_tile", "Open the selected object's tile with its measured mask, ID and frame. Toggle Highlight object to compare. Edit object mask edits that mask and returns to labeling after saving; tile intensity editing is in 03 Tiles. Old results need a unique exact crop match or recalculation.", "Открыть тайл с маской, ID и рамкой выбранного объекта. «Подсветить объект» позволяет сравнить с исходником. «Править маску объекта…» меняет маску и после сохранения возвращает к разметке; яркости тайла редактируют в 03 «Тайлы». Для старых результатов нужно единственное точное совпадение фрагмента или пересчёт.", "פתיחת האריח עם מסכת העצם שנבחר, מזהה ומסגרת. תיבת ההדגשה מאפשרת השוואה. עריכת מסכת האובייקט משנה את המסכה ומחזירה לתיוג לאחר שמירה; עריכת עוצמות האריח נמצאת ב־03 אריחים. תוצאות ישנות דורשות התאמה מדויקת ויחידה או חישוב מחדש."),
    ("edit_object_mask", "Edit the selected measured mask with Brush and Eraser. Save mask edits keeps its ID, recalculates six predictors and returns to that object for class review, retaining its gallery position and matching filters. Other objects and labels stay available; native pixels do not change. Cancel or no changes creates no version.", "Правьте выбранную измеренную маску кистью и ластиком. «Сохранить правки масок» сохраняет ID, пересчитывает шесть признаков и возвращает к этому объекту для повторной проверки класса, сохраняя место галереи и подходящие фильтры. Остальные объекты и классы остаются доступными; native-пиксели не меняются. Отмена или отсутствие правок не создаёт версию.", "ערכו את מסכת המדידה שנבחרה במברשת ובמחק. שמירת עריכות המסכות שומרת את המזהה, מחשבת מחדש שש תכונות ומחזירה לעצם לבדיקת סיווג מחדש, תוך שמירת מיקום הגלריה והמסננים המתאימים. שאר העצמים והתיוגים נשארים זמינים; פיקסלי המקור אינם משתנים. ביטול או היעדר שינויים אינם יוצרים גרסה."),
    ("tile_editor", "In 03 Tiles, cut, erase, remove local background or draw a rectangle for gamma. Save tile activates changed pixels and makes older measurements stale. Their files and labels remain on disk. To correct a measured object during labeling, choose Edit object mask.", "В 03 «Тайлы» отсеките сторону, сотрите участок, удалите локальный фон или выделите прямоугольник для гаммы. «Сохранить тайл» активирует изменённые пиксели и делает прежние измерения неактуальными; их файлы и классы остаются на диске. Для правки объекта при разметке используйте «Править маску объекта…».", "ב־03 אריחים חתכו צד, מחקו אזור, הסירו רקע מקומי או בחרו מלבן לגאמה. שמירת האריח מפעילה פיקסלים שהשתנו והופכת מדידות קודמות ללא עדכניות; הקבצים והתיוגים נשארים בדיסק. לתיקון עצם בזמן התיוג בחרו עריכת מסכת האובייקט."),
    ("measure_objects", "In Automatic, use Search settings → Import YOLO… to compare pixel edges and indices. Measure from TXT skips tiles without files. Find and measure objects searches them automatically. Both activate a draft only on success.", "В режиме «Автоматический» откройте «Настройки поиска → Импорт YOLO…», чтобы сравнить границы и индексы пикселей. «Измерить по TXT» пропускает тайлы без файлов. «Найти и измерить объекты» ищет на них автоматически. Черновик активируется только при успехе.", "במצב אוטומטי בחרו הגדרות חיפוש ← ייבוא YOLO… להשוואת גבולות ואינדקסים של פיקסלים. מדידה לפי TXT מדלגת על אריחים ללא קובץ. חיפוש ומדידת עצמים מזהה בהם עצמים אוטומטית. הטיוטה מופעלת רק לאחר הצלחה."),
    ("tile_resolution", "Choose the pixel detail for the map, model, native crop and tile mask.", "Выберите детализацию карты, модели, native-фрагмента и маски тайла.", "בחרו את רמת הפירוט במפה, במודל, בחיתוך המקור ובמסכת האריח."),
    ("open_measurements", "Open Objects to review existing measurements.", "Открыть «Объекты» для проверки готовых измерений.", "פתיחת דף עצמים לבדיקת המדידות הקיימות ללא הפעלת חיפוש חדש."),
    ("object_workspace", "Masks opens in Manual. Choose Automatic for measured masks and search, or SAM for model proposals. Use Classes, Features or Gallery to review measured objects.", "«Маски» открываются в ручном режиме. Для измеренных масок и поиска выберите «Автоматический», для подсказок модели — «SAM». Измеренные объекты доступны в «Классах», «Признаках» и «Галерее».", "מסכות נפתחות במצב ידני. בחרו אוטומטי למסכות שנמדדו ולחיפוש או SAM להצעות של המודל. בדקו עצמים שנמדדו במחלקות, במאפיינים או בגלריה."),
    ("object_features", "Select a measured object to inspect its six mask features.", "Выберите измеренный объект, чтобы проверить шесть признаков маски.", "בחרו עצם שנמדד לבדיקת ששת מאפייני המסכה."),
    ("refresh_results", "Reload the current measurements without repeating the search.", "Обновить данные текущего измерения без повторного поиска объектов.", "טעינת המדידות הנוכחיות מחדש ללא חיפוש עצמים חוזר."),
    ("excel_export", "Save the full current measurement table as an Excel workbook.", "Сохранить всю актуальную таблицу измерений в Excel.", "שמירת טבלת המדידות העדכנית המלאה בחוברת Excel."),
    ("ml_bundle", "Save manually typed objects with predictors, targets and metadata in separate CSV files inside a ZIP.", "Сохранить объекты с ручным типом, разделив признаки, цели и метаданные по CSV внутри ZIP.", "שמירת עצמים שסווגו ידנית עם תכונות, יעדים ומטא־נתונים בקובצי CSV נפרדים ב־ZIP."),
    ("feature_statistics", "Drag to pan, scroll to zoom, and move the divider to resize the chart. Use Chart colors to change its appearance.",
     "Перетаскивайте график для панорамирования, используйте колесо для масштаба и разделитель для размера. Цвет меняется в меню «Цвета графика».",
     "גררו להזזה, גלגלו לזום וגררו את המפריד לשינוי גודל התרשים. צבעי התרשים משנים את המראה."),
):
    _HELP[key] = (english, russian)
    HELP_HEBREW[key] = hebrew


for key, english, russian, hebrew in (
    ('image_fullscreen', 'Open a resizable image window or maximize the current image window. The same action bar is available in all views. F11 switches to full screen.',
     'Откройте отдельное окно изображения или разверните текущее окно. Во всех режимах доступна одна панель действий. F11 включает полноэкранный режим.',
     'פתחו חלון תמונה נפרד או הגדילו את החלון הנוכחי. בכל התצוגות זמין אותו סרגל פעולות. F11 עובר למסך מלא.'),
    ('black_tiles','Exclude tiles only when every valid native pixel is zero. Restore remembers your manual inclusion. EXCLUDED marks these tiles on the map.',
     'Исключать тайлы только при нулевых действительных native-пикселях. «Вернуть» запоминает ручное включение. На карте такие тайлы подписаны EXCLUDED.',
     'החרגת אריחים רק כאשר כל פיקסלי המקור התקפים הם אפס. שחזור זוכר את ההכללה הידנית. אריחים אלה מסומנים במפה EXCLUDED.'),
    ('segmentation_review', 'Browse native/model tiles and exact measured masks. Click parts or check IDs to select them.',
     'Просматривайте native/model-тайлы и точные измеренные маски. Выбирайте части щелчком или галочкой у номера.',
     'עיינו באריחי מקור ומודל ובמסכות מדידה מדויקות. בחרו חלקים בלחיצה או בסימון מספרים.'),
    ('mask_correction','Preview connections between ends or paint/erase a selected mask. Save one connected native mask in a new version; tile intensities stay unchanged.',
     'Проверьте соединение концов или дорисуйте/сотрите часть выбранной маски. Сохраните одну связную native-маску в новой версии; яркости тайла сохраняются.',
     'בדקו חיבור קצוות או הוסיפו/מחקו במסכה נבחרת. שמרו מסכת מקור קשירה אחת בגרסה חדשה; עוצמות האריח נשמרות.'),
    ('delete_masks','Remove selected noise masks from a new results version. Undo last mask change restores the complete parent.',
     'Удалите выбранные маски шума в новой версии результатов. Отмена изменения масок возвращает родительскую версию целиком.',
     'הסירו מסכות רעש נבחרות בגרסת תוצאות חדשה. ביטול שינוי המסכות האחרון משחזר את גרסת האב המלאה.'),
    ('merge_objects', 'Merge at least two selected masks from one tile. Features are recalculated in a new measurement version. Undo restores its parent.',
     'Объединить минимум две выбранные маски одного тайла. Признаки пересчитываются в новой версии измерений. Отмена возвращает родительскую версию.',
     'אחדו לפחות שתי מסכות שנבחרו מאריח אחד. התכונות מחושבות מחדש בגרסת מדידה חדשה. ביטול משחזר את גרסת האב.'),
):
    _HELP[key] = (english, russian)
    HELP_HEBREW[key] = hebrew


for _key, (_title, _first, *_extra) in {**TOPIC_TEXT, **TRAINING_HELP_TEXT}.items():
    _HELP[_key] = _first[:2]
    HELP_HEBREW[_key] = _first[2]


from .wall_review_text import HELP as _WALL_REVIEW_HELP
_HELP['wall_review'] = _WALL_REVIEW_HELP[:2]
HELP_HEBREW['wall_review'] = _WALL_REVIEW_HELP[2]

from .mask_measurement_help import HINT as _MASK_MEASUREMENT_HELP
_HELP['mask_measurements'] = _MASK_MEASUREMENT_HELP[:2]
HELP_HEBREW['mask_measurements'] = _MASK_MEASUREMENT_HELP[2]

from .roi_help import HINT as _ROI_HELP
_HELP['roi_manager'] = _ROI_HELP[:2]
HELP_HEBREW['roi_manager'] = _ROI_HELP[2]

from .fiber_help import HINT as _FIBER_HELP
_HELP['fiber_analysis'] = _FIBER_HELP[:2]
HELP_HEBREW['fiber_analysis'] = _FIBER_HELP[2]

from . import classic_help, recipe_help, soloimage_help, stack_help, synthetic_help
_HELP['synthetic_data'] = synthetic_help.HINT[:2]
HELP_HEBREW['synthetic_data'] = synthetic_help.HINT[2]
for _key, _guide in (('soloimage', soloimage_help), ('classic_layers', classic_help),
                     ('recipes', recipe_help), ('stack_viewer', stack_help)):
    _HELP[_key] = _guide.HINT[:2]
    HELP_HEBREW[_key] = _guide.HINT[2]


_HELP['pixel_size_um'] = (
    _HELP['pixel_size_um'][0] + ' Each prepared version retains its channel, plane and scale. '
    'When metadata conflict, automatic calibration keeps pixel units.',
    _HELP['pixel_size_um'][1] + ' У каждой версии подготовки свои канал, плоскость и масштаб. '
    'При конфликте метаданных автоматический режим оставляет пиксельные единицы.')
HELP_HEBREW['pixel_size_um'] += (
    ' גרסת ההכנה שומרת את הערוץ, המישור והכיול. אם יש סתירה במטא־נתונים, המצב האוטומטי משאיר יחידות פיקסל.')


def help_text(key, language=None):
    language = language or get_language()
    if language == 'he':
        return HELP_HEBREW.get(key, 'יש לרחף מעל ? לקבלת הסבר.')
    entry = _HELP.get(key)
    if entry is None:
        return "Hover over ? for help." if (language or get_language()) == "en" else "Наведите на ? для пояснения."
    return entry[1] if (language or get_language()) == "ru" else entry[0]


def attach_help(widget, key):
    # The same stable key routes F1 and the clickable badge to detailed help.
    # Tooltip text is only the localized summary for the current widget.
    widget.setToolTip(help_text(key))
    widget.setWhatsThis(help_text(key))
    widget.setProperty("helpKey", key)
    return widget


class _HelpBadge(QtWidgets.QLabel):
    def sizeHint(self):
        # MainWindow scales its font and border through its inherited theme.
        # Keep the badge square while allowing that style to supply its size.
        hint = super().sizeHint()
        side = max(20, hint.width(), hint.height())
        return QtCore.QSize(side, side)


def help_label(key):
    label = _HelpBadge("?")
    label.setObjectName("helpBadge")
    label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    label.setMinimumSize(20, 20)
    label.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
    label.setCursor(QtCore.Qt.CursorShape.WhatsThisCursor)
    attach_help(label, key)
    return label


def _show_image_help(widget, key, language):
    window = widget.window()
    current = widget
    while current is not None and not (isinstance(window, QtWidgets.QDialog) and window.isModal()):
        if hasattr(current, 'show_help'):
            current.show_help(key)
            return
        current = current.parentWidget()
    # A child help window stays usable when opened from a modal mask editor.
    from .help_center import HelpCenter
    help_window = getattr(window, '_image_help_window', None)
    if help_window is None:
        help_window = window._image_help_window = HelpCenter(parent=window, language=language)
    help_window.open_topic(key)
    help_window.show()
    help_window.raise_()
    help_window.activateWindow()


def image_help_button(parent, key, language):
    button = QtWidgets.QToolButton(parent)
    button.setText('?')
    button.setAccessibleName(tr('Open help', language=language))
    button.clicked.connect(lambda: _show_image_help(button, button.property('helpKey'), language))
    return attach_help(button, key)


def install_image_help(window, fallback, language):
    shortcut = QtGui.QShortcut(QtGui.QKeySequence('F1'), window)

    def show():
        focus = QtWidgets.QApplication.focusWidget()
        while focus is not None:
            key = focus.property('helpKey')
            if key:
                _show_image_help(window, key, language)
                return
            if focus is window:
                break
            focus = focus.parentWidget()
        _show_image_help(window, fallback, language)

    shortcut.activated.connect(show)
    return shortcut
