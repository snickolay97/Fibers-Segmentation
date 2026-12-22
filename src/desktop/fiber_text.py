"""Control labels and actionable messages for the fiber workspace."""
from .i18n import register_translations, tr


def length_text(state, px, um):
    units = f'{px:.5g} px'
    if um is not None:
        units = f'{um:.5g} µm  ·  {units}'
    return f"{tr('Fiber length (2D)')}  ·  {tr(state)}\n{units}"

def width_text(summary, preview=False):
    def units(key):
        px, um = summary[key + '_px'], summary[key + '_um']
        if px is None:
            return '—'
        return (f'{um:.5g} µm  ·  ' if um is not None else '') + f'{px:.5g} px'

    ar = summary['fiber_ar_um'] if summary['fiber_ar_um'] is not None else summary['fiber_ar_px']
    median = tr('Median width preview' if preview else 'Median width')
    return (f"{median}  {units('median')}\n"
            f"{tr('Mean width (area / length)')}  {units('mean_width')}\n"
            f"{tr('Fiber AR')}  {ar:.5g}\n"
            f"{tr('Valid sections')}  {summary['accepted']} / {summary['total']}")


_TEXT = {
    'Older report. Calculate again to update widths and AR.': (
        'Старый отчёт. Нажмите «Рассчитать» для обновления ширины и AR.',
        'דוח קודם. לחצו על חישוב לעדכון הרוחב ויחס AR.'),
    'Median width preview': ('Предпросмотр медианы ширины', 'תצוגה מקדימה של חציון הרוחב'),
    'Mean width (area / length)': ('Средняя ширина (площадь / длина)', 'רוחב ממוצע (שטח / אורך)'),
    'Fiber AR': ('AR волокна', 'יחס אורך לרוחב הסיב'),
    'Fiber AR = length / mean width. Check that the axis spans one complete fiber.': (
        'AR волокна = длина / средняя ширина. Проверьте, что ось проходит по всему волокну.',
        'יחס אורך לרוחב הסיב = אורך חלקי רוחב ממוצע. ודאו שהציר עובר לאורך סיב שלם אחד.'),
    'Show steps': ('Показать шаги', 'הצגת השלבים'),
    'Fiber length (2D)': ('Длина волокна (2D)', 'אורך סיב (2D)'),
    'Axis estimate': ('Оценка по оси', 'אומדן לפי הציר'),
    'Axis preview': ('Предпросмотр оси', 'תצוגה מקדימה של הציר'),
    'Check the axis in Fiber…': ('Проверьте ось в «Волокно…»', 'בדקו את הציר בחלון סיב…'),
    'Length unavailable · Open Fiber… for details': (
        'Длина недоступна · Подробности в «Волокно…»', 'האורך אינו זמין · לפרטים פתחו סיב…'),
    'No valid width sections. Length follows the axis.': (
        'Нет сечений для медианы. Длина рассчитана по оси. Средняя ширина равна площади, делённой на длину.',
        'אין חתכים תקינים לחציון. האורך מחושב לאורך הציר והרוחב הממוצע הוא השטח חלקי האורך.'),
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
