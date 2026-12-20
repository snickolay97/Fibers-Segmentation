"""Pure-Python English/Russian/Hebrew catalogue shared with the worker."""

from .hebrew import HEBREW_TRANSLATIONS, translate_hebrew

LANGUAGES = ('en', 'ru', 'he')

_language = "en"

# Russian source strings remain accepted for the existing pipeline's messages.
_EN = {
    "Исходники": "Sources", "Подготовка": "Preparation", "Тайлы": "Tiles",
    "Разметка": "Annotations", "Результаты": "Results", "Новый проект": "New project",
    "Открыть": "Open", "Сохранить": "Save", "Тёмная тема": "Dark theme", "Светлая тема": "Light theme",
    "Набор:": "Dataset:", "Набор": "Dataset", "Готов к работе": "Ready",
    "Добавить изображения": "Add images", "Подключить готовую нарезку": "Open prepared tiles",
    "Открыть подготовленные тайлы": "Open prepared tiles", "Открыть тайлы…": "Open tiles…",
    "К подготовке →": "Prepare →", "Выбор": "Select", "Изображение": "Image",
    "Размеры": "Dimensions", "Оси": "Axes", "Тип": "Type", "Статус": "Status",
    "Добавьте изображения или подключите готовую нарезку": "Add images or open prepared tiles",
    "Исходные изображения остаются на диске. Выберите изображения для подготовки или подключите существующий набор v3.":
        "Source images stay on disk. Select images to prepare, or open a previously prepared v3 tile dataset.",
    "Выберите строку, чтобы увидеть путь и свойства изображения. Галочки задают пакет обработки.":
        "Select a row to inspect image properties. Checkboxes select the images to process.",
    "Размер модельного тайла": "Model tile size", "Размер обзорной карты": "Overview size",
    "Канал (нумерация с 0)": "Channel (starting at 0)", "Плоскость стека": "Stack plane",
    "Калибровка µm/px": "Calibration, µm/px", "Не задана · исходные px": "Not set · source pixels",
    "Сохранить raw-тайлы": "Save raw tiles", "Сохранить анимации поиска": "Save search animations",
    "Сохранить модельные маски покрытия": "Save model coverage masks",
    "Крупные объекты уменьшаются до модельного тайла целиком. Native-фрагменты сохраняют пространственный масштаб для измерений.":
        "Large objects are reduced to fit a model tile while staying whole. Native crops preserve source scale for measurements.",
    "Параметры фильтрации и защитной маски": "Filtering and protective mask",
    "Bilateral: размер": "Bilateral: diameter", "Bilateral: интенсивность": "Bilateral: intensity sigma",
    "Bilateral: пространство": "Bilateral: spatial sigma", "Top-hat: радиус": "Top-hat: radius",
    "Доля порога Otsu": "Safety Otsu factor", "Соединение защитной маски": "Protective bridge kernel",
    "Буфер защитной маски": "Protective buffer kernel", "Порог очистки объекта": "Object cleanup threshold",
    "Локальная доля Otsu": "Local Otsu factor", "Минимальная площадь (native px²)": "Minimum area, native px²",
    "Минимальная ширина коридора": "Minimum corridor width", "Исходный канал": "Source channel",
    "Фильтрация": "Filtering", "Защитная маска": "Protective mask", "Предпросмотр": "Preview",
    "Предпросмотр снимка": "Preview selected image", "Подготовить выбранные снимки": "Prepare selected images",
    "Здесь появится отфильтрованное изображение": "The filtered image will appear here",
    "Здесь появится защитная маска": "The protective mask will appear here",
    "Предпросмотр служит проверкой параметров. Полная подготовка использует весь TIFF; набор сохраняет собственный снимок настроек.":
        "Preview helps check settings. Preparation uses the full TIFF; each dataset stores its own settings snapshot.",
    "Подключите или подготовьте набор, чтобы проверить тайлы": "Prepare or open a dataset to review its tiles",
    "ID или имя тайла": "Tile ID or filename", "Все тайлы": "All tiles", "Активные": "Active",
    "Исключённые": "Excluded", "Яркие области": "Bright regions", "Карта": "Overview",
    "Модельный": "Model", "Принадлежность": "Ownership", "Полигоны": "Polygons",
    "Обзорная карта ещё не открыта": "No overview is open yet",
    "Выберите тайл из списка или нажмите на карту": "Select a tile from the list or click the overview",
    "Native-фрагмент сохраняет исходный пространственный масштаб": "Native crop preserves the source spatial scale",
    "Маска принадлежности пикселей тайлу": "Exact pixel ownership mask",
    "Полигонная разметка выбранного тайла": "Polygon annotations for the selected tile",
    "На карте выбор определяется точной маской принадлежности пикселей.":
        "Overview selection uses the exact pixel ownership mask.",
    "ID: 4, 12-18 · или выделите тайлы": "IDs: 4, 12-18 · or select tiles",
    "Исключить": "Exclude", "Вернуть": "Restore", "Обновить карту": "Rebuild overview",
    "Проверка завершена": "Review complete", "Обзорная карта": "Overview",
    "Импортировать папку разметки": "Import annotation folder", "Проверить разметку": "Check annotations",
    "Открыть папку": "Open folder", "Разметка ещё не подключена": "No annotations are connected",
    "Импортируйте YOLO segmentation: один TXT на модельный PNG, нормализованные координаты полигона. Разметка связана с текущими ID тайлов.":
        "Import YOLO segmentation: one TXT per model PNG, with normalized polygon coordinates. Annotations belong to the current tile IDs.",
    "Выберите тайл на странице «Тайлы», чтобы увидеть его разметку": "Select a tile on the Tiles page to view its annotations",
    "Только имеющаяся разметка": "Use existing annotations only",
    "Требовать разметку всех активных тайлов": "Require annotations for every active tile",
    "Для отсутствующей разметки выделять объекты автоматически": "Automatically detect objects where annotations are missing",
    "Режим измерений": "Measurement mode", "Рассчитать признаки": "Extract features",
    "Пустой TXT означает отсутствие размеченных объектов. Автоматически найденные объекты получают класс Unknown. Native используется для измерений и обратного переноса полигонов.":
        "An empty TXT means no annotated objects. Automatically detected objects have the Unknown source class. Measurements and polygon mapping use native crops.",
    "Признаки ещё не рассчитаны": "Features have not been extracted yet",
    "AR = большая / малая ось маски. Площади v3 измерены в исходных пикселях; µm² доступны при заданной калибровке. Скелет даёт концы и количество пикселей ветвления.":
        "AR = major / minor mask axis. v3 areas use source pixels; µm² requires calibration. Skeleton features count endpoints and branching pixels.",
    "Выберите объект в таблице для проверки маски": "Select an object in the table to inspect its mask",
    "Обновить результаты": "Refresh results", "Открыть папку результатов": "Open results folder",
    "Экспорт всей таблицы": "Export full table", "Экспорт видимых строк": "Export visible rows",
    "Остановить": "Stop", "Журнал": "Log", "Измерения": "Measurements",
    "Подключение набора": "Opening dataset", "Выбор тайла": "Selecting tile", "Импорт разметки": "Importing annotations",
    "Чтение изображения": "Reading image", "Чтение тайлов": "Reading tiles", "Проверка набора": "Validating dataset",
    "Поиск границ": "Finding boundaries", "Защитные компоненты": "Protected components",
    "Сохранение тайлов": "Saving tiles", "Нарезка": "Slicing", "Обработка": "Processing",
    "Готов": "Ready", "Готов к проверке": "Ready for review", "Выполняется": "Running",
    "Остановлен": "Stopped", "Ошибка": "Error", "Подключён": "Connected", "Ожидает": "Pending",
    "Незавершён": "Incomplete", "Нужна проверка": "Needs review", "Новый": "New",
    "Ожидает разметку": "Awaiting annotations", "Прерван": "Interrupted", "Проверен": "Reviewed",
    "Нужна проверка тайлов": "Tile review required", "активен": "active", "исключён": "excluded",
    "Проект сохранён: ": "Project saved: ", "Создан проект ": "Created project ", "Открыт проект ": "Opened project ",
    "Создать проект": "Create project", "Открыть проект": "Open project", "Проект SoLoData (*.json)": "SoLoData project (*.json)",
    "Добавлено исходников: {v0}": "Sources added: {v0}",
    "Добавьте изображение для предпросмотра.": "Add an image to preview.",
    "Выберите хотя бы один TIFF галочкой на странице «Исходники».": "Check at least one TIFF on the Sources page.",
    "Сначала подготовьте снимок или подключите готовую нарезку.": "Prepare an image or open prepared tiles first.",
    "Дождитесь завершения текущей задачи или остановите её.": "Wait for the current job to finish or stop it.",
    "Дождитесь текущей операции": "Wait for the current operation",
    "Не удалось обновить набор: ": "Could not refresh dataset: ", "Набор недоступен или незавершён: ": "Dataset unavailable or incomplete: ",
    "Проверка набора: ": "Dataset validation: ",
    "Обзорная карта · нажмите на область для выбора тайла": "Overview · click a region to select its tile",
    "Карта отсутствует. Нажмите «Обновить карту».": "Overview missing. Click Rebuild overview.",
    "Тайлов: {v0} · Активных: {v1} · Исключённых: {v2} · Ярких областей: {v3}":
        "Tiles: {v0} · Active: {v1} · Excluded: {v2} · Bright regions: {v3}",
    "Тайл {v0} · {v1} · Native: {v2} px · Исходных px / модельный px: {v3:.4f} · Принадлежащих пикселей: {v4}":
        "Tile {v0} · {v1} · Native: {v2} px · Source px / model px: {v3:.4f} · Owned pixels: {v4}",
    "{v0}\nОси: {v1} · Размеры: {v2} · Тип: {v3}": "{v0}\nAxes: {v1} · Dimensions: {v2} · Type: {v3}",
    "  · исключён": "  · excluded", "  · яркая область": "  · bright region",
    "Native · исходный пространственный масштаб": "Native · source spatial scale",
    "Точная принадлежность · белые пиксели относятся к выбранному тайлу": "Exact ownership · white pixels belong to the selected tile",
    "Файл разметки отсутствует": "Annotation file missing", "Нужен полигон YOLO с минимум тремя точками": "YOLO polygon needs at least three points",
    "Размеченных полигонов: {v0}": "Annotated polygons: {v0}", "Пустой TXT · размеченных объектов нет": "Empty TXT · no annotated objects",
    "Ошибка разметки: ": "Annotation error: ", "В выбранном пикселе нет тайла": "No tile owns the selected pixel",
    "Выделите тайлы или введите их ID/диапазоны.": "Select tiles or enter their IDs/ranges.", "Исключение: ": "Exclusion: ", "Возврат: ": "Restore: ",
    "Проверка тайлов завершена: ": "Tile review completed: ", "Подготовьте или подключите набор.": "Prepare or open a dataset.",
    "Разметка ещё не импортирована": "No annotations have been imported", "Активных тайлов": "Active tiles",
    "Всего": "Total", "С разметкой": "Annotated", "Пустых TXT": "Empty TXT", "Без TXT": "Missing TXT",
    "Некорректных TXT": "Invalid TXT", "Неизвестные имена": "Unknown filenames", "Ошибки": "Errors",
    "Полигонов": "Polygons", "Корректных TXT": "Valid TXT", "Лишних TXT": "Extra TXT",
    "Отсутствующие TXT": "Missing TXT", "Пустые TXT": "Empty TXT", "Размеченные TXT": "Annotated TXT",
    "Проверка разметки завершена": "Annotation check completed", "Ошибка проверки: ": "Validation error: ",
    "Результаты требуют пересчёта: разметка или состав тайлов изменились": "Results need recalculation: annotations or active tiles have changed",
    "Выберите набор для просмотра результатов": "Select a dataset to view results",
    "{v0} объектов · {v1}": "{v0} objects · {v1}", "Результаты обновлены": "Results refreshed",
    "Не удалось открыть CSV: ": "Could not open CSV: ",
    "Объект {v0} · {v1} · {v2}": "Object {v0} · {v1} · {v2}",
    "Сохранённая маска объекта отсутствует": "Saved object mask is missing", "Некорректный идентификатор объекта": "Invalid object ID",
    "Папка ещё не создана.": "The folder has not been created yet.", "Сначала рассчитайте признаки.": "Extract features first.",
    "Экспорт результатов": "Export results", "CSV сохранён: ": "CSV saved: ",
    "Разметка или состав тайлов изменились. Пересчитайте признаки перед экспортом.": "Annotations or active tiles have changed. Recalculate features before exporting.",
    "Экспортировано объектов: {v0} · {v1}": "Exported objects: {v0} · {v1}",
    " · запуск…": " · starting…", "Запуск: ": "Starting: ", "Останавливается…": "Stopping…",
    "Задача завершилась ошибкой": "The job failed", "Результат: ": "Result: ", "Неизвестная ошибка": "Unknown error",
    "Ошибка: ": "Error: ", "Ошибка · подробности в журнале": "Error · see the log", "Ошибка процесса: ": "Process error: ",
    "Остановлено · завершённые результаты сохранены": "Stopped · completed results were retained", "Задача": "Job", " · завершено": " · completed",
    "Обработчик не подтвердил результат": "The worker did not confirm a result", "Код завершения: {v0}": "Exit code: {v0}",
    "Задача не завершена: ": "Job incomplete: ", "Не удалось перечитать проект: ": "Could not reload project: ",
    "Останавливается после текущей операции…": "Stopping after the current operation…",
    "Запрошена безопасная остановка. Текущая операция может требовать времени.": "Safe stop requested. The current operation may take time to finish.",
    "Задача выполняется": "A job is running",
    "Остановить задачу и закрыть приложение после безопасного завершения текущей операции?": "Stop the job and close the application after the current operation finishes safely?",
    "Этот проект уже открыт в другом окне SoLoData. Закройте его или выберите другой проект.": "This project is already open in another SoLoData window. Close it there or choose a different project.",
}


