# SoLoData · v1 · preparation

## en · Thin fibers disappear or the preview looks black

To brighten dark areas before tiling, open Preparation → Choose filters, turn on Gamma correction and adjust Gamma. This is a power-law curve. A value of 1 leaves brightness unchanged. Above 1, both faint signal and background brighten. Compare the same region in the image preview. The separate Brightness (gamma) tool in the tile editor changes pixels in an existing tile. Display levels only adjust the view.

In Preparation check the channel and plane first. Compare the same patch of the original and the processing preview. The uint16 processing conversion keeps the high byte. For example, values 120 and 240 both become 0, while 256 becomes 1. Gamma cannot recover contrast lost in this conversion. If contrast survives, compare previews with one filter changed at a time and inspect both signal and background. The protective mask guides tile boundaries. Check the final object masks separately before trusting a count.

## ru · Пропали тонкие волокна или предпросмотр выглядит чёрным

Для степенного осветления тёмных участков перед нарезкой откройте «Подготовка → Выбор фильтров», включите «Гамма-коррекция» и настройте поле «Гамма». Значение 1 оставляет яркость без изменений. Выше 1 светлеют и слабый сигнал, и фон. Сравните один и тот же участок в предпросмотре снимка. Отдельный инструмент «Яркость (гамма)» редактора меняет пиксели уже готового тайла. Уровни просмотра влияют только на отображение.

В «Подготовке» сначала проверьте канал и плоскость. Сравните один участок исходника и предпросмотра обработки. Для обработки uint16 берётся старший байт. Например, значения 120 и 240 оба превращаются в 0, а 256 превращается в 1. Гамма не восстановит потерянное при этом различие. Если контраст сохранился, меняйте по одному фильтру и сравнивайте сигнал и фон. Защитная маска направляет границы тайлов. Перед подсчётом отдельно проверьте итоговые маски объектов.

## he · סיבים דקים נעלמו או שהתצוגה המקדימה שחורה

כדי להבהיר אזורים כהים לפני החיתוך לאריחים פתחו את ״הכנה ← בחירת מסננים״, הפעילו ״תיקון גאמה״ וכוונו את ״גאמה״. זו עקומת חזקה. בערך 1 הבהירות נשארת ללא שינוי. מעל 1 מתבהרים גם האות החלש וגם הרקע. השוו את אותו אזור בתצוגה המקדימה. כלי הבהירות הנפרד בעורך האריחים משנה פיקסלים באריח קיים. רמות התצוגה משפיעות רק על התצוגה.

בהכנה בדקו תחילה את הערוץ והמישור. השוו את אותו אזור במקור ובתצוגה המקדימה של העיבוד. בעיבוד של uint16 נשמר הבית הגבוה. לדוגמה, גם 120 וגם 240 הופכים ל־0 ואילו 256 הופך ל־1. גאמה אינה יכולה לשחזר את ההבדל שאבד בהמרה. אם נשמר ניגוד, שנו מסנן אחד בכל פעם והשוו את האות ואת הרקע. מסכת ההגנה מנחה את גבולות האריחים. לפני הספירה בדקו בנפרד את מסכות העצמים הסופיות.
