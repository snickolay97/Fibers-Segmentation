# SoLoData · v1 · preparation

## en · Thin fibers disappear or the preview looks black

In Preparation check the channel and plane first. Compare the same patch of the original and the processing preview. The uint16 processing conversion keeps the high byte. For example, values 120 and 240 both become 0, while 256 becomes 1. Gamma cannot recover contrast lost in this conversion. If contrast survives, compare previews with one filter changed at a time and inspect both signal and background. The protective mask guides tile boundaries. Check the final object masks separately before trusting a count.

## ru · Пропали тонкие волокна или предпросмотр выглядит чёрным

В «Подготовке» сначала проверьте канал и плоскость. Сравните один участок исходника и предпросмотра обработки. Для обработки uint16 берётся старший байт. Например, значения 120 и 240 оба превращаются в 0, а 256 превращается в 1. Гамма не восстановит потерянное при этом различие. Если контраст сохранился, меняйте по одному фильтру и сравнивайте сигнал и фон. Защитная маска направляет границы тайлов. Перед подсчётом отдельно проверьте итоговые маски объектов.

## he · סיבים דקים נעלמו או שהתצוגה המקדימה שחורה

בהכנה בדקו תחילה את הערוץ והמישור. השוו את אותו אזור במקור ובתצוגה המקדימה של העיבוד. בעיבוד של uint16 נשמר הבית הגבוה. לדוגמה, גם 120 וגם 240 הופכים ל־0 ואילו 256 הופך ל־1. גאמה אינה יכולה לשחזר את ההבדל שאבד בהמרה. אם נשמר ניגוד, שנו מסנן אחד בכל פעם והשוו את האות ואת הרקע. מסכת ההגנה מנחה את גבולות האריחים. לפני הספירה בדקו בנפרד את מסכות העצמים הסופיות.
