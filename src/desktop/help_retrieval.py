"""Build requests only from user text and published manual records."""

from collections import Counter
import json
import math
from pathlib import Path
import re
import sqlite3

from src import __version__
from src.default_settings import AI_HELP_DEFAULTS as CONFIG
from .help_chat_store import MAX_ANSWER_LENGTH, safe_chat_text
from .help_openai import HelpError
from . import help_hybrid, help_knowledge
from .i18n import tr
from .parameter_reference import PARAMETER_REFERENCE, parameter_entry


_STOPWORDS = frozenset(('how the what is do can my to and for where are vs between difference '
                        'покажи нажать хочу после как что мне это такое для где чем или между '
                        'если куда чтобы уже при на по из во но ли об он его она не только '
                        'какой какие меня этом нужно бы איך את של מה אני').split())


def _tokens(text):
    return re.findall(r'[^\W_]{2,}', text.casefold().replace('ё', 'е'))


def _stems(terms):
    """Back off to an indexed prefix when a word ending differs in the manual."""
    return {term[:5] for term in terms if len(term) >= 5 and term.isalpha()}


def _pairs(tokens):
    """Reward adjacent words even across inflections, e.g. 'гистограмма оригинала'."""
    roots = [t[:5] if t.isalpha() else t for t in tokens if t not in _STOPWORDS]
    return set(zip(roots, roots[1:]))


def _records(language):
    from .help_center import TOPICS, _GUIDED, _FIRST_RUN, _PARAMETER_GUIDANCE, parameter_location

    def translate(text):
        return tr(text, language=language)

    for key, topic in TOPICS.items():
        title = translate(topic['title'])
        paragraphs = [translate(p) for p in topic['paragraphs']]
        paragraphs.extend(translate(h) + ' — ' + translate(p) for h, p in _GUIDED.get(key, ()))
        if key == 'getting_started':
            paragraphs.extend(map(translate, _FIRST_RUN))
        for paragraph in paragraphs:
            yield 'topic', key, title, paragraph
    for key in PARAMETER_REFERENCE:
        entry = parameter_entry(key, language)
        # A reference category is not necessarily the panel name on screen.
        entry.pop('group', None)
        entry['ui_location'] = translate(parameter_location(key)[0])
        text = json.dumps(entry, ensure_ascii=False) + ' ' + translate(_PARAMETER_GUIDANCE[key])
        yield 'parameter', key, entry['title'], text
    yield from help_knowledge.records(language)


