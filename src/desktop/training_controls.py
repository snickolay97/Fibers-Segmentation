"""Action captions, contextual help and layout helpers for the annotation editor."""
from .help import attach_help
from . import segmentation_ui_text as segmentation_ui_text  # Register segmentation controls.
from .i18n import get_language, register_translations, tr
from .image_controls import tool_icon
from .qt import QtCore, QtWidgets


_MICROSCOPY_TEXT = {
    'Check the mask and save the draft (Ctrl+S).': (
        'Проверьте маску и сохраните черновик (Ctrl+S).',
        'בדקו את המסכה ושמרו את הטיוטה (Ctrl+S).'),
    'Review each SAM proposal before adding it to the draft.': (
        'Проверьте каждое предложение SAM перед добавлением в черновик.',
        'בדקו כל הצעה של SAM לפני הוספתה לטיוטה.'),
    'Choose a saved draft for an active tile in this dataset.': (
        'Выберите черновик активного тайла из этого набора.',
        'בחרו טיוטה שמורה של אריח פעיל במערך זה.'),
    '2D Microscopy': ('2D-микроскопия', 'מיקרוסקופיה דו־ממדית'),
    'Cell or nucleus': ('Клетка или ядро', 'תא או גרעין'),
    'Nucleus': ('Ядро', 'גרעין'),
    'Cell': ('Клетка', 'תא'),
    'Percentile contrast for display and SAM': ('Процентильный контраст для просмотра и SAM',
                                                'ניגודיות לפי אחוזונים לתצוגה ול־SAM'),
    'Stretch the selected channel between the 1st and 99.8th percentiles. Original intensities stay available for measurements.': (
        'Растянуть контраст выбранного канала между 1-м и 99,8-м процентилями. Измерения используют исходную яркость.',
        'מתיחת ניגודיות הערוץ הנבחר בין האחוזון ה־1 לאחוזון ה־99.8. המדידות משתמשות בעוצמות המקור.'),
    'Open a source image region to annotate cells or nuclei.': (
        'Откройте область исходного снимка для разметки клеток или ядер.',
        'פתחו אזור בתמונת המקור כדי לתייג תאים או גרעינים.'),
    'Apply the selected image region before importing, running SAM, or exporting.': (
        'Откройте выбранную область снимка перед импортом, запуском SAM или экспортом.',
        'פתחו את אזור התמונה שנבחר לפני ייבוא, הפעלת SAM או ייצוא.'),
    'Open an annotation saved from a source image.': (
        'Откройте разметку, сохранённую для исходного снимка.', 'פתחו תיוג שנשמר עבור תמונת מקור.'),
    'Open this draft in the editor mode that saved it.': (
        'Откройте черновик в том режиме редактора, в котором он был сохранён.',
        'פתחו את הטיוטה במצב העורך שבו נשמרה.'),
    'Finish or cancel SAM before importing or exporting microscopy masks.': (
        'Завершите или отмените SAM перед импортом или экспортом масок.',
        'סיימו או בטלו את פעולת SAM לפני ייבוא או ייצוא המסכות.'),
    'Finish or cancel the current mask edit first.': (
        'Сначала завершите или отмените текущую правку маски.', 'סיימו או בטלו תחילה את עריכת המסכה הנוכחית.'),
    'Imported {count} draft masks. Use Confirm mask after inspecting each mask.': (
        'Импортировано масок в черновик: {count}. После проверки каждой маски нажмите «Подтвердить маску».',
        'יובאו {count} מסכות טיוטה. לאחר בדיקת כל מסכה לחצו על אישור מסכה.'),
    'Accepted {count} AIS proposals as draft masks.': ('Принято предложений AIS в черновик: {count}.',
                                                      'התקבלו {count} הצעות AIS כמסכות טיוטה.'),
    'Exclude uncertain shape': ('Исключить неоднозначную форму', 'החרגת צורה לא ודאית'),
    'Keep an uncertain object in the draft and exclude its mask from measurements.': (
        'Сохранить неоднозначный объект в черновике и исключить его маску из измерений.',
        'השארת עצם לא ודאי בטיוטה והחרגת המסכה שלו מהמדידות.'),
    'Clear the uncertain-shape exclusion before confirming this mask.': (
        'Снимите отметку об исключении неоднозначной формы перед подтверждением маски.',
        'בטלו את החרגת הצורה הלא ודאית לפני אישור המסכה.'),
    'Exported {count} confirmed microscopy objects to {path}.': (
        'Экспортировано проверенных объектов: {count}. Папка: {path}.',
        'יוצאו {count} עצמים מאושרים אל {path}.'),
    'This mask shares pixels with another confirmed object. Adjust the boundary and confirm again.': (
        'У этой маски есть общие пиксели с другим подтверждённым объектом. Исправьте границу и подтвердите форму снова.',
        'למסכה הזו יש פיקסלים משותפים עם עצם מאושר אחר. התאימו את הגבול ואשרו מחדש.'),
}
register_translations({key: values[0] for key, values in _MICROSCOPY_TEXT.items()},
                      hebrew={key: values[1] for key, values in _MICROSCOPY_TEXT.items()})


