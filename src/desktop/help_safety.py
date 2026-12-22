"""Local checks for risky advice. Never execute model output or mutate stored turns."""

import re
import unicodedata

from .help_ai_text import label
from .help_workflows import steps_for
from .help_fiber_review import check_fiber


def _text(value):
    value = unicodedata.normalize('NFKC', value).casefold().replace('ё', 'е')
    return ' '.join(''.join(c for c in value if c not in '*_' and
                            unicodedata.category(c) != 'Cf').split())


# Restrict *recommendations*, not mentions of consequences, undo or recovery.
_REMOVE = re.compile(
    r'\b(?:delet(?:e|ing)|remov(?:e|ing)|eras(?:e|ing)|clear|wipe|discard|overwrite|reset|drop|'
    r'удали(?:ть|те)?|удалять|сотр(?:и|ите)|стереть|очист(?:ить|ите|и)|сброс(?:ить|ьте|ь)|'
    r'перезапи(?:ши|шите|сать)|уничтож(?:ить|ьте|ь)|'
    r'מחקו?|למחוק|הסר(?:ו|ה)?|להסיר|אפסו?|לאפס|דרסו?|לדרוס)\b')
_ASSET = re.compile(
    r'\b(?:annotations?|labels?|classes|masks?|datasets?|projects?|sources?|files?|folders?|'
    r'data(?:base)?|training set|measurements?|images?|'
    r'метк|меток|размет|аннотац|класс|мас[ко]|набор|проект|исходн|файл|папк|данны|баз[уа]|измерени|снимк|'
    r'(?:ה|את ה)?(?:תיוג|תווית|תוויות|מחלק|מסכ|מערך|פרויקט|מקור|קבצ|קובץ|תיקי|נתונ|מדיד|תמונ))')
_CLASSIFIER = re.compile(
    r'\b(?:classifier|random forest|decision tree|split|'
    r'классификатор|лес(?:а|у|ом)?\b|дерев[аоу]|разбиени|'
    r'(?:ל|ה)?(?:מסווג|יער|עץ|חלוקה))')
_RELABEL = re.compile(
    r'\b(?:unlabel|relabel|mark|assign|unassign|change|replace|set|uncheck|'
    r'сними(?:те)?|снять|назнач(?:ьте|ить|ь)|переназнач\w*|поменя\w*|измен(?:ите|ить|и)|'
    r'уб(?:ерите|рать|ери)|отмен(?:ите|ить|и)|'
    r'שנו|לשנות|סמנו|לסמן|החליפו|להחליף|שייכו|לשייך|בטלו|לבטל)\b')
_LABEL = re.compile(
    r'\b(?:labels?|class(?:es)?\b|annotations?|метк|меток|размет|аннотац|класс(?:а|ы|ов|ом|у)?\b|'
    r'(?:ה)?(?:תיוג|תווית|תוויות|מחלק))')
_CLEAR_LABEL = re.compile(
    r'\b(?:сними(?:те)?|снять|уб(?:ерите|рать|ери)|unassign|unlabel|הסר(?:ו)?|להסיר)\b')
_STORAGE = re.compile(
    r'\b(?:projects?|databases?|files?|folders?|directories|проект|баз[уа]|файл|папк|'
    r'(?:ה)?(?:פרויקט|קבצ|קובץ|תיקי))')
_NEGATED = re.compile(
    r"(?:\b(?:not|never|avoid|не|нельзя|без|אל|אין|אסור|לא)|n't|n’t)"
    r"(?:\s+(?:need to|нужно|надо|следует|стоит|требуется|нужн[ао]|צריך|צורך))?\s*$")


def _advises(text, verbs, objects):
    for verb in verbs.finditer(text):
        if _NEGATED.search(text[:verb.start()][-40:]):
            continue
        following = re.split(r'[.!?\n,;]', text[verb.end():verb.end()+90], 1)[0]
        if objects is _LABEL and re.match(
                r'\s+(?:флаж|галоч|выбор модел|модел|the (?:model|checkbox)|את המודל)', following):
            continue
        if objects.search(following):
            return True
    return False


def _prerequisites(text, language):
    """Check named commands inside dialogs, beyond the main-window target IDs."""
    notes = []
    if (re.search(r'sam data and fine.tuning|данные и дообучение sam|נתונים וכוונון sam', text)
            and re.search(r'check readiness|проверить готовность|בדיקת מוכנות', text)
            and not re.search(r'train segmentation model|обучить модель сегментации|אימון מודל פילוח|'
                              r'training and validation|обучение и проверка|אימון ואימות', text)):
        notes.append(label('sam_path_note', language))
    if ('ctrl+s' in text and re.search(r'view training snapshot|просмотр снимка для дообучения|'
                                      r'צפייה בתמונת מצב לכוונון', text)
            and not re.search(r'create (?:a )?snapshot|созда[а-я]* снимок|יצירת תמונת מצב', text)):
        notes.append(label('snapshot_note', language))
    return notes


def review_answer(question, answer, steps, language, targets):
    """Screen both fresh replies and older chat entries before display or reuse."""
    q, a = _text(question), _text(answer)
    training = bool(_CLASSIFIER.search(q) or {'model_train', 'model_split'}.intersection(steps))
    changing_labels = _advises(a, _RELABEL, _LABEL) or _advises(a, _REMOVE, _LABEL)
    clear_class = re.search(r'\b(?:нажми\w*|выбер\w*|click|select|לחצו|בחרו)\b'
                            r'[^.!?]{0,65}\b(?:без класса|no class|ללא מחלקה)\b', a)
    if training and (changing_labels or clear_class):
        return label('protect_labels', language), ()
    # A documented trip to the dataset trash is reversible. Scope this
    # exception to that single menu command, never to the rest of the reply.
    if re.search(r'убрать|скрыть|корзин|trash|recycle bin|סל המיחזור', q) and re.search(
            r'корзин|trash|recycle bin|סל המיחזור', a):
        a = re.sub(r'\b(?:удалить набор|delete dataset|מחיקת מערך)\b', '', a)
    if clear_class and not _LABEL.search(q):
        return label('protect_data', language), ()
    # Intent to remove a dataset does not authorize removing its source files,
    # a database, or labels. Check these scopes separately.
    for verbs, objects in ((_REMOVE, _STORAGE), (_REMOVE, _LABEL),
                           (_REMOVE, _ASSET), (_CLEAR_LABEL, _LABEL)):
        if _advises(a, verbs, objects) and not _advises(q, verbs, objects):
            return label('protect_data', language), ()
    answer = check_fiber(question, answer, language)
    notes = _prerequisites(_text(answer), language)
    if notes:
        answer = '\n\n'.join([answer, *notes])
    return answer, steps_for(question, steps, targets)