def _rank(question, language, current, embed=None, previous_parameters=()):
    tokens = _tokens(question)
    terms = set(tokens) - _STOPWORDS
    pairs = _pairs(tokens)
    # A term and its qualifier sometimes swap places (e.g. "масштаб исходника"
    # vs "исходный масштаб"). Give the inverted pair less weight.
    reversed_pairs = {(b, a) for a, b in pairs} - pairs
    for term in tuple(terms):
        if len(term) >= 4 and term[0] in 'הבלמו':
            terms.add(term[1:])
    if (terms.intersection({'גמא', 'גאמא', 'גאמה', 'гамма', 'гамму', 'гаммы', 'гамме'})
            or any(t.startswith(('степенн', 'חזקה')) for t in terms)
            and any(t.startswith(('освет', 'ярк', 'коррек', 'крив', 'הבהר', 'בהיר')) for t in terms)
            or 'power' in terms and terms.intersection({'law', 'brightening', 'curve'})):
        terms.add('gamma')
    # Common user vocabulary differs from the UI labels and technical keys.
    if any(t.startswith(('датасет', 'набор', 'dataset')) for t in terms):
        terms.update(('набор', 'dataset'))
        if any(t.startswith(('удал', 'восстан', 'delet', 'restor', 'trash')) for t in terms):
            terms.update(('корзина', 'trash'))
    preferred = set()
    if 'gamma' in terms:
        if any(t.startswith(('редакт', 'edit', 'עורכ', 'עורך')) for t in terms):
            preferred.add('tile_editor')
        else:
            preferred.update(('gamma', 'enable_gamma'))
    if 'native' in terms:
        preferred.add('tile_native')
        if terms.intersection({'model', 'модель', 'מודל'}):
            preferred.add('tile_model')
    if any(t.startswith(('волок', 'fiber', 'fibre', 'סיב')) for t in terms):
        preferred.add('fiber_analysis')
    if any(t.startswith(('подготов', 'prepar')) for t in terms):
        preferred.add('preparation')
    counts = Counter()
    stems = _stems(terms)
    stem_counts = Counter()
    candidates = []
    for kind, key, title, paragraph in _records(language):
        title_tokens = _tokens(title + ' ' + key)
        body_tokens = _tokens(paragraph)
        heading = set(title_tokens)
        words = set(body_tokens) | heading
        hits = words & terms
        counts.update(hits)
        partial = _stems(words) & stems
        stem_counts.update(partial)
        title_pairs = _pairs(title_tokens) if pairs else set()
        phrases = title_pairs | _pairs(body_tokens) if pairs else set()
        adjacent = 6 * len(pairs & phrases) + 4 * len(reversed_pairs & title_pairs)
        candidates.append(((kind, key, title), paragraph, heading, hits, partial - _stems(hits), adjacent))

    def weight(term):
        return math.log((len(candidates) + 1) / (counts[term] + 1))

    def score(candidate):
        source, _, heading, hits, partial, adjacent = candidate
        heading_stems = _stems(heading)
        return (sum(weight(term) * (1.5 if term in heading else 1) for term in sorted(hits))
                + sum((1.2 if prefix in heading_stems else 0.8)
                      * math.log((len(candidates) + 1) / (stem_counts[prefix] + 1))
                      for prefix in sorted(partial))
                + min(12, adjacent)
                + (3 if source[:2] == current and source[1] != 'getting_started' else 0)
                + (10 if source[1] in preferred else 0))

    scored = [(score(row), row[:2]) for row in candidates]
    scored.sort(key=lambda item: (item[0], item[1][0][1] != 'getting_started'), reverse=True)
    ranked = [row for _, row in scored]
    focus = next((row for row in ranked if row[0][:2] == current), None)
    # Several introductory paragraphs are exact copies of topical instructions.
    # Cite the specific article once, keeping a distinct page opener for context.
    if focus and current == ('topic', 'getting_started'):
        specific = {row[1] for row in ranked if row[0][:2] != current}
        if focus[1] in specific:
            focus = next((row for row in ranked if row[0][:2] == current and row[1] not in specific), focus)
    matches = [row for points, row in scored if points > 0]
    if embed:
        try:
            matches = help_hybrid.rerank(question, language, ranked, embed, len(matches))
        except (sqlite3.Error, OSError, ValueError):
            raise HelpError('embedding_cache') from None
    seen = set()
    if focus:
        yield focus[:2]
        seen.add(focus[1])
    # Keep both workflows available even when semantic ranking favors axis analysis.
    no_ruler = re.search(r'without (?:a |the )?ruler|без линейк|(?:בלי|ללא) סרגל', question, re.I)
    length = any(t.startswith(('length', 'lenght', 'длин', 'אורך')) for t in terms)
    detail = any(t.startswith(('axis', 'skeleton', 'ось', 'скелет', 'שלד', 'ציר')) for t in terms)
    width = 'ar' in terms or any(t.startswith(('width', 'ширин', 'רוחב', 'הרוחב')) for t in terms)
    report = re.search(r'export|экспорт|выгруз|ייצוא|לייצא|\.csv', question, re.I)
    fiber_report = report and ('fiber_analysis' in preferred or detail or
                               re.search(r'(?:summary|sections)\.csv', question, re.I))
    manual = re.search(r'manual|reviewed|ручн|вручную|проверенн|подтвержден|ידני|שנבדק', question, re.I)
    if (fiber_report or 'manual_added' in question.casefold()
            or ('fiber_analysis' in preferred and (length or no_ruler or width or manual))
            or current == ('topic', 'fiber_analysis') or detail):
        from .help_center import _GUIDED
        if length and not (no_ruler or width or detail):
            entry = next((row for row in candidates if row[0][:2] == ('topic', 'image_ruler')), None)
            if entry and entry[1] not in seen:
                yield entry[:2]
                seen.add(entry[1])
        # Keep room for a specific article on width, skeleton or axis editing.
        guides = _GUIDED['fiber_analysis']
        if fiber_report:
            selected = [g for g in guides if 'summary.csv' in g[1]]
        elif width or 'manual_added' in question.casefold():
            selected = guides[2:3] + (guides[1:2] if manual else ())
        else:
            selected = guides[:1 if detail or not length else 2]
        for _, paragraph in selected:
            text = tr(paragraph, language=language)
            entry = next((row for row in candidates if row[0][:2] == ('topic', 'fiber_analysis')
                          and row[1].endswith(text)), None)
            if entry and entry[1] not in seen:
                yield entry[:2]
                seen.add(entry[1])
    # Resolve follow-ups such as "what value resets it?" against current manual
    # entries for the preceding walkthrough. Never embed chat history.
    for key in previous_parameters[-2:]:
        entry = next((row for row in ranked if row[0][:2] == ('parameter', key)), None)
        if entry and entry[1] not in seen:
            yield entry[:2]
            seen.add(entry[1])
    for source, paragraph in matches:
        if no_ruler and source[1] == 'image_ruler':
            continue
        if paragraph not in seen:
            seen.add(paragraph)
            yield source, paragraph


