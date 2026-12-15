"""Recipe v1 is data only. A loaded document must match a canonical action list."""
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

from src.classic_layers import CLASSIC_VERSION, DEFAULTS, validate_params
from .export_safety import publish_new, require_new_export
from .recipe_defaults import RECIPE_DEFAULTS as D, RECIPE_VERSION


RESULT_FORMAT = 'SoLoData-RecipeResult-v1'


# Optional steps can be omitted, but changing the order would change the method.
STEPS = {
    'background': ('background', 'radius'),
    'filter': ('filter', 'filter_radius', 'outlier_delta'),
    'threshold': ('method', 'low', 'high', 'polarity'),
    'morphology': ('morphology', 'morph_radius'),
    'components': ('min_area', 'max_area', 'min_circularity', 'exclude_source', 'exclude_roi'),
}
OPTIONAL = ('background', 'filter', 'morphology')
_UNITS = dict(radius='px', filter_radius='px', morph_radius='px', low='DN', high='DN',
              outlier_delta='DN', min_area='px2', max_area='px2', min_circularity='%',
              bbox='xyxy_px_end_exclusive', channel='index0', plane='index0')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


def _index(n):
    return type(n) is int and 0 <= n <= D['max_index']


@dataclass(frozen=True)
class Recipe:
    params: dict = field(default_factory=lambda: dict(DEFAULTS))
    channel: int = D['channel']
    plane: int = D['plane']
    bounds: tuple | None = D['bounds']
    review: bool = D['review']

    def __post_init__(self):
        if not _index(self.channel) or not _index(self.plane) or type(self.review) is not bool:
            raise ValueError('recipe_invalid')
        if self.bounds is not None:
            box = tuple(self.bounds)
            if (len(box) != 4 or not all(map(_index, box))
                    or box[0] >= box[2] or box[1] >= box[3]):
                raise ValueError('recipe_bounds')
            object.__setattr__(self, 'bounds', box)
        if not isinstance(self.params, dict) or set(self.params) - set(DEFAULTS):
            raise ValueError('recipe_invalid')
        params = validate_params({**DEFAULTS, **self.params})
        # Do not let the current values of disabled controls affect replay.
        for step in OPTIONAL:
            if params[step] == 'none':
                for key in STEPS[step]:
                    params[key] = DEFAULTS[key]
        object.__setattr__(self, 'params', MappingProxyType(params))

    def document(self):
        actions = [dict(action='select', source='project_sources', series=0, channel=self.channel,
                        plane=self.plane, bbox=list(self.bounds) if self.bounds else None)]
        for step, keys in STEPS.items():
            if step not in OPTIONAL or self.params[step] != 'none':
                actions.append(dict(action=step, params={key: self.params[key] for key in keys}))
        if self.review:
            actions.append(dict(action='review'))
        actions.extend((dict(action='measure', signal='original', calibration='source_xy'),
                        dict(action='export', outputs=['measurements.csv', 'instances.tif'])))
        return dict(format='SoLoData-Recipe', version=RECIPE_VERSION, classic_version=CLASSIC_VERSION,
                    units=dict(_UNITS), actions=actions)


def _unique_keys(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('recipe_invalid')
    return value


def read_document(path):
    """A completed run is also a journal of replayable actions, never a source of paths."""
    try:
        with Path(path).open('rb') as file:
            raw = file.read(D['max_manifest_bytes'] + 1)
        if len(raw) > D['max_manifest_bytes']:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=_unique_keys)
        if data['format'] == RESULT_FORMAT:
            checksum = data.pop('manifest_sha256')
            if checksum != hashlib.sha256(canonical(data)).hexdigest():
                raise ValueError
        elif len(raw) > D['max_recipe_bytes']:
            raise ValueError
        return data
    except (KeyError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError('recipe_invalid') from exc


def read_recipe(path):
    """Reject unknown actions, keys, order and versions before any output operation."""
    try:
        data = read_document(path)
        if data['format'] == RESULT_FORMAT:
            data = data['identity']['recipe']
        select, *steps = data['actions']
        params = {}
        review = False
        for step in steps:
            if step['action'] in STEPS:
                params.update(step['params'])
            elif step['action'] == 'review':
                review = True
        recipe = Recipe(params, select['channel'], select['plane'], select['bbox'], review)
        if canonical(recipe.document()) != canonical(data):
            raise ValueError
        return recipe
    except (KeyError, ValueError, TypeError, IndexError, RecursionError, OverflowError) as exc:
        raise ValueError('recipe_invalid') from exc


def write_json_export(path, data, *, project=None):
    target = require_new_export(path, project=project, extension='json')
    with TemporaryDirectory(dir=target.parent) as temporary:
        staged = Path(temporary) / 'document.json'
        staged.write_text(json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False), encoding='utf8')
        publish_new(staged, target, project=project)
    return target
