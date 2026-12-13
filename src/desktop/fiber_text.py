"""Control labels and actionable messages for the fiber workspace."""
from .i18n import register_translations

_TEXT = {
    'Fiber…': ('Волокно…', 'סיב…'),
    'Fiber · 2D': ('Волокно · 2D', 'סיב · 2D'),
    'Select one measured mask and optionally one line in its channel.': (
        'Выберите одну измеренную маску. Можно добавить линию в том же канале.',
        'בחרו מסכה מדודה אחת. אפשר להוסיף קו באותו ערוץ.'),
    'Checking the fiber measurement…': ('Проверка измерения волокна…', 'בדיקת מדידת הסיב…'),
    'Check the measurement and the original TIFF.': (
        'Проверьте версию измерений и исходный TIFF.', 'בדקו את גרסת המדידה ואת קובץ ה־TIFF המקורי.'),
    'Use a smaller object.': ('Выберите объект меньшего размера.', 'בחרו עצם קטן יותר.'),
    'Increase the step or reduce the radius.': (
        'Увеличьте шаг или уменьшите радиус.', 'הגדילו את הצעד או הקטינו את הרדיוס.'),
    'Check the scale.': ('Проверьте масштаб.', 'בדקו את קנה המידה.'),
    'Draw a simple open path inside this mask.': (
        'Проведите внутри маски незамкнутую ось без самопересечений.',
        'שרטטו בתוך המסכה מסלול פתוח שאינו חוצה את עצמו.'),
    'This version failed verification.': ('Версия не прошла проверку целостности.', 'בדיקת הגרסה נכשלה.'),
    'Suggested axis': ('Предложенная ось', 'ציר מוצע'),
    'Trace from review': ('Проверенная трасса', 'מסלול מהבדיקה'),
    'Region line': ('Линия из областей', 'קו מאזורי עניין'),
    'Manual axis': ('Ручная ось', 'ציר ידני'),
    'Step, px': ('Шаг, px', 'צעד, פיקסלים'),
    'Radius, px': ('Радиус, px', 'רדיוס, פיקסלים'),
    'Whole plane': ('Вся плоскость', 'כל המישור'),
    'Include brightness gradients from the full source plane.': (
        'Включить градиенты яркости всей исходной плоскости.', 'כללו מפלי בהירות של מישור המקור כולו.'),
    'Calculate': ('Рассчитать', 'חישוב'),
    'Confirm and save…': ('Подтвердить и сохранить…', 'אישור ושמירה…'),
    'Confirm this path as one fiber and save the projected measurements?': (
        'Подтвердить этот путь как одно волокно и сохранить измерения проекции?',
        'לאשר מסלול זה כסיב אחד ולשמור את מדידות ההיטל?'),
    'Save graph': ('Сохранить граф', 'שמירת גרף'),
    'Export…': ('Экспорт…', 'ייצוא…'),
    'Close fiber': ('Закрыть', 'סגירה'),
    'Discard unsaved changes?': ('Отменить несохранённые изменения?', 'לוותר על שינויים שלא נשמרו?'),
    'Use a manual path or save the graph.': (
        'Задайте путь вручную или сохраните граф.', 'בחרו מסלול ידני או שמרו את הגרף.'),
    'Disconnected mask': ('Маска с разрывами', 'מסכה מנותקת'),
    'Loop or hole': ('Цикл или отверстие', 'לולאה או חור'),
    'Branching': ('Есть ветвления', 'יש הסתעפויות'),
    'No unique axis': ('Нет однозначной оси', 'אין ציר חד־משמעי'),
    'Check the class or crossing': ('Проверьте класс или пересечение', 'בדקו את המחלקה או את ההצטלבות'),
    'Shape requires review': ('Форма требует проверки', 'נדרשת בדיקת הצורה'),
    'Clipping possible': ('Возможна обрезка', 'ייתכן קיטום'),
    'Added pixels unknown': ('Нет карты достроек', 'חסרה מפת תוספות'),
    'Graph': ('Граф', 'גרף'),
    'Branches and nodes': ('Ветви и узлы', 'ענפים וצמתים'),
    'Branch': ('Ветвь', 'ענף'),
    'Node A': ('Узел A', 'צומת A'),
    'Node B': ('Узел B', 'צומת B'),
    'Ends {e}  ·  Junctions {j}  ·  Cycles {c}  ·  Components {n}': (
        'Концы {e}  ·  Узлы ветвления {j}  ·  Циклы {c}  ·  Компоненты {n}',
        'קצוות {e}  ·  הסתעפויות {j}  ·  מחזורים {c}  ·  רכיבים {n}'),
    'Branch lengths describe the skeleton. Their sum is not a fiber measurement.': (
        'Длины ветвей относятся к скелету. Сумма длин не определяет длину волокна.',
        'אורכי הענפים מתארים את השלד. הסכום אינו אורך של סיב.'),
    'Orientation': ('Ориентация', 'כיווניות'),
    'Axis, px': ('Ось, px', 'ציר, px'),
    'Axis, µm': ('Ось, мкм', 'ציר, µm'),
    'Crop': ('Фрагмент', 'מקטע'),
    'Plane': ('Плоскость', 'מישור'),
    'Angle': ('Угол', 'זווית'),
    'Shares in % · Axis by length · Brightness by gradient energy, including background · 0° along X, 90° up': (
        'Доли в % · Ось взвешена по длине · Яркость по энергии градиента с фоном · 0° вдоль X, 90° вверх',
        'אחוזים · ציר לפי אורך · בהירות לפי אנרגיית הגרדיאנט כולל הרקע · 0° לאורך X, ‏90° מעלה'),
    'Comparison': ('Сравнение', 'השוואה'),
    'Manual reference': ('Ручной эталон', 'ייחוס ידני'),
    'Reference length': ('Эталон длины', 'אורך ייחוס'),
    'Reference median width': ('Эталон медианы ширины', 'חציון רוחב לייחוס'),
    'Difference = measured value − reference': ('Разность = измерение − эталон', 'הפרש = מדידה פחות ייחוס'),
    'Path length': ('Длина оси', 'אורך הציר'),
    'Chord': ('Хорда', 'מיתר'),
    'Tortuosity': ('Извилистость', 'פתלתלות'),
    'Median width': ('Медиана ширины', 'חציון רוחב'),
    'Valid sections': ('Принято сечений', 'חתכים תקינים'),
    'Check the axis, then calculate.': ('Проверьте ось и нажмите «Рассчитать».', 'בדקו את הציר ולחצו על חישוב.'),
    'Graph only': ('Только граф', 'גרף בלבד'),
    'Measurement scale': ('Масштаб измерений', 'קנה מידה של המדידה'),
    'Confirmed axis': ('Подтверждённая ось', 'ציר מאושר'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})

REASONS = dict(disconnected='Disconnected mask', cycle='Loop or hole', junction='Branching',
               review_class='Check the class or crossing', review_shape='Shape requires review')
METHODS = dict(suggested='Suggested axis', manual='Manual axis', roi='Region line', trace='Trace from review')
