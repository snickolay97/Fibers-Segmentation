"""Filter decoded suggestions without opening widgets, adding or reordering steps."""

import re

from src.default_settings import AI_HELP_DEFAULTS


_FILTERS = {
    'enable_bilateral', 'bilateral_d', 'bilateral_sigma_color', 'bilateral_sigma_space',
    'enable_tophat', 'tophat_radius', 'enable_gamma', 'gamma', 'auto_protection',
    'otsu_safety_factor', 'enable_closing', 'bridge_kernel_size', 'enable_dilation',
    'buffer_kernel_size',
}
_PREVIEW = {'preview', 'preview_filtered', 'preview_protection'}
_MASK_MODES = {'mask_auto', 'mask_manual', 'mask_sam'}
_MODELS = {'models_page', 'model_classes', 'model_pixels', 'model_instances',
           'model_sam', 'model_split', 'model_train'}
_EXPORTS = {'export_ml', 'export_table', 'export_visible', 'export_excel'}


def _preparation(text, route, skip):
    # A composite uses the selected file and plane, but chooses its own channels.
    if 'combine_channels' in route and not {'preview', 'whole_image', 'prepare'}.intersection(route):
        if not re.search(r'один канал|одиночн|single channel|one channel|ערוץ (?:יחיד|אחד)', text):
            skip.add('channel')
    # A saved preview is stale after changing a filter. Do not suggest running
    # it before an edit unless the user actually wants an initial comparison.
    if 'preview' in route and _FILTERS.intersection(route[route.index('preview') + 1:]):
        if not re.search(r'до измен|перед измен|сначала.*(?:провер|посмотр)|before|first.*preview|לפני', text):
            skip.update(_PREVIEW)


def _masks(text, route, skip):
    # Manual drafts, measured mask corrections and SAM proposals use different
    # editors. Preserve a route through multiple modes when comparing them.
    if not _MASK_MODES.intersection(route):
        return
    if re.search(r'сравн.*режим|переключ.*режим|compare.*modes|switch.*modes|בין מצבי', text):
        return
    without_model = re.search(r'без (?:нейро|модел|sam)|without (?:an? |the )?(?:model|sam|neural)|'
                              r'no (?:model|sam)|(?:בלי|ללא) (?:מודל|רשת|sam)', text)
    if without_model:
        skip.add('mask_sam')
    if not without_model and re.search(r'sam\b', text) and 'mask_sam' in route:
        if not re.search(r'автоматическ|automatic|אוטומטי', text):
            skip.add('mask_auto')
    if 'mask_manual' not in route:
        return
    measured = ('objects_gallery' in route or
                re.search(r'измерен|после поиска|галере|measured|measurements?|after detection|'
                          r'gallery|נמדד|מדיד|גלריה', text))
    draft = re.search(r'чернов|до измер|еще нет|без измер|draft|before measur|no measurements?|'
                      r'not (?:yet )?measured|טיוט|לפני מדיד|ללא מדיד', text)
    if measured and not draft:
        skip.add('mask_manual')
        if 'mask_auto' not in route:
            # Do not continue from an unavailable correction into class edits.
            if 'objects_gallery' in route and route.index('objects_gallery') < route.index('mask_manual'):
                skip.add('objects_masks')
            if 'objects_classes' in route[route.index('mask_manual') + 1:]:
                skip.add('objects_classes')


