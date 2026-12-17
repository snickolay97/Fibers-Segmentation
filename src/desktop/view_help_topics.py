"""Contextual guides for image viewing and the image tabs."""

from src.default_settings import APPEARANCE_DEFAULTS, TIFF_VIEW_DEFAULTS, TILE_VIEW_DEFAULTS


_COLORS = APPEARANCE_DEFAULTS['button_colors']
_TILE_PREVIEW_SIDES = ' / '.join(str(side) for side in TIFF_VIEW_DEFAULTS['preview_sides'])
_TILE_MAP_SIDE = TIFF_VIEW_DEFAULTS['preview_side']
_TILE_NATIVE_MP = TILE_VIEW_DEFAULTS['native_pixels'] // 1_000_000

IMAGE_VIEW_READOUT_HELP = (
    'Below the image, the status shows the dimensions of the displayed frame and its zoom. Fit to window adjusts the image to the available space when the panel changes size. At 100%, one displayed image pixel occupies one physical screen pixel. A reduced frame is labeled Preview and may represent several source pixels per displayed pixel. For source detail use the original-resolution view when available.',
    'Под изображением указаны размеры отображаемого кадра и его масштаб. В режиме «По размеру окна» изображение подстраивается под доступное место при изменении размера панели. При 100% один пиксель кадра занимает один физический пиксель экрана. Уменьшенный кадр помечен как «Предпросмотр»: одному пикселю кадра могут соответствовать несколько пикселей источника. Для проверки деталей используйте просмотр в исходном разрешении, если он доступен.',
    'מתחת לתמונה מופיעים ממדי המסגרת המוצגת ומידת התקריב שלה. במצב ״התאמה לחלון״ התמונה מותאמת לשטח הזמין בעת שינוי גודל הלוח. בתקריב של 100 אחוז כל פיקסל מוצג תופס פיקסל פיזי אחד במסך. מסגרת מוקטנת מסומנת כתצוגה מקדימה, ובכל פיקסל מוצג עשויים להיכלל כמה פיקסלי מקור. לבדיקת הפרטים השתמשו בתצוגה ברזולוציית המקור כשהיא זמינה.',
)


