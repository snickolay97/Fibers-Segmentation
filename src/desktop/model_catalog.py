"""Stable model identities and task boundaries shared by the GUI and workers.

The catalogue describes integrations shipped with the application. A report
can identify a backend but cannot register code or enable a new action.
"""
from dataclasses import dataclass

from .i18n import register_translations, tr


@dataclass(frozen=True)
class Task:
    key: str
    title: str
    help_key: str


@dataclass(frozen=True)
class Model:
    key: str
    title: str
    task: str
    actions: tuple[str, ...]


TASKS = (
    Task('classes', 'Object classes', 'model_evaluation'),
    Task('sam', 'SAM masks', 'segmentation_feedback_training'),
    Task('instances', 'Instance segmentation', 'models_workspace'),
    Task('pixels', 'Pixel map', 'pixel_segmentation'),
)
_CLASS_ACTIONS = ('fit', 'evaluate', 'predict')
MODELS = (
    Model('tree', 'Decision tree', 'classes', _CLASS_ACTIONS),
    Model('forest', 'Random forest', 'classes', _CLASS_ACTIONS),
    Model('sam1_vit_b', 'SAM1 ViT-B', 'sam', ('fine_tune', 'compare', 'activate', 'rollback')),
    Model('yolo_seg', 'YOLO11s-seg', 'instances', ('read_report',)),
    Model('mask_rcnn', 'Mask R-CNN R50 FPN', 'instances', ('read_report',)),
    Model('mask2former', 'Mask2Former R50', 'instances', ('read_report',)),
    Model('pixel_forest', 'Random forest', 'pixels', ('fit', 'predict')),
)


def models_for(task, action):
    return tuple(m for m in MODELS if m.task == task and action in m.actions)


OBJECT_MODEL_IDS = tuple(m.key for m in models_for('classes', 'fit'))
INSTANCE_MODEL_IDS = tuple(m.key for m in models_for('instances', 'read_report'))
LEGACY_OBJECT_MODEL_IDS = ('tree', 'forest')

_TEXT = {
    'Object classes': ('Классы объектов', 'מחלקות עצמים'),
    'SAM masks': ('Маски с SAM', 'מסכות עם SAM'),
    'Instance segmentation': ('Сегментация экземпляров', 'פילוח מופעים'),
    'Pixel map': ('Карта пикселей', 'מפת פיקסלים'),
    'Decision tree': ('Дерево решений', 'עץ החלטה'),
    'Random forest': ('Случайный лес', 'יער אקראי'),
    'Select one or more supported classifiers without duplicates.': (
        'Выберите хотя бы один доступный классификатор без повторов.',
        'בחרו מסווג נתמך אחד לפחות ללא כפילויות.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


def normalize_model_ids(model_ids=None):
    """Keep requests deterministic and preserve the legacy pair by default."""
    if model_ids is None:
        return LEGACY_OBJECT_MODEL_IDS
    if (not isinstance(model_ids, (list, tuple)) or not model_ids
            or any(not isinstance(key, str) or key not in OBJECT_MODEL_IDS for key in model_ids)
            or len(set(model_ids)) != len(model_ids)):
        raise ValueError(tr('Select one or more supported classifiers without duplicates.'))
    return tuple(key for key in OBJECT_MODEL_IDS if key in model_ids)