_RU = {english: russian for russian, english in _EN.items()}


def get_language():
    return _language


def set_language(language):
    global _language
    if language not in LANGUAGES:
        raise ValueError("Supported interface languages are en, ru and he")
    _language = language


def tr(text, language=None, **values):
    # Normalize older Russian messages to canonical English for Hebrew lookup.
    # Apply placeholders after lookup so paths and identifiers remain data.
    language = language or _language
    if language == "ru":
        translated = _RU.get(text, text)
    elif language == 'he':
        canonical = _EN.get(text, text)
        translated = translate_hebrew(canonical)
    else:
        translated = _EN.get(text, text)
    return translated.format(**values) if values else translated


def register_translations(english_to_russian, *, hebrew=None):
    """Allow additional shared widget catalogues to register canonical text."""
    _EN.update({russian: english for english, russian in english_to_russian.items()})
    _RU.update(english_to_russian)
    if hebrew:
        HEBREW_TRANSLATIONS.update(hebrew)


def supported_languages():
    return LANGUAGES


register_translations({
    'Operation cancelled': 'Операция отменена',
    'Existing dataset uses different settings. Choose a new output folder.':
        'Для этого набора использовались другие настройки. Выберите новую папку результатов.',
    'Existing dataset comes from a different or modified source. Choose a new output folder.':
        'Набор создан из другого или изменённого исходника. Выберите новую папку результатов.',
    'Dataset publication must stay inside the selected output directory':
        'Сохраняйте набор внутри выбранной папки результатов.',
    'Filtered and raw outputs have different tile manifests':
        'Манифесты обработанных тайлов и RAW не совпадают.',
    'Raw output already exists without matching filtered output. Choose new output folders.':
        'Тайлы RAW уже есть, а соответствующих обработанных тайлов нет. Выберите новые папки результатов.',
    'Source TIFF changed during processing; results were not published':
        'Исходный TIFF изменился во время обработки. Результаты не опубликованы.',
    'Unsafe publication rollback path': 'Небезопасный путь для отмены публикации.',
    'Dataset names must be safe filenames': 'Укажите допустимые имена наборов без пути к папке.',
    'Checking faint structures at tile boundaries': 'Проверка слабых структур у границ тайлов',
    'Automatic protection requires the matching initial protective mask.':
        'Для автозащиты нужна исходная защитная маска с теми же настройками.',
}, hebrew={
    'Checking faint structures at tile boundaries': 'בדיקת מבנים חלשים בגבולות האריחים',
    'Automatic protection requires the matching initial protective mask.':
        'להגנה אוטומטית נדרשת מסכת הגנה ראשונית עם אותן הגדרות.',
})