# Caption, icon, Help article and the action-specific hover / What's This text.
_ACTIONS = [
    (('Save fiber to library', 'Добавить волокно в библиотеку', 'שמירת הסיב בספרייה'), 'save', 'synthetic_data',
     ('Copy the selected confirmed, isolated fiber and its native pixels.',
      'Скопировать выбранное проверенное одиночное волокно с исходными пикселями.',
      'העתקת סיב בודד ומאושר עם פיקסלי המקור.')),
    (('Save multiple fibers…', 'Добавить несколько волокон…', 'שמירת כמה סיבים…'), 'save', 'synthetic_data',
     ('Choose reviewed fibers from the current region for the library.',
      'Выберите проверенные волокна из текущей области для библиотеки.',
      'בחרו סיבים מאושרים באזור הנוכחי עבור הספרייה.')),
    (('Synthetic tiles…', 'Синтетические тайлы…', 'אריחים סינתטיים…'), 'new', 'synthetic_data',
     ('Browse the mask library or build a synthetic copy of the current region.',
      'Открыть библиотеку масок или создать синтетическую копию текущей области.',
      'עיון בספריית המסכות או יצירת עותק סינתטי של האזור הנוכחי.')),
    (('Save selected mask on both tiles', 'Сохранить выбранную маску на обоих тайлах', 'שמירת המסכה שנבחרה בשני האריחים'),
     'save', 'training_annotations',
     ('Copy the selected object with its class and review status. Drafts stay drafts.',
      'Скопировать выбранный объект с классом и статусом проверки. Черновик останется черновиком.',
      'העתקת העצם שנבחר עם המחלקה ומצב הבדיקה. טיוטה נשארת טיוטה.')),
    (('Apply region', 'Открыть область', 'פתיחת אזור'), 'fit', 'training_annotations',
     ('Open the specified X/Y and size in native pixels. Opening the same region keeps your work.',
      'Открыть область по X/Y, ширине и высоте в исходных пикселях. Повторное открытие той же области сохраняет разметку.',
      'פתיחת האזור לפי X/Y ומידות בפיקסלי המקור. פתיחה חוזרת של אותו אזור שומרת את העבודה.')),
    (('Previous region', 'Предыдущая область', 'האזור הקודם'), 'back', 'training_annotations',
     ('Return to the last region and restore its saved draft.', 'Вернуться к предыдущей области и открыть её сохранённый черновик.', 'חזרה לאזור הקודם וטעינת הטיוטה השמורה שלו.')),
    (('New object', 'Новый объект', 'עצם חדש'), 'new', 'training_annotations',
     ('Start a separate object and paint its mask with the brush.', 'Создать отдельный объект и нарисовать его маску кистью.', 'יצירת עצם נפרד וציור המסכה שלו במברשת.')),
    (('Draw contour', 'Нарисовать контур', 'ציור קו מתאר'), 'contour', 'training_annotations',
     ('Click along the outline. Press Enter or double-click to close it.', 'Отмечайте вершины контура. Enter или двойной щелчок замыкают его.', 'לחצו לאורך המתאר. לחצו Enter או לחיצה כפולה לסגירה.')),
    (('Use contour', 'Применить контур', 'החלת המתאר'), 'apply', 'training_annotations',
     ('Fill the closed contour to create an object mask.', 'Заполнить замкнутый контур и создать маску объекта.', 'מילוי המתאר הסגור ליצירת מסכה לעצם.')),
    (('Undo', 'Отменить', 'ביטול'), 'undo', 'training_annotations',
     ('Reverse the last mask or annotation edit (Ctrl+Z).', 'Отменить последнюю правку маски или разметки (Ctrl+Z).', 'ביטול העריכה האחרונה במסכה או בתיוג (Ctrl+Z).')),
    (('Redo', 'Повторить', 'ביצוע חוזר'), 'redo', 'training_annotations',
     ('Reapply the edit you just undid (Ctrl+Shift+Z).', 'Вернуть отменённую правку (Ctrl+Shift+Z).', 'ביצוע מחדש של העריכה שבוטלה (Ctrl+Shift+Z).')),
    (('Rename', 'Переименовать', 'שינוי שם'), 'edit', 'training_annotations',
     ('Name the selected object. F2 and double-click also open the name field.', 'Изменить имя выбранного объекта. Поле имени также открывается по F2 или двойному щелчку.', 'שינוי שם העצם שנבחר. גם F2 או לחיצה כפולה פותחים את שדה השם.')),
    (('Delete object', 'Удалить объект', 'מחיקת עצם'), 'delete', 'training_annotations',
     ('Remove the selected object. Ctrl+Z restores its mask, class and review status.',
      'Удалить выбранный объект. Ctrl+Z восстанавливает его маску, класс и статус проверки.',
      'הסרת העצם שנבחר. Ctrl+Z משחזר את המסכה, המחלקה ומצב הבדיקה שלו.')),
    (('Confirm mask and class', 'Подтвердить маску и класс', 'אישור מסכה ומחלקה'), 'apply', 'training_annotations',
     ('Confirm the mask and its class for training and measurement.', 'Подтвердить маску и её класс для обучения и измерений.', 'אישור המסכה והמחלקה שלה לאימון ולמדידה.')),
    (('Save draft', 'Сохранить черновик', 'שמירת טיוטה'), 'save', 'training_annotations',
     ('Save a new version of this region with objects and pending proposals (Ctrl+S).', 'Сохранить новую версию области с объектами и предложениями модели (Ctrl+S).', 'שמירת גרסה של האזור עם העצמים וההצעות הממתינות (Ctrl+S).')),
    (('Open saved version…', 'Открыть версию…', 'פתיחת גרסה שמורה…'), 'open', 'training_annotations',
     ('Choose a saved annotation.json to reopen an earlier version.', 'Выбрать сохранённый annotation.json и открыть прежнюю версию.', 'בחרו קובץ annotation.json שמור כדי לפתוח גרסה קודמת.')),
    (('Import instance mask TIFF…', 'Импорт масок экземпляров из TIFF…', 'ייבוא מסכות עצמים מ־TIFF…'),
     'open', 'microscopy_2d',
     ('Load a label TIFF into an empty region. Zero is background and each positive ID becomes a draft mask.',
      'Загрузить карту TIFF в пустую область. Ноль означает фон, каждый положительный ID становится черновиком маски.',
      'טעינת מפת תוויות TIFF לאזור ריק. אפס מסמן רקע וכל מזהה חיובי הופך למסכת טיוטה.')),
    (('Export microscopy measurements…', 'Экспорт измерений микроскопии…', 'ייצוא מדידות מיקרוסקופיה…'),
     'export', 'microscopy_2d',
     ('Export confirmed shapes and measurements from the source image region.',
      'Экспортировать проверенные формы и измерения по области исходного снимка.',
      'ייצוא צורות מאושרות ומדידות מאזור בתמונת המקור.')),
    (('Accept AIS proposals as drafts', 'Принять предложения AIS в черновик', 'קבלת הצעות AIS כטיוטות'),
     'apply', 'microscopy_2d',
     ('Accept all non-overlapping AIS proposals as a single edit. Review their shapes before exporting.',
      'Принять все неперекрывающиеся предложения AIS одной правкой. Проверьте формы перед экспортом.',
      'קבלת כל הצעות AIS שאינן חופפות בעריכה אחת. בדקו את הצורות לפני הייצוא.')),
    (('Export this region…', 'Экспорт этой области…', 'ייצוא האזור…'), 'export', 'training_annotations',
     ('Write the reviewed objects of the current region in the native SoLoData format.', 'Выгрузить проверенные объекты текущей области в формате SoLoData.', 'ייצוא העצמים המאושרים באזור הנוכחי בפורמט SoLoData.')),
    (('Export dataset…', 'Экспорт датасета…', 'ייצוא מערך נתונים…'), 'export', 'training_annotations',
     ('Export reviewed project regions for U-Net, instance masks, object classification and Mask R-CNN.', 'Выгрузить проверенные области проекта для U-Net, разделения экземпляров, классификации объектов и Mask R-CNN.', 'ייצוא האזורים המאושרים בפרויקט עבור U-Net, הפרדת עצמים, סיווג ו־Mask R-CNN.')),
    (('Export annotation effort CSV…', 'Экспорт действий разметки в CSV…', 'ייצוא פעולות תיוג ל‑CSV…'),
     'export', 'training_annotations',
     ('Export recorded annotation actions from the whole project.',
      'Выгрузить записанные действия разметки по всему проекту.',
      'ייצוא פעולות התיוג שנרשמו עבור הפרויקט כולו.')),
    (('Publish to measurements', 'Передать в измерения', 'העברה למדידות'), 'merge', 'training_annotations',
     ('Create a measurement version from the reviewed masks on this tile.', 'Создать версию измерений по проверенным маскам этого тайла.', 'יצירת גרסת מדידות מהמסכות המאושרות באריח הזה.')),
    (('Generate mask', 'Построить маску', 'יצירת מסכה'), 'run', 'local_sam',
     ('Run the selected model with the current points and box. The result appears in cyan.', 'Запустить выбранную модель по текущим точкам и рамке. Предложенная маска появится голубым.', 'הפעלת המודל שנבחר בעזרת הנקודות והמלבן הנוכחיים. המסכה המוצעת תופיע בתכלת.')),
    (('Cancel SAM', 'Отменить SAM', 'ביטול SAM'), 'close', 'local_sam',
     ('Stop inference and release the model from memory.', 'Остановить расчёт и освободить память модели.', 'עצירת החישוב ושחרור המודל מהזיכרון.')),
    (('Clear prompts', 'Очистить подсказки', 'ניקוי הנחיות'), 'delete', 'local_sam',
     ('Remove all input points and the box before starting another object.', 'Удалить все точки и рамку перед разметкой следующего объекта.', 'הסרת כל הנקודות והמלבן לפני תחילת עצם נוסף.')),
    (('Add to draft', 'Добавить в черновик', 'הוספה לטיוטה'), 'apply', 'sam_accept_as_object',
     ('Turn the selected cyan proposal into an editable draft object.', 'Создать редактируемый объект из выбранной голубой маски.', 'הפיכת ההצעה שנבחרה בצבע תכלת לטיוטה הניתנת לעריכה.')),
    (('Reject proposal', 'Отклонить предложение', 'דחיית הצעה'), 'close', 'local_sam',
     ('Discard the selected proposal and keep existing objects.', 'Убрать выбранную маску модели, сохранив размеченные объекты.', 'מחיקת ההצעה שנבחרה ושמירה על העצמים הקיימים.')),
    (('Use installed weights', 'Выбрать установленные веса', 'בחירת משקולות מותקנות'), 'open', 'local_sam',
     ('Find local weights matching the selected model profile.', 'Найти на компьютере веса выбранной модели.', 'איתור משקולות מקומיות שמתאימות למודל שנבחר.')),
    (('Use GPU environment', 'Использовать GPU-окружение', 'שימוש בסביבת GPU'), 'levels', 'local_sam',
     ('Select the installed CUDA worker for this model.', 'Выбрать установленное окружение CUDA для этой модели.', 'בחירת סביבת CUDA המותקנת עבור המודל הזה.')),
    (('Download official weights…', 'Загрузить официальные веса…', 'הורדת משקולות רשמיות…'), 'download', 'local_sam',
     ('Download and verify the official checkpoint for this profile.', 'Загрузить и проверить официальные веса выбранного профиля.', 'הורדה ואימות של המשקולות הרשמיות לפרופיל שנבחר.')),
    (('Download official decoder…', 'Загрузить декодер…', 'הורדת מפענח…'), 'download', 'local_sam',
     ('Download the μSAM instance decoder used by AIS.', 'Загрузить декодер экземпляров μSAM для режима AIS.', 'הורדת מפענח העצמים של μSAM עבור AIS.')),
]

