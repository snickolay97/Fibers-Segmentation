"""Text for the optional local segmentation feedback and candidate workflow."""
from .i18n import register_translations

TEXT = """
Synthetic tile|Синтетический тайл|אריח סינתטי
Known pixels {known} · Target pixels {target}|Известно пикселей {known} · В маске {target}|פיקסלים ידועים {known} · במסכה {target}
Split with a line|Разделить линией|פיצול באמצעות קו
Split by markers|Разделить по маркерам|פיצול לפי סמנים
Cancel separation|Отменить разделение|ביטול הפיצול
Discard the preview and keep the original mask (Esc).|Закрыть предпросмотр и оставить маску целой (Esc).|ביטול התצוגה המקדימה ושמירה על המסכה המקורית (Esc).
Select a mask and click inside each touching particle. Esc cancels.|Выберите маску и щёлкните внутри каждой из двух слипшихся частиц. Esc отменяет ввод.|בחרו מסכה ולחצו בתוך כל אחד משני החלקיקים הנוגעים. לביטול לחצו Esc.
Click inside the second particle. Esc cancels.|Щёлкните внутри второй частицы. Esc отменяет ввод.|לחצו בתוך החלקיק השני. לביטול לחצו Esc.
Choose two different pixels inside the selected mask.|Выберите две разные точки внутри выбранной маски.|בחרו שני פיקסלים שונים בתוך המסכה שנבחרה.
Choose one connected mask for marker separation.|Для разделения по маркерам выберите одну связную маску.|לפיצול לפי סמנים בחרו מסכה קשירה אחת.
The mask includes excluded pixels. Check the exclusions before splitting.|Маска содержит исключённые пиксели. Проверьте исключения перед разделением.|המסכה כוללת פיקסלים שהוחרגו. בדקו את ההחרגות לפני הפיצול.
Marker separation failed. Move the markers or use a line.|Разделить маску не удалось. Переставьте маркеры или разделите маску линией.|הפיצול נכשל. הזיזו את הסמנים או פצלו בעזרת קו.
Blue {a} + orange {b} = {total} px. Click to move the nearest marker, confirm or cancel (Esc).|Голубая часть {a} + оранжевая {b} = {total} пикс. Щелчок сдвигает ближайший маркер. Подтвердите разделение или отмените его (Esc).|כחול {a} + כתום {b} = {total} פיקסלים. לחצו להזזת הסמן הקרוב, אשרו או בטלו (Esc).
Trace one crossing fiber|Обвести одно из пересекающихся волокон|סימון אחד הסיבים המצטלבים
Trace the first fiber from end to end and adjust the width.|Проведите линию вдоль одного волокна от конца до конца. При необходимости измените толщину и повторите.|ציירו לאורך סיב אחד מקצה לקצה. במידת הצורך שנו את הרוחב וציירו שוב.
Confirm shape|Подтвердить форму|אישור צורה
Confirm separation|Подтвердить разделение|אישור הפיצול
Unresolved crossing|Неразрешённое пересечение|הצטלבות שטרם הוכרעה
Exclude this unresolved shape from segmentation supervision.|Исключить спорную форму из обучения сегментации.|להוציא צורה לא ודאית מהאימון.
All shapes and background reviewed|Все формы и фон проверены|כל הצורות והרקע נבדקו
Confirm binary coverage after checking every object in the valid region.|Подтвердить фон после проверки форм всех объектов допустимой области.|אישור הרקע לאחר בדיקת כל צורות העצמים באזור התקף.
Merge marked objects|Объединить объекты|איחוד עצמים
Second object|Второй объект|עצם שני
Mark as a missed object|Отметить как пропуск модели|סימון עצם שהמודל החמיץ
Import measurement masks|Импортировать маски измерения|ייבוא מסכות ממדידה
Train segmentation model…|Обучить модель сегментации…|אימון מודל פילוח…
View training snapshot…|Просмотр снимка для дообучения…|צפייה בתמונת מצב לכוונון…
Browse saved examples and compare the original SAM and reviewed masks.|Просмотреть сохранённые примеры и сравнить маски SAM с проверенными.|עיון בדוגמאות השמורות והשוואת מסכות SAM למסכות שנבדקו.
Training snapshot viewer|Просмотр снимка для дообучения|מציג תמונת מצב לכוונון
Snapshot source|Исходник|מקור
Snapshot split|Часть набора|חלוקת המערך
Sample ID|ID примера|מזהה דוגמה
Training examples|Обучение|דוגמאות אימון
Validation|Валидация|אימות
Final test|Итоговый тест|מבחן סופי
Retired final test|Использованный итоговый тест|מבחן סופי שכבר נוצל
Unassigned|Без разбиения|ללא שיוך
Original SAM mask|Исходная маска SAM|מסכת SAM מקורית
Reviewed mask|Подтверждённая маска|מסכה מאושרת
Select an example to view its masks.|Выберите пример, чтобы посмотреть его маски.|בחרו דוגמה לצפייה במסכות שלה.
Create a snapshot in Dataset → Train segmentation model… to view examples.|Чтобы увидеть примеры, создайте снимок через «Датасет → Обучить модель сегментации…».|לצפייה בדוגמאות צרו תמונת מצב דרך מערך נתונים ← אימון מודל פילוח…
Could not read the training snapshot.|Не удалось прочитать снимок для дообучения.|קריאת תמונת המצב לכוונון נכשלה.
This snapshot contains no examples.|В этом снимке нет примеров.|תמונת מצב זו אינה כוללת דוגמאות.
Final-test masks are hidden in this viewer.|Маски итогового теста скрыты в этом просмотрщике.|מסכות המבחן הסופי מוסתרות במציג זה.
Could not read this saved example.|Не удалось прочитать сохранённый пример.|קריאת הדוגמה השמורה נכשלה.
No original SAM mask was saved for this example.|Для этого примера исходная маска SAM не сохранена.|לא נשמרה מסכת SAM מקורית לדוגמה זו.
Reviewed pixels: {known} · Target pixels: {target}|Проверено пикселей: {known} · В подтверждённой маске: {target}|פיקסלים שנבדקו: {known} · פיקסלים במסכה המאושרת: {target}
Added: {added} · Removed: {removed}|Добавлено: {added} · Удалено: {removed}|נוספו: {added} · הוסרו: {removed}
Select an object before drawing its separator.|Сначала выберите объект, который нужно разделить.|בחרו עצם לפני ציור קו מפריד.
Draw a line across one connected object.|Проведите линию через один связный объект.|ציירו קו החוצה עצם מחובר אחד.
Extend or redraw the line until it separates the mask into two parts.|Продлите или перерисуйте линию, чтобы она разделила маску на две части.|האריכו או ציירו שוב את הקו כדי לחלק את המסכה לשני חלקים.
Check both colored parts. Confirm separation or draw the line again.|Проверьте обе цветные части. Подтвердите разделение или проведите линию заново.|בדקו את שני החלקים הצבעוניים. אשרו את הפיצול או ציירו מחדש.
Imported {imported} masks. Already linked: {existing}. Skipped: {skipped}.|Импортировано {imported} масок. Уже связаны: {existing}. Пропущено: {skipped}.|יובאו {imported} מסכות. כבר קושרו: {existing}. דולגו: {skipped}.
Shape reviewed|Форма проверена|הצורה נבדקה
Confirm false positive|Подтвердить ложное выделение|אישור זיהוי שגוי
Confirm that the proposed pixels contain no target object?|Подтверждаете, что в предложенной маске нет целевого объекта?|האם לאשר שאין עצם מטרה בפיקסלים המוצעים?
Segmentation training|Обучение сегментации|אימון פילוח
Training snapshot|Снимок обучающих данных|תמונת מצב של נתוני האימון
Experiment groups…|Группы экспериментов…|קבוצות ניסוי…
Assign sources from one experiment to the same group before splitting.|Объединить TIFF одного эксперимента до разбиения на выборки.|שייכו מקורות מאותו ניסוי לאותה קבוצה לפני חלוקת הנתונים.
Close without saving experiment groups.|Закрыть таблицу без сохранения групп.|סגירת הטבלה ללא שמירת הקבוצות.
Use the same experiment name for related TIFFs. Leave unknown membership empty.|Укажите одно имя эксперимента для связанных TIFF. Если эксперимент неизвестен, оставьте поле пустым.|השתמשו באותו שם ניסוי עבור קובצי TIFF קשורים. אם הניסוי אינו ידוע, השאירו את התא ריק.
Source TIFF|Исходный TIFF|קובץ TIFF מקור
Experiment group|Эксперимент|קבוצת ניסוי
Recorded experiments: {count} · sources with unknown experiment: {unknown}|Известных экспериментов: {count} · источников без эксперимента: {unknown}|ניסויים מתועדים: {count} · מקורות שהניסוי שלהם אינו ידוע: {unknown}
Save experiment groups|Сохранить группы|שמירת הקבוצות
Invalid experiment group file.|Некорректные данные групп экспериментов.|נתוני קבוצות הניסוי אינם תקינים.
Experiment groups changed. Reopen the table.|Группы уже изменены в другом окне. Откройте таблицу заново.|קבוצות הניסוי השתנו. פתחו את הטבלה מחדש.
Check readiness|Проверить готовность|בדיקת מוכנות
Create snapshot|Создать снимок данных|יצירת תמונת מצב
Allow within-source demonstration|Разрешить демонстрацию внутри одного источника|התרת הדגמה בתוך מקור יחיד
Base checkpoint|Исходная модель|מודל בסיס
Epochs|Эпохи|מחזורי אימון
Training device|Устройство обучения|התקן אימון
Start batch|Начать обучение|התחלת אימון
Resume run|Продолжить запуск|המשך ריצה
Cancel training|Отменить обучение|ביטול האימון
Candidate run|Версия кандидата|גרסת המועמד
Validation comparison|Сравнить на валидации|השוואת אימות
Open final test once|Открыть итоговый тест один раз|פתיחת המבחן הסופי פעם אחת
Opening the final test consumes its independent groups. Continue?|После открытия эти группы больше нельзя использовать для независимого итогового теста. Продолжить?|פתיחת המבחן תנצל את קבוצות הבדיקה העצמאיות. להמשיך?
Activate reviewed candidate|Активировать проверенного кандидата|הפעלת מועמד שנבדק
Roll back deployment|Вернуть предыдущую модель|שחזור המודל הקודם
Experimental activation|Экспериментальная активация|הפעלה ניסיונית
I checked the comparison and difficult objects.|Я проверил сравнение и сложные объекты.|בדקתי את ההשוואה ואת המקרים המורכבים.
Working model settings|Текущие настройки модели|הגדרות המודל הנוכחיות
Active: {run} · snapshot {snapshot}|Активна {run} · снимок {snapshot}|פעיל: {run} · תמונת מצב {snapshot}
Samples: {samples} · sources: {sources} · groups: {groups}|Примеров: {samples} · источников: {sources} · групп: {groups}|דוגמאות: {samples} · מקורות: {sources} · קבוצות: {groups}
Command in progress…|Выполняется операция…|הפעולה מתבצעת…
Comparison baseline|Модель для сравнения|מודל ייחוס להשוואה
Fixed pretrained base|Исходная предобученная модель|מודל הבסיס המקורי
Continue selected candidate with replay|Продолжить выбранного кандидата на накопленных данных|המשך המועמד הנבחר עם נתונים מצטברים
Another SoLoData process is using this resource.|Ресурс занят другим процессом SoLoData.|משאב זה בשימוש בתהליך אחר של SoLoData.
Candidate weights or training identity changed.|Изменились веса кандидата или идентификатор обучения.|משקולות המועמד או זהות האימון השתנו.
Open report|Открыть отчёт|פתיחת דוח
Review this mask for binary training without assigning a class.|Подтвердить форму маски для обучения сегментации без назначения класса.|אישור צורת המסכה לאימון בינארי גם ללא מחלקה.
Save both parts and the line or markers as a new draft. Review each part.|Сохранить обе части и линию или маркеры в новом черновике. Проверьте каждую часть.|שמירת שני החלקים והקו או הסמנים בטיוטה חדשה. בדקו כל חלק בנפרד.
Choose another object to combine with the selected mask.|Выбрать второй объект для объединения с текущим.|בחרו עצם נוסף לאיחוד עם המסכה שנבחרה.
Record that a model missed this manually drawn object.|Записать, что модель пропустила объект, который вы обвели вручную.|תיעוד החמצה של העצם שסומן ידנית.
Copy exact masks from the active measurement for shape review.|Загрузить точные маски из текущего измерения для проверки формы.|העתקת המסכות המדויקות מהמדידה הפעילה לבדיקת הצורה.
Prepare reviewed data, train a candidate and compare versions.|Подготовить проверенные данные, обучить кандидата и сравнить версии.|הכנת נתונים שנבדקו, אימון מועמד והשוואת גרסאות.
Mark the proposed area as a verified false positive.|Записать подтверждённое ложное выделение в пределах предложенной маски.|תיעוד זיהוי שגוי מאומת בתחום המסכה המוצעת.
""".strip().splitlines()
rows = [row.split('|') for row in TEXT]
register_translations({en:ru for en,ru,he in rows}, hebrew={en:he for en,ru,he in rows})