TOPIC_TEXT = {
    'prep_source': (
        ('Source channel tab', 'Вкладка «Исходный канал»', 'לשונית ערוץ מקור'),
        ('Start here to check the selected TIFF, channel and slice/frame before filtering. Display resolution sets the detail in the quick view. Open View at source resolution to inspect the visible area of the TIFF at higher detail.',
         'Начните с этой вкладки и проверьте выбранный TIFF, канал и срез или кадр до фильтрации. Детализация быстрого вида задаётся в меню «Разрешение просмотра». Для проверки видимой области TIFF с большей детализацией откройте «Просмотр в исходном разрешении».',
         'התחילו כאן כדי לבדוק את קובץ ה־TIFF, הערוץ והחתך או הפריים לפני הסינון. רזולוציית התצוגה קובעת את רמת הפירוט בתצוגה המהירה. פתחו תצוגה ברזולוציית המקור לבדיקת האזור הנראה ב־TIFF בפירוט רב יותר.')),
    'prep_filtering': (
        ('Filtering tab', 'Вкладка «Фильтрация»', 'לשונית סינון'),
        ('Click Preview selected image above the tabs to calculate the layers for the selected TIFF, channel and slice/frame. If Source channel is open, the preview switches to Filtering.',
         'Нажмите «Предпросмотр снимка» над вкладками, чтобы рассчитать слои для выбранного TIFF, канала и среза или кадра. Если открыт «Исходный канал», откроется вкладка «Фильтрация».',
         'לחצו על ״תצוגה מקדימה של התמונה שנבחרה״ מעל הלשוניות כדי לחשב את השכבות עבור ה־TIFF, הערוץ והחתך או הפריים שנבחרו. אם לשונית ערוץ המקור פתוחה, התצוגה תעבור ללשונית סינון.'),
        ('Preview selected image calculates the enabled bilateral, white top-hat and gamma steps on the whole plane. Compare this grayscale image to Source channel to see retained signal and background. The displayed PNG is reduced for large images.',
         '«Предпросмотр снимка» выполняет включённые bilateral, white top-hat и гамма-коррекцию на всей плоскости. Сравните полученное серое изображение с исходным каналом и проверьте сигнал и фон. Для больших изображений экранный PNG уменьшен.',
         'תצוגת TIFF נבחר מפעילה על המישור כולו את השלבים שהופעלו: bilateral, white top-hat וגאמה. השוו את התמונה בגוני אפור לערוץ המקור ובדקו אות ורקע. PNG לתצוגה מוקטן בתמונות גדולות.')),
    'prep_mask': (
        ('Protective mask tab', 'Вкладка «Защитная маска»', 'לשונית מסכת הגנה'),
        ('If there is no calculated preview for the selected TIFF, channel and slice/frame, click Preview selected image to load the mask.',
         'Если для выбранного TIFF, канала и среза или кадра нет готового предпросмотра, нажмите «Предпросмотр снимка», чтобы показать маску.',
         'אם אין תצוגה מחושבת עבור ה־TIFF, הערוץ והחתך או הפריים שנבחרו, לחצו על ״תצוגה מקדימה של התמונה שנבחרה״ כדי להציג את המסכה.'),
        ('White pixels mark areas protected during tile boundary search. The mask uses thresholding and the enabled closing and dilation steps. Check whether a fiber stays connected. Object measurements use their own masks.',
         'Белые пиксели показывают области, защищённые при поиске границ тайлов. Маска строится по порогу с включёнными операциями замыкания и расширения. Проверьте, осталось ли волокно связным. Для измерения объектов используются отдельные маски.',
         'פיקסלים לבנים מסמנים אזורים מוגנים בחיפוש גבולות האריחים. המסכה משתמשת בסף ובשלבי הסגירה וההרחבה שהופעלו. בדקו אם הסיב נשאר קשיר. מדידות עצמים משתמשות במסכות נפרדות.')),
    'prep_resolution': (
        ('Display resolution and 1:1', 'Разрешение просмотра и 1:1', 'רזולוציית תצוגה ו־1:1'),
        ('Display resolution in Preparation applies to Source channel, Filtering and Protective mask. Higher values use more memory. The first increase on a saved preview may recalculate the filtered image and mask at their saved settings. Full-size TIFFs are saved for reuse.',
         '«Разрешение просмотра» в «Подготовке» действует для «Исходного канала», «Фильтрации» и «Защитной маски». Повышение разрешения увеличивает расход памяти. При первом повышении для сохранённого предпросмотра фильтрация и маска могут пересчитаться с их сохранёнными настройками. Полноразмерные TIFF сохраняются для повторного просмотра.',
         'רזולוציית התצוגה בהכנה חלה על ערוץ המקור, הסינון ומסכת ההגנה. ערכים גבוהים יותר משתמשים ביותר זיכרון. העלאה ראשונה בתצוגה שמורה עשויה לחשב מחדש את הסינון ואת המסכה עם ההגדרות השמורות. קובצי TIFF בגודל מלא נשמרים לשימוש חוזר.'),
        ('Use View at source resolution or 1:1 on the desired layer. Select Source pixels in that window for the highest detail available for the visible area. Press Fit to window to see the whole image. For large areas, the status shows the rendered size alongside the source size.',
         'Откройте нужный слой кнопкой «Просмотр в исходном разрешении» или 1:1. В этом окне выберите «Исходные пиксели», чтобы видеть максимум деталей в видимой области. Нажмите «По размеру окна», чтобы увидеть всё изображение. Для больших областей статус показывает размеры исходного участка и кадра просмотра.',
         'פתחו את השכבה הרצויה באמצעות תצוגה ברזולוציית המקור או 1:1. בחלון בחרו פיקסלי מקור לפירוט המרבי לאזור הנראה. לחצו על התאמה לחלון להצגת התמונה כולה. באזורים גדולים מוצגים גם ממדי המקור וגם ממדי התצוגה.'),
        ('Save displayed image and Compare with file use the visible region at its rendered resolution. Use 1:1 for the source pixel grid.',
         'Сохранение видимого изображения и сравнение с файлом используют видимую область в разрешении просмотра. Нажмите 1:1 для просмотра на исходной сетке.',
         'שמירת התמונה המוצגת והשוואה לקובץ משתמשות באזור הנראה ברזולוציית התצוגה שלו. לחצו 1:1 לשימוש בסריג פיקסלי המקור.')),
    'tile_overview': (
        ('Overview tab', 'Вкладка «Обзорная карта»', 'לשונית מפת סקירה'),
        ('Click a tile to select it. Its number appears on Edit tile. If nothing is selected, click Edit tile first, then click a tile on the map to open it. Drag with the left or middle button to move the map, even at Fit. Use the middle button with the ruler or contour. Fit recenters the map. Detailed boundary map or 1:1 generates a separate map with source dimensions.',
         'Щёлкните по тайлу. Его номер появится на кнопке «Править тайл». Если тайл ещё не выбран, можно сначала нажать «Править тайл…», затем щёлкнуть по тайлу на карте. Тяните карту левой или средней кнопкой мыши, в том числе вверх. С линейкой или контуром используйте среднюю кнопку. «По размеру окна» вернёт карту в центр. «Подробная карта границ» или 1:1 создаёт отдельную карту в размерах исходника.',
         'לחצו על אריח כדי לבחור אותו. מספרו יופיע בכפתור עריכת אריח. כשאין בחירה אפשר ללחוץ תחילה על עריכת אריח ואז על האריח במפה. גררו עם הלחצן השמאלי או האמצעי כדי להזיז את המפה גם כלפי מעלה. עם סרגל או קו מתאר גררו בלחצן האמצעי. התאמה לחלון מחזירה את המפה למרכז. מפת גבולות מפורטת או 1:1 יוצרת מפה נפרדת במידות המקור.')),
    'tile_model': (
        ('Model grid tab', 'Вкладка «Сетка модели»', 'לשונית רשת המודל'),
        ('Model tiles use a fixed square canvas. Compare the same tile on Source scale to see whether the native crop was padded or reduced. For example, a 3000-pixel crop can fit a 1500-pixel model canvas at two source pixels per model pixel.',
         'Модельные тайлы имеют фиксированный квадратный холст. Сравните тот же тайл на вкладке «Исходный масштаб» (Native), чтобы увидеть, где добавлены поля или уменьшен исходный фрагмент. Например, фрагмент шириной 3000 пикселей помещается в холст 1500 пикселей при масштабе два исходных пикселя на пиксель модели.',
         'לאריחי המודל משטח ריבועי בגודל קבוע. השוו לאותו אריח בלשונית ״קנה מידה מקורי״ (Native) כדי לראות אם נוספו שוליים או אם החיתוך הוקטן. לדוגמה, חיתוך של 3000 פיקסלים יכול להיכנס למשטח של 1500, עם שני פיקסלי מקור לפיקסל מודל.')),
    'tile_native': (
        ('Source scale tab (Native)', 'Вкладка «Исходный масштаб» (Native)', 'לשונית קנה מידה מקורי (Native)'),
        ('Select a tile in the list or on the overview map and click Preview tile. Double-click a list row to open Source scale directly.',
         'Выберите тайл в списке или на обзорной карте и нажмите «Просмотр тайла». Двойной щелчок по строке тоже открывает вкладку «Исходный масштаб».',
         'בחרו אריח ברשימה או במפת הסקירה ולחצו על תצוגה מקדימה של האריח. לחיצה כפולה על שורה ברשימה פותחת ישירות את ״קנה מידה מקורי״.'),
        ('The prepared crop on the source grid. Use this view to inspect details and check measurement locations. Select Saved pixels to see the saved grid at full detail within the viewer limit.',
         'Подготовленный фрагмент на исходной сетке. Используйте этот вид для проверки мелких деталей и поиска измеренного объекта. Выберите «Пиксели файла» для просмотра полной сетки в пределах лимита просмотрщика.',
         'החיתוך המוכן בסריג המקור. השתמשו בו לבדיקת פרטים ולאיתור עצמים שנמדדו. בחרו פיקסלים מהקובץ להצגת הרשת השמורה בפירוט מלא כשהיא בגבולות המציג.')),
    'tile_ownership': (
        ('Valid pixels tab', 'Вкладка «Допустимые пиксели»', 'לשונית פיקסלים תקפים'),
        ('White means the native pixel belongs to this tile. Black marks padding or pixels outside its active ownership. The caption shows the share of owned pixels. A fully white crop has 100% ownership. At a value close to 100%, zoom in at the edges to inspect small black areas. Open Source scale to see the specimen.',
         'Белым показаны исходные пиксели, принадлежащие этому тайлу. Чёрным показаны поля или пиксели за пределами его активной области. В подписи указана доля принадлежащих тайлу пикселей. Полностью белый фрагмент означает 100%. Если доля близка к 100%, увеличьте край, чтобы увидеть небольшие чёрные участки. Сам образец виден на вкладке «Исходный масштаб».',
         'לבן מציין פיקסלים השייכים לאריח. שחור מסמן ריפוד או פיקסלים מחוץ לתחום השיוך הפעיל. הכיתוב מציג את שיעור הפיקסלים השייכים לאריח. חיתוך לבן כולו מציין שיוך של 100%. כשהערך קרוב ל־100%, הגדילו את הקצוות כדי לראות אזורים שחורים קטנים. פתחו את ״קנה מידה מקורי״ כדי לראות את הדגימה.')),
    'tile_resolution': (
        ('Tile display resolution', 'Разрешение просмотра тайлов', 'רזולוציית תצוגת אריחים'),
        (f'In Tiles, Display resolution applies to the map, model image, native crop and tile mask. Choose {_TILE_PREVIEW_SIDES} pixels for the long side. Automatic uses up to {_TILE_MAP_SIDE} pixels for the map. It displays each tile on its saved grid up to {_TILE_NATIVE_MP} MP and reduces larger tiles to a preview up to {_TILE_MAP_SIDE} pixels on the long side.',
         f'В «Тайлах» настройка «Разрешение просмотра» действует для карты, модели, native-фрагмента и маски. Выберите {_TILE_PREVIEW_SIDES} пикселей по длинной стороне. В режиме «Авто» карта ограничена {_TILE_MAP_SIDE} пикселями по длинной стороне. Отдельный тайл до {_TILE_NATIVE_MP} Мп показывается на сохранённой сетке, более крупный — в предпросмотре до {_TILE_MAP_SIDE} пикселей по длинной стороне.',
         f'באריחים, רזולוציית התצוגה חלה על המפה, תמונת המודל, חיתוך המקור ומסכת האריח. בחרו {_TILE_PREVIEW_SIDES} פיקסלים לצלע הארוכה. במצב אוטומטי הצלע הארוכה של המפה מוגבלת ל־{_TILE_MAP_SIDE} פיקסלים. אריח בודד עד {_TILE_NATIVE_MP} מגה־פיקסל מוצג ברשת השמורה. אריח גדול יותר מוקטן לתצוגה מקדימה עד {_TILE_MAP_SIDE} פיקסלים בצלע הארוכה.'),
        (f'Saved pixels uses the file grid up to {_TILE_NATIVE_MP} MP and scales larger files for display. For a saved tile over {_TILE_NATIVE_MP} MP, 1:1 opens the file in the system image viewer. On the map, 1:1 generates a detailed boundary map on the source grid.',
         f'«Пиксели файла» показывает сохранённую сетку до {_TILE_NATIVE_MP} Мп и уменьшает более крупные файлы для просмотра. Если отдельный тайл больше {_TILE_NATIVE_MP} Мп, кнопка 1:1 откроет его файл в системном просмотрщике. На вкладке «Карта» кнопка 1:1 создаёт подробную карту границ в размерах исходника.',
         f'פיקסלים מהקובץ מציג את הרשת השמורה עד {_TILE_NATIVE_MP} מגה־פיקסל ומקטין קבצים גדולים יותר לתצוגה. בקובץ אריח מעל {_TILE_NATIVE_MP} מגה־פיקסל, לחיצה על 1:1 פותחת את הקובץ במציג התמונות של מערכת ההפעלה. במפה, לחיצה על 1:1 יוצרת מפת גבולות מפורטת בסריג המקור.')),
    'channel_composite': (
        ('Combine channels…', 'Объединить каналы…', 'שילוב ערוצים…'),
        ('In Preparation select an image and open Combine channels. Choose one slice/frame and enable the channels to combine. Set each color, gain from 0 to 1600% and opacity from 0 to 100%. The blend sums the colored signals and clips at white in each RGB component. For example, red and green at full intensity produce yellow.',
         'В «Подготовке» выберите снимок и откройте «Объединить каналы». Выберите один срез или кадр и отметьте нужные каналы. Для каждого задайте цвет, усиление от 0 до 1600% и непрозрачность от 0 до 100%. Цветные сигналы суммируются с ограничением каждого компонента RGB. Например, красный и зелёный при полной яркости дают жёлтый.',
         'בהכנה בחרו תמונה ופתחו שילוב ערוצים. בחרו חתך או פריים אחד וסמנו את הערוצים הדרושים. קבעו צבע, הגבר בין 0 ל־1600% ואטימות בין 0 ל־100% לכל ערוץ. האותות הצבועים מתחברים ונחתכים בכל רכיב RGB. לדוגמה, אדום וירוק בעוצמה מלאה נותנים צהוב.'),
        ('Use the dedicated Save full-resolution composite button for an RGB image at the original width and height. TIFF supports large exports and carries supported isotropic OME calibration. PNG and JPEG are available up to 32 MP. The blend is an 8-bit RGB visualization of the chosen plane.',
         'Кнопка «Сохранить наложение в исходном разрешении» записывает RGB в исходной ширине и высоте. TIFF поддерживает большой экспорт и записывает поддерживаемую одинаковую по X/Y калибровку OME. PNG и JPEG доступны до 32 Мп. Результат — 8-битная RGB-визуализация выбранной плоскости.',
         'כפתור השמירה ברזולוציית המקור יוצר RGB ברוחב ובגובה המקוריים. TIFF תומך בייצוא גדול וכולל כיול OME איזוטרופי נתמך. PNG ו־JPEG זמינים עד 32 מגה־פיקסל. התוצאה היא תצוגת RGB של 8 סיביות של המישור שנבחר.')),
    'button_colors': (
        ('Colored buttons', 'Цветные кнопки', 'כפתורים צבעוניים'),
        (f'Settings → Appearance → Colored buttons is {"on" if _COLORS else "off"} by default. Clear the checkbox for neutral buttons. Click OK to apply the change to all open windows and keep it for future sessions.',
         f'В разделе «Настройки → Внешний вид» по умолчанию {"включены" if _COLORS else "выключены"} «Цветные кнопки». Снимите флажок для нейтрального оформления. Нажмите OK, чтобы применить выбор ко всем открытым окнам и сохранить его для следующих запусков.',
         f'בהגדרות ← מראה האפשרות כפתורים צבעוניים {"מופעלת" if _COLORS else "כבויה"} כברירת מחדל. בטלו את הסימון לכפתורים בגוונים ניטרליים. לחצו על OK כדי להחיל את הבחירה בכל החלונות הפתוחים ולשמור אותה להפעלות הבאות.'),
        ('Some buttons use green for adding or confirming, red for deleting or rejecting, and blue for saving. SAM + is green, SAM − is red and SAM box is blue. Brush and Contour use purple. Eraser and Clear use amber. The main run button is teal.',
         'Цвет некоторых кнопок подсказывает действие. Зелёный означает добавление или подтверждение, красный — удаление или отклонение, синий — сохранение. Кнопка SAM + зелёная, SAM − красная, а «SAM: прямоугольник» синяя. Кисть и контур выделены фиолетовым, ластик и очистка — янтарным. Основная кнопка запуска остаётся бирюзовой.',
         'בחלק מהכפתורים הצבע מציין את הפעולה. ירוק מסמן הוספה או אישור, אדום מסמן מחיקה או דחייה וכחול מסמן שמירה. הכפתור SAM + ירוק, SAM − אדום וכפתור המלבן כחול. המברשת וקו המתאר מסומנים בסגול, והמחק והניקוי בצבע ענבר. כפתור ההפעלה הראשי בצבע טורקיז.'),
        ('With colors off, the active button stays highlighted. Icons and the + and − signs remain visible. Masks, prompt points and class swatches keep their colors.',
         'При отключении цветов активная кнопка остаётся выделенной. Значки и знаки «+» и «−» видны в обоих вариантах. Цвета масок, точек SAM и образцов классов не меняются.',
         'גם כשהצבעים כבויים הכפתור הפעיל נשאר מודגש. הסמלים והסימנים + ו־− נשארים גלויים. צבעי המסכות, נקודות ההנחיה של SAM ודוגמאות הצבע של המחלקות נשמרים.')),
    'interface_scale': (
        ('Interface scale', 'Масштаб интерфейса', 'קנה מידה של הממשק'),
        ('Open Settings → Appearance. Automatic grows fonts and controls as the main window gets larger, up to 180%. That limit cannot be selected manually. Manual choices are 100%, 125%, 150%, 175% and 200%. In a smaller window the interface uses a smaller scale to keep the controls in view and returns to your choice when there is enough space. This setting applies in addition to Windows display scaling.',
         'Откройте «Настройки → Внешний вид». Автомасштаб увеличивает текст и элементы при увеличении главного окна, до 180%. Выбрать 180% вручную нельзя. Вручную можно выбрать 100%, 125%, 150%, 175% или 200%. Если места мало, интерфейс временно уменьшает масштаб, чтобы элементы оставались доступны, и возвращается к выбранному значению при увеличении окна. Настройка действует поверх системного масштаба Windows.',
         'פתחו הגדרות → מראה. במצב אוטומטי הגופנים והפקדים גדלים כשהחלון הראשי גדל, עד 180%. אין בחירה ידנית של 180%. אפשר לבחור ידנית 100%, 125%, 150%, 175% או 200%. בחלון קטן הממשק משתמש בקנה מידה נמוך יותר כדי לשמור על הפקדים נגישים, וחוזר לערך שנבחר כשיש מספיק מקום. קנה המידה נוסף לקנה המידה של Windows.')),
}
