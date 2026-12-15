"""Messages for dataset and annotation identity checks."""
from .i18n import register_translations

TILES_CHANGED = ('The prepared tiles have changed or are incomplete. Restore the original dataset '
                 'or prepare a new version before measuring.')
UNVERIFIED_LABELS = ('The saved annotations cannot be verified. Import the original TXT folder again '
                     'before measuring. An empty TXT confirms there are no objects on that tile.')

register_translations({
    TILES_CHANGED: ('Подготовленные тайлы изменены или сохранены не полностью. Восстановите исходный набор '
                    'или подготовьте новую версию перед измерением.'),
    UNVERIFIED_LABELS: ('Не удалось проверить сохранённую разметку. Перед измерением снова импортируйте '
                        'исходную папку TXT. Пустой TXT подтверждает отсутствие объектов на этом тайле.'),
}, hebrew={
    TILES_CHANGED: ('האריחים שהוכנו השתנו או שחסרים בהם קבצים. יש לשחזר את המערך המקורי '
                    'או להכין גרסה חדשה לפני המדידה.'),
    UNVERIFIED_LABELS: ('לא ניתן לאמת את הסימונים השמורים. לפני המדידה יש לייבא שוב את תיקיית '
                        'קובצי ה־TXT המקורית. קובץ TXT ריק מאשר שאין עצמים באריח הזה.'),
})
