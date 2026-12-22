"""Versioned, replayable synthetic scenes. No writes to acquisitions or measurements."""
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import tempfile

import cv2
import numpy as np
import tifffile

from src.default_settings import SYNTHETIC_DEFAULTS as D, SYNTHETIC_DEFAULTS_VERSION
from src import synthetic_engine as engine
from .i18n import register_translations, tr
from .project_ownership import require_current, require_owned_path
from .segmentation_lock import OperationLock
from .service import _check_cancel
from .storage_names import filesystem_path, version_path


FORMAT = 'solodata-synthetic-v1'
TILE = 'solodata-synthetic-tile-v1'
_INVALID = 'Check the synthetic tile size, layer count and generation settings.'
_COMPAT = 'Use the same pixel variant, depth, channel and calibration for all layers.'
_POSITION = 'No valid placement. Adjust the crossing angle, reduce layers or enlarge the usable area.'
_BROKEN = 'The synthetic recipe or its saved pixels have changed or are invalid.'
_EMPTY = 'Add at least one fiber to the scene.'
_TEXT = {
    _INVALID: ('Проверьте размер тайла, число слоёв и настройки генерации.',
               'בדקו את גודל האריח, מספר השכבות והגדרות היצירה.'),
    _COMPAT: ('Выберите одинаковый вариант пикселей, разрядность, канал и калибровку для всех слоёв.',
              'בחרו גרסת פיקסלים, עומק, ערוץ וכיול זהים לכל השכבות.'),
    _POSITION: ('Не удалось разместить волокна. Измените угол пересечения, уменьшите число слоёв или увеличьте доступную область.',
                'לא ניתן למקם את הסיבים. שנו את זווית ההצלבה, הפחיתו את מספר השכבות או הגדילו את השטח הזמין.'),
    _BROKEN: ('Рецепт или его изображения изменились либо повреждены.',
              'המתכון או הפיקסלים השמורים השתנו או נפגמו.'),
    _EMPTY: ('Добавьте хотя бы одно волокно.', 'הוסיפו לפחות סיב אחד.'),
}
register_translations({k:v[0] for k,v in _TEXT.items()}, hebrew={k:v[1] for k,v in _TEXT.items()})


