"""Localized captions for the model evaluation charts."""

from .hebrew import HEBREW_TRANSLATIONS
from .i18n import register_translations, tr


SPLIT_WARNING_STYLE = ('QLabel { background: #fff3cf; color: #5b3a00; '
                       'border: 1px solid #c58b16; padding: 8px; }')


_TEXT = {
    'Data charts…': ('Графики данных…', 'תרשימי נתונים…'),
    'Performance charts…': ('Графики качества…', 'תרשימי ביצועים…'),
    'Help for this chart': ('Справка по этому графику', 'עזרה לתרשים זה'),
    'Exported chart labels use English in the Hebrew interface. The explanations above remain in Hebrew.': (
        'В интерфейсе на иврите подписи экспортируемых графиков даны по-английски. Пояснения выше остаются на иврите.',
        'בממשק העברי, הכיתוב בתרשימים המיוצאים הוא באנגלית. ההסברים למעלה נשארים בעברית.'),
    'Object class': ('Класс объекта', 'מחלקת העצם'),
    'Number of reviewed objects': ('Число объектов с ручным классом', 'מספר עצמים שסווגו ידנית'),
    'Reviewed objects': ('Объекты с ручным классом', 'עצמים שסווגו ידנית'),
    'No test set — demonstration only': ('Тестовой выборки нет — только демонстрация', 'אין קבוצת בדיקה — הדגמה בלבד'),
    'Only one independent TIFF/experiment group is available (n=1).': (
        'Доступна только одна независимая группа TIFF/эксперимента (n=1).',
        'זמינה רק קבוצה עצמאית אחת של TIFF או ניסוי (n=1).'),
    'Add reviewed objects from independent TIFFs/experiments and confirm their groups. For a same-source check, explicitly select Stratified objects; it does not test new sources.': (
        'Добавьте объекты с ручными классами из независимых TIFF/экспериментов и подтвердите их группы. Для проверки на тех же снимках явно выберите разбиение по объектам; это не тест на новых источниках.',
        'הוסיפו עצמים שסווגו ידנית מקובצי TIFF או ניסויים עצמאיים ואשרו את הקבוצות. לבדיקה באותם מקורות, בחרו במפורש חלוקה לפי עצמים; זו אינה בדיקה על מקורות חדשים.'),
    'No test set is available for this plan.': ('Для этого плана тестовая выборка недоступна.', 'אין קבוצת בדיקה זמינה לתוכנית זו.'),
    'All available objects are used for demonstration training; no held-out test is drawn.': (
        'Все доступные объекты используются для демонстрационного обучения; отложенный тест не показан, потому что его нет.',
        'כל העצמים הזמינים משמשים לאימון הדגמה; לא מוצג חלק בדיקה מוחזק בצד, כי אין כזה.'),
    'Split unavailable': ('Разбиение недоступно', 'החלוקה אינה זמינה'),
    'Adjust the selected groups/classes or K in Split plan, then preview again.': (
        'Проверьте выбранные группы, классы и K в плане разбиения, затем повторите проверку плана.',
        'בדקו את הקבוצות, המחלקות ו־K בתוכנית החלוקה, ואז הציגו שוב את התוכנית.'),
    'Train demonstration (no test)': ('Обучить демонстрацию (без теста)', 'אימון הדגמה (ללא בדיקה)'),
    'Same-source object check': ('Проверка объектов на тех же снимках', 'בדיקת עצמים באותם מקורות'),
    'Feature': ('Признак', 'תכונה'),
    'Feature value': ('Значение признака', 'ערך התכונה'),
    'Area [source px²]': ('Площадь [исходные пиксели²]', 'שטח [פיקסלי מקור בריבוע]'),
    'Area [µm²]': ('Площадь [мкм²]', 'שטח [מיקרומטר בריבוע]'),
    'Equivalent-ellipse axis ratio': ('Отношение осей эквивалентного эллипса', 'יחס צירי האליפסה השקולה'),
    'Solidity [area / convex-hull area]': ('Solidity [площадь / площадь выпуклой оболочки]', 'מוצקות [שטח / שטח המעטפת הקמורה]'),
    'Euler number [components − holes]': ('Число Эйлера [компоненты − отверстия]', 'מספר אוילר [רכיבים פחות חורים]'),
    'Skeleton endpoints [count]': ('Концы скелета [число]', 'קצות שלד [מספר]'),
    'Branch pixels [count]': ('Пиксели ветвления [число]', 'פיקסלי הסתעפות [מספר]'),
    'Particle fraction p': ('Доля частиц p', 'שיעור החלקיקים p'),
    'Impurity': ('Неоднородность классов', 'אי־טוהר'),
    'Two-class illustration: particles versus fibers': ('Пример двух классов: частицы и волокна', 'דוגמה לשתי מחלקות: חלקיקים וסיבים'),
    'Majority-class baseline': ('Прогноз частого класса', 'תחזית המחלקה השכיחה'),
    'Decision tree': ('Дерево решений', 'עץ החלטה'),
    'Test macro-F1': ('Macro-F1 на тесте', 'macro-F1 בבדיקה'),
    'Recall [correct / true-class objects]': ('Полнота [верные прогнозы / объекты ручного класса]', 'כיסוי [נכונים / עצמים במחלקה האמיתית]'),
    'Mean decrease in test macro-F1 (±1 SD)': ('Среднее снижение macro-F1 на тесте (±1 СО)', 'ירידה ממוצעת ב־macro-F1 בבדיקה (סטיית תקן אחת)'),
    'Class counts': ('Число объектов по классам', 'מספר עצמים לפי מחלקה'),
    'Train and test counts': ('Классы в обучении и тесте', 'מחלקות באימון ובבדיקה'),
    'Features by class': ('Признаки по классам', 'תכונות לפי מחלקה'),
    'Impurity criteria': ('Критерии информативности', 'מדדי אי־טוהר'),
    'Per-class recall': ('Полнота по классам', 'כיסוי לפי מחלקה'),
    'Permutation importance': ('Перестановочная важность', 'חשיבות לפי ערבוב'),
    'Reviewed objects: {count}. Pearson r measures linear association. A dash marks an undefined coefficient.': (
        'Объектов с ручным классом — {count}. Корреляция Пирсона r измеряет линейную связь. Прочерк обозначает неопределённый коэффициент.',
        'מספר העצמים שסווגו ידנית הוא {count}. המתאם r של פירסון מודד קשר ליניארי. מקף מציין מקדם שאינו מוגדר.'),
    'Counts include all reviewed objects in the preview. A zero means the class is absent.': (
        'Включены все объекты предпросмотра с ручной меткой. Ноль означает отсутствие класса.',
        'הספירות כוללות את כל העצמים שסווגו ידנית בתצוגה המקדימה. אפס מציין שמחלקה חסרה.'),
    'Blue shows training counts and orange shows test counts.': (
        'Синим показано обучение, оранжевым — тест.',
        'כחול מציין את מספר העצמים באימון וכתום את מספרם בבדיקה.'),
    'No valid split is available. See Split plan for the reason.': (
        'Допустимого разбиения нет. Причина указана в плане разбиения.',
        'אין חלוקה תקינה. הסיבה מופיעה בתוכנית החלוקה.'),
    'Feature histograms use the same bin edges for all classes in the selected group.': (
        'На гистограмме признака границы интервалов общие для всех классов выбранной группы.',
        'ההיסטוגרמות משתמשות באותם גבולות תאים לכל המחלקות בקבוצה שנבחרה.'),
    'Imagine a group of 10 objects. At p = 0.2 there are 2 particles and 8 fibers. The curves show three ways to describe the class mix.': (
        'Представьте группу из 10 объектов. При p = 0,2 в ней 2 частицы и 8 волокон. Три кривые по-разному описывают, насколько смешаны классы.',
        'דמיינו קבוצה של 10 עצמים. כאשר p = 0.2 יש בה 2 חלקיקים ו־8 סיבים. שלוש העקומות מתארות בדרכים שונות עד כמה המחלקות מעורבבות.'),
    'Higher macro-F1 is better. The displayed test score averages F1 across the classes present in the test set.': (
        'Чем выше macro-F1, тем лучше. На графике усреднены F1 по классам, представленным в тесте.',
        'ערך macro-F1 גבוה יותר עדיף. הציון בתרשים הוא ממוצע F1 על פני המחלקות שמופיעות בבדיקה.'),
    'Recall is the fraction of correctly predicted objects within each true class. n is the test support.': (
        'Полнота — доля верных прогнозов среди объектов данного ручного класса. n — число таких объектов в тесте.',
        'כיסוי הוא שיעור התחזיות הנכונות מתוך העצמים במחלקה האמיתית. n הוא מספר העצמים מאותה מחלקה בבדיקה.'),
    'Random Forest on the test set. Bars show mean macro-F1 decrease after shuffling a feature, with ±1 standard deviation over shuffles.': (
        'Случайный лес на тесте. Показано среднее снижение macro-F1 после перемешивания признака и ±1 стандартное отклонение по перестановкам.',
        'יער אקראי בחלק הבדיקה. העמודות מציגות ירידה ממוצעת ב־macro-F1 לאחר ערבוב תכונה וסטיית תקן אחת לכל כיוון על פני הערבובים.'),
    'No test scores are available for this evaluation.': (
        'Для этой оценки нет тестовых метрик.', 'אין ציוני בדיקה להערכה זו.'),
    'Permutation importance was not recorded for this evaluation.': (
        'В этой оценке перестановочная важность не сохранена.', 'חשיבות לפי ערבוב לא נשמרה בהערכה זו.'),
}

