"""Project-local mask library, synthetic scenes and explicit training supervision."""
from src.default_settings import SYNTHETIC_DEFAULTS as D

HINT = (
    'Save isolated reviewed fibers in the project library. Compose synthetic tiles on a copy and use them only for training.',
    'Сохраните проверенные отдельные волокна в библиотеку проекта. Соберите синтетические тайлы на копии для обучения.',
    'שמרו סיבים מבודדים ומאושרים בספריית הפרויקט. הרכיבו אריחים סינתטיים על עותק לאימון בלבד.',
)

_SECTIONS = (
    (('Collect fibers', 'Соберите библиотеку', 'איסוף סיבים'), (
        'In Objects → Masks → Manual or SAM, select Fiber and confirm the mask and class. Under More editing options, save one fiber or check several. Save on confirmation is off by default and applies in the current editor. Include only connected, isolated objects clear of edges, Ignore and other objects. A rejected selection must be corrected before saving. Archive hides a donor. Saving the same revision restores it.',
        'В разделе «Объекты → Маски → Ручной» или SAM выберите класс «Волокно» и подтвердите маску и класс. В «Дополнительных действиях» добавьте одно волокно либо отметьте несколько. Автосохранение при подтверждении действует в текущем редакторе и изначально выключено. Нужен один связный объект без касания края, исключений и соседей. При отказе исправьте весь выбор. Архив скрывает образец. Вернуть его можно повторным сохранением той же версии.',
        'בעצמים ← מסכות ← ידני או SAM בחרו סיב ואשרו את המסכה והמחלקה. בפעולות הנוספות שמרו סיב אחד או סמנו כמה. שמירה בעת אישור כבויה כברירת מחדל ותקפה בעורך הנוכחי. נדרש עצם רציף ומבודד שאינו נוגע בקצה, בפיקסלים מוחרגים או בשכנים. במקרה של דחייה תקנו את הבחירה. הארכיון מסתיר דגימה ושמירת אותה גרסה מחזירה אותה.',
    )),
    (('Choose a background', 'Выберите фон', 'בחירת רקע'), (
        'Open Synthetic tiles from Models → SAM masks or from Dataset in the editor. Use noise or reopen the current region as a copy. Lift only fibers you intend to move. Clear the selection to leave all original pixels in place. Check the restored background for residual signal. Remaining masks and excluded pixels are protected. Use matching pixel variants, bit depths, channels and scales. A missing scale gives pixel units only.',
        'Откройте «Синтетические тайлы» в разделе «Модели → Маски с SAM» или на вкладке «Датасет» редактора. Создайте фон с шумом или откройте копию текущей области. Выберите волокна для перемещения. Если снять все отметки, исходное изображение останется под новыми слоями. Осмотрите восстановленный фон на следы волокон. Оставленные маски и исключённые пиксели защищены. Совмещайте одинаковые варианты пикселей, разрядность, канал и масштаб. Без калибровки доступны только пиксели.',
        'פתחו אריחים סינתטיים ממודלים ← מסכות SAM או מלשונית מערך הנתונים בעורך. בחרו רעש או עותק של האזור הנוכחי. סמנו סיבים להזזה. ביטול כל הסימונים משאיר את התמונה המקורית מתחת לשכבות. בדקו אם נשאר אות ברקע המשוחזר. המסכות שנותרו והפיקסלים המוחרגים מוגנים. נדרשת התאמה בגרסת פיקסלים, עומק, ערוץ וכיול. ללא כיול היחידות הן פיקסלים.',
    )),
    (('Rotate and cross', 'Поверните и пересеките', 'סיבוב והצלבה'), (
        'Add two fibers, select both layers and drag them. Positive angles turn counterclockwise. Random rotation draws an angle per unlocked layer. For a crossing, try 50% on each axis and 60°. Check the measured angle. The local tangent depends on the selected point. Lock the anchor to keep it fixed. Ctrl+Z undoes, Ctrl+Y redoes. Move inward if clipping or loss of connectivity blocks rendering.',
        'Добавьте два волокна, выделите оба слоя и перетащите их. Положительный угол задаёт поворот против часовой стрелки. Случайный поворот выбирает угол для каждого незакреплённого слоя. Для пересечения задайте по 50% вдоль обеих осей и 60°. Проверьте измеренный угол. Направление касательной зависит от точки. Закрепите опорный слой. Ctrl+Z отменяет действие, Ctrl+Y повторяет. Если форма обрезается, сдвиньте её внутрь. При потере связности измените угол.',
        'הוסיפו שני סיבים, סמנו את שתי השכבות וגררו אותן. זווית חיובית מסובבת נגד כיוון השעון. סיבוב אקראי בוחר זווית נפרדת לכל שכבה שאינה נעולה. נסו הצטלבות של 60° במיקום 50% לאורך כל ציר. בדקו את הזווית הנמדדת. כיוון המשיק תלוי בנקודה. נעלו את שכבת העוגן. Ctrl+Z לביטול ו־Ctrl+Y לביצוע חוזר. אם הצורה נחתכת הזיזו אותה פנימה. אם הרציפות נפגעה שנו את הזווית.',
    )),
    (('Signal and masks', 'Сигнал и маски', 'אות ומסכות'), (
        'Choose addition with saturation, maximum for bright fibers, opaque replacement or translucent layers (1–100%). Gain is 0.1–3. Compare with real crossings. Full masks can share pixels. Visible masks use layer priority even for additive signal. Overlaps count layers per pixel. These simulations do not enter measurements.',
        'Выберите сложение с насыщением, максимум для светлых волокон, непрозрачные или полупрозрачные слои (1–100%). Усиление от 0,1 до 3. Сравните с реальными пересечениями. Полные маски могут иметь общие пиксели. Видимые маски распределяют их по порядку слоёв даже при сложении. Карта перекрытий считает слои в каждом пикселе. Синтетика хранится отдельно от измерений.',
        'בחרו חיבור ברוויה, מקסימום לסיבים בהירים, שכבות אטומות או שקיפות חלקית (1–100%). ההגבר בין 0.1 ל־3. השוו להצטלבויות אמיתיות. מסכות מלאות יכולות לחלוק פיקסלים. במסכות נראות הסדר קובע גם בחיבור אותות. מפת החפיפה סופרת שכבות בכל פיקסל. הנתונים הסינתטיים נשמרים בנפרד ממדידות.',
    )),
    (('Batch and replay', 'Серия и повторное открытие', 'סדרה ופתיחה מחדש'), (
        'One tile saves the preview. A batch randomizes positions and angles of unlocked fibers. Varying the count samples with replacement plus fixed layers. Set gain variation up to 50%. Crossing probability controls attempts, incidental contacts are possible. Cancel discards the incomplete batch. To edit a saved tile, open its recipe.json under synthetic/Generation_001/Tile_001. Changes create a new version.',
        'Один тайл сохраняет сцену предпросмотра. Серия меняет положения и углы незакреплённых волокон. При переменном количестве выбор идёт с повторами, закреплённые слои добавляются сверх этого числа. Разброс усиления до 50%. Вероятность задаёт частоту принудительных пересечений, возможны и случайные. Отмена удаляет незавершённую серию. Для правки откройте recipe.json из synthetic/Generation_001/Tile_001. Сохранение создаст новую версию.',
        'אריח אחד שומר את התצוגה. סדרה משנה מיקומים וזוויות של סיבים שאינם נעולים. כשמספר הסיבים משתנה הדגימה עם החזרה, בתוספת השכבות הקבועות. שינוי ההגבר עד 50%. ההסתברות שולטת בהצלבות מתוכננות וייתכנו גם מגעים אקראיים. ביטול משליך את הסדרה החלקית. לעריכה פתחו את recipe.json מתוך synthetic/Generation_001/Tile_001. השמירה יוצרת גרסה חדשה.',
    )),
    (('Training only', 'Только для обучения', 'לאימון בלבד'), (
        'Assign experiment groups first. Select a generation in Training and validation before creating a new snapshot. Off by default. Every donor and real background must belong to the frozen training split. Check the accepted count. Entire tiles may be skipped for the 20% or 50% cap, unknown sources, missing signal or ambiguous prompts. Validation and final test remain independent. Keep the whole project folder for replay.',
        'Сначала назначьте группы экспериментов. В «Обучении и проверке» выберите серию до создания нового снимка. По умолчанию синтетика отключена. Все доноры и реальный фон должны принадлежать обучающей части. Проверьте число принятых примеров. Целые тайлы могут пропускаться из-за лимита 20% или 50%, неизвестного источника, отсутствия сигнала или неоднозначных подсказок. Валидация и итоговый тест остаются независимыми. Для воспроизведения сохраняйте папку проекта целиком.',
        'תחילה שייכו קבוצות ניסוי. באימון ואימות בחרו סדרה לפני יצירת תמונת מצב חדשה. האפשרות כבויה כברירת מחדל. מקור כל סיב וכל רקע אמיתי חייב להשתייך לקבוצת האימון. בדקו את מספר הדוגמאות שהתקבלו. אריח שלם עלול להידחות בגלל מגבלת 20% או 50%, מקור לא ידוע, אות חסר או נקודות עמומות. האימות והמבחן הסופי נשארים עצמאיים. שמרו את תיקיית הפרויקט המלאה לשחזור.',
    )),
)


