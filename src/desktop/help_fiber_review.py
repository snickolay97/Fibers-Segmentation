"""Check fiber-specific pitfalls in new replies and previously stored explanations."""

import re

from .fiber_help import _GUIDE, _OBJECTS, _WIDTH
from .help_workflows import workflow
from .i18n import tr


_EXPORT = (
    '1. In Objects → Features select the measured object. Open Fiber… → Open version… and choose the confirmed axis matching this mask and scale.\n'
    '2. For comparison, open Comparison. Select matching units first, then enter Reference length. The difference is measured minus reference. After a change use Confirm and save… again. Skip this step to export unchanged data.\n'
    '3. Click Export… inside Fiber and choose a destination. Check summary.csv for length, widths and Fiber AR, and sections.csv for individual sections. Keep the version folder together. Results exports a separate table.',
    '1. В «Объекты → Признаки» выберите измеренный объект. Откройте «Волокно… → Открыть версию…» и выберите подтверждённую ось для этой маски и масштаба.\n'
    '2. На вкладке «Сравнение» сначала выберите единицы эталона, затем введите его длину. Разность равна измеренной длине за вычетом эталона. После изменения эталона нажмите «Подтвердить и сохранить…». Для экспорта без изменений пропустите этот шаг.\n'
    '3. Нажмите «Экспорт…» в окне волокна и выберите место назначения. Проверьте длину, ширину и AR в summary.csv, отдельные сечения в sections.csv. Храните файлы версии вместе. Из «Результатов» выгружается другая таблица.',
    '1. בעצמים ← מאפיינים בחרו עצם שנמדד. בסיב… בחרו פתיחת גרסה… ובחרו את הציר המאושר למסכה ולקנה המידה האלה.\n'
    '2. בהשוואה בחרו תחילה יחידות והזינו אורך ייחוס. ההפרש הוא האורך הנמדד פחות הייחוס. לאחר שינוי הייחוס בחרו אישור ושמירה… שוב. לייצוא ללא שינוי דלגו על שלב זה.\n'
    '3. בחרו ייצוא… בחלון הסיב ובחרו יעד. בדקו אורך, רוחב ויחס AR בקובץ summary.csv וחתכים בקובץ sections.csv. שמרו את התיקייה בשלמותה. טבלת התוצאות נפרדת.',
)


def check_fiber(question, answer, language):
    """Prefer verified localized instructions when an answer contradicts the manual."""
    if language not in ('en', 'ru', 'he'):
        return answer
    i = ('en', 'ru', 'he').index(language)
    kind = workflow(question)
    if language == 'he':
        for title in ('Confirm mask and class', 'Confirm and save…', 'Show steps', 'Fiber length (2D)',
                      'Open version…', 'Calculate', 'Draw contour'):
            answer = answer.replace(title, tr(title, language=language))
    if language == 'ru':
        answer = answer.replace('эквивалентному эллипсу той же площади', 'эквивалентному эллипсу')
    text = answer.casefold().replace('*', '')
    if kind == 'report':
        opened = re.search(r'open version|открыть версию|פתיחת גרסה', text)
        edited = re.search(r'\bcalculate\b|рассчитать|enter your reference|введите эталон', text)
        if not opened or (edited and edited.start() < opened.start()) or 'measurements.xlsx' in text:
            return _EXPORT[i]
    if kind == 'legacy' and (not re.search(r'pixel|пиксел|פיקסל', text) or re.search(
            r'section itself was manually|повторный расч[её]т.{0,60}не включит|cannot recalculate', text)):
        return _WIDTH[i] + '\n\n' + _GUIDE[i]
    if kind == 'card' and not re.search(r'automatic.*estimat|proposed.axis|оценк|אומדן', text):
        return _WIDTH[i]
    if (kind == 'publish' or ('מסכה ידנית' in text and 'ללא סרגל' in question)) and (
            'fiber' in text or 'волок' in text or 'סיב' in text):
        if not re.search(r'\byes\b|\bда\b|\bכן\b', text) or re.search(
                r'פרסום תוצאת המדידה|open masks → automatic|перейдите в автоматический', text):
            return _OBJECTS[i] + '\n\n' + _WIDTH[i] + '\n\n' + _GUIDE[i]
    if re.search(r'mean width is based (?:only )?on accepted|средн\w* ширин\w* (?:зависит от|по) принят', text):
        return _WIDTH[i] + '\n\n' + _GUIDE[i]
    return answer
