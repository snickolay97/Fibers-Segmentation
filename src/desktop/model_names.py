"""Editable display names beside the immutable evaluation artifacts."""

import json
from pathlib import Path

from . import model_chart_text as model_chart_text  # Register the shared model names.
from .i18n import tr
from .model_catalog import OBJECT_MODEL_IDS, models_for
from .project import atomic_json


_MODEL_TITLES = {model.key: model.title for model in models_for('classes', 'evaluate')}
_MODEL_TITLES['dummy'] = 'Majority-class baseline'


def model_title(model, language=None):
    """Keep stable report keys separate from labels, including for archived classifiers."""
    return tr(_MODEL_TITLES[model], language=language) if model in _MODEL_TITLES else model


def _name_path(report, model):
    if model not in OBJECT_MODEL_IDS:
        raise ValueError(model)
    return Path(report).with_name(f'{model}_name.json')


def model_alias(report, model):
    if model in OBJECT_MODEL_IDS:
        try:
            name = json.loads(_name_path(report, model).read_text(encoding='utf-8'))['name']
            if isinstance(name, str):
                return name.strip()[:80]
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return ''


def model_display_name(report, model):
    alias = model_alias(report, model)
    title = model_title(model)
    return f'{alias} ({title})' if alias else title


def save_model_name(report, model, name):
    atomic_json(_name_path(report, model), {'name': name.strip()[:80]})