def install(topics, guided, related, translate):
    key = 'synthetic_data'
    size = f"{D['width']} × {D['height']} px ({D['min_side']}–{D['max_side']} px)"
    batch = f"1–{D['max_count']}"
    tolerance = f"±{D['angle_tolerance_deg']:g}°"
    limits = translate(
        f"Default size {size}. Choose {batch} tiles, seed {D['seed']} by default. A targeted batch allows "
        f"{D['placement_attempts']} placement attempts per tile, angle tolerance {tolerance}.",
        f"Исходный размер {size}. В серии {batch} тайлов, начальное значение seed {D['seed']}. "
        f"При заданном пересечении доступно до {D['placement_attempts']} попыток на тайл с допуском {tolerance}.",
        f"גודל התחלתי {size}. בחרו {batch} אריחים. ערך seed התחלתי {D['seed']}. "
        f"בהצלבה מוגדרת יש עד {D['placement_attempts']} ניסיונות לכל אריח עם סטייה של {tolerance}.")
    safety = translate(
        'Keep mask_library and synthetic inside the project. Ordinary exports cannot overwrite these folders. '
        'A marked synthetic TIFF cannot be imported as an experimental image, even if renamed.',
        'Храните mask_library и synthetic внутри проекта. При обычном экспорте эти папки защищены от перезаписи. '
        'TIFF с меткой синтетики нельзя импортировать как экспериментальный снимок даже после переименования.',
        'שמרו את mask_library ואת synthetic בפרויקט. התיקיות מוגנות מפני כתיבה בייצוא רגיל. '
        'אי אפשר לייבא TIFF עם סימון סינתטי כתמונה מניסוי גם אחרי שינוי שם הקובץ.')
    topics[key] = dict(title=translate('Synthetic tiles and mask library', 'Синтетические тайлы и библиотека масок',
                                       'אריחים סינתטיים וספריית מסכות'),
                       paragraphs=(translate(*HINT), limits, safety), parameters=())
    guided[key] = tuple((translate(*title),translate(*body)) for title,body in _SECTIONS)
    related[key] = ('training_annotations','segmentation_feedback_training','models_workspace')
    for target in related[key]:
        related[target] = (*related.get(target,()),key)
