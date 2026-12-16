"""Localized wording for the classical segmentation preview and recovery paths."""
from .i18n import register_translations

TITLE = 'Classic layers and particles'
LAYERS = dict(source='Original signal', preparation='Preparation · current',
              factory='Preparation · factory', background='Estimated background',
              filtered='Filtered signal', threshold='Threshold mask', mask='Selected particles',
              overlay='Mask on original', comparison='A pink · B green · both blue', reference='Pinned A')
ERRORS = {
    'classic_limit': 'Reduce the region or filter radius. Use a smaller tile if necessary.',
    'classic_image': 'Check the native grid, bit depth and mask size.',
    'classic_range': 'Check the lower and upper bounds for signal and area.',
    'classic_parameters': 'Check the layer parameters.',
    'classic_particles': 'Too many particles. Reduce the region or adjust the threshold.',
    'classic_threshold': 'The automatic cutoff is undefined. Choose a manual range.',
    'classic_region': 'Choose a region containing valid pixels.',
    'classic_changed': 'The source or active tile changed. Reopen or reimport it.',
    'classic_binary': 'Choose a binary TIFF with zero outside the valid grid.',
}
_TEXT = {
    'Cancel': ('Отмена', 'ביטול'),
    TITLE: ('Слои и анализ частиц', 'שכבות וניתוח חלקיקים'),
    LAYERS['source']: ('Исходный сигнал', 'עוצמת המקור'),
    LAYERS['preparation']: ('Подготовка · текущая', 'הכנה · נוכחית'),
    LAYERS['factory']: ('Подготовка · заводская', 'הכנה · ברירת מחדל'),
    LAYERS['background']: ('Оценённый фон', 'רקע משוער'),
    LAYERS['filtered']: ('После фильтра', 'לאחר סינון'),
    LAYERS['threshold']: ('Пороговая маска', 'מסכת סף'),
    LAYERS['mask']: ('Отобранные частицы', 'חלקיקים שנבחרו'),
    LAYERS['overlay']: ('Маска на исходнике', 'מסכה על המקור'),
    LAYERS['comparison']: ('A розовый · B зелёный · оба синие', 'A ורוד · B ירוק · שניהם כחולים'),
    LAYERS['reference']: ('Закреплённая A', 'מסכה A קבועה'),
    'Region · Shift + drag': ('Область · Shift + протянуть', 'אזור · Shift וגרירה'),
    'Width in pixels': ('Ширина в пикселях', 'רוחב בפיקסלים'),
    'Height in pixels': ('Высота в пикселях', 'גובה בפיקסלים'),
    'Select a source region up to {size} × {size} px.': (
        'Выберите область исходника до {size} × {size} px.', 'בחרו אזור מקור עד {size} × {size} פיקסלים.'),
    'Entire field': ('Весь участок', 'כל השדה'),
    'Open area': ('Открыть область', 'פתיחת אזור'),
    'Drag to select or click to center the frame. Wheel to zoom, Ctrl + drag to pan.': (
        'Протяните рамку мышью или щёлкните, чтобы переместить её центр. Колесо меняет масштаб, Ctrl и перетаскивание сдвигают снимок.',
        'גררו לבחירה או לחצו למרכוז המסגרת. גלגלו להגדלה וגררו עם Ctrl להזזת התמונה.'),
    'Close layers': ('Закрыть слои', 'סגירת שכבות'),
    'Original histogram…': ('Гистограмма исходника…', 'היסטוגרמת מקור…'),
    'Load binary TIFF…': ('Загрузить маску TIFF…', 'טעינת מסכה מ־TIFF…'),
    'Remove binary input': ('Убрать входную маску', 'הסרת מסכת קלט'),
    'Does the binary TIFF match this exact source grid and position?': (
        'Бинарный TIFF соответствует этой сетке и позиции исходника?',
        'האם ה־TIFF הבינארי מתאים בדיוק לרשת ולמיקום במקור?'),
    'Binary input': ('Входная маска', 'מסכת קלט'),
    'Only B': ('Только B', 'רק B'),
    'Pin as A': ('Закрепить как A', 'קביעה בתור A'),
    'Clear A': ('Снять A', 'ניקוי A'),
    'Fit field': ('Вписать участок', 'התאמת השדה'),
    'Record recipe…': ('Записать рецепт…', 'הקלטת מתכון…'),
    'Export layers…': ('Экспорт слоёв…', 'ייצוא שכבות…'),
    'Prepare a draft with Calculate. Existing objects stay unchanged.': (
        'Для черновика нажмите «Рассчитать». Ранее найденные объекты сохраняются.',
        'לחצו על חישוב להכנת טיוטה. העצמים הקיימים נשארים ללא שינוי.'),
    'Calculating image layers…': ('Расчёт слоёв изображения…', 'חישוב שכבות התמונה…'),
    'Check the image, region and destination.': (
        'Проверьте снимок, область и место экспорта.', 'בדקו את התמונה, האזור ויעד הייצוא.'),
    'Constant signal. Use a manual range.': ('Однородный сигнал. Задайте диапазон вручную.',
                                              'עוצמה אחידה. בחרו טווח ידני.'),
    'Cutoff {value}': ('Порог {value}', 'סף {value}'),
    '{kept} of {candidates} particles · {area_px} px² · {percent}% of ROI': (
        'Отобрано {kept} из {candidates} частиц · {area_px} px² · {percent}% ROI',
        'נבחרו {kept} מתוך {candidates} חלקיקים · {area_px} פיקסלים² · {percent}% מהאזור'),
    'Image edge {source_edge} · ROI edge {roi_edge} · seam {seam} · excluded by edge {excluded_edge}': (
        'Край снимка {source_edge} · край ROI {roi_edge} · шов {seam} · исключено по краям {excluded_edge}',
        'שולי תמונה {source_edge} · גבול אזור {roi_edge} · תפר {seam} · נפסלו בגבול {excluded_edge}'),
    'Morphology {before_morph_px} → {after_morph_px} px²': (
        'Морфология {before_morph_px} → {after_morph_px} px²',
        'מורפולוגיה {before_morph_px} ← {after_morph_px} פיקסלים²'),
    'Saved draft · {folder}': ('Черновик сохранён · {folder}', 'טיוטה נשמרה · {folder}'),
    ERRORS['classic_limit']: ('Уменьшите область или радиус фильтра. При необходимости возьмите тайл поменьше.',
                              'הקטינו את האזור או רדיוס המסנן. במידת הצורך בחרו אריח קטן יותר.'),
    ERRORS['classic_image']: ('Проверьте исходную сетку, разрядность и размер маски.',
                              'בדקו את רשת המקור, עומק הסיביות וגודל המסכה.'),
    ERRORS['classic_range']: ('Проверьте границы яркости и площади.', 'בדקו את גבולות העוצמה והשטח.'),
    ERRORS['classic_parameters']: ('Проверьте параметры слоёв.', 'בדקו את פרמטרי השכבות.'),
    ERRORS['classic_particles']: ('Слишком много частиц. Уменьшите область или измените порог.',
                                  'יותר מדי חלקיקים. הקטינו את האזור או שנו את הסף.'),
    ERRORS['classic_threshold']: ('Автоматический порог не определён. Задайте диапазон вручную.',
                                  'הסף האוטומטי אינו מוגדר. בחרו טווח ידני.'),
    ERRORS['classic_region']: ('Выберите область с допустимыми пикселями.', 'בחרו אזור עם פיקסלים תקפים.'),
    ERRORS['classic_changed']: ('Исходник или тайл изменился. Откройте или импортируйте его повторно.',
                                'המקור או האריח השתנו. פתחו או ייבאו אותם מחדש.'),
    ERRORS['classic_binary']: ('Выберите бинарный TIFF с нулями за пределами допустимой области.',
                               'בחרו TIFF בינארי ובו אפסים מחוץ לאזור התקף.'),
}
register_translations({en: ru for en, (ru, he) in _TEXT.items()},
                      hebrew={en: he for en, (ru, he) in _TEXT.items()})
