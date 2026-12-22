"""Resolve ambiguous destinations from the question, independently of model wording."""

import re

from .help_routes import excludes_steps, validate_steps


def workflow(question):
    text = ' '.join(question.casefold().replace('ё', 'е').split())

    def has(pattern):
        return re.search(pattern, text)

    if has(r'tiff|тифф') and has(r'add|добав|להוסיף') and has(r'prepare tiles|подготов.*тайл|הכנ.*אריח'):
        return 'prepare'
    if has(r'tile|тайл|אריח'):
        if (has(r'restor|recover|вернут|восстанов|להחזיר|שחזור') and
                has(r'exclud|исключ|שהוחר|שהוצא|מוחרג')):
            return 'restore'
        if has(r'work(?:ing)? area|рабоч\w* област|אזור העבודה|גבולות האריחים|границ\w* (?:всех )?тайл|tile boundaries'):
            return 'area'
    if has(r'manual_added|manually added|0\s*(?:/|из|out of)\s*\d+') and has(r'fiber|width|ширин|сечен|section|חתכ|רוחב'):
        return 'legacy'
    fiber = has(r'волок|fiber|fibre|сечен|сохраненн\w* ос|saved axis|סיב|summary\.csv|sections\.csv')
    if (fiber and has(r'export|экспорт|выгруз|לייצא|ייצוא')
            and not has(r'gallery|галере|גלריה|visible rows|видим.*строк|xlsx|excel|обучающ|training|overlay')):
        return 'report'
    if has(r'mask|маск|מסכ') and has(r'draw|нарисов|рисова|לצייר') and has(r'confirm|подтвер|לאשר'):
        return 'draw'
    if fiber and has(r'directly in objects|object (?:card|panel)|without opening|без открытия|карточк|בכרטיס|בלי לפתוח'):
        return 'card'
    if has(r'mask|маск|מסכ|reviewed|проверенн.*объект') and has(
            r'reviewed|подтвержден|проверенн|ручн|вручную|manual|ידני|שנבדק|מאושרת') and has(
            r'features|признак|מאפיינ|width|ширин|длин|length|רוחב|אורך|\bar\b'):
        return 'publish'
    return ''


def steps_for(question, steps, targets):
    """Use only complete local routes for supported procedures. Never repair unknown IDs."""
    valid = validate_steps(question, steps, targets)
    if not targets or (steps and not valid) or excludes_steps(question):
        return valid
    kind = workflow(question)
    if kind == 'prepare' and re.search(r'покаж|как|show|how|איך', question, re.I):
        route = ('data_page', 'add_images', 'preparation_page', 'preview_source', 'channel', 'plane',
                 'prepare', 'tiles_page')
    elif ('tile_size' in valid and 'preview_protection' in valid and 'preview' in valid
          and not re.search(r'фильтрац|filter|סינון', question, re.I)):
        route = ('preparation_page', 'tile_size', 'preview_source', 'channel', 'plane', 'preview',
                 'preview_protection')
    elif ('gamma' in valid and 'preview_filtered' in valid and 'preview' in valid
          and not re.search(r'protect|защит|הגנה', question, re.I)):
        route = tuple(key for key in valid if key != 'preview_protection')
    elif kind == 'restore' and valid:
        route = ('tiles_page', 'tile_filter', 'tile_list', 'tile_restore')
    elif kind == 'area' and (valid or re.search(r'покаж|как|show|how|איך', question, re.I)):
        detailed = re.search(r'подробн|detailed|מפורט', question, re.I)
        route = ('tiles_page', 'boundary_map', 'wall_review') if detailed else ('tiles_page', 'wall_review')
    elif kind == 'draw' and valid and not {'fiber', 'objects_features', 'mask_sam'}.intersection(valid):
        route = ('objects_page', 'objects_masks', 'mask_manual', 'mask_draw', 'mask_class', 'mask_confirm')
    elif kind == 'card':
        route = ('objects_page', 'objects_features')
    elif kind == 'report' or (kind == 'legacy' and valid):
        route = ('objects_page', 'objects_features', 'fiber')
    elif (kind == 'publish' or 'mask_confirm' in valid) and ('objects_features' in valid or 'fiber' in valid):
        prefix = ('objects_page', 'objects_masks')
        if 'mask_sam' in valid:
            prefix += ('mask_sam',)
        else:
            prefix += ('mask_manual',)
            if not re.search(r'reviewed|подтвержден|проверенн|שנבדק|מאושרת', question, re.I):
                if 'mask_draw' in valid:
                    prefix += ('mask_draw',)
                prefix += ('mask_class', 'mask_confirm')
        analysis = 'fiber' in valid and not re.search(r'which other objects|какие еще объект|אילו עצמים', question, re.I)
        route = prefix + ('objects_features',) + (('fiber',) if analysis else ())
    elif 'fiber' in valid and set(valid) <= {'fiber', 'objects_features', 'objects_page'}:
        route = ('objects_page', 'objects_features', 'fiber')
    else:
        return valid
    return route if all(k in targets for k in route) else valid