def _integer(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def _dimensions(w, h):
    if not all(_integer(v, D['min_side'], D['max_side']) for v in (w, h)):
        raise ValueError(tr(_INVALID))


def blank_scene(width=D['width'], height=D['height'], seed=D['seed']):
    """A known, simulated noise field, independent of any acquisition."""
    _dimensions(width, height)
    if not _integer(seed, 0, D['max_seed']):
        raise ValueError(tr(_INVALID))
    rng = np.random.default_rng(seed)
    image = rng.normal(9, 2, size=(height, width)).clip(0, 255).astype(np.uint8)
    return dict(background=image, valid=np.ones_like(image, bool), unknown=np.zeros_like(image, bool),
                background_source=None, layers=[], sources=[], pixel_source=None, background_seed=seed)


def _source(meta):
    return {key:meta.get(key) for key in (
        'source_id', 'source_sha256', 'experiment_id', 'experiment_ids', 'dataset_id', 'pixel_source',
        'channel', 'plane', 'pixel_size_um', 'requires_group_confirmation')}


def _compatible(a, b):
    if a.get('channel') != b.get('channel') or a.get('pixel_source') != b.get('pixel_source'):
        raise ValueError(tr(_COMPAT))
    p, q = a.get('pixel_size_um'), b.get('pixel_size_um')
    if (p is None) != (q is None) or (p is not None and not math.isclose(p,q,rel_tol=1e-6)):
        raise ValueError(tr(_COMPAT))


def add_layer(scene, item):
    """Prepare a centered instance. The caller owns selection and insertion."""
    image = scene['background']
    h, w = image.shape
    if (len(scene['layers'])+1)*image.size > D['max_layer_pixels'] or len(scene['layers']) >= D['max_layers']:
        raise ValueError(tr(_INVALID))
    source = scene.get('background_source')
    if source is None and scene['layers']:
        source = scene['layers'][0]['metadata']
    if source is not None:
        _compatible(source, item['metadata'])
        if item['image'].dtype != image.dtype:
            raise ValueError(tr(_COMPAT))
    else:
        scene['pixel_source'] = item['pixel_source']
        if image.dtype != item['image'].dtype:
            scene['background'] = (image.astype(np.uint16)*257 if image.dtype == np.uint8
                                   else (image >> 8).astype(np.uint8))
    return dict(item, x=(w-1)/2, y=(h-1)/2, angle=0., gain=D['gain'], locked=False)


def scene_from_session(project, session, ids=None):
    """Extract movable donors from one observed region. Keep other annotations unknown."""
    from .mask_library import items_from_session, session_metadata
    _dimensions(*session.image.shape[::-1])
    requested = None if ids is None else list(dict.fromkeys(ids))
    items = [] if requested == [] or (requested is None and not session.objects) else items_from_session(
        project, session, requested)
    meta = items[0]['metadata'] if items else session_metadata(project, session)
    if len(items)>D['max_layers'] or len(items)*session.image.size>D['max_layer_pixels']:
        raise ValueError(tr(_INVALID))
    moving = {v['metadata']['object_id'] for v in items}
    from .training_annotations import excluded_crossings
    valid = session.valid & ~session.ignore & ~excluded_crossings(session)
    unknown = ~valid
    protected = unknown.copy()
    removed = []
    for ident, obj in session.objects.items():
        if ident in moving:
            removed.append(obj['mask'])
        else:
            protected |= obj['mask']
    if len(removed) != len(items):
        raise ValueError(tr(_INVALID))
    background = (engine.restore_background(session.image, removed, valid=session.valid, protected=protected)
                  if removed else session.image.copy())
    source = _source(meta)
    source.update(image_fingerprint=session.image_fingerprint, bounds=session.context.get('bounds'),
                  annotation_id=session.id, removed_ids=sorted(moving))
    scene = dict(background=background, valid=~protected, layers=[], sources=[source],
                 background_source=source, pixel_source=source['pixel_source'],
                 unknown=protected if session.shape_complete else np.ones_like(protected))
    for item in items:
        x0,y0,x1,y1 = item['metadata']['crop_bounds']
        layer = add_layer(scene,item)
        layer.update(x=(x0+x1-1)/2, y=(y0+y1-1)/2)
        layer['original_pose'] = [layer['x'],layer['y']]
        scene['layers'].append(layer)
    return scene


def _scatter(layer, rng, shape, angle_range, jitter):
    h, w = shape
    angle = float(rng.uniform(*angle_range))
    a = math.radians(angle)
    y, x = np.nonzero(layer['mask'])
    x = x - (layer['mask'].shape[1]-1)/2
    y = y - (layer['mask'].shape[0]-1)/2
    u = x*math.cos(a) + y*math.sin(a)
    v = y*math.cos(a) - x*math.sin(a)
    def coord(size, arr):
        lo, hi = 1-arr.min(), size-2-arr.max()
        if lo > hi:
            raise ValueError(tr(_POSITION))
        return float(rng.uniform(lo, hi))
    gain = layer.get('gain',1.) * rng.uniform(1-jitter,1+jitter)
    return dict(layer, angle=angle, x=coord(w,u), y=coord(h,v),
                gain=float(np.clip(gain,D['min_gain'],D['max_gain'])))


def _random_layers(scene, rng, angle_range, jitter, count_range):
    layers = scene['layers']
    if count_range:
        pool = [x for x in layers if not x.get('locked')]
        n = int(rng.integers(count_range[0],count_range[1]+1))
        layers = [x for x in layers if x.get('locked')] + [pool[i] for i in rng.integers(len(pool),size=n)]
    return [x if x.get('locked') else _scatter(x,rng,scene['background'].shape,angle_range,jitter)
            for x in layers]


def _place_pair(layers, rng, angle):
    # Keep a fixed anchor if present. Never transform a locked layer.
    j = next((i for i in range(1,len(layers)) if not layers[i].get('locked')),0)
    if len(layers)<2 or layers[j].get('locked'):
        raise ValueError(tr(_INVALID))
    i = 0 if j else 1
    layers[j] = engine.place_crossing(layers[i],layers[j],angle,
                                        first_fraction=float(rng.uniform(.25,.75)),
                                        second_fraction=float(rng.uniform(.25,.75)))
    return {i,j}


def verified_crossing(result, pair, angle):
    """A forced pair needs one contact at its requested angle, with two arms per fiber."""
    hits = [p for p in result['crossings'] if {p['first'],p['second']} == pair]
    if len(hits)!=1 or hits[0]['angle_deg'] is None or abs(hits[0]['angle_deg']-angle)>D['angle_tolerance_deg']:
        return False
    if angle == 0:
        return True  # Parallel overlap is a distinct scenario.
    first, second = sorted(pair)
    for i,j in ((first,second),(second,first)):
        mask = result['masks'][i]
        x,y,w,h = cv2.boundingRect(mask.view(np.uint8))
        roi = np.s_[y:y+h,x:x+w]
        other = result['masks'][j][roi]
        count, _, stats, _ = cv2.connectedComponentsWithStats((mask[roi] & ~other).view(np.uint8), connectivity=8)
        if count != 3 or min(stats[1:,cv2.CC_STAT_AREA]) < 2:
            return False
    return True


def _materialize(scene, rng, multiple, mode, angle_range, jitter, count_range, angle, probability, cancelled):
    cross = multiple and angle is not None and rng.random()<probability
    for retry in range(D['placement_attempts'] if multiple else 1):
        _check_cancel(cancelled)
        try:
            layers = (_random_layers(scene,rng,angle_range,jitter,count_range) if multiple else scene['layers'])
            pair = _place_pair(layers,rng,angle) if cross else None
            result = engine.render(scene['background'],layers,valid=scene['valid'],mode=mode)
            if pair and not verified_crossing(result,pair,angle):
                continue
            result['requested_crossing'] = dict(pair=sorted(pair),angle_deg=angle) if pair else None
            result['rejected_placements'] = retry
            if any(q['components']!=1 for q in result['quality']):
                raise ValueError(tr(_POSITION))
            return layers, result
        except ValueError:
            if not multiple:
                raise
    raise ValueError(tr(_POSITION))


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


def _write_image(root, name, array):
    out = root/name
    out.parent.mkdir(parents=True, exist_ok=True)
    if array.dtype == bool:
        array = array.astype(np.uint8)
    tifffile.imwrite(out,array,metadata={'axes':'YX','solodata_synthetic':True},compression='zlib')
    return _hash(out)


def _write_json(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2),encoding='utf8')
    return _hash(path)


