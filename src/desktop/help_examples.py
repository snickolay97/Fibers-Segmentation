"""Local, language-specific illustrations for steps outside the current main window."""

import json
from pathlib import Path
import re

from .fiber_help import STEPS
from .help_workflows import workflow
from .qt import QtCore, QtGui


_ROOT = Path(__file__).parent / 'assets' / 'guides'
_CAPTIONS = {
    **dict(STEPS),
    'save_button': (
        'Check the path and choose Confirm and save… to record a new version.',
        'Проверьте ось и нажмите «Подтвердить и сохранить…», чтобы записать новую версию.',
        'בדקו את הנתיב ובחרו אישור ושמירה… לשמירת גרסה חדשה.'),
    'confirm_path': (
        'Confirm only if this path follows one complete fiber.',
        'Подтвердите, только если путь проходит по одному целому волокну.',
        'אשרו רק אם הנתיב עוקב אחרי סיב שלם אחד.'),
    'polyline': (
        'Choose Polyline ruler. Click along the curve and finish with Enter or a double click.',
        'Выберите «Ломаная линейка». Отметьте точки вдоль изгиба, завершите двойным щелчком или Enter.',
        'בחרו סרגל קו שבור. סמנו נקודות לאורך העיקול וסיימו בלחיצה כפולה או Enter.'),
    'charts_window': (
        'Open the charts window. Return to Results for table export.',
        'Откройте графики в отдельном окне. Для экспорта таблицы вернитесь в «Результаты».',
        'פתחו את התרשימים בחלון נפרד. לייצוא הטבלה חזרו לתוצאות.'),
    'return_card': (
        'Close Fiber. Verify the confirmed length and widths on the same object in Features.',
        'Закройте окно волокна. В «Признаках» проверьте подтверждённую длину и ширину того же объекта.',
        'סגרו את חלון הסיב. בדקו את האורך והרוחב המאושרים של אותו עצם במאפיינים.'),
    'dimensions': (
        'Read length, median width, mean width and Fiber AR on the selected object card. Check the axis status.',
        'Посмотрите длину, медиану, среднюю ширину и AR в карточке выбранного объекта. Проверьте статус оси.',
        'קראו בכרטיס העצם את האורך, חציון הרוחב, הרוחב הממוצע ויחס AR. בדקו את מצב הציר.'),
    'publish': (
        'If prompted, Yes measures all reviewed objects in this region. Cancel returns to Masks.',
        'Если появится запрос, «Да» передаст в измерения все проверенные объекты области. «Отмена» вернёт к маскам.',
        'אם מופיעה בקשה, כן מעביר למדידה את כל העצמים שנבדקו באזור. ביטול מחזיר למסכות.'),
    'restore_version': (
        'Open version… and select the confirmed axis for this mask and scale.',
        'Нажмите «Открыть версию…» и выберите подтверждённую ось для этой маски и масштаба.',
        'פתחו גרסה ובחרו את הציר המאושר למסכה ולקנה המידה האלה.'),
    'compare_tab': ('Open Comparison.', 'Откройте «Сравнение».', 'פתחו השוואה.'),
    'units': ('Choose the reference units.', 'Выберите единицы эталона.', 'בחרו יחידות לערך הייחוס.'),
    'reference': (
        'Enter the reference length. The difference is measured minus reference. Save the change as a new version.',
        'Введите длину эталона. Разность равна измеренной длине за вычетом эталона. Сохраните новую версию.',
        'הזינו אורך ייחוס. ההפרש הוא הערך הנמדד פחות הייחוס. שמרו גרסה חדשה.'),
    'export_fiber': (
        'Export… copies the saved version. Check summary.csv and sections.csv in the new folder.',
        'Нажмите «Экспорт…» для сохранённой версии. Проверьте summary.csv и sections.csv в новой папке.',
        'בחרו ייצוא… לגרסה שנשמרה. בדקו את summary.csv ואת sections.csv בתיקייה החדשה.'),
    'graph_button': (
        'For an ambiguous path choose Save graph to keep branches without reporting one fiber length.',
        'Если путь неоднозначен, «Сохранить граф» запишет ветви без расчёта единой длины.',
        'כשהנתיב אינו חד משמעי שמרו את הגרף לתיעוד הענפים ללא אורך סיב יחיד.'),
    'reset_axis': (
        'Suggested axis restores the initial path. Calculate again after changing the axis.',
        '«Предложенная ось» возвращает исходный путь. После изменения оси повторите расчёт.',
        'הציר המוצע משחזר את הנתיב הראשוני. חשבו מחדש לאחר שינוי הציר.'),
    'profile': (
        'Compare normal width with twice the distance to background. Red marks excluded sections.',
        'Сравните ширину по нормали с удвоенным расстоянием до фона. Красным отмечены исключённые сечения.',
        'השוו רוחב בניצב לציר למרחק הכפול לרקע. אדום מסמן חתכים שנפסלו.'),
    'outline': (
        'In Working area mark at least three points around the area to keep.',
        'В режиме «Рабочая область» задайте минимум три точки вокруг нужной области.',
        'באזור עבודה סמנו לפחות שלוש נקודות סביב האזור שיישמר.'),
    'border': (
        'Clear Exclude boundary tiles to keep tiles crossing the outline. Select it to include them in review.',
        'Снимите флажок, чтобы оставить пограничные тайлы. Включите его, чтобы добавить их к кандидатам.',
        'בטלו את הסימון לשמירת אריחי הגבול. סמנו אותו כדי להוסיף אותם לבדיקה.'),
    'scan': ('Choose Review tiles.', 'Нажмите «Проверить тайлы».', 'בחרו בדיקת אריחים.'),
    'boundaries': (
        'Toggle Tile boundaries to see all outlines. The selection stays unchanged.',
        'Включите «Границы тайлов», чтобы увидеть все контуры. Выбор не изменится.',
        'הפעילו גבולות האריחים להצגת כל הגבולות ללא שינוי הבחירה.'),
    'candidates': (
        'Click an active tile on the map to toggle it. Orange tiles are marked for exclusion.',
        'Щелчок по активному тайлу меняет его выбор. Оранжевым отмечены кандидаты на исключение.',
        'לחצו על אריח פעיל במפה לשינוי הבחירה. אריחים כתומים מסומנים להחרגה.'),
    'apply_tiles': (
        'Check the list before excluding checked tiles. You can later restore them under Excluded.',
        'Сверьте список перед исключением отмеченных тайлов. Вернуть их можно из списка «Исключённые».',
        'בדקו את הרשימה לפני החרגת האריחים המסומנים. ניתן להחזירם מרשימת המוחרגים.'),
}