def _models(text, route, skip):
    if not _MODELS.intersection(route):
        return
    # Classifier controls do not operate on a SAM decoder or a pixel model.
    if {'model_sam', 'model_instances', 'model_pixels'}.intersection(route) and 'model_classes' not in route:
        skip.update(('model_split', 'model_train'))
    if 'charts' in route and 'results_page' not in route:
        skip.add('charts')  # Result charts cannot display classifier diagnostics.
    # A question may begin with "Can I" and still request a real workflow.
    # Only suppress the whole group for explanatory, conflicting suggestions.
    if (skip.intersection(route).intersection({'model_train', 'model_split', 'charts'})
            and re.search(r'(?:^|[.?!]\s)(?:почему|можно ли|зачем|why\b|can |is |האם|למה|מדוע)', text)
            and not re.search(r'покаж|показ|куда|где|нажа|откры|как |show|where|click|open|how |'
                              r'איפה|היכן|להציג|הרא|לח[וץ]|איך', text)):
        skip.update(_MODELS)
    if 'objects_classes' not in route:
        return
    if re.search(r'прогноз|предсказ|predict|inference|חיזוי|ניבוי|תחזי', text):
        if not re.search(r'обучи|обучат|train|לאמן|אימון', text):
            skip.update(('models_page', 'model_classes', 'model_train', 'model_split'))
    elif {'model_split', 'model_train'}.intersection(route) and not re.search(
            r'назнач|размет|помет|метк|подпис|assign|label|annotat|תייג|תיוג|לסמן', text):
        # Choosing classifiers does not require changing a user's labels.
        skip.add('objects_classes')
        if not {'objects_masks', 'objects_features', 'objects_gallery'}.intersection(route):
            skip.add('objects_page')


def _exports(text, route, skip):
    # A frame opened in the whole-image viewer can lose the backing file and
    # overlay. Do not redirect a save operation away from the existing viewer.
    if ('whole_image' in route
            and re.search(r'просмотрщик|viewer|מציג', text)
            and re.search(r'сохран|экспорт|отправ|save|export|share|שמירה|לשמור|ייצוא|לייצא', text)
            and not re.search(r'откро|откры|open|לפתוח', text)):
        skip.update(('preparation_page', 'preview_source', 'channel', 'plane', 'whole_image'))
    # Export formats are alternatives. A request for both should keep both.
    excel = re.search(r'excel|xlsx|эксел|אקסל', text)
    bundle = re.search(r'zip|\bml\b|обучающ\w* набор|training (?:set|bundle)|ערכת אימון', text)
    formats = re.sub(r'без (?:импорта )?csv|without (?:importing )?csv|(?:בלי|ללא) (?:ייבוא )?csv', '', text)
    if excel and 'export_excel' in route and not bundle and not re.search(
            r'csv|видим|visible|גלוי', formats):
        skip.update(_EXPORTS - {'export_excel'})
    if bundle and not excel and re.search(r'признак|класс|обуч|feature|class|train|תכונ|מאפיינ|מחלק|אימון', text):
        # Sending checked masks to measurement is not a training ZIP export.
        if 'dataset' in route and 'objects_classes' in route and 'export_ml' not in route:
            skip.update(('dataset', 'objects_classes', 'objects_page'))


def excludes_steps(question):
    return bool(re.search(r'без (?:пошагов\w* )?(?:шагов|инструкци)|no steps|without steps|'
                          r'(?:בלי|ללא) (?:שלבים|הוראות)', question, re.I))


def validate_steps(question, steps, targets):
    """Return a subsequence of the trusted target IDs produced by decode_answer."""
    if (not steps or not targets or len(steps) > AI_HELP_DEFAULTS['max_steps']
            or any(not isinstance(key, str) or key not in targets for key in steps)):
        return ()
    route = tuple(dict.fromkeys(steps))
    text = ' '.join(question.casefold().replace('ё', 'е').split())
    if excludes_steps(text):
        return ()
    skip = set()
    if 'language' in route and not re.search(
            r'созда|откры|сохран|архив|create|open|save|archive|ליצור|לפתוח|לשמור|ארכיון', text):
        skip.add('project_menu')
    # A tonal adjustment leaves the valid-pixel mask unchanged.
    if ('edit_tile' in route and re.search(r'яркост|гамм|контраст|brightness|gamma|contrast|בהירות|גמא|ניגוד', text)
            and not re.search(r'маск|допустим|стереть|mask|valid|eras|מסכ|תקפי|מחיק', text)):
        skip.add('tile_ownership')
    _preparation(text, route, skip)
    _masks(text, route, skip)
    _models(text, route, skip)
    _exports(text, route, skip)
    return tuple(key for key in route if key not in skip)