register_translations({
    "Full screen": "Во весь экран", "Exit full screen": "Выйти из полного экрана",
    "Full screen · double-click or F11; Esc to close": "Во весь экран: двойной щелчок или F11; Esc — закрыть",
    "Bilateral denoising": "Bilateral-сглаживание", "White top-hat": "White top-hat",
    "Gamma correction": "Гамма-коррекция", "Morphological closing": "Морфологическое замыкание",
    "Protective dilation": "Защитное расширение", "Segmentation": "Сегментация",
    "Skipping bilateral filter": "Bilateral-фильтр пропущен",
    "Skipping white top-hat": "White top-hat пропущен",
    "Skipping gamma correction": "Гамма-коррекция пропущена",
    "Closing protective gaps": "Замыкание разрывов защитной маски",
    "Skipping protective closing": "Замыкание защитной маски пропущено",
    "Adding protective buffer": "Добавление защитного буфера",
    "Skipping protective dilation": "Защитное расширение пропущено",
    "Denoising": "Сглаживание", "Subtracting background": "Вычитание фона",
    "Enhancing contrast": "Гамма-преобразование", "Building protective mask": "Создание защитной маски",
    "Filtering complete": "Фильтрация завершена",
    "Language": "Язык", "No prepared datasets": "Нет подготовленных наборов",
    "Create a tile dataset on Preparation, or open a folder prepared earlier.":
        "Создайте набор на странице «Подготовка» или откройте ранее подготовленную папку.",
    "Open prepared tile dataset — select a dataset folder, not its parent":
        "Открыть подготовленные тайлы — выберите папку конкретного набора, не родительскую папку",
    "Open a dataset folder containing model PNGs, native, valid_masks and overview. This skips filtering and slicing.":
        "Откройте папку ранее подготовленного pipeline набора с модельными PNG, native, valid_masks и overview. Фильтрация и нарезка выполняться не будут.",
    "Manual object classes": "Ручные классы объектов", "Class": "Класс", "Unclassified": "Без класса",
    "Save class": "Сохранить класс", "Save and next": "Сохранить и дальше", "Previous": "Назад",
    "Next": "Дальше", "Next unclassified": "Следующий без класса", "Export training CSV": "Экспорт обучающей таблицы",
    "{assigned} / {total} objects classified": "Классифицировано: {assigned} / {total}",
    "Select an object from the results table": "Выберите объект в таблице результатов",
    "{tile} · Object {object}": "{tile} · Объект {object}",
    "Recalculate current results before assigning classes": "Пересчитайте актуальные результаты перед присвоением классов",
    "Manual classes are saved separately from segmentation labels": "Ручные классы сохраняются отдельно от разметки сегментации",
    "Particle": "Частица", "Fiber": "Волокно", "Agglomeration": "Агломерация",
    "Crossed tubes": "Перекрещенные трубочки", "Self-crossed tube": "Пересечение трубочки самой собой",
    "Adhered objects": "Несколько слипшихся объектов", "All classes": "Все классы", "Source class": "Исходный класс",
    "Manual class": "Ручной класс", "Manual class ID": "ID ручного класса", "Reviewed": "Проверен",
    "Search by tile or object": "Поиск по тайлу или объекту", "No results": "Нет результатов",
    "Objects: {visible} / {total}": "Объекты: {visible} / {total}",
    "Fit to window": "По размеру окна", "Select an image to preview": "Выберите изображение для просмотра",
    "Loading preview…": "Загрузка предпросмотра…", "Image missing": "Изображение отсутствует",
    "Could not open image: {error}": "Не удалось открыть изображение: {error}",
    "Features": "Признаки", "Manual class saved": "Ручной класс сохранён",
    "No unclassified objects match the current filters": "Нет объектов без класса в текущем фильтре",
    "Only classified objects": "Только объекты с классом",
    "Export training data": "Экспорт обучающих данных",
    "Exported {rows} objects to {path}": "Экспортировано {rows} объектов: {path}",
    "No unique slicing manifest was found.": "Не найден однозначный manifest нарезки.",
    "Could not read the tile ownership mask.": "Не удалось прочитать маску принадлежности тайла.",
    "The dataset has no current feature table.": "У набора нет актуальной таблицы признаков.",
    "Recalculate features: annotations or active tiles have changed.": "Пересчитайте признаки: разметка или состав тайлов изменились.",
    "Recalculate features before exporting the training table.": "Пересчитайте признаки перед экспортом обучающей таблицы.",
    "Processing was stopped by the user.": "Обработка остановлена пользователем.",
    "Validating the saved dataset": "Проверка сохранённого набора", "Add and select source images.": "Добавьте и выберите исходные снимки.",
    "Reusing a verified dataset": "Проверенный набор используется повторно", "Preparing {name}": "Подготовка {name}",
    "Processing stopped.": "Обработка остановлена.", "Dataset processed": "Набор обработан",
    "Preparation did not finish. See the execution log.": "Подготовка не завершилась. Подробности в журнале выполнения.",
    "Choose a folder containing text annotation files.": "Выберите папку с текстовыми файлами разметки.",
    "Validating annotation polygons": "Проверка полигонов разметки", "Annotation errors:\n": "Разметка содержит ошибки:\n",
    "Unknown object extraction mode.": "Неизвестный режим получения объектов.",
    "Fix annotation errors before extracting features.": "Исправьте ошибки разметки перед расчётом.",
    "Some active tiles have no annotation files.": "Для части активных тайлов отсутствуют файлы разметки.",
    "Import annotations first, or select automatic object detection.": "Сначала импортируйте разметку или выберите автоматическое выделение объектов.",
    "Select an image to preview.": "Выберите снимок для предпросмотра.",
    "Reading a crop for preview": "Чтение фрагмента для предпросмотра", "Unknown action: {action}": "Неизвестная операция: {action}",
    "YOLO segmentation TXT folder": "Папка с TXT в формате YOLO segmentation",
    "Image is missing": "Изображение отсутствует", "Could not open image: {message}": "Не удалось открыть изображение: {message}",
    "Class {id}": "Класс {id}", "Search by tile, object or class": "Поиск по тайлу, объекту или классу",
    "Source: {class_name}": "Исходный: {class_name}", "Manual: {class_name}": "Ручной: {class_name}",
    "Yes": "Да", "Source class ID": "ID исходного класса", "Tile": "Тайл", "Object": "Объект",
    "Source dataset": "Исходный набор", "Area, px²": "Площадь, px²", "AR (major / minor axis)": "AR (большая / малая ось)",
    "Solidity": "Плотность формы", "Euler number": "Число Эйлера", "Skeleton endpoints": "Концы скелета",
    "Branch pixels": "Пиксели ветвления", "Measurement space": "Пространство измерения",
    "Source px / model px": "Исходных px / модельный px", "Area, µm²": "Площадь, µm²",
    "Sphere": "Сфера", "Curve": "Кривая", "Self-intersecting curve": "Самопересекающаяся кривая",
    "Intersecting curves": "Пересекающиеся кривые", "Unknown": "Неизвестный",
    "Invalid object tile name": "Некорректное имя тайла объекта",
    "Object ID must be a positive integer": "ID объекта должен быть положительным целым числом",
    "Object classification requires a saved measurement version": "Классификация объектов требует сохранённой версии измерений",
    "Measurement CSV is missing or outside its measurement directory": "CSV измерений отсутствует или находится вне папки измерений",
    "Measurement CSV has invalid object identity columns": "Некорректные столбцы идентификаторов объектов в CSV измерений",
    "Scientific measurement CSV must not contain manual targets": "CSV научных измерений не должен содержать ручные целевые метки",
    "Measurement CSV contains duplicate object identities": "CSV измерений содержит повторяющиеся идентификаторы объектов",
    "Unsupported manual object labels format": "Неподдерживаемый формат ручных классов объектов",
    "Manual labels belong to a different measurement version or CSV": "Ручные классы относятся к другой версии измерений или CSV",
    "Invalid manual object labels": "Некорректные ручные классы объектов",
    "Manual label references an unknown measured object": "Ручной класс ссылается на неизвестный измеренный объект",
    "Invalid manual class or review state": "Некорректный ручной класс или состояние проверки",
    "Manual label object identity mismatch": "Идентификатор объекта ручного класса не совпадает",
    "Unknown manual object class": "Неизвестный ручной класс объекта",
    "The selected object does not exist in this measurement version": "Выбранного объекта нет в этой версии измерений",
    "Manual label output must not be a symlink": "Файл ручных классов не должен быть символической ссылкой",
    "Training export must not overwrite measurement data or manual labels": "Обучающий экспорт не должен перезаписывать измерения или ручные классы",
    "Training export requires feature columns: {columns}": "Обучающий экспорт требует столбцы признаков: {columns}",
    "Feature {feature} must be a finite number for object {object}": "Признак {feature} объекта {object} должен быть конечным числом",
    "Export must not overwrite measurement data, object masks, or manual labels": "Экспорт не должен перезаписывать измерения, маски объектов или ручные классы",
    "No": "Нет", "source_pixels": "Исходные пиксели", "tile_pixels": "Пиксели тайла",
})