_UI = [
    ('Save fibers on confirmation', 'В библиотеку при подтверждении', 'שמירת סיבים בעת אישור'),
    ('Mask library', 'Библиотека масок', 'ספריית מסכות'),
    ('Fibers available in the library from this selection: {count}',
     'В библиотеке доступно волокон из выбранных — {count}', 'סיבים זמינים בספרייה מתוך הבחירה — {count}'),
    ('Choose confirmed isolated fibers.', 'Выберите подтверждённые одиночные волокна.', 'בחרו סיבים בודדים שאושרו.'),
    ('Brush diameter in original image pixels. Use a smaller value near narrow edges.',
     'Диаметр кисти в пикселях исходного снимка. Уменьшите его для тонких деталей.',
     'קוטר המברשת בפיקסלים של תמונת המקור. הקטינו אותו לפרטים עדינים.'),
    ('More points sample the region more densely. Doubling the grid side gives four times as many points.',
     'Чем больше точек, тем плотнее поиск. Если увеличить число точек на стороне вдвое, их общее число вырастет вчетверо.',
     'ככל שיש יותר נקודות הדגימה צפופה יותר. הכפלת מספר הנקודות בצלע מגדילה פי ארבעה את מספר הנקודות הכולל.'),
    ('How many points to process at once. Reduce this if memory runs out. The grid stays the same.',
     'Сколько точек обрабатывать одновременно. Если не хватает памяти, уменьшите пакет. Сетка останется прежней.',
     'כמה נקודות לעבד בו־זמנית. הקטינו את האצווה אם הזיכרון נגמר. הרשת תישאר זהה.'),
    ('Interactive prompts mark one object. AMG and AIS search the region automatically when supported by the model.',
     'Интерактивные подсказки указывают один объект. AMG и AIS ищут объекты по всей области, если модель это поддерживает.',
     'הנחיות אינטראקטיביות מסמנות עצם אחד. AMG ו־AIS מחפשים עצמים בכל האזור אם המודל תומך בכך.'),
    ('CPU uses the processor. CUDA uses a compatible GPU and requires a GPU worker.',
     'CPU использует процессор. Для CUDA нужны совместимая видеокарта и GPU-окружение.',
     'CPU משתמש במעבד. ל־CUDA דרושים כרטיס גרפי תואם וסביבת GPU.'),
    ('Mask editor', 'Редактор масок', 'עורך המסכות'),
    ('Confirm mask', 'Подтвердить маску', 'אישור מסכה'),
    ('Measurement masks', 'Маски для измерений', 'מסכות למדידה'),
    ('Training dataset', 'Данные для обучения', 'נתוני אימון'),
    ('Temporary SAM proposal', 'Временное предложение SAM', 'הצעת SAM זמנית'),
    ('Review the cyan proposal before adding it to the draft.',
     'Проверьте голубую маску SAM перед добавлением в черновик.',
     'בדקו את הצעת SAM בצבע תכלת לפני הוספתה לטיוטה.'),
    ('Publish reviewed objects ({n})', 'Передать проверенные объекты ({n})', 'העברת עצמים מאושרים ({n})'),
    ('New objects', 'Новые объекты', 'עצמים חדשים'),
    ('Update measured objects?', 'Обновить измеренные объекты?', 'לעדכן עצמים מדודים?'),
    ('Measured IDs on the left will be replaced by the masks on the right. Changed masks receive new IDs.',
     'Слева указаны номера измеренных объектов, справа — маски, которые их заменят. При изменении формы объект получит новый номер.',
     'מזהי העצמים המדודים יוחלפו במסכות המפורטות. מסכה שצורתה השתנתה תקבל מזהה חדש.'),
    ('Ready for measurement: {ready} of {total}', 'Готово к измерениям: {ready} из {total}',
     'מוכנים למדידה: {ready} מתוך {total}'),
    ('Create a mask or add a SAM proposal to the draft.',
     'Создайте маску или добавьте предложение SAM в черновик.',
     'צרו מסכה או הוסיפו הצעת SAM לטיוטה.'),
    ('Select a class and click “Confirm mask and class”.',
     'Выберите класс и нажмите «Подтвердить маску и класс».',
     'בחרו מחלקה ולחצו על ״אישור מסכה ומחלקה״.'),
    ('Checking masks and existing measurements…', 'Проверка масок и текущих измерений…',
     'בדיקת המסכות והמדידות הקיימות…'),
    ('Help', 'Справка', 'עזרה'),
    ('Previous tile', 'Предыдущий тайл', 'האריח הקודם'),
    ('Next tile', 'Следующий тайл', 'האריח הבא'),
    ('Open the adjacent active tile in this dataset. The current draft is saved first.',
     'Открыть соседний активный тайл в этом наборе. Текущий черновик сначала сохраняется.',
     'פתיחת האריח הפעיל הסמוך במערך הזה. הטיוטה הנוכחית נשמרת תחילה.'),
    ('Annotated tile', 'Тайл с разметкой', 'אריח עם תיוג'),
    ('Tile without overlays', 'Тайл без наложений', 'אריח ללא שכבות תיוג'),
    ('Show tile without overlays', 'Показать тайл без наложений', 'הצגת האריח ללא שכבות סימון'),
    ('Right-click a positive or negative point to remove only that point.',
     'Щёлкните по положительной или отрицательной точке правой кнопкой, чтобы удалить только её.',
     'לחצו בלחצן הימני על נקודה חיובית או שלילית כדי להסיר רק אותה.'),
    ('Points: {count}/{limit} · Right-click a point to remove it.',
     'Точки: {count} из {limit}. Правый щелчок удаляет точку.',
     'נקודות: {count} מתוך {limit}. לחיצה ימנית על נקודה מסירה אותה.'),
    ('Points: {count} · Right-click a point to remove it.',
     'Точки: {count}. Правый щелчок удаляет точку.',
     'נקודות: {count}. לחיצה ימנית על נקודה מסירה אותה.'),
    ('Too many points for EfficientSAM. Right-click the extra points or switch models.',
     'Превышен лимит точек EfficientSAM. Удалите лишние правым щелчком или смените модель.',
     'מספר הנקודות חורג מהמגבלה של EfficientSAM. הסירו נקודות בלחיצה ימנית או החליפו מודל.'),
    ('Annotate', 'Разметка', 'תיוג'), ('Model', 'Модель', 'מודל'), ('Dataset', 'Датасет', 'מערך נתונים'),
    ('Tool', 'Инструмент', 'כלי'), ('Objects', 'Объекты', 'עצמים'), ('Object name', 'Имя объекта', 'שם העצם'),
    ('Region', 'Область', 'אזור'),
    ('Show pixel source, channel, plane and region coordinates.', 'Показать вариант пикселей, канал, плоскость и координаты области.', 'הצגת מקור הפיקסלים, הערוץ, המישור וקואורדינטות האזור.'),
    ('For Mask R-CNN, review the whole valid region and export again. See manifest.json for exclusions.',
     'Для Mask R-CNN проверьте всю допустимую область и повторите экспорт. Подробности указаны в manifest.json.',
     'עבור Mask R-CNN יש לבדוק את כל האזור התקף ולייצא שוב. פרטי ההשמטות מופיעים ב־manifest.json.'),
    ('Preview after each prompt', 'Маска после каждой подсказки', 'תצוגת מסכה לאחר כל הנחיה'),
    ('Update the proposed mask after each point or completed box. Turn this off to use Generate mask manually.',
     'Обновлять маску после каждой точки или завершённой рамки. Снимите флажок, чтобы запускать расчёт кнопкой «Построить маску».',
     'עדכון המסכה המוצעת לאחר כל נקודה או השלמת מלבן. הסירו את הסימון להפעלה ידנית בלחצן יצירת המסכה.'),
    ('Mark the background as known after reviewing every object in the valid region.',
     'Отметьте фон как проверенный, когда проверите все объекты в допустимой области.',
     'סמנו את הרקע כידוע לאחר בדיקת כל העצמים באזור התקף.'),
    ('Add a point inside one object or drag a box around it.', 'Щёлкните внутри одного объекта или обведите его рамкой.', 'לחצו בתוך עצם אחד או גררו מלבן סביבו.'),
    ('Prompts ready. Choose Generate mask.', 'Подсказки готовы. Нажмите «Построить маску».', 'ההנחיות מוכנות. לחצו על יצירת מסכה.'),
    ('To compare models, keep the points and box, switch models, then choose Generate mask.',
     'Чтобы сравнить модели, оставьте те же точки и рамку, смените модель и нажмите «Построить маску».',
     'להשוואה שמרו את הנקודות והמלבן, החליפו מודל ולחצו על יצירת מסכה.'),
    ('Prompts are kept. Choose Generate mask to compare the selected model.',
     'Точки и рамка сохранены. Нажмите «Построить маску», чтобы сравнить выбранную модель.',
     'הנקודות והמלבן נשמרו. לחצו על יצירת מסכה להשוואת המודל שנבחר.'),
    ('Updating the mask with the latest prompts…', 'Обновление маски по последним подсказкам…', 'עדכון המסכה לפי ההנחיות האחרונות…'),
    ('Accept or reject the edited proposal before generating another mask.', 'Примите или отклоните исправленную маску перед новым расчётом.', 'יש לקבל או לדחות את ההצעה שנערכה לפני יצירת מסכה נוספת.'),
    ('The model returned an empty mask. Try a tighter box or another point inside the object.', 'Модель вернула пустую маску. Обведите объект теснее или поставьте точку в другой части объекта.', 'המודל החזיר מסכה ריקה. נסו מלבן צמוד יותר או נקודה אחרת בתוך העצם.'),
    ('Exporting training dataset…', 'Экспорт обучающего датасета…', 'מערך נתוני האימון מיוצא…'),
    ('Dataset size: {side} × {side} px.', 'Размер в датасете: {side} × {side} пкс.', 'גודל במערך הנתונים: {side} × {side} פיקסלים.'),
    ('Native region sizes.', 'Исходные размеры областей.', 'גדלים מקוריים של האזורים.'),
    ('Check manifest.json. Objects missing on the export grid: {lost}. Regions without known pixels: {empty}.',
     'Проверьте manifest.json. Объектов без маски на сетке экспорта: {lost}. Областей без проверенных пикселей: {empty}.',
     'בדקו את manifest.json. עצמים ללא מסכה ברשת הייצוא: {lost}. אזורים ללא פיקסלים שנבדקו: {empty}.'),
    ('Dataset saved to {path}. Regions: {regions}, objects: {objects}, COCO images: {coco_images}.',
     'Датасет сохранён в {path}. Областей: {regions}, объектов: {objects}, изображений COCO: {coco_images}.',
     'מערך הנתונים נשמר ב־{path}. אזורים: {regions}, עצמים: {objects}, תמונות COCO: {coco_images}.'),
    ('Finish or cancel the dataset export before closing.', 'Дождитесь экспорта или отмените его перед закрытием окна.', 'לפני סגירת החלון יש להמתין לסיום הייצוא או לבטל אותו.'),
    ('Stop export', 'Отменить экспорт', 'ביטול הייצוא'),
    ('Cancel the export and discard its unfinished output.', 'Отменить экспорт и убрать незавершённый результат.', 'ביטול הייצוא ומחיקת הפלט החלקי שלו.'),
    ('Choose a Python executable for the model worker.', 'Выбрать исполняемый файл Python для расчёта модели.', 'בחירת קובץ ההפעלה של Python עבור המודל.'),
    ('Choose the local weights for this model.', 'Выбрать локальные веса модели.', 'בחירת המשקולות המקומיות של המודל.'),
    ('Hide SAM mask', 'Скрыть маску SAM', 'הסתרת מסכת SAM'),
    ('Show SAM mask', 'Показать маску SAM', 'הצגת מסכת SAM'),
    ('SAM mask opacity', 'Непрозрачность маски SAM', 'אטימות מסכת SAM'),
    ('Hide or show the cyan SAM proposal while keeping it available for review.',
     'Скрыть или показать голубую маску SAM. Предложение остаётся доступным для проверки.',
     'הסתירו או הציגו את הצעת SAM בצבע תכלת. ההצעה תישאר זמינה לבדיקה.'),
    ('Adjust how much of the image shows through the cyan SAM mask.',
     'Настроить, насколько хорошо снимок виден через голубую маску SAM.',
     'קבעו באיזו מידה התמונה נראית דרך מסכת SAM בצבע תכלת.'),
    ('Choose an instance decoder for automatic μSAM segmentation.', 'Выбрать декодер экземпляров для автоматической сегментации μSAM.', 'בחירת מפענח עצמים לפילוח אוטומטי באמצעות μSAM.'),
]