def _asset(root, layer, assets):
    # Reuse immutable cutouts across the entire batch, even when sampling with replacement.
    key = (id(layer['image']),id(layer['mask']))
    if key not in assets:
        prefix = f'inputs/Donor_{len(assets)+1:03d}'
        assets[key] = {prefix+suffix:_write_image(root,prefix+suffix,layer[k])
                       for k,suffix in (('image','.tif'),('mask','_mask.tif'))}
    return assets[key]


def _save_tile(root, number, scene, layers, result, assets, base_files, mode, seed, cancelled):
    name = f'Tile_{number:03d}'
    directory = root/name
    directory.mkdir()
    sources = [scene['background_source']] if scene.get('background_source') is not None else []
    entries, files = [], {}
    shift = 8 if result['image'].dtype == np.uint16 else 0
    exclusive_signal = ((result['overlaps']==1)
                        & ((result['image'] >> shift)!=(scene['background'] >> shift)))
    for j,layer in enumerate(layers,1):
        _check_cancel(cancelled)
        meta = layer['metadata']
        source = _source(meta)
        if source not in sources:
            sources.append(source)
        record = {k:layer[k] for k in ('id','class_id','x','y','angle','gain')}
        if 'original_pose' in layer:
            record['original_pose'] = layer['original_pose']
        record.update(instance_id=j, name=layer['name'], source=source, metadata=meta,
                      exclusive_signal_px=int((result['masks'][j-1] & exclusive_signal).sum()),
                      background=float(layer['background']), locked=bool(layer.get('locked')),
                      alpha=layer.get('alpha',D['alpha']), assets=_asset(root,layer,assets))
        entries.append(record)
        for key in ('masks','visible'):
            path = f'{key}/{j:04d}.tif'
            files[path] = _write_image(directory,path,result[key][j-1])
    # Unannotated original pixels stay unknown. An inserted instance supervises only its own pixels.
    unknown = (scene['unknown'] & ~result['foreground']) | ~scene['valid']
    for key, array in (('image',result['image']),('valid',scene['valid']),('unknown',unknown),
                       ('foreground',result['foreground']),('overlaps',result['overlaps'])):
        files[key+'.tif'] = _write_image(directory,key+'.tif',array)
    recipe = dict(format=TILE, contains_synthetic_signal=True, defaults_version=SYNTHETIC_DEFAULTS_VERSION,
                  seed=seed, number=number, mode=mode, pixel_source=scene['pixel_source'],
                  background_source=scene.get('background_source'),background_files=base_files,
                  background_seed=scene.get('background_seed'), sources=sources, layers=entries, files=files,
                  coordinates='native xy pixel centers, origin top left, angle degrees CCW',
                  visibility='exclusive projection, last layer first', axes=result['axes'],
                  requested_crossing=result['requested_crossing'],crossings=result['crossings'], quality=result['quality'])
    digest = _write_json(directory/'recipe.json',recipe)
    pairs = {(c['first'],c['second']) for c in result['crossings']}
    return dict(id=name,path=name,sha256=digest,instances=len(entries),pairs=len(pairs),
                intersections=len(result['crossings']),rejected_placements=result['rejected_placements'],
                no_exclusive_signal=sum(e['exclusive_signal_px']==0 for e in entries))