register_translations({
    'Original resolution…': 'Исходное разрешение…', 'Original resolution': 'Исходное разрешение',
    'Slice / frame (0-based)': 'Срез / кадр (с 0)',
    'From TIFF metadata': 'Из метаданных TIFF',
    'Manual / source pixels': 'Вручную / исходные пиксели',
    'TIFF: {value} µm/px · {origin}': 'TIFF: {value} мкм/px · {origin}',
    'This image has one 2D plane. Slice/frame is not used (0).': 'В этом снимке одна двумерная плоскость. Срез/кадр не используется (0).',
    'Slice/frame selects one Z, time or image plane; it does not combine the stack.': 'Срез/кадр выбирает одну плоскость Z, времени или изображения; стек не объединяется.',
    'No supported isotropic TIFF calibration. Measurements use source pixels.': 'Поддерживаемая одинаковая калибровка X/Y в TIFF отсутствует. Измерения — в исходных пикселях.',
    'Manual calibration applies to the processing batch. Set 0 to keep pixel units.': 'Ручная калибровка применяется ко всему пакету. Укажите 0 для пиксельных единиц.',
    'Preview processes the whole selected image before reducing it for display. It can take time; unchanged completed previews are reused.': 'Предпросмотр обрабатывает весь выбранный снимок, затем уменьшает для показа. Это требует времени; готовый вариант с теми же параметрами используется повторно.',
    'Reading and filtering the whole image at source resolution': 'Чтение и фильтрация всего снимка в исходном разрешении',
    'Whole image · {name} · source {width} × {height} px · display {dw} × {dh} px': 'Всё изображение · {name} · исходник {width} × {height} px · просмотр {dw} × {dh} px',
    'Folder names updated. Original project backup: {path}': 'Названия папок обновлены. Резервная копия исходного проекта: {path}',
    'Folder rename postponed: {error}': 'Переименование папок отложено: {error}',
    'Detach or return panel': 'Вынести или вернуть панель',
    'Maximize or restore window': 'Развернуть или восстановить окно',
    'Actual pixels · 1:1': 'Исходные пиксели · 1:1', 'Image': 'Изображение',
    'Could not open the original file in the system image viewer.': 'Не удалось открыть оригинал в системном просмотрщике изображений.',
    "Open object's tile": 'Открыть тайл объекта',
    'Open the full tile for the selected object. Native pixels are preferred; the model canvas is a fallback.': 'Открыть весь тайл выбранного объекта. Предпочтителен native-фрагмент; при его отсутствии откроется модельный тайл.',
    'Native crop · source-pixel scale': 'Native-фрагмент · масштаб исходных пикселей',
    'Model tile · resized/padded canvas': 'Модельный тайл · поле с изменённым размером или отступами',
    'Tile {tile} · Object {object} · {space}': 'Тайл {tile} · Объект {object} · {space}',
    'Object position is not stored in this results version; the full tile is shown.': 'Положение объекта в этой версии результатов не сохранено; показан весь тайл.',
    'The selected object has no unambiguous tile in this dataset.': 'Не удалось однозначно определить тайл выбранного объекта в этом наборе.',
    'The tile image is missing. Restore its native or model image and try again.': 'Изображение тайла отсутствует. Верните его native- или модельный файл и повторите.',
    'Detailed boundary map…': 'Подробная карта границ…',
    'Detailed boundary map · source-pixel resolution': 'Подробная карта границ · разрешение исходных пикселей',
    'Project folder name': 'Имя папки проекта',
    'A folder with this name already exists. Choose another project name.': 'Папка с таким именем уже существует. Выберите другое имя проекта.',
    'Choose a valid folder name without path separators.': 'Введите допустимое имя папки без разделителей пути.',
    'Choose the parent folder for the new project': 'Выберите, где создать папку нового проекта',
    'Adding images': 'Добавление изображений',
    'The source changed during import. Import it again.': 'Исходник изменился во время импорта. Повторите импорт.',
    'The destination must be outside the imported dataset.': 'Папка назначения должна находиться вне импортируемого набора.',
    'Linked files and folders cannot be imported as dataset data.': 'Ссылки на файлы и папки нельзя импортировать как данные набора.',
    'Copying source into project: {name}': 'Копирование исходника в проект: {name}',
    'Copying prepared tiles into project': 'Копирование готовых тайлов в проект',
    'The dataset changed during import. Import it again.': 'Набор изменился во время импорта. Повторите импорт.',
}, hebrew={
    'Original resolution…': 'רזולוציה מקורית…', 'Original resolution': 'רזולוציה מקורית',
    'Slice / frame (0-based)': 'חתך / פריים (מ־0)',
    'From TIFF metadata': 'ממטא־נתוני TIFF',
    'Manual / source pixels': 'ידני / פיקסלי מקור',
    'TIFF: {value} µm/px · {origin}': 'TIFF: {value} מיקרומטר לפיקסל · {origin}',
    'This image has one 2D plane. Slice/frame is not used (0).': 'בתמונה זו מישור דו־ממדי אחד. חתך/פריים אינו בשימוש (0).',
    'Slice/frame selects one Z, time or image plane; it does not combine the stack.': 'חתך/פריים בוחר מישור Z, זמן או תמונה אחד; אין שילוב של הערימה.',
    'No supported isotropic TIFF calibration. Measurements use source pixels.': 'אין ב־TIFF כיול נתמך וזהה בצירי X/Y. המדידות משתמשות בפיקסלי מקור.',
    'Manual calibration applies to the processing batch. Set 0 to keep pixel units.': 'כיול ידני חל על כל אצוות העיבוד. הגדירו 0 להשארת יחידות פיקסלים.',
    'Preview processes the whole selected image before reducing it for display. It can take time; unchanged completed previews are reused.': 'התצוגה מעבדת את כל התמונה שנבחרה לפני הקטנה להצגה. הפעולה עשויה להימשך זמן; תצוגות שהושלמו באותן הגדרות משמשות שוב.',
    'Reading and filtering the whole image at source resolution': 'קריאה וסינון של כל התמונה ברזולוציית המקור',
    'Whole image · {name} · source {width} × {height} px · display {dw} × {dh} px': 'כל התמונה · {name} · מקור {width} × {height} פיקסלים · תצוגה {dw} × {dh} פיקסלים',
    'Folder names updated. Original project backup: {path}': 'שמות התיקיות עודכנו. גיבוי הפרויקט המקורי: {path}',
    'Folder rename postponed: {error}': 'שינוי שמות התיקיות נדחה: {error}',
    'Detach or return panel': 'ניתוק או החזרת הלוח',
    'Maximize or restore window': 'הגדלה או שחזור של החלון',
    'Actual pixels · 1:1': 'פיקסלים מקוריים · 1:1', 'Image': 'תמונה',
    'Could not open the original file in the system image viewer.': 'לא ניתן לפתוח את הקובץ המקורי במציג התמונות של המערכת.',
    "Open object's tile": 'פתיחת האריח של העצם',
    'Open the full tile for the selected object. Native pixels are preferred; the model canvas is a fallback.': 'פתיחת האריח המלא של העצם הנבחר. עדיפות לפיקסלי מקור; משטח המודל משמש כגיבוי.',
    'Native crop · source-pixel scale': 'חיתוך מקור · קנה מידה של פיקסלי המקור',
    'Model tile · resized/padded canvas': 'אריח מודל · משטח ששונה בגודלו או נוסף לו ריפוד',
    'Tile {tile} · Object {object} · {space}': 'אריח {tile} · עצם {object} · {space}',
    'Object position is not stored in this results version; the full tile is shown.': 'מיקום העצם אינו שמור בגרסת תוצאות זו; מוצג האריח המלא.',
    'The selected object has no unambiguous tile in this dataset.': 'לא נמצא אריח חד־משמעי לעצם הנבחר במערך זה.',
    'The tile image is missing. Restore its native or model image and try again.': 'תמונת האריח חסרה. שחזרו את תמונת המקור או המודל ונסו שוב.',
    'Detailed boundary map…': 'מפת גבולות מפורטת…',
    'Detailed boundary map · source-pixel resolution': 'מפת גבולות מפורטת · רזולוציית פיקסלי המקור',
    'Project folder name': 'שם תיקיית הפרויקט',
    'A folder with this name already exists. Choose another project name.': 'כבר קיימת תיקייה בשם זה. בחרו שם אחר לפרויקט.',
    'Choose a valid folder name without path separators.': 'בחרו שם תיקייה תקין ללא מפרידי נתיב.',
    'Choose the parent folder for the new project': 'בחרו היכן ליצור את תיקיית הפרויקט החדש',
    'Adding images': 'הוספת תמונות',
    'The source changed during import. Import it again.': 'קובץ המקור השתנה במהלך הייבוא. ייבאו אותו שוב.',
    'The destination must be outside the imported dataset.': 'תיקיית היעד חייבת להיות מחוץ למערך המיובא.',
    'Linked files and folders cannot be imported as dataset data.': 'אי אפשר לייבא קישורים לקבצים ולתיקיות כנתוני מערך.',
    'Copying source into project: {name}': 'העתקת קובץ מקור לפרויקט: {name}',
    'Copying prepared tiles into project': 'העתקת אריחים מוכנים לפרויקט',
    'The dataset changed during import. Import it again.': 'המערך השתנה במהלך הייבוא. ייבאו אותו שוב.',
})

