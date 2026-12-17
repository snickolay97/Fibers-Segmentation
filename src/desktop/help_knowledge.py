"""Read curated multilingual workflow notes from the application package only."""

from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).with_name('ai_help') / 'knowledge'
_VERSION = 1
_LANGUAGES = ('en', 'ru', 'he')
# Each filename is a real Help topic. Never enumerate arbitrary Markdown files.
_TOPICS = (
    'getting_started', 'sources', 'preparation', 'tile_native',
    'local_sam', 'training_annotations', 'mask_measurements', 'object_features',
    'fiber_analysis', 'soloimage', 'model_evaluation',
    'segmentation_feedback_training', 'recovery', 'image_export', 'settings',
    'segmentation', 'manual_types', 'merge_objects', 'mask_correction', 'manual_object',
    'mask_start', 'sam_confirm_shape', 'wall_review', 'models_workspace',
    'training_charts', 'permutation_importance', 'pixel_segmentation',
    'results', 'export', 'recipes', 'view_training_snapshot', 'object_prediction_review',
)


def _read_topic(key):
    path = _ROOT / (key + '.md')
    if path.resolve().parent != _ROOT.resolve():
        raise ValueError('Unexpected knowledge path')
    header, *sections = path.read_text(encoding='utf-8').split('\n## ')
    if header.strip() != f'# SoLoData · v{_VERSION} · {key}':
        raise ValueError('Unknown knowledge version or topic')
    articles = {}
    for section in sections:
        heading, _, content = section.partition('\n')
        lang, _, title = heading.partition(' · ')
        if lang in articles or not title.strip() or not content.strip():
            raise ValueError('Duplicate or incomplete article')
        articles[lang] = ('topic', key, title.strip(), content.strip())
    if set(articles) != set(_LANGUAGES):
        raise ValueError('Incomplete language coverage')
    return articles


@lru_cache(maxsize=len(_LANGUAGES))
def records(language):
    """A damaged optional note must not prevent retrieval from built-in Help."""
    if language not in _LANGUAGES:
        raise ValueError('Unsupported language')
    result = []
    for key in _TOPICS:
        try:
            result.append(_read_topic(key)[language])
        except (OSError, ValueError, RuntimeError):
            continue
    return tuple(result)
