"""Localize training-worker diagnostics while preserving the original error detail."""
import json
import re

from .i18n import get_language, register_translations, tr


_MESSAGES = {
    'The synthetic generation or its source and pixel records failed verification.': (
        'Не удалось проверить синтетический набор, его источники или пиксели. Проверьте файлы набора.',
        'אימות הנתונים הסינתטיים, המקורות או הפיקסלים נכשל. יש לבדוק את קובצי האוסף.'),
    'Synthetic training requires independent real training and validation groups.': (
        'Для добавления синтетики нужны независимые группы реальных источников для обучения и валидации.',
        'הוספת נתונים סינתטיים דורשת קבוצות נפרדות של מקורות אמיתיים לאימון ולאימות.'),
    'No usable synthetic examples. Check training sources, SAM size, prompts and the synthetic share limit.': (
        'Нет подходящих синтетических примеров. Проверьте принадлежность всех исходников и фона к обучающей группе, размер тайла для SAM, отдельный сигнал каждого волокна, наличие однозначных точек и предел доли синтетики.',
        'אין דוגמאות סינתטיות מתאימות. יש לבדוק את שיוך המקורות והרקע לאימון, את גודל האריח עבור SAM, את האות הנפרד לכל סיב, את קיום הנקודות ואת שיעור הנתונים הסינתטיים.'),
    'Select a project.json file.': ('Выберите файл project.json.', 'יש לבחור קובץ project.json.'),
    'Invalid segmentation run ID.': ('Некорректный идентификатор запуска сегментации.', 'מזהה הרצת הסגמנטציה אינו תקין.'),
    'Unknown segmentation run.': ('Запуск сегментации не найден в этом проекте.', 'הרצת הסגמנטציה לא נמצאה בפרויקט זה.'),
    'Install the isolated environment with tools/install_segmentation_training.ps1.': (
        'Установите отдельное окружение обучения скриптом tools/install_segmentation_training.ps1.',
        'יש להתקין את סביבת האימון הנפרדת באמצעות tools/install_segmentation_training.ps1.'),
    'The selected baseline is not installed.': ('Выбранная модель для сравнения не установлена.', 'מודל הייחוס שנבחר להשוואה אינו מותקן.'),
    'Choose a local pretrained checkpoint.': ('Выберите локальный файл предобученных весов.', 'יש לבחור קובץ מקומי של משקולות שאומנו מראש.'),
    'Training requires a SAM1 ViT-B checkpoint.': ('Для обучения требуются веса SAM1 ViT-B.', 'לאימון נדרשות משקולות של SAM1 ViT-B.'),
    'Unsupported comparison profile.': ('Этот профиль модели не поддерживается для сравнения.', 'פרופיל המודל אינו נתמך להשוואה.'),
    'Unsupported interactive training profile or device.': ('Этот профиль модели или устройство не поддерживается для интерактивного обучения.',
        'פרופיל המודל או ההתקן אינם נתמכים לאימון אינטראקטיבי.'),
    'Only SAM1 ViT-B interactive mask decoder training is supported.': (
        'Поддерживается обучение декодера интерактивных масок SAM1 ViT-B.',
        'האימון נתמך עבור מפענח המסכות האינטראקטיביות של SAM1 ViT-B.'),
    'CUDA is unavailable in the segmentation training environment.': (
        'CUDA недоступна в окружении обучения сегментации. Проверьте установку GPU или выберите CPU.',
        'CUDA אינה זמינה בסביבת האימון. יש לבדוק את התקנת התמיכה במעבד הגרפי או לבחור CPU.'),
    'Segmentation training ran out of memory. The previous restart, if available, is retained.': (
        'Во время обучения закончилась память. Если ранее была сохранена точка продолжения, она доступна для возобновления.',
        'הזיכרון אזל במהלך האימון. אם נשמרה נקודה להמשך, היא זמינה לחידוש האימון.'),
    'Invalid or empty native supervision.': ('Отсутствуют пригодные проверенные пиксели или повреждены маски в исходном разрешении.',
        'לא נמצאו פיקסלים מאושרים מתאימים, או שהמסכות ברזולוציה המקורית אינן תקינות.'),
    'Training requires both training and validation supervision.': (
        'Для запуска нужны проверенные примеры и в обучающей, и в валидационной выборке. Проверьте сводку готовности данных.',
        'נדרשות דוגמאות מאושרות גם בקבוצת האימון וגם בקבוצת האימות. יש לבדוק את סיכום מוכנות הנתונים.'),
    'No examples in the selected evaluation split.': ('В выбранной проверочной выборке нет примеров.', 'אין דוגמאות בקבוצת ההערכה שנבחרה.'),
    'The selected split contains no eligible examples.': ('В выбранной выборке нет пригодных примеров.', 'אין בקבוצה שנבחרה דוגמאות מתאימות.'),
    'A supervised interactive sample requires a positive prompt.': (
        'Для интерактивного примера нужна положительная точка на проверенных пикселях.', 'לדוגמה אינטראקטיבית נדרשת נקודה חיובית על פיקסלים מאושרים.'),
    'Unknown segmentation training configuration.': ('Обнаружены неизвестные параметры обучения сегментации.', 'נמצאו פרמטרי אימון סגמנטציה שאינם מוכרים.'),
    'Invalid segmentation training configuration.': ('Проверьте значения параметров обучения сегментации.', 'יש לבדוק את ערכי פרמטרי האימון.'),
    'Snapshot manifest verification failed.': ('Манифест снимка данных не прошёл проверку целостности.', 'בדיקת התקינות של מפרט תמונת הנתונים נכשלה.'),
    'Duplicate or changed snapshot sample.': ('В снимке найден повторяющийся или изменённый пример.', 'בתמונת הנתונים נמצאה דוגמה כפולה או שונה.'),
    'Snapshot sample checksum mismatch.': ('Контрольная сумма примера не совпадает с манифестом снимка.', 'חתימת הדוגמה אינה תואמת למפרט תמונת הנתונים.'),
    'The evaluated snapshot differs from the training snapshot.': ('Снимок для сравнения отличается от снимка обучения.',
        'תמונת הנתונים להערכה שונה מזו ששימשה לאימון.'),
    'Native pixels changed while building the snapshot.': ('Исходные пиксели изменились во время сборки. Создайте снимок заново.',
        'הפיקסלים המקוריים השתנו בזמן הבנייה. יש ליצור מחדש את תמונת הנתונים.'),
    'Source data or annotation versions changed while building the snapshot.': (
        'Во время сборки изменились исходные данные или версии разметки. Создайте снимок заново.',
        'המקורות או גרסאות הסימון השתנו בזמן הבנייה. יש ליצור מחדש את תמונת הנתונים.'),
    'Previously held-out and training groups now share a source or experiment.': (
        'У ранее разделённых обучающей и контрольной групп обнаружился общий источник или эксперимент. Проверьте группировку.',
        'נמצא מקור או ניסוי משותף לקבוצת אימון ולקבוצת הערכה שהופרדו בעבר. יש לבדוק את שיוך הקבוצות.'),
    'Two previously separate experimental groups now share identity. Resolve grouping before reuse.': (
        'Две ранее отдельные экспериментальные группы теперь связаны. Уточните их идентичность перед повторным использованием.',
        'שתי קבוצות ניסוי שהיו נפרדות מקושרות כעת. יש לברר את זהותן לפני שימוש חוזר.'),
    'A consumed final test group is also assigned to training or validation.': (
        'Группа уже использовалась в итоговом тесте и пересекается с обучением или валидацией. Проверьте группировку.',
        'קבוצה שכבר שימשה למבחן הסופי משויכת גם לאימון או לאימות. יש לבדוק את שיוך הקבוצות.'),
    'This test group has already been opened. Reserve new independent groups.': (
        'Эта группа уже использовалась для итогового теста. Для нового теста выделите независимые источники.',
        'קבוצה זו כבר שימשה למבחן הסופי. למבחן חדש יש להקצות מקורות בלתי תלויים.'),
    'Only an independent test split can be opened.': (
        'Для итогового теста нужна отдельная выборка независимых источников.', 'למבחן הסופי נדרשת קבוצת מקורות עצמאית ונפרדת.'),
    'Independent testing requires a source-held-out test group.': (
        'Для независимого тестирования нужны источники, отложенные до итоговой проверки.',
        'למבחן בלתי תלוי נדרשים מקורות שנשמרו מראש למבחן הסופי.'),
    'Parent candidate and training profile differ.': ('Профиль родительской модели отличается от профиля этого обучения.',
        'פרופיל מודל האב שונה מהפרופיל שנבחר לאימון.'),
    'Continuation requires replay of all previous training groups.': (
        'Для продолжения обучения новый снимок должен включать все прежние обучающие группы.',
        'להמשך האימון תמונת הנתונים החדשה חייבת לכלול את כל קבוצות האימון הקודמות.'),
    'This run cannot start in its current state.': ('Запуск в текущем состоянии не может начаться. Проверьте его статус.',
        'אי אפשר להתחיל את ההרצה במצבה הנוכחי. יש לבדוק את הסטטוס שלה.'),
    'Cannot resume: training snapshot, configuration, code, environment or base changed.': (
        'Возобновление невозможно: изменились снимок, настройки, код, окружение или исходные веса. Проверьте условия сохранённого запуска.',
        'אי אפשר לחדש את האימון: תמונת הנתונים, ההגדרות, הקוד, הסביבה או משקולות הבסיס השתנו. יש לבדוק את תנאי ההרצה השמורה.'),
    'Training outputs already exist. Resume or choose a new run.': ('Результаты уже существуют. Возобновите этот запуск или создайте новый.',
        'כבר קיימים תוצרים. יש לחדש את ההרצה הקיימת או ליצור הרצה חדשה.'),
    'Training code, source weights or snapshot changed.': ('Изменились код обучения, исходные веса или снимок данных.',
        'קוד האימון, משקולות המקור או תמונת הנתונים השתנו.'),
    'The base checkpoint cannot be a training output.': ('Для результата обучения нужен путь, отличный от файла исходных весов.',
        'יש לשמור את תוצאת האימון בנתיב שונה מקובץ משקולות הבסיס.'),
    'Original baseline weights changed.': ('Изменились исходные веса модели сравнения.', 'משקולות המקור של מודל הייחוס השתנו.'),
    'The base checkpoint changed while loading.': ('Исходный файл весов изменился при загрузке.', 'קובץ משקולות הבסיס השתנה בזמן הטעינה.'),
    'The training base or snapshot changed before candidate publication.': (
        'Перед сохранением кандидата изменились базовые веса или снимок данных.', 'משקולות הבסיס או תמונת הנתונים השתנו לפני שמירת המודל המועמד.'),
    'Candidate weights or training identity changed.': ('Изменились веса кандидата или данные о его обучении.',
        'משקולות המודל המועמד או פרטי האימון שלו השתנו.'),
    'A published candidate is immutable.': ('Сохранённый кандидат доступен только для чтения. Для дальнейшего обучения создайте новый запуск.',
        'מודל מועמד שפורסם זמין לקריאה בלבד. לאימון נוסף יש ליצור הרצה חדשה.'),
    'A candidate already exists in this run.': ('В этом запуске уже сохранён кандидат.', 'כבר נשמר מודל מועמד בהרצה זו.'),
    'Explicit review of the comparison and difficult structures is required.': (
        'Перед активацией подтвердите, что вы проверили сравнение и сложные структуры.',
        'לפני ההפעלה יש לאשר שבדקת את ההשוואה ואת המבנים המורכבים.'),
    'A passing independent comparison is required. Experimental activation requires an explicit choice.': (
        'Для обычной активации необходимо успешное независимое сравнение. Экспериментальная активация требует явного выбора.',
        'להפעלה רגילה נדרשת השוואה בלתי תלויה שעומדת בתנאים. הפעלה ניסיונית דורשת בחירה מפורשת.'),
    'No previous deployment.': ('В этом проекте нет предыдущей активации для отката.', 'אין בפרויקט הפעלה קודמת שאפשר לחזור אליה.'),
    'The file or folder could not be found.': ('Файл или папка не найдены. Проверьте путь.', 'הקובץ או התיקייה לא נמצאו. יש לבדוק את הנתיב.'),
    'This file or folder already exists.': ('Этот файл или папка уже существуют. Выберите новое место.', 'הקובץ או התיקייה כבר קיימים. יש לבחור מיקום חדש.'),
    'There is not enough disk space.': ('Недостаточно свободного места на диске.', 'אין די מקום פנוי בדיסק.'),
    'Access to the requested file is denied.': ('Не удалось получить доступ к файлу. Проверьте права и блокировки.',
        'הגישה לקובץ נחסמה. יש לבדוק הרשאות ונעילות.'),
    'Choose a snapshot or run belonging to the current project.': (
        'Выберите снимок или запуск, принадлежащий открытому проекту.', 'יש לבחור תמונת נתונים או הרצה השייכת לפרויקט הפתוח.'),
    'The worker environment is missing a dependency.': ('В окружении обработчика отсутствует зависимость. Проверьте установку окружения обучения.',
        'חסרה תלות בסביבת תהליך העבודה. יש לבדוק את התקנת סביבת האימון.'),
    'The segmentation operation could not be completed.': ('Не удалось завершить операцию сегментации.', 'לא ניתן להשלים את פעולת הסגמנטציה.'),
    'Technical details': ('Технические подробности', 'פרטים טכניים'),
    'Segmentation run identity mismatch.': ('Не совпадает контрольная сумма параметров сохранённого запуска.', 'חתימת פרטי ההרצה השמורה אינה תואמת.'),
    'The snapshot differs from the recorded training snapshot.': ('Снимок данных отличается от указанного для этого запуска.',
        'תמונת הנתונים שונה מזו שנרשמה עבור ההרצה.'),
    'A previously assigned held-out group would change its role.': (
        'Группа, ранее отложенная для проверки, меняет назначение. Сохраните исходное разделение.',
        'השיוך של קבוצה שנשמרה בעבר להערכה ישתנה. יש לשמור על החלוקה המקורית.'),
    'The reference run previously used a selected held-out group.': (
        'Модель сравнения уже использовала одну из выбранных контрольных групп. Выберите другую исходную модель или группу.',
        'מודל הייחוס כבר השתמש באחת מקבוצות ההערכה שנבחרו. יש לבחור מודל ייחוס או קבוצה אחרים.'),
    'Select a different run as the comparison reference.': ('Для сравнения выберите другой запуск.', 'יש לבחור הרצה אחרת כבסיס להשוואה.'),
    'Select one comparison reference.': ('Выберите одну модель для сравнения.', 'יש לבחור מודל ייחוס אחד להשוואה.'),
    'Cyclic model lineage.': ('Обнаружена циклическая связь между версиями модели. Проверьте исходные запуски.',
        'נמצא קשר מעגלי בהיסטוריית גרסאות המודל. יש לבדוק את הרצות המקור.'),
    'Comparison weights changed during evaluation.': ('Веса моделей изменились во время сравнения.',
        'משקולות המודלים השתנו במהלך ההשוואה.'),
    'The previously selected baseline weights changed.': ('Веса ранее выбранной модели сравнения изменились.',
        'משקולות מודל הייחוס שנבחר קודם השתנו.'),
    'The previously selected candidate changed.': ('Ранее выбранный кандидат изменился.', 'המודל המועמד שנבחר קודם השתנה.'),
    'Invalid native segmentation supervision.': ('Проверенные маски или область известных пикселей не согласуются с исходным изображением.',
        'המסכות המאושרות או תחום הפיקסלים הידועים אינם תואמים לתמונת המקור.'),
    'Invalid native training prompt or supervision.': ('Координаты подсказки или проверенная маска не соответствуют исходному региону.',
        'קואורדינטות ההנחיה או המסכה המאושרת אינן תואמות לאזור המקורי.'),
    'Invalid native point prompt.': ('Проверьте координаты и знак точки в исходном разрешении.', 'יש לבדוק את מיקום הנקודה ואת הסימון שלה ברזולוציה המקורית.'),
    'Missing usable simulated positive prompt.': ('Для примера не удалось восстановить допустимую положительную точку.',
        'לא ניתן לשחזר נקודה חיובית תקינה עבור הדוגמה.'),
    'Prompt disagrees with verified native supervision.': ('Сохранённая точка не соответствует проверенной разметке.', 'הנקודה השמורה אינה תואמת לסימון המאושר.'),
    'Unexpected replay sequence.': ('Последовательность сохранённых подсказок некорректна.', 'רצף ההנחיות השמורות אינו תקין.'),
    'Invalid snapshot sample path.': ('Путь к примеру выходит за пределы снимка или указан неверно.', 'נתיב הדוגמה אינו תקין או נמצא מחוץ לתמונת הנתונים.'),
    'Duplicate supervision identity. Resolve the repeated instance before training.': (
        'Один и тот же экземпляр повторяется в проверенных данных. Уточните его идентичность перед обучением.',
        'אותו מופע מופיע יותר מפעם אחת בנתונים המאושרים. יש לברר את זהותו לפני האימון.'),
    'Expected a native boolean mask with matching dimensions.': ('Маска должна быть бинарной и совпадать по размеру с исходной областью.',
        'נדרשת מסכה בינארית בגודל אזור המקור.'),
    'Evaluation requires known pixels and a 0–32 native-pixel boundary tolerance.': (
        'Для оценки нужны известные пиксели и допуск границы от 0 до 32 пикселей исходного изображения.',
        'להערכה נדרשים פיקסלים ידועים ומרווח גבול של 0 עד 32 פיקסלים ברזולוציה המקורית.'),
    'Expected a 32-bit unsigned seed and an explicit boolean demonstration option.': (
        'Проверьте начальное число (0–4294967295) и переключатель демонстрационного режима.',
        'יש לבדוק את ערך האתחול (0–4294967295) ואת בחירת מצב ההדגמה.'),
    'Snapshot sample is missing native image, target, known, validity or ignore arrays. Rebuild the snapshot.': (
        'В примере отсутствует изображение или одна из требуемых масок. Соберите новый снимок данных.',
        'התמונה או אחת המסכות הנדרשות חסרה בדוגמה. יש ליצור תמונת נתונים חדשה.'),
    'Source changed during fingerprinting.': ('Файл источника изменился при вычислении его контрольной суммы.', 'קובץ המקור השתנה בזמן חישוב חתימתו.'),
    'A new region overlaps both sides of an earlier within-source demonstration.': (
        'Новая область перекрывает обучающую и валидационную части прежней демонстрации. Проверьте границы области.',
        'האזור החדש חופף הן לחלק האימון והן לחלק האימות של הדגמה קודמת מאותו מקור. יש לבדוק את גבולות האזור.'),
    'Cannot resume without restart.pt. Start a new run.': ('Для возобновления отсутствует restart.pt. Создайте новый запуск.',
        'הקובץ restart.pt הדרוש לחידוש חסר. יש להתחיל הרצה חדשה.'),
    'Completed candidate or summary does not match the saved run.': ('Кандидат или его отчёт не соответствуют сохранённому запуску.',
        'המודל המועמד או דוח הסיכום אינם תואמים להרצה השמורה.'),
    'Missing candidate or changed base weights.': ('Отсутствует файл кандидата или изменились базовые веса.', 'קובץ המודל המועמד חסר או שמשקולות הבסיס השתנו.'),
    'Candidate checkpoint changed after training.': ('Веса кандидата изменились после обучения.', 'משקולות המודל המועמד השתנו לאחר האימון.'),
    'Candidate checkpoint changed before publication.': ('Веса кандидата изменились перед сохранением результата.', 'משקולות המודל המועמד השתנו לפני שמירת התוצאה.'),
    'Unsupported evaluation split or device.': ('Для выбранной выборки или устройства сравнение не поддерживается.',
        'ההשוואה אינה נתמכת בקבוצת הנתונים או בהתקן שנבחרו.'),
    'Non-finite segmentation loss. The previous restart is available.': (
        'Функция потерь приняла нечисловое или бесконечное значение. Доступна предыдущая точка продолжения.',
        'ערך פונקציית ההפסד אינו מספר סופי. נקודת החידוש הקודמת זמינה.'),
    'Segmentation training cancelled. The last completed step can be resumed.': (
        'Обучение отменено. Его можно возобновить с последнего завершённого шага.', 'האימון בוטל. ניתן לחדש אותו מהשלב האחרון שהושלם.'),
    'Training cancelled.': ('Обучение отменено.', 'האימון בוטל.'),
    'Another SoLoData process is using this resource.': ('Этот ресурс сейчас занят другим процессом SoLoData.',
        'תהליך אחר של SoLoData משתמש כעת במשאב הזה.'),
}
register_translations({k:v[0] for k,v in _MESSAGES.items()},hebrew={k:v[1] for k,v in _MESSAGES.items()})