register_translations({key: values[0] for key, values in _TEXT.items()},
                      hebrew={key: values[1] for key, values in _TEXT.items()})


SOURCE_WARNING = 'Source independence is unverified. Check TIFF copies and experiment groups before interpreting scores.'
SOURCE_SCOPE = 'Source independence is unverified'


def unverified_sources(payload):
    """Old table reports did not record whether source identities could be matched."""
    plan = payload.get('plan')
    if not plan or not plan.get('test') or plan.get('split_mode') == 'object':
        return False
    return (plan.get('source_identity_verified') is False
            or ('source_identity_verified' not in plan and 'training_file' in payload.get('snapshot', {})))


def split_warning(payload, *, language=None):
    """Explain the actual planner outcome without inventing a data-size cause."""
    def local(text):
        # Older reports persist localized planner errors. Recover their exact
        # registered meaning when the UI or the plot-label language changes.
        canonical = next((key for key, value in HEBREW_TRANSLATIONS.items() if value == text), text)
        return tr(canonical, language=language)
    plan = payload.get('plan')
    if plan is None:
        return (local('Split unavailable'),
                local(payload.get('plan_error')) if payload.get('plan_error') else local('No valid split is available. See Split plan for the reason.'),
                local('Adjust the selected groups/classes or K in Split plan, then preview again.'))
    if plan.get('demo') or not plan.get('test'):
        groups = {row['group'] for row in payload['snapshot']['rows']}
        reason = ('Only one independent TIFF/experiment group is available (n=1).'
                  if len(groups) == 1 and plan.get('split_mode', 'group') == 'group'
                  else 'No test set is available for this plan.')
        return (local('No test set — demonstration only'), local(reason),
                local('Add reviewed objects from independent TIFFs/experiments and confirm their groups. For a same-source check, explicitly select Stratified objects; it does not test new sources.'))
    return (local(SOURCE_WARNING),) if unverified_sources(payload) else ()