register_translations({
    "Choose a prepared dataset, then choose how to find objects.": "Выберите подготовленный набор, затем укажите, как искать объекты.",
    "Segmentation guide": "Справка по сегментации",
    "1. YOLO annotations (optional)": "1. Разметка YOLO (необязательно)",
    "Open saved annotations": "Открыть сохранённую разметку",
    "2. Object selection and measurement": "2. Выбор объектов и измерение",
    "3. Run and review": "3. Запуск и проверка",
    "Measure using selected mode": "Измерить в выбранном режиме",
    "Measure with automatic fallback": "Измерить с автопоиском при отсутствии TXT",
    "Open existing results": "Открыть готовые результаты",
    "Feature statistics": "Статистика признаков",
    "Export Excel workbook": "Сохранить Excel (.xlsx)",
    "Export ML bundle": "Сохранить набор для ML",
    "No current objects to plot.": "Нет актуальных объектов для графика.",
    "No current measurements to export.": "Нет актуальных измерений для экспорта.",
    "Too many rows for one Excel sheet. Export CSV instead.": "Данные не помещаются на один лист Excel. Выгрузите CSV.",
    "Assign at least one manual type before exporting an ML bundle.": "Назначьте вручную тип хотя бы одному объекту перед экспортом для ML.",
    "Use the .{extension} file extension.": "Используйте расширение .{extension}.",
    "All measured objects in the selected dataset": "Все измеренные объекты выбранного набора",
    "Histogram": "Гистограмма",
    "Scatter plot": "Диаграмма рассеяния",
    "Box plot": "Ящик с усами",
    "Sample covariance": "Выборочная ковариация",
    "Pearson correlation": "Корреляция Пирсона",
    "Plot": "Вид графика",
    "Histogram bins": "Интервалы гистограммы",
    "Objects used: {used} / {total}": "Использовано объектов: {used} из {total}",
    "Insufficient finite data": "Недостаточно конечных значений",
}, hebrew={
    "Choose a prepared dataset, then choose how to find objects.": "בחרו מערך מוכן ואז בחרו כיצד למצוא עצמים.",
    "Segmentation guide": "מדריך פילוח",
    "1. YOLO annotations (optional)": "1. תיוגי YOLO (אופציונלי)",
    "Open saved annotations": "פתיחת תיוגים שמורים",
    "2. Object selection and measurement": "2. בחירת עצמים ומדידה",
    "3. Run and review": "3. הפעלה ובדיקה",
    "Measure using selected mode": "מדידה במצב הנבחר",
    "Measure with automatic fallback": "מדידה עם זיהוי אוטומטי כשחסר TXT",
    "Open existing results": "פתיחת תוצאות קיימות",
    "Feature statistics": "סטטיסטיקת תכונות",
    "Export Excel workbook": "ייצוא Excel (.xlsx)",
    "Export ML bundle": "ייצוא חבילת נתונים ל־ML",
    "No current objects to plot.": "אין עצמים עדכניים להצגה.",
    "No current measurements to export.": "אין מדידות עדכניות לייצוא.",
    "Too many rows for one Excel sheet. Export CSV instead.": "יש יותר מדי שורות לגיליון Excel אחד. ייצאו CSV.",
    "Assign at least one manual type before exporting an ML bundle.": "שייכו ידנית סוג לעצם אחד לפחות לפני ייצוא חבילת ML.",
    "Use the .{extension} file extension.": "השתמשו בסיומת .{extension}.",
    "All measured objects in the selected dataset": "כל העצמים שנמדדו במערך הנבחר",
    "Histogram": "היסטוגרמה",
    "Scatter plot": "תרשים פיזור",
    "Box plot": "תרשים קופסה",
    "Sample covariance": "קווריאנס מדגמי",
    "Pearson correlation": "מתאם פירסון",
    "Plot": "סוג תרשים",
    "Histogram bins": "מספר תאים בהיסטוגרמה",
    "Objects used: {used} / {total}": "עצמים ששימשו: {used} מתוך {total}",
    "Insufficient finite data": "אין די ערכים סופיים",
})