def operator_error(error, language=None):
    """Keep the worker's diagnostic available together with a localized explanation."""
    language = language or get_language()
    if isinstance(error,dict):
        raw = json.dumps(error,ensure_ascii=False,default=str)
        detail = error.get('error') or error.get('message') or raw
        if isinstance(detail,dict): detail = detail.get('message') or detail.get('error') or raw
        detail = str(detail)
        original = detail if len(error)==1 and isinstance(next(iter(error.values())),str) else raw
    else:
        original = detail = str(error).strip() or type(error).__name__
    if detail.startswith('{') and not isinstance(error,dict):
        try:
            obj=json.loads(detail)
            if isinstance(obj,dict) and ('error' in obj or 'message' in obj):
                return operator_error(obj,language)
        except ValueError:
            pass
    last = detail.strip().splitlines()[-1] if detail.strip() else ''
    message = re.sub(r'^(?:[A-Za-z_][\w.]*Error|Exception):\s*', '', last)
    translated = tr(message,language)
    if message not in _MESSAGES and translated == message:
        low = detail.casefold()
        if 'out of memory' in low or 'cannot allocate memory' in low:
            key='Segmentation training ran out of memory. The previous restart, if available, is retained.'
        elif 'no space left' in low or '[winerror 112]' in low:
            key='There is not enough disk space.'
        elif isinstance(error,FileExistsError) or '[winerror 183]' in low:
            key='This file or folder already exists.'
        elif isinstance(error,FileNotFoundError) or '[errno 2]' in low or '[winerror 2]' in low:
            key='The file or folder could not be found.'
        elif isinstance(error,PermissionError) or 'permission denied' in low or '[winerror 5]' in low:
            key='Access to the requested file is denied.'
        elif 'different project' in low or 'outside the project' in low or 'belong to this project' in low:
            key='Choose a snapshot or run belonging to the current project.'
        elif 'no module named' in low:
            key='The worker environment is missing a dependency.'
        elif language=='en' or re.search('[а-яА-Яא-ת]',message):
            return original
        else:
            key='The segmentation operation could not be completed.'
        translated=tr(key,language)
    if translated == original:
        return original
    return translated+'\n\n'+tr('Technical details',language)+'\n'+original