def generate_batch(project, scene, *, count=D['count'], seed=D['seed'], mode=D['mode'], crossing_angle=None,
                   angle_range=D['angle_range'], gain_jitter=D['gain_jitter'], random_count=None,
                   crossing_probability=D['crossing_probability'], progress=None, cancelled=None):
    """Publish all tiles together or leave no visible version. One tile preserves the exact layout."""
    layers = scene['layers']
    if not layers:
        raise ValueError(tr(_EMPTY))
    shape = scene['background'].shape
    _dimensions(*shape[::-1])
    fixed = sum(bool(x.get('locked')) for x in layers)
    cap = min(D['max_layers'], D['max_layer_pixels']//scene['background'].size)
    if (not _integer(count,1,D['max_count']) or not _integer(seed,0,D['max_seed'])
            or not 0<=gain_jitter<=.5 or not 0<=crossing_probability<=1 or len(layers)>cap
            or not -360<=angle_range[0]<=angle_range[1]<=360
            or mode not in ('add','max','replace','alpha')
            or (crossing_angle is not None and not 0<=crossing_angle<=90)
            or (random_count is not None and (fixed==len(layers) or not _integer(random_count[0],1,cap-fixed)
                or not _integer(random_count[1],random_count[0],cap-fixed)))
            or (count>1 and crossing_angle is not None and crossing_probability and
                (fixed==len(layers) or (fixed+random_count[0] if random_count else len(layers))<2))):
        raise ValueError(tr(_INVALID))
    for layer in layers:
        _compatible(scene.get('background_source') or layers[0]['metadata'],layer['metadata'])
    _check_cancel(cancelled)
    require_current(project)
    folder = Path(project.workspace).resolve(strict=True) / 'synthetic'
    lock = require_owned_path(project, folder / '.generation.lock')
    parent = filesystem_path(folder)
    parent.mkdir(exist_ok=True)
    rng = np.random.default_rng(seed)
    with OperationLock(filesystem_path(lock)), tempfile.TemporaryDirectory(dir=parent,prefix='.staging-') as tmp:
        stage = Path(tmp)
        base_files = {f'inputs/{k}.tif':_write_image(stage,f'inputs/{k}.tif',scene[k])
                      for k in ('background','valid','unknown')}
        samples,assets = [],{}
        for i in range(1,count+1):
            rendered, result = _materialize(scene,rng,count>1,mode,angle_range,gain_jitter,random_count,
                                            crossing_angle,crossing_probability,cancelled)
            samples.append(_save_tile(stage,i,scene,rendered,result,assets,base_files,mode,seed,cancelled))
            del result
            if progress:
                progress(i,count)
        counts = {k:sum(s[k] for s in samples) for k in
                  ('instances','pairs','intersections','rejected_placements','no_exclusive_signal')}
        counts['tiles_with_overlaps'] = sum(s['pairs']>0 for s in samples)
        doc = dict(format=FORMAT, samples=samples, seed=seed, count=count, mode=mode, counts=counts,
                   opencv_version=cv2.__version__, tifffile_version=tifffile.__version__,
                   contains_synthetic_signal=True, angle_range=angle_range, crossing_angle=crossing_angle,
                   gain_jitter=gain_jitter, random_count=random_count,crossing_probability=crossing_probability,
                   generator_version=2,numpy_version=np.__version__,defaults_version=SYNTHETIC_DEFAULTS_VERSION)
        _write_json(stage/'manifest.json',doc)
        _check_cancel(cancelled)
        require_current(project)
        require_owned_path(project, lock)
        destination = version_path(parent,'Generation')
        stage.rename(destination)
    return Path(project.workspace)/'synthetic'/destination.name


def _read_image(root, key, hashes, *, mask=False):
    path = root/key
    if path.resolve()!=path or path.stat().st_size>80*1024**2:
        raise ValueError(tr(_BROKEN))
    raw = path.read_bytes()
    if sha256(raw).hexdigest()!=hashes[key]:
        raise ValueError(tr(_BROKEN))
    with tifffile.TiffFile(io.BytesIO(raw)) as f:
        if len(f.pages)!=1:
            raise ValueError(tr(_BROKEN))
        page = f.pages[0]
        if (len(page.shape)!=2 or max(page.shape)>D['max_side'] or page.dtype not in (np.uint8,np.uint16)):
            raise ValueError(tr(_BROKEN))
        data = page.asarray()
    if mask and data.max()>1:
        raise ValueError(tr(_BROKEN))
    return data.astype(bool) if mask else data


def load_scene(tile_dir):
    """Restore saved background and donors without consulting mutable project data."""
    tile = filesystem_path(tile_dir).resolve(strict=True)
    root = tile.parent
    try:
        if ((root/'manifest.json').stat().st_size>64*1024**2 or (tile/'recipe.json').stat().st_size>64*1024**2
                or (tile/'recipe.json').resolve()!=tile/'recipe.json'
                or (root/'manifest.json').resolve()!=root/'manifest.json'):
            raise ValueError(tr(_BROKEN))
        doc = json.loads((root/'manifest.json').read_bytes())
        sample, = [s for s in doc['samples'] if s['path']==tile.name]
        raw = (tile/'recipe.json').read_bytes()
        data = json.loads(raw)
        if (doc['format']!=FORMAT or data['format']!=TILE or sha256(raw).hexdigest()!=sample['sha256']
                or data['mode'] not in engine.MODES or data['pixel_source'] not in ('original','active')
                or not isinstance(data['layers'],list) or not 0<len(data['layers'])<=D['max_layers']):
            raise ValueError(tr(_BROKEN))
        scene = {k:_read_image(root,f'inputs/{k}.tif',data['background_files'],mask=k!='background')
                 for k in ('background','valid','unknown')}
        shape = scene['background'].shape
        _dimensions(*shape[::-1])
        if (scene['valid'].shape!=shape or scene['unknown'].shape!=shape
                or scene['background'].size*len(data['layers'])>D['max_layer_pixels']):
            raise ValueError(tr(_BROKEN))
        scene.update(layers=[],**{k:data[k] for k in ('sources','mode','background_source','pixel_source','background_seed')})
        assets = {}
        for record in data['layers']:
            if (not isinstance(record['name'],str) or not isinstance(record['id'],str)
                    or not isinstance(record['metadata'],dict) or record['source']!=_source(record['metadata'])
                    or type(record['locked']) is not bool or type(record['class_id']) is not int
                    or record['class_id']!=1 or not D['min_gain']<=record['gain']<=D['max_gain']
                    or any(type(record[k]) not in (float,int) or not math.isfinite(record[k])
                           for k in ('angle','x','y','gain','background','alpha'))):
                raise ValueError(tr(_BROKEN))
            files = record['assets']
            key, = [k for k in files if re.fullmatch(r'inputs/Donor_[0-9]{3}\.tif',k)]
            signature = tuple(sorted(files.items()))
            if signature not in assets:
                image = _read_image(root,key,files)
                mask = _read_image(root,key[:-4]+'_mask.tif',files,mask=True)
                if image.shape!=mask.shape or image.size>4_194_304:
                    raise ValueError(tr(_BROKEN))
                assets[signature] = (image,mask)
            image,mask = assets[signature]
            scene['layers'].append(dict(record,image=image,mask=mask,pixel_source=data['pixel_source']))
        preview = engine.render(scene['background'], scene['layers'], valid=scene['valid'], mode=scene['mode'])
        expected = {'image':preview['image'], 'overlaps':preview['overlaps'],
                    'foreground':preview['foreground'], 'valid':scene['valid'],
                    'unknown':(scene['unknown'] & ~preview['foreground']) | ~scene['valid']}
        for key in ('masks','visible'):
            expected.update({f'{key}/{i:04d}':a for i,a in enumerate(preview[key],1)})
        for key, array in expected.items():
            other = _read_image(tile,key+'.tif',data['files'],mask=array.dtype==bool)
            if other.dtype!=array.dtype or not np.array_equal(array,other):
                raise ValueError(tr(_BROKEN))
        return scene
    except (KeyError, TypeError, ValueError, OSError, IndexError, AttributeError, OverflowError) as exc:
        raise ValueError(tr(_BROKEN)) from exc