_rows = _UI + [row for caption, _, _, help_text in _ACTIONS for row in (caption, help_text)]
register_translations({en: ru for en, ru, he in _rows}, hebrew={en: he for en, ru, he in _rows})
_specs = {caption[0]: (icon, topic, tip[0]) for caption, icon, topic, tip in _ACTIONS}
_specs.update({
    'Confirm mask': ('apply','sam_confirm_shape','Review this mask for binary training without assigning a class.'),
    'Confirm separation': ('apply','segmentation_feedback_training','Save both parts and the line or markers as a new draft. Review each part.'),
    'Cancel separation': ('close','segmentation_feedback_training','Discard the preview and keep the original mask (Esc).'),
    'Merge marked objects': ('contour','segmentation_feedback_training','Choose another object to combine with the selected mask.'),
    'Mark as a missed object': ('new','segmentation_feedback_training','Record that a model missed this manually drawn object.'),
    'Import measurement masks': ('open','segmentation_feedback_training','Copy exact masks from the active measurement for shape review.'),
    'Train segmentation model…': ('levels','segmentation_feedback_training','Prepare reviewed data, train a candidate and compare versions.'),
    'View training snapshot…': ('compare', 'view_training_snapshot', 'Browse saved examples and compare the original SAM and reviewed masks.'),
    'Confirm false positive': ('delete','segmentation_feedback_training','Mark the proposed area as a verified false positive.'),
    'Hide SAM mask': ('compare', 'local_sam', 'Hide or show the cyan SAM proposal while keeping it available for review.'),
})