def captions(language):
    index = ('en', 'ru', 'he').index(language)
    return {key: value[index] for key, value in _CAPTIONS.items()}


def sequence(ids, question):
    """Expand trusted main-window anchors locally, beyond the model's eight-ID limit."""
    route = list(ids)
    kind = workflow(question)
    if route and route[-1] == 'fiber' and 'objects_features' not in route:
        route.insert(-1, 'objects_features')
    if 'objects_features' in route:
        pos = route.index('objects_features') + 1
        if kind == 'publish' or 'mask_confirm' in route:
            route.insert(pos, 'publish')
            pos += 1
        if 'fiber' not in route and (kind in ('card', 'publish') or route[-1] == 'objects_features'):
            route.insert(pos, 'dimensions')
    if not route:
        return route
    if 'charts' in route and re.search(r'открыть график|open charts|לפתוח.*תרשימ', question, re.I):
        route.insert(route.index('charts') + 1, 'charts_window')
    if route[-1] == 'mask_ruler' and re.search(r'ломан|polyline|изогнут|קו שבור', question, re.I):
        return route + ['polyline']
    if route[-1] == 'wall_review':
        if re.search(r'границ[ыау] (?:всех )?тайл|tile boundaries|גבולות האריחים', question, re.I):
            return route + ['boundaries']
        return route + ['outline', 'border', 'scan', 'boundaries', 'candidates', 'apply_tiles']
    if route[-1] != 'fiber' or 'objects_features' not in route:
        return route
    if kind == 'report':
        route.append('restore_version')
        if re.search(r'compar|reference|сравн|эталон|השווא|ייחוס', question, re.I):
            route.extend(('compare_tab', 'units', 'reference', 'save_button', 'confirm_path'))
        return route + ['export_fiber']
    if re.search(r'no suggested axis|splits|нет оси|разветв|הסתעפות', question, re.I):
        return route + ['canvas', 'graph_button']
    if re.search(r'поправ|вернуть первонач|adjust|restore.*axis|לתקן', question, re.I):
        return route + ['canvas', 'reset_axis', 'calculate', 'length']
    if re.search(r'edt|width curves|кривые ширины', question, re.I):
        return route + ['calculate', 'profile']
    if re.search(r'сохранить граф|save graph|שמירת גרף', question, re.I):
        return route + ['graph_button', 'calculate', 'save_button', 'confirm_path']
    return route + [key for key, _ in STEPS] + ['confirm_path', 'return_card']


def example(language, key):
    """Read only packaged assets. No project data or external paths enter this lookup."""
    if language not in ('en', 'ru', 'he'):
        return None
    root = _ROOT / language
    try:
        name, x, y, width, height = json.loads((root / 'targets.json').read_text('utf8'))[key]
        if not re.fullmatch('[a-z]+', name):
            return None
        image = QtGui.QImage(str(root / (name + '.png')))
        rect = QtCore.QRect(x, y, width, height)
        if image.rect().contains(rect) and not rect.isEmpty():
            return image, QtCore.QRectF(rect)
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return None