register_translations({"Export training CSV / Excel": "Экспорт обучения CSV / Excel"},
                      hebrew={"Export training CSV / Excel": "ייצוא נתוני אימון CSV / Excel"})


register_translations({
    'Choose a new export name. Existing files cannot be replaced.': 'Выберите новое имя файла для экспорта. Заменять существующие файлы нельзя.',
    'Choose an export folder outside protected project data.': 'Выберите для экспорта папку за пределами защищённых данных проекта.',
    'This dataset is read-only. Import a private copy into this project before editing.': 'Набор доступен только для чтения. Перед правкой импортируйте его копию в этот проект.',
    'The destination changed. Choose a new export path.': 'Место сохранения изменилось. Выберите новый путь для экспорта.',
    'The project changed or cannot be verified. Reopen it before saving.': 'Проект изменился или его не удалось проверить. Заново откройте проект перед сохранением.',
    'Another operation is saving this project. Try again.': 'Другая операция уже сохраняет проект. Повторите попытку.',
    'Retry reading drafts': 'Повторить чтение черновиков',
    'Continue from this version…': 'Продолжить с этой версии…',
    'Could not verify {version}. Retry reading the drafts.': 'Не удалось проверить {version}. Повторите чтение черновиков.',
    'Viewing {version} only. Saving and export are blocked.': 'Версия {version} открыта для просмотра. Сохранение и экспорт заблокированы.',
    'Continue from {version}? Saving will create a new draft. Existing versions will be kept.': 'Продолжить с версии {version}? При сохранении появится новый черновик. Прежние версии сохранятся.',
    'The saved drafts changed. Reopen the region before continuing.': 'Сохранённые черновики изменились. Откройте область заново, чтобы продолжить.',
    'Conflicting annotation histories. Open a saved version to review it.': 'Истории разметки расходятся. Откройте сохранённую версию для проверки.',
    'Save changes': 'Сохранить изменения',
    'Discard changes': 'Отказаться от изменений',
    'Cancel transition': 'Отменить переход',
    'Unsaved tile changes': 'Несохранённые изменения тайла',
    'Save changes to tile {tile} in project {project} before continuing?': 'Сохранить изменения тайла {tile} в проекте «{project}», прежде чем продолжить?',
    'Wait for the tile operation to finish before continuing.': 'Дождитесь завершения операции с тайлом.',
    'Apply or cancel the preview before saving.': 'Перед сохранением примените изменения из предпросмотра или отмените их.',
    'This editor no longer owns the project. Reopen the tile.': 'Сеанс редактора завершён. Заново откройте тайл.',
    'The tile save could not be confirmed. Check the active version before trying again.': 'Не удалось подтвердить сохранение тайла. Перед повторной попыткой проверьте активную версию.',
    'The project could not be reloaded. Reopen it before making changes.': 'Не удалось перечитать проект. Заново откройте его перед внесением изменений.',
    'The project was saved, but the search index could not be updated.': 'Проект сохранён. Обновить поисковый индекс не удалось.',
    'The project catalog changed or cannot be verified. Reopen the project before retrying.': 'Каталог проекта изменился или недоступен для проверки. Заново откройте проект и повторите попытку.',
    'Unsaved annotations': 'Несохранённая разметка',
    'Save changes to annotations in project {project} before continuing?': 'Сохранить изменения разметки в проекте «{project}», прежде чем продолжить?',
}, hebrew={
    'Choose a new export name. Existing files cannot be replaced.': 'בחרו שם קובץ חדש לייצוא. אי אפשר להחליף קובץ קיים.',
    'Choose an export folder outside protected project data.': 'בחרו תיקיית ייצוא מחוץ לנתוני הפרויקט המוגנים.',
    'This dataset is read-only. Import a private copy into this project before editing.': 'המערך זמין לקריאה בלבד. לפני העריכה ייבאו עותק נפרד לפרויקט הזה.',
    'The destination changed. Choose a new export path.': 'יעד השמירה השתנה. בחרו נתיב חדש לייצוא.',
    'The project changed or cannot be verified. Reopen it before saving.': 'הפרויקט השתנה או שהאימות נכשל. פתחו מחדש את הפרויקט לפני השמירה.',
    'Another operation is saving this project. Try again.': 'פעולה אחרת שומרת את הפרויקט כרגע. נסו שוב.',
    'Retry reading drafts': 'קריאה חוזרת של הטיוטות',
    'Continue from this version…': 'המשך מהגרסה הזאת…',
    'Could not verify {version}. Retry reading the drafts.': 'לא ניתן לאמת את {version}. נסו לקרוא שוב את הטיוטות.',
    'Viewing {version} only. Saving and export are blocked.': 'הגרסה {version} פתוחה לצפייה בלבד. השמירה והייצוא חסומים.',
    'Continue from {version}? Saving will create a new draft. Existing versions will be kept.': 'להמשיך מהגרסה {version}? השמירה תיצור טיוטה חדשה. הגרסאות הקיימות יישמרו.',
    'The saved drafts changed. Reopen the region before continuing.': 'הטיוטות השמורות השתנו. כדי להמשיך פתחו מחדש את האזור.',
    'Conflicting annotation histories. Open a saved version to review it.': 'יש סתירה בין היסטוריות הסימון. פתחו גרסה שמורה לבדיקה.',
    'Save changes': 'שמירת השינויים',
    'Discard changes': 'ויתור על השינויים',
    'Cancel transition': 'ביטול המעבר',
    'Unsaved tile changes': 'שינויים באריח שטרם נשמרו',
    'Save changes to tile {tile} in project {project} before continuing?': 'לשמור את השינויים באריח {tile} בפרויקט {project} לפני ההמשך?',
    'Wait for the tile operation to finish before continuing.': 'המתינו עד לסיום הפעולה באריח.',
    'Apply or cancel the preview before saving.': 'לפני השמירה החילו את שינויי התצוגה המקדימה או בטלו אותם.',
    'This editor no longer owns the project. Reopen the tile.': 'ההפעלה של העורך הסתיימה. פתחו מחדש את האריח.',
    'The tile save could not be confirmed. Check the active version before trying again.': 'לא ניתן לאמת את שמירת האריח. בדקו את הגרסה הפעילה לפני ניסיון נוסף.',
    'The project could not be reloaded. Reopen it before making changes.': 'לא ניתן לטעון שוב את הפרויקט. פתחו אותו מחדש לפני עריכה.',
    'The project was saved, but the search index could not be updated.': 'הפרויקט נשמר. עדכון אינדקס החיפוש נכשל.',
    'The project catalog changed or cannot be verified. Reopen the project before retrying.': 'קטלוג הפרויקט השתנה או שאי אפשר לאמת אותו. פתחו מחדש את הפרויקט ונסו שוב.',
    'Unsaved annotations': 'סימונים שטרם נשמרו',
    'Save changes to annotations in project {project} before continuing?': 'לשמור את שינויי הסימון בפרויקט {project} לפני ההמשך?',
})