def action_help(widget, topic, tip):
    attach_help(widget, topic)
    widget.setToolTip(tr(tip))
    widget.setWhatsThis(tr(tip))
    widget.setAccessibleDescription(tr(tip))


class _ActionButton(QtWidgets.QPushButton):
    """Wrap translated actions to the space left by the theme, icon and padding."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.wrap_caption()

    def wrap_caption(self):
        caption = self.accessibleName()
        if not caption or not self.text():
            return
        option = QtWidgets.QStyleOptionButton()
        self.initStyleOption(option)
        contents = self.style().subElementRect(QtWidgets.QStyle.SubElement.SE_PushButtonContents, option, self)
        width = contents.width() - self.iconSize().width() - 8
        if width <= 0:
            return
        lines, words = [], []
        for word in caption.split():
            if words and self.fontMetrics().horizontalAdvance(' '.join([*words, word])) > width:
                lines.append(' '.join(words))
                words = []
            words.append(word)
        display = '\n'.join([*lines, ' '.join(words)])
        if self.text() != display:
            self.setText(display)


def action_button(parent, title, callback, *, primary=False):
    icon, topic, tip = _specs[title]
    button = _ActionButton(tr(title), parent)
    button.setAutoDefault(False)
    button.setAccessibleName(tr(title))
    button.setProperty('primary', primary or title in ('Generate mask', 'Export dataset…'))
    button.setProperty('buttonIcon', icon)
    role = {'Clear prompts': 'clear', 'Reject proposal': 'remove'}.get(title)
    if role is None:
        role = {'new': 'add', 'apply': 'add', 'contour': 'draw', 'delete': 'remove',
                'save': 'save', 'export': 'save'}.get(icon)
    if role:
        button.setProperty('buttonRole', role)
    button.ensurePolished()
    button.setIcon(tool_icon(button, icon))
    button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
    action_help(button, topic, tip)
    button.clicked.connect(callback)
    return button


def tab_page(tabs, title):
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(panel)
    layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
    scroll.setWidget(panel)
    # The project-wide Dataset label also names a different selector in the main window.
    caption = tr(title)
    if title == 'Dataset' and get_language() == 'ru':
        caption = next(row[1] for row in _UI if row[0] == title)
    tabs.addTab(scroll, caption)
    return layout