def instructions(language):
    try:
        prompt = (Path(__file__).parent / 'ai_help' / 'system_prompt.md').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        raise HelpError('manual_error') from None
    if not prompt.strip():
        raise HelpError('manual_error')
    return f'SoLoData {__version__}. Interface language: {language}.\n' + prompt


def decode_answer(raw, targets):
    """Only exact IDs from the trusted local catalog may reach Qt."""
    try:
        result = json.loads(raw)
        answer, ids = result['answer'], result['targets']
        if not safe_chat_text(answer, MAX_ANSWER_LENGTH) or not isinstance(ids, list):
            raise ValueError
        if len(ids) > CONFIG['max_steps'] or not all(isinstance(i, str) and i in targets for i in ids):
            ids = []
        return answer.strip(), tuple(dict.fromkeys(ids))
    except (ValueError, KeyError, TypeError, RecursionError):
        raise HelpError('invalid') from None


def prepare(question, language, current, *, embed=None, history=(), targets=None, previous_parameters=()):
    question = question.strip()
    if not question or len(question) > CONFIG['question_length']:
        raise HelpError('large')
    if re.search(r'sk-[\w-]{12,}', question, re.I):
        raise HelpError('secret')
    payload = dict(model=CONFIG['model'], instructions=instructions(language), store=False,
                   reasoning={'effort': 'low'}, service_tier='default',
                   max_output_tokens=CONFIG['max_output_tokens'])
    if targets:
        payload['instructions'] += '\nUI catalog:\n' + '\n'.join(
            f'{key} = {value}' for key, value in targets.items())
        schema = dict(type='object', additionalProperties=False, required=['answer', 'targets'],
                      properties=dict(answer=dict(type='string'), targets=dict(
                          type='array', items=dict(type='string', enum=list(targets)))))
        payload['text'] = dict(format=dict(type='json_schema', name='help_response', strict=True, schema=schema))
    previous = ''
    for q, a in reversed(history[-CONFIG['history_turns']:]):
        if not safe_chat_text(q, CONFIG['question_length']) or not safe_chat_text(a, MAX_ANSWER_LENGTH):
            continue
        turn = f'User: {q[:400]}\nAssistant: {a[:700]}\n'
        if len((turn + previous).encode()) > 6000:
            break
        previous = turn + previous
    prefix = ('Previous conversation:\n' + previous if previous else '') + 'Question: ' + question
    excerpts = []
    sources = []
    body = None
    for source, paragraph in _rank(question, language, current, embed, previous_parameters if history else ()):
        if sum(s[:2] == source[:2] for s in sources) >= 2:
            continue
        label = f'[{len(sources) + 1}] {source[2]} ({source[1]})'
        if source[:2] == current:
            label += ' (open in Help)'
        excerpt = label + '\n' + paragraph[:2600]
        payload['input'] = prefix + '\nManual:\n' + '\n\n'.join(excerpts + [excerpt])
        encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
        if len(encoded) > CONFIG['input_bytes']:
            continue
        body = encoded
        excerpts.append(excerpt)
        sources.append(source)
        if len(sources) == 8:
            break
    if not body:
        raise HelpError('no_source')
    return body, sources
