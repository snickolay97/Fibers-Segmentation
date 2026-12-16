"""How to choose a command, a source and a plane without changing a batch."""

HINT = (
    'Press Ctrl+Shift+P to find an image tool in English, Russian or Hebrew. Select a row to see its requirements.',
    'Нажмите Ctrl+Shift+P для поиска инструмента на русском, английском или иврите. Выберите строку, чтобы узнать условия запуска.',
    'לחצו Ctrl+Shift+P לחיפוש כלי בעברית, באנגלית או ברוסית. בחרו שורה כדי לראות מה נחוץ להפעלה.',
)

_SECTIONS = (
    (('Find a tool', 'Найти инструмент', 'חיפוש כלי'), (
        'Open SoLoImage or press Ctrl+Shift+P in the main window. Search by name or synonym in any of the three languages. For example, type Otsu or порог for layers. Select a row and press Enter or Open tool. The note below the table explains any missing input. Help opens the selected guide. Finish or cancel a running task before opening another tool.',
        'Откройте SoLoImage или нажмите Ctrl+Shift+P в главном окне. Введите название или синоним на одном из трёх языков. Например, Otsu или «порог» найдёт слои. Выберите строку и нажмите Enter или «Открыть инструмент». Под таблицей указано, чего не хватает для запуска. Кнопка «Справка» открывает инструкцию для выбранной команды. Дождитесь завершения текущей задачи или отмените её.',
        'פתחו את SoLoImage או לחצו Ctrl+Shift+P בחלון הראשי. חפשו שם או מילה נרדפת בכל אחת משלוש השפות. לדוגמה, הקלידו Otsu או סף כדי למצוא שכבות. בחרו שורה ולחצו Enter או פתיחת כלי. מתחת לטבלה מופיעים התנאים החסרים. עזרה פותחת את מדריך הכלי. סיימו את הפעולה הנוכחית או בטלו אותה לפני פתיחת כלי אחר.',
    )),
    (('Choose the input', 'Выбрать входные данные', 'בחירת הקלט'), (
        'Pick a project image and a zero-based channel and plane. For example, channel 1 is the second channel. This local choice leaves Preparation and the checked batch unchanged. Source layers use the factory preparation settings for comparison. Use Preparation → Layers… to compare with your current settings. Open TIFF from disk lets you inspect an external stack without adding it to a project.',
        'Выберите снимок проекта, канал и плоскость с нуля. Канал 1 соответствует второму каналу. Этот выбор действует в SoLoImage и сохраняет настройки «Подготовки» и флажки пакета. В «Слоях снимка» сравнение идёт с заводской подготовкой. Для сравнения с текущими настройками выберите «Подготовка → Слои…». Команда «Открыть TIFF с диска» позволяет посмотреть внешний стек без добавления в проект.',
        'בחרו תמונת פרויקט, ערוץ ומישור במספור מאפס. לדוגמה, ערוץ 1 הוא הערוץ השני. הבחירה מקומית ומשאירה את פרמטרי ההכנה ואת הסימון באצווה ללא שינוי. שכבות המקור משוות להגדרות ברירת המחדל. להשוואה להגדרות הנוכחיות בחרו הכנה ← שכבות… . ניתן לפתוח TIFF מהדיסק ולבדוק ערימה חיצונית ללא הוספתה לפרויקט.',
    )),
    (('Use a measured mask', 'Работать с измеренной маской', 'שימוש במסכה מדודה'), (
        'Tile layers use the active tile in Objects. In Objects → Masks → Automatic select measured objects, then open Features for measurements, regions or a single fiber. Use Results → Measurements to review the recorded versions. A draft from Layers is a separate export. It leaves measured masks, training classes and the protective mask intact.',
        '«Слои тайла» используют активный тайл из «Объектов». В «Объекты → Маски → Автоматический» выделите измеренные объекты и перейдите в «Признаки» для работы с измерениями, областями или одиночным волокном. Сохранённые версии доступны в «Результаты → Измерения». Черновик из «Слоёв» выгружается отдельно. Измеренные маски, классы обучения и защитная маска остаются прежними.',
        'שכבות האריח משתמשות באריח הפעיל בעצמים. בעצמים ← מסכות ← אוטומטי בחרו עצמים מדודים ועברו למאפיינים למדידות, לאזורים או לסיב יחיד. הגרסאות השמורות נמצאות בתוצאות ← מדידות. טיוטה משכבות מיוצאת בנפרד. המסכות המדודות, מחלקות האימון ומסכת ההגנה נשמרות ללא שינוי.',
    )),
    (('Browse the command list', 'Прокрутить список команд', 'גלילה ברשימת הפקודות'), (
        'Scroll over the list with the wheel or drag the vertical scroll bar. The arrow keys ↑ and ↓ move one row, and Page Up or Page Down moves a page. These keys also work while typing a search. To jump to the first or last command, press Home or End in the table, or Ctrl+Home or Ctrl+End in the search field. Press Enter to open the selected command.',
        'Прокручивайте список колёсиком мыши или перетаскивайте вертикальный ползунок. Стрелки ↑ и ↓ перемещают выделение на строку, Page Up и Page Down листают по странице. Эти клавиши работают и в поле поиска. Для перехода к первой или последней команде нажмите Home или End в таблице, Ctrl+Home или Ctrl+End в поле поиска. Enter открывает выбранную команду.',
        'גללו מעל הרשימה בגלגלת העכבר או גררו את פס הגלילה האנכי. החצים ↑ ו־↓ מעבירים את הבחירה בשורה אחת ו־Page Up או Page Down מדפדפים בעמוד. מקשים אלה פועלים גם בשדה החיפוש. כדי לעבור לפקודה הראשונה או האחרונה השתמשו ב־Home או End בטבלה, או ב־Ctrl+Home או Ctrl+End בשדה החיפוש. לחצו Enter לפתיחת הפקודה שנבחרה.',
    )),
    (('Adjust column widths', 'Изменить ширину столбцов', 'שינוי רוחב העמודות'), (
        'Drag the divider next to Command or Workspace in the header. Double-click the divider to fit the visible results. Hover over a clipped entry to read its text. A refresh or a language switch preserves manual widths and the scroll position in this window.',
        'Перетащите границу заголовка «Команда» или «Раздел». Двойной щелчок по границе подбирает ширину по найденным строкам. Чтобы прочитать обрезанный текст, наведите на него указатель. При обновлении и смене языка в этом окне сохраняются заданная ширина и позиция прокрутки.',
        'גררו את הגבול של כותרת העמודה פקודה או סביבת עבודה. לחיצה כפולה על הגבול מתאימה את הרוחב לתוצאות המוצגות. העבירו את הסמן מעל טקסט שנחתך כדי לקרוא אותו במלואו. רוחב שנקבע ידנית ומיקום הגלילה בחלון זה נשמרים ברענון ובהחלפת שפה.',
    )),
)


def install(topics, guided, related, translate):
    key = 'soloimage'
    topics[key] = dict(title=translate('SoLoImage and command search', 'SoLoImage и поиск команд',
                                       'SoLoImage וחיפוש פקודות'), paragraphs=(), parameters=())
    guided[key] = tuple((translate(*heading), translate(*body)) for heading, body in _SECTIONS)
    related[key] = ('classic_layers', 'recipes', 'stack_viewer', 'roi_manager', 'mask_measurements', 'fiber_analysis')
    for target in (*related[key], 'shortcuts', 'preparation', 'object_workspace'):
        related[target] = tuple(dict.fromkeys((*related.get(target, ()), key)))
    topics['shortcuts']['paragraphs'] += (translate(*HINT),)
    topics['preparation']['paragraphs'] += (guided[key][1][1],)
    topics['object_workspace']['paragraphs'] += (guided[key][2][1],)
