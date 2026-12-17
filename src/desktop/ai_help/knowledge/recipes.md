# SoLoData · v1 · recipes

## en · Why a batch recipe JSON can be rejected

A recipe stores data in a fixed action sequence. Select the source region, optionally correct the background and filter, apply a threshold, optionally use morphology, find components, optionally review, then measure the original signal and export. The loader rejects reordered actions, unknown actions or keys, duplicate keys and unsupported versions before processing. The format has no executable macros.

## ru · Почему программа отклоняет JSON пакетного рецепта

Рецепт хранит параметры обработки в фиксированном порядке действий. После выбора области идут коррекция фона и фильтр, пороговая обработка, морфология, выделение компонент, проверка, измерение исходного сигнала и экспорт. Коррекцию фона, фильтр, морфологию и проверку можно пропустить. При загрузке программа отклоняет перестановку действий, неизвестные действия и поля, повторяющиеся ключи и неподдерживаемые версии. Формат не поддерживает исполняемые макросы.

## he · מדוע קובץ JSON של מתכון לעיבוד באצווה עשוי להידחות

מתכון שומר נתונים ברצף פעולות קבוע. לאחר בחירת האזור באים תיקון רקע וסינון, קביעת סף, מורפולוגיה, איתור רכיבים, בדיקה, מדידת האות המקורי וייצוא. אפשר לדלג על תיקון הרקע, הסינון, המורפולוגיה והבדיקה. בעת הטעינה התוכנה דוחה שינויים בסדר הפעולות, פעולות ושדות לא מוכרים, מפתחות כפולים וגרסאות שאינן נתמכות. הפורמט אינו מאפשר הרצת פקודות מאקרו.