register_translations({
    'The tile version is already active. Choose Save changes to finish recording it in the project history.': 'Версия тайла уже активна. Нажмите «Сохранить изменения», чтобы завершить запись в историю проекта.',
    'Finish or cancel the current contour before saving.': 'Перед сохранением завершите или отмените текущий контур.',
    'Wait for the annotation operation to finish before continuing.': 'Дождитесь завершения операции с разметкой.',
}, hebrew={
    'The tile version is already active. Choose Save changes to finish recording it in the project history.': 'גרסת האריח כבר פעילה. בחרו ״שמירת השינויים״ כדי להשלים את הרישום בהיסטוריית הפרויקט.',
    'Finish or cancel the current contour before saving.': 'לפני השמירה השלימו את קו המתאר הנוכחי או בטלו אותו.',
    'Wait for the annotation operation to finish before continuing.': 'המתינו לסיום פעולת הסימון לפני שתמשיכו.',
})

register_translations({
    'Draft already saved. Press Ctrl+S to finish the history entry. {reason}':
        'Черновик уже сохранён. Нажмите Ctrl+S, чтобы завершить запись в историю. {reason}',
}, hebrew={
    'Draft already saved. Press Ctrl+S to finish the history entry. {reason}':
        'הטיוטה כבר נשמרה. לחצו על Ctrl+S כדי להשלים את הרישום בהיסטוריה. {reason}',
})
