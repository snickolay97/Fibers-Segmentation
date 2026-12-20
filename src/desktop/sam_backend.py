"""Small local segmenter boundary, deliberately free of torch and model imports."""
from dataclasses import asdict, dataclass, field
from pathlib import Path
import hashlib
import json
import math
from numbers import Real
import os
import re
import stat
import subprocess
import threading
import time
import urllib.request
from urllib.parse import urlsplit
from zipfile import BadZipFile
import numpy as np

from .i18n import register_translations, tr
from .file_revision import file_revision
from src.default_settings import ANNOTATION_DEFAULTS, MICROSCOPY_DEFAULTS


_WEIGHT_HASHES = {}

SAM3_REQUIRED_FILES = ('model.safetensors', 'config.json', 'processor_config.json')
EFFICIENT_SAM_REVISION = 'd525f622e6f640acf5a0fc37c7ca1f243da5bde0'
EFFICIENT_SAM_POINT_LIMIT = 6
MICROSCOPY_PERCENTILE = 'microscopy_percentile'
_MICROSCOPY_PERCENTILES = MICROSCOPY_DEFAULTS['contrast_percentiles']
_UNSAFE_WORKER = 'Select a trusted local Python executable outside the data project.'
_UNSAFE_URL = 'The SAM download address is not approved. Choose verified local weights instead.'
register_translations({
    _UNSAFE_WORKER: 'Выберите доверенный локальный интерпретатор Python за пределами проекта с данными.',
    _UNSAFE_URL: 'Адрес загрузки SAM не разрешён. Выберите проверенные локальные веса.',
}, hebrew={
    _UNSAFE_WORKER: 'בחרו קובץ הפעלה מקומי ומהימן של Python מחוץ לתיקיית פרויקט הנתונים.',
    _UNSAFE_URL: 'כתובת ההורדה של SAM אינה מאושרת. בחרו משקולות מקומיות שנבדקו.',
})


# Keep profile identifiers, display names and architecture selection shared by
# the editor, worker and command-line tools. Importing this registry is cheap.
SAM_PROFILES = {
    'vit_b': dict(backend='micro_sam', label='μSAM · vit_b', sam1_architecture='vit_b'),
    'vit_b_lm': dict(backend='micro_sam', label='μSAM · vit_b_lm', sam1_architecture='vit_b'),
    'vit_l': dict(backend='micro_sam', label='SAM1 · ViT-L', sam1_architecture='vit_l'),
    'vit_h': dict(backend='micro_sam', label='SAM1 · ViT-H', sam1_architecture='vit_h'),
    'sam2.1_hiera_small': dict(backend='sam2', label='SAM 2.1 · Hiera Small',
                             config='configs/sam2.1/sam2.1_hiera_s.yaml'),
    'sam2.1_hiera_large': dict(backend='sam2', label='SAM 2.1 · Hiera Large',
                             config='configs/sam2.1/sam2.1_hiera_l.yaml'),
    'sam3': dict(backend='sam3', label='SAM 3 · Meta'),
    'efficient_sam_vitt': dict(backend='efficient_sam', label='EfficientSAM · ViT-Tiny'),
}


register_translations({
    'SAM checkpoint is missing. Select a local file or download official weights explicitly.':
        'Нет checkpoint SAM. Выберите локальный файл или явно загрузите официальные веса.',
    'SAM requires a selected uint8 or uint16 grayscale region.':
        'SAM требуется выбранная серая область uint8 или uint16.',
    'SAM prompt is outside the selected native region.': 'Подсказка SAM находится вне выбранной области в исходном разрешении.',
    'The positive prompt is outside valid pixels.': 'Положительная подсказка находится вне действительных пикселей.',
    'SAM validity does not match the selected image.': 'Validity SAM не соответствует выбранному изображению.',
    'SAM request exceeds the bounded region limit (4 MP). Open a smaller region.':
        'Запрос SAM превышает предел области 4 Мп. Откройте меньшую область.',
    'SAM returned an unexpected mask size.': 'SAM вернул маску неверного размера.',
    'SAM returned a stale result. Run the request again.': 'SAM вернул устаревший результат. Повторите запрос.',
    'SAM was cancelled; the draft is unchanged.': 'SAM отменён; черновик сохранён без изменения.',
    'Choose the optional SAM Python environment. Manual annotation remains available.':
        'Выберите Python отдельного окружения SAM. Ручная разметка остаётся доступной.',
    'This model does not support the selected automatic mode or its instance decoder is missing.':
        'Модель не поддерживает выбранный автоматический режим или отсутствует instance decoder.',
    'Add a positive point or a rectangle before requesting SAM.':
        'Добавьте положительную точку или прямоугольник перед запросом SAM.',
    'Unsupported SAM model profile.': 'Неподдерживаемый профиль SAM.',
    'SAM request has an invalid structure.': 'Запрос SAM имеет некорректную структуру.',
    'SAM returned an invalid response.': 'SAM вернул некорректный ответ.',
})


class SamError(RuntimeError):
    """A recoverable optional segmentation error."""

    def __init__(self, message, code='request'):
        super().__init__(tr(message))
        self.code = code


def has_sam3_bundle(folder):
    """Check for the local SAM 3 bundle without loading its weights."""
    if not folder:
        return False
    try:
        files = ((Path(folder) / name).stat() for name in SAM3_REQUIRED_FILES)
        return all(stat.S_ISREG(file.st_mode) and file.st_size > 0 for file in files)
    except OSError:
        return False


@dataclass(frozen=True)
class SamModel:
    backend: str
    profile: str
    checkpoint: str
    device: str = 'cpu'
    decoder: str | None = None
    python: str | None = None

    def validate(self):
        if (not isinstance(self.backend, str) or not isinstance(self.profile, str)
                or self.profile not in SAM_PROFILES
                or self.backend != SAM_PROFILES[self.profile]['backend']):
            raise SamError('Unsupported SAM model profile.')
        if self.device not in ('cpu', 'cuda'):
            raise SamError('SAM device must be cpu or cuda.')
        return self.identity()

    def identity(self):
        if self.backend == 'sam3':
            folder = Path(self.checkpoint or '')
            if not has_sam3_bundle(self.checkpoint):
                raise SamError('Select the SAM 3 folder containing model.safetensors, config.json and processor_config.json.',
                               'checkpoint')
            return dict(backend=self.backend, profile=self.profile, device=self.device,
                        checkpoint_sha256=file_hash(folder / 'model.safetensors'),
                        config_sha256=file_hash(folder / 'config.json'),
                        processor_sha256=file_hash(folder / 'processor_config.json'), decoder_sha256=None)
        return dict(backend=self.backend, profile=self.profile, device=self.device,
                    checkpoint_sha256=file_hash(self.checkpoint),
                    decoder_sha256=file_hash(self.decoder) if self.decoder else None)


@dataclass
class SamRequest:
    image: np.ndarray
    valid: np.ndarray
    context: dict = field(default_factory=dict)
    points: list = field(default_factory=list)
    box: list | None = None
    mode: str = 'interactive'
    parameters: dict = field(default_factory=dict)

    def _validate_image(self):
        if (not isinstance(self.image, np.ndarray) or self.image.ndim != 2
                or self.image.dtype not in (np.dtype('uint8'), np.dtype('uint16'))):
            raise SamError('SAM requires a selected uint8 or uint16 grayscale region.')
        h, w = self.image.shape
        if h <= 0 or w <= 0:
            raise SamError('SAM request has an invalid structure.')
        if h * w > ANNOTATION_DEFAULTS['max_sam_pixels']:
            raise SamError('SAM request exceeds the bounded region limit (4 MP). Open a smaller region.')
        _validate_validity(self.valid, self.image.shape)
        _request_dictionary(self.context)
        if ('model_input_normalization' in self.context
                and self.input_normalization != MICROSCOPY_PERCENTILE):
            raise SamError('SAM request has an invalid structure.')

    @property
    def input_normalization(self):
        return self.context.get('model_input_normalization')

    def image_preparation(self):
        return _image_preparation(self.image, valid=self.valid, normalization=self.input_normalization)

    def validate(self):
        self._validate_image()
        h, w = self.image.shape
        if not isinstance(self.points, (list, tuple)):
            raise SamError('SAM request has an invalid structure.')
        for point in self.points:
            if not isinstance(point, (list, tuple)) or len(point) != 3:
                raise SamError('SAM request has an invalid structure.')
            x, y, label = point
            if (type(x) not in (int, float) or type(y) not in (int, float)
                    or not _finite_number(x) or not _finite_number(y)
                    or type(label) is not int or label not in (0, 1)):
                raise SamError('SAM request has an invalid structure.')
            if not (0 <= x < w and 0 <= y < h):
                raise SamError('SAM prompt is outside the selected native region.')
            if label and not self.valid[int(y), int(x)]:
                raise SamError('The positive prompt is outside valid pixels.')
        if self.box is not None:
            if (not isinstance(self.box, (list, tuple)) or len(self.box) != 4
                    or any(type(value) not in (int, float) or not _finite_number(value) for value in self.box)):
                raise SamError('SAM request has an invalid structure.')
            x0, y0, x1, y1 = self.box
            if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
                raise SamError('SAM prompt is outside the selected native region.')
        if not isinstance(self.mode, str) or self.mode not in ('interactive', 'amg', 'ais'):
            raise SamError('SAM request has an invalid structure.')
        _request_dictionary(self.parameters)
        if self.mode == 'interactive' and not (self.box or any(p[2] for p in self.points)):
            raise SamError('Add a positive point or a rectangle before requesting SAM.')

    def image_key(self, model):
        """Bind cached image data to exact pixels, validity, region and model bytes."""
        self._validate_image()
        return self._image_key(model.identity())

    def _image_key(self, model_identity):
        return digest(dict(model=model_identity, context=self.context,
                           pixels=array_hash(self.image), valid=array_hash(self.valid),
                           preparation=self.image_preparation()))

    def key(self, model):
        return self.keys(model.identity())[0]

    def keys(self, model_identity):
        """Compute the request and image keys in one pass over both native arrays."""
        self.validate()
        coordinates = len(self.points) + (2 if self.box else 0)
        if model_identity['backend'] == 'efficient_sam' and coordinates > EFFICIENT_SAM_POINT_LIMIT:
            raise SamError('EfficientSAM supports up to six points. A box uses two of them.', 'prompt_limit')
        image_key = self._image_key(model_identity)
        key = digest(dict(image_key=image_key, points=self.points, box=self.box,
                          mode=self.mode, parameters=self.parameters))
        return key, image_key


def _finite_number(value):
    try:
        return not isinstance(value, (bool, np.bool_)) and isinstance(value, Real) and math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _request_dictionary(value):
    if not isinstance(value, dict):
        raise SamError('SAM request has an invalid structure.')
    try:
        json.dumps(value, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as error:
        raise SamError('SAM request has an invalid structure.') from error


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode('utf-8')).hexdigest()


def _reject_json_constant(value):
    raise ValueError('Non-finite JSON number: ' + value)


def read_protocol_json(path):
    """Read finite JSON only; each endpoint validates its own v1 envelope."""
    return json.loads(Path(path).read_text(encoding='utf-8'), parse_constant=_reject_json_constant)


def array_hash(value):
    pixels = np.ascontiguousarray(value)
    result = hashlib.sha256(str(pixels.dtype).encode() + str(pixels.shape).encode())
    result.update(pixels)
    return result.hexdigest()


def file_hash(path):
    if not path or not Path(path).is_file():
        raise SamError('SAM checkpoint is missing. Select a local file or download official weights explicitly.', 'checkpoint')
    source = Path(path).resolve()
    before = file_revision(source)
    key = (str(source), before)
    # Windows change time can be identical for two writes in one clock tick.
    # Rehash recently changed files until that timestamp is safely in the past;
    # installed multi-GB checkpoints retain the normal revision-based cache.
    changed_ns = before[-1]
    if changed_ns is not None and os.name == 'nt':
        changed_ns = (changed_ns - 116444736000000000) * 100
    cacheable = changed_ns is not None and time.time_ns() - changed_ns >= 2_000_000_000
    if cacheable and key in _WEIGHT_HASHES:
        return _WEIGHT_HASHES[key]
    result = hashlib.sha256()
    with source.open('rb') as reader:
        for block in iter(lambda: reader.read(1024 * 1024), b''):
            result.update(block)
    if file_revision(source) != before:
        raise SamError('SAM checkpoint changed while being read.', 'stale')
    if len(_WEIGHT_HASHES) >= 8:
        _WEIGHT_HASHES.clear()
    if cacheable:
        _WEIGHT_HASHES[key] = result.hexdigest()
    return result.hexdigest()


def _grayscale_pixels(image):
    pixels = np.asarray(image)
    if pixels.ndim != 2 or pixels.dtype not in (np.uint8, np.uint16):
        raise SamError('SAM requires a selected uint8 or uint16 grayscale region.')
    return pixels


def _validate_validity(valid, shape):
    if not isinstance(valid, np.ndarray) or valid.dtype != np.dtype(bool) or valid.shape != shape:
        raise SamError('SAM validity does not match the selected image.')


def prepare_image(image, *, valid=None, normalization=None):
    """Prepare model-only RGB bytes without altering the scientific native array."""
    pixels = _grayscale_pixels(image)
    preparation = _image_preparation(pixels, valid=valid, normalization=normalization)
    if normalization == MICROSCOPY_PERCENTILE:
        gray = _microscopy_grayscale(pixels, valid, preparation['microscopy_contrast']['applied_cutoffs'])
    else:
        gray = pixels if pixels.dtype == np.uint8 else (pixels >> 8).astype(np.uint8)
    return np.stack((gray, gray, gray), axis=-1), preparation


def microscopy_preview(image, valid):
    """Return the microscopy model input as single-channel uint8 on the native grid."""
    pixels = _grayscale_pixels(image)
    contrast = _microscopy_contrast(pixels, valid)
    return _microscopy_grayscale(pixels, valid, contrast['applied_cutoffs'])


def _image_preparation(pixels, *, valid=None, normalization=None):
    """Describe validated input without allocating its model RGB view."""
    preparation = dict(
        native_dtype=str(pixels.dtype), uint16_to_uint8='right_shift_8' if pixels.dtype == np.uint16 else 'identity',
        channels='selected_grayscale_repeated_RGB', input_shape=list(pixels.shape),
        native_pixels_modified=False)
    if normalization is None:
        return preparation
    if normalization != MICROSCOPY_PERCENTILE:
        raise SamError('SAM request has an invalid structure.')
    if pixels.dtype == np.uint16:
        preparation['uint16_to_uint8'] = normalization
    preparation['microscopy_contrast'] = _microscopy_contrast(pixels, valid)
    return preparation


def _microscopy_contrast(pixels, valid):
    _validate_validity(valid, pixels.shape)
    owned_pixels = pixels[valid]
    contrast = dict(profile=MICROSCOPY_PERCENTILE, percentiles=list(_MICROSCOPY_PERCENTILES),
                    observed_cutoffs=None, applied_cutoffs=None, operation='no_valid_pixels_black')
    if not owned_pixels.size:
        return contrast
    observed = np.percentile(owned_pixels, _MICROSCOPY_PERCENTILES, method='linear', overwrite_input=True).tolist()
    contrast['observed_cutoffs'] = observed
    if observed[1] > observed[0]:
        contrast.update(applied_cutoffs=observed, operation='percentile_clip')
        return contrast
    lower, upper = float(owned_pixels.min()), float(owned_pixels.max())
    if upper > lower:
        contrast.update(applied_cutoffs=[lower, upper], operation='valid_minmax')
    else:
        contrast['operation'] = 'constant_black'
    return contrast


def _microscopy_grayscale(pixels, valid, cutoffs):
    if cutoffs is None:
        return np.zeros(pixels.shape, dtype=np.uint8)
    lower, upper = cutoffs
    gray = pixels.astype(np.float64)
    gray -= lower
    gray *= 255.0 / (upper - lower)
    np.clip(gray, 0.0, 255.0, out=gray)
    np.rint(gray, out=gray)
    result = gray.astype(np.uint8)
    result[~valid] = 0
    return result


def _installation_root(application):
    """Recognize only an app in the active launcher's versioned package tree."""
    launcher = Path(os.environ.get('SOLODATA_PILOT_LAUNCHER') or '')
    if (launcher.is_absolute() and launcher.name.lower() == 'solodata.exe'
            and application.name == 'app' and application.parent.parent == launcher.parent / 'packages'):
        return launcher.parent
    return None


def restored_worker_python(saved, device, *, profile):
    """Refresh only bundled interpreters. Their ._pth files bind them to their own release."""
    if saved:
        installation = _installation_root(Path(__file__).resolve().parents[2])
        if not installation:
            return saved
        worker = Path(saved)
        old_app = worker.parent.parent
        if old_app != installation / 'app' and _installation_root(old_app) != installation:
            return saved
        if worker not in (old_app / '.sam-env/python.exe', old_app / '.sam-gpu-env/python.exe'):
            return saved
    return installed_worker_python(device, profile=profile)


def installed_worker_python(device, *, profile=None, application_root=None):
    """Find a dedicated interpreter without importing torch or probing hardware."""
    if device not in ('cpu', 'cuda'):
        raise SamError('SAM device must be cpu or cuda.')
    root = Path(application_root) if application_root is not None else Path(__file__).resolve().parents[2]
    if profile == 'sam3':
        environment = root / '.sam3-env'
    else:
        environment = root / ('.sam-gpu-env' if device == 'cuda' else '.sam-env')
    for relative in ('Scripts/python.exe', 'python.exe', 'bin/python'):
        candidate = environment / relative
        if candidate.is_file():
            # Preserve the environment selected by a POSIX bin/python symlink.
            return str(candidate.absolute())
    return None


def installed_model_files(profile, workspace, *, application_root=None):
    """Find known checkpoint filenames locally; never download or load a model.

    Project-local weights take priority. A microscopy decoder is paired only
    from the same folder as its checkpoint; actual compatibility is checked
    by the worker when the owner requests inference.
    """
    if profile not in SAM_PROFILES:
        raise SamError('Unsupported SAM model profile.')
    workspace = Path(workspace)
    application_root = Path(application_root) if application_root is not None else Path(__file__).resolve().parents[2]
    folders = (workspace / 'models' / 'sam', workspace / 'models', workspace / '.sam-models',
               application_root / '.sam-models')
    installation = _installation_root(application_root)
    if installation:
        folders += (installation / 'app' / '.sam-models',)
    for folder in folders:
        checkpoint = folder / OFFICIAL_WEIGHTS[profile]['filename']
        if profile == 'sam3':
            if has_sam3_bundle(checkpoint):
                return dict(checkpoint=str(checkpoint.resolve()), decoder=None)
            continue
        if not checkpoint.is_file():
            continue
        decoder = folder / OFFICIAL_WEIGHTS['vit_b_lm_decoder']['filename'] if profile == 'vit_b_lm' else None
        return dict(checkpoint=str(checkpoint.resolve()),
                    decoder=str(decoder.resolve()) if decoder is not None and decoder.is_file() else None)
    return None


def supported_modes(model):
    if model.backend == 'micro_sam':
        modes = ('interactive', 'amg')
        if model.profile == 'vit_b_lm' and model.decoder and Path(model.decoder).is_file():
            modes += ('ais',)
        return modes
    return ('interactive',)


OFFICIAL_WEIGHTS = {
    'sam3': dict(filename='sam3', registry='https://huggingface.co/facebook/sam3'),
    'efficient_sam_vitt': dict(
        filename='efficient_sam_vitt_torchscript.pt',
        size_bytes=41074768,
        url=f'https://raw.githubusercontent.com/yformer/EfficientSAM/{EFFICIENT_SAM_REVISION}/torchscripted_model/efficient_sam_vitt_torchscript.pt',
        checksum='sha256:1d300fa20a94f40bf307616a3979f4d4b6a4a347edd08ed37d69535c2185188e',
        license='Apache-2.0', registry=f'https://github.com/yformer/EfficientSAM/tree/{EFFICIENT_SAM_REVISION}'),
    'vit_b': dict(filename='sam_vit_b_01ec64.pth',
                  url='https://dl.fbaipublicfiles.com/segment_anything/sam_vit_b_01ec64.pth',
                  size_bytes=375042383,
                  checksum='sha256:ec2df62732614e57411cdcf32a23ffdf28910380d03139ee0f4fcbe91eb8c912',
                  license='Apache-2.0', registry='https://github.com/facebookresearch/segment-anything#model-checkpoints'),
    'vit_l': dict(filename='sam_vit_l_0b3195.pth',
                  url='https://dl.fbaipublicfiles.com/segment_anything/sam_vit_l_0b3195.pth',
                  size_bytes=1249524607,
                  checksum='sha256:3adcc4315b642a4d2101128f611684e8734c41232a17c648ed1693702a49a622',
                  license='Apache-2.0', registry='https://github.com/facebookresearch/segment-anything#model-checkpoints'),
    'vit_h': dict(filename='sam_vit_h_4b8939.pth',
                  url='https://dl.fbaipublicfiles.com/segment_anything/sam_vit_h_4b8939.pth',
                  size_bytes=2564550879,
                  checksum='sha256:a7bf3b02f3ebf1267aba913ff637d9a2d5c33d3173bb679e46d9f338c26f262e',
                  license='Apache-2.0', registry='https://github.com/facebookresearch/segment-anything#model-checkpoints'),
    'vit_b_lm': dict(filename='vit_b_lm.pt',
                     url='https://uk1s3.embassy.ebi.ac.uk/public-datasets/bioimage.io/diplomatic-bug/1.2/files/vit_b.pt',
                     checksum='sha256:ffe862fa5b58d78375506041faf0eb3927ced5b5391e8be383e6d7ac07aed924',
                     license='CC-BY-4.0',
                     registry='https://uk1s3.embassy.ebi.ac.uk/public-datasets/bioimage.io/diplomatic-bug/1.2/files/rdf.yaml'),
    'vit_b_lm_decoder': dict(filename='vit_b_lm_decoder.pt',
                             url='https://uk1s3.embassy.ebi.ac.uk/public-datasets/bioimage.io/diplomatic-bug/1.2/files/vit_b_decoder.pt',
                             checksum='sha256:3a1566aada52e24299286527ec60c966d213db86ee656c67439c71c1b4182c26',
                             license='CC-BY-4.0',
                             registry='https://uk1s3.embassy.ebi.ac.uk/public-datasets/bioimage.io/diplomatic-bug/1.2/files/rdf.yaml'),
    'sam2.1_hiera_small': dict(filename='sam2.1_hiera_small.pt',
                               url='https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_small.pt',
                               checksum='sha256:6d1aa6f30de5c92224f8172114de081d104bbd23dd9dc5c58996f0cad5dc4d38',
                               license='Apache-2.0',
                               registry='https://huggingface.co/facebook/sam2.1-hiera-small/blob/main/sam2.1_hiera_small.pt'),
    'sam2.1_hiera_large': dict(filename='sam2.1_hiera_large.pt',
                               url='https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_large.pt',
                               checksum='sha256:2647878d5dfa5098f2f8649825738a9345572bae2d4350a2468587ece47dd318',
                               license='Apache-2.0',
                               registry='https://huggingface.co/facebook/sam2.1-hiera-large/blob/main/sam2.1_hiera_large.pt'),
}


_WEIGHT_HOSTS = frozenset({'dl.fbaipublicfiles.com', 'raw.githubusercontent.com', 'uk1s3.embassy.ebi.ac.uk'})


def _check_download_url(url, *, redirect=False):
    """Limit both initial requests and redirects before the next network operation."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ''
        known = host in _WEIGHT_HOSTS or (
            redirect and host.endswith(('.fbcdn.net', '.githubusercontent.com', '.embassy.ebi.ac.uk')))
        if (known and parsed.scheme == 'https' and parsed.netloc.lower() in (host, host + ':443')
                and re.fullmatch(r'[a-z0-9.-]+', host)):
            return
    except ValueError as error:
        raise SamError(_UNSAFE_URL, 'download') from error
    raise SamError(_UNSAFE_URL, 'download')


class _WeightRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_download_url(newurl, redirect=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_official(profile, destination, *, decoder=False, progress=None, cancelled=None):
    """Download explicitly and verify SHA-256 with the application's standard library."""
    if profile == 'sam3':
        raise SamError('Download SAM 3 with tools/sam3_weights.py after obtaining access to facebook/sam3.',
                       'download')
    asset = OFFICIAL_WEIGHTS[profile + '_decoder' if decoder else profile]
    url = asset['url']
    _check_download_url(url)
    opener = urllib.request.build_opener(_WeightRedirects())
    target = Path(destination).absolute()
    if target.is_dir() or not target.suffix:
        target = target / asset['filename']
    target = target.parent.resolve() / target.name
    target.parent.mkdir(parents=True, exist_ok=True)
    sidecar_path = target.with_suffix(target.suffix + '.json')
    if os.path.lexists(target) or os.path.lexists(sidecar_path):
        raise SamError('Weights already exist. Select another destination; existing weights are preserved.', 'download')
    temporary = target.with_suffix(target.suffix + '.partial')
    temporary_created = False
    try:
        # Claim staging before network IO. A competing download must neither
        # overwrite nor remove a .partial file owned by another request.
        writer = temporary.open('xb')
        temporary_created = True
        with writer, opener.open(url, timeout=30) as source:
            total, done = int(source.headers.get('Content-Length', 0)), 0
            while True:
                if cancelled and cancelled():
                    raise SamError('SAM download was cancelled.', 'cancelled')
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > asset.get('size_bytes', 4 * 1024**3):
                    raise SamError('Official SAM checkpoint checksum does not match. Download it again.', 'checksum')
                writer.write(chunk)
                if progress:
                    progress(done, total)
        if done != asset.get('size_bytes', done):
            raise SamError('Official SAM checkpoint checksum does not match. Download it again.', 'checksum')
        actual = file_hash(temporary)
        if 'sha256:' + actual != asset['checksum']:
            raise SamError('Official SAM checkpoint checksum does not match. Download it again.', 'checksum')
        from .export_safety import publish_new
        publish_new(temporary, target)
        metadata = dict(asset, path=str(target), sha256=actual, official_checksum_verified=True)
        with sidecar_path.open('x', encoding='utf-8') as sidecar:
            json.dump(metadata, sidecar, indent=2)
        return metadata
    finally:
        if temporary_created and temporary.exists():
            temporary.unlink()


@dataclass
class SamResult:
    key: str
    masks: list
    scores: list
    provenance: dict
    raw_masks: list | None = None

    @classmethod
    def from_arrays(cls, key, request, masks, scores, provenance):
        if not isinstance(request, SamRequest):
            raise SamError('SAM returned an invalid response.', 'protocol')
        request._validate_image()
        if (not isinstance(key, str) or not key or not isinstance(masks, (list, tuple))
                or not isinstance(scores, (list, tuple)) or len(scores) != len(masks)
                or not isinstance(provenance, dict)):
            raise SamError('SAM returned an invalid response.', 'protocol')
        try:
            json.dumps(provenance, allow_nan=False)
        except (TypeError, ValueError, OverflowError) as error:
            raise SamError('SAM returned an invalid response.', 'protocol') from error
        prior_clipped = provenance.get('clipped_invalid_pixels', 0)
        if type(prior_clipped) is not int or prior_clipped < 0:
            raise SamError('SAM returned an invalid response.', 'protocol')
        if any(not _finite_number(score) for score in scores):
            raise SamError('SAM returned an invalid response.', 'protocol')
        valid = request.valid
        result, clipped = [], 0
        for mask in masks:
            if not isinstance(mask, np.ndarray) or mask.dtype != np.dtype(bool):
                raise SamError('SAM returned an invalid response.', 'protocol')
            if mask.shape != valid.shape:
                raise SamError('SAM returned an unexpected mask size.', 'protocol')
            binary = mask
            clipped += int(np.count_nonzero(binary & ~valid))
            result.append(binary & valid)
        provenance = dict(provenance, clipped_invalid_pixels=prior_clipped + clipped,
                          reviewed=False, mask_grid='native_region_YX')
        return cls(key, result, [float(score) for score in scores], provenance,
                   list(masks) if not prior_clipped else None)

    def is_current(self, model, request):
        return self.key == request.key(model)


class SamJob:
    """One cancellable subprocess; a late/cancelled result is never applicable.

    Image embeddings are deliberately not reused across processes. The complete
    request and its result are bound to native bytes, checkpoint SHA256, region,
    preparation and prompts, so editing even a low uint16 bit changes identity.
    """

    def __init__(self, model, request, workdir):
        self._prepare(model, request, workdir)
        self._log = (self.directory / 'worker.log').open('wb')
        try:
            self.process = _spawn_sam(self._python, self.directory, log=self._log)
        except OSError as error:
            self._log.close()
            raise SamError(str(error), 'environment') from error

    def _prepare(self, model, request, workdir):
        model_identity = model.validate()
        self.key, image_key = request.keys(model_identity)
        if request.mode not in supported_modes(model):
            raise SamError('This model does not support the selected automatic mode or its instance decoder is missing.')
        self.model, self.request = model, request
        self.directory = Path(workdir).resolve()
        self._python = _worker_python(model.python, self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        if (self.directory / 'request.json').exists():
            raise SamError('SAM job directory already contains a request.', 'protocol')
        np.savez(self.directory / 'input.npz', image=request.image, valid=np.asarray(request.valid, bool))
        document = dict(schema_version=1, key=self.key, image_key=image_key,
                        model=asdict(model), model_identity=model_identity,
                        context=request.context, points=request.points, box=request.box,
                        mode=request.mode, parameters=request.parameters)
        (self.directory / 'request.json').write_text(json.dumps(document), encoding='utf-8')
        self.cancelled, self._result, self._error = False, None, None

    @property
    def progress(self):
        try:
            lines = (self.directory / 'worker.log').read_text(encoding='utf-8', errors='replace').splitlines()
            for line in reversed(lines):
                try:
                    event = json.loads(line)
                    if event.get('type') == 'progress':
                        message = tr(event.get('message', ''))
                        if 'current' in event and 'total' in event:
                            message += f" {event['current']}/{event['total']}"
                        return message
                except (ValueError, AttributeError):
                    pass
        except OSError:
            pass
        return ''

    def cancel(self):
        self.cancelled = True
        _stop_worker(self.process)
        self._log.close()

    def poll(self):
        if self.cancelled:
            raise SamError('SAM was cancelled; the draft is unchanged.', 'cancelled')
        if self._result is not None:
            return self._result
        if self._error is not None:
            raise self._error
        exit_code = self.process.poll()
        if exit_code is None:
            return None
        self._log.close()
        return self._read_response(exit_code)

    def _read_response(self, exit_code):
        """Use the same strict result verification for both process lifetimes."""
        try:
            document = read_protocol_json(self.directory / 'response.json')
            if (not isinstance(document, dict) or type(document.get('schema_version')) is not int
                    or document['schema_version'] != 1 or not isinstance(document.get('key'), str)
                    or not document['key']):
                raise SamError('SAM returned an invalid response.', 'protocol')
            if document.get('key') != self.key:
                raise SamError('SAM returned a stale result. Run the request again.', 'stale')
            if 'error' in document:
                if (not isinstance(document['error'], str) or not document['error'].strip()
                        or not isinstance(document.get('code'), str) or not document['code'].strip()
                        or any(key in document for key in ('mask_keys', 'scores', 'provenance'))
                        or 'details' in document and not isinstance(document['details'], str)):
                    raise SamError('SAM returned an invalid response.', 'protocol')
                raise SamError(document['error'], document['code'])
            keys = document.get('mask_keys')
            if (exit_code != 0 or not isinstance(keys, list)
                    or any(not isinstance(key, str) or not key for key in keys)
                    or len(set(keys)) != len(keys) or not isinstance(document.get('scores'), list)
                    or not isinstance(document.get('provenance'), dict)):
                raise SamError('SAM returned an invalid response.', 'protocol')
            # Own the file handle even if NumPy fails while opening a corrupt
            # ZIP. A standalone NPY array is not a v1 multi-mask container.
            with (self.directory / 'result.npz').open('rb') as stream:
                loaded = np.load(stream, allow_pickle=False)
                if not isinstance(loaded, np.lib.npyio.NpzFile):
                    raise SamError('SAM returned an invalid response.', 'protocol')
                with loaded as archive:
                    if len(archive.files) != len(keys) or set(archive.files) != set(keys):
                        raise SamError('SAM returned an invalid response.', 'protocol')
                    masks = [archive[key] for key in keys]
            provenance = document['provenance'].copy()
            domain = document.get('mask_domain')
            if domain not in (None, 'native_before_validity'):
                raise SamError('SAM returned an invalid response.', 'protocol')
            reported = provenance.get('clipped_invalid_pixels', 0)
            if domain == 'native_before_validity':
                # The new worker stores the model output. Clip once for the canvas.
                provenance.pop('clipped_invalid_pixels', None)
                provenance['mask_domain'] = domain
            self._result = SamResult.from_arrays(self.key, self.request, masks, document['scores'], provenance)
            if domain and (type(reported) is not int or reported != self._result.provenance['clipped_invalid_pixels']):
                self._result = None
                raise SamError('SAM returned an invalid response.', 'protocol')
            return self._result
        except SamError as error:
            self._error = error
            raise
        except (OSError, ValueError, KeyError, TypeError, EOFError, BadZipFile) as error:
            self._error = SamError('SAM worker failed: ' + str(error), 'protocol')
            raise self._error from error


def _worker_python(value, directory):
    """Keep custom environments, but never dispatch project files or shell scripts."""
    if not value:
        raise SamError('Choose the optional SAM Python environment. Manual annotation remains available.', 'environment')
    path = Path(os.path.abspath(value))
    workspace = directory.parent.parent if directory.parent.name.casefold() == 'jobs' else None

    def permitted(candidate):
        return (not str(candidate).startswith(('\\\\', '//'))
                and (workspace is None or not candidate.is_relative_to(workspace))
                and re.fullmatch(r'python(?:3(?:\.[0-9]+)?)?(?:\.exe)?', candidate.name, re.IGNORECASE)
                and (os.name != 'nt' or candidate.suffix.lower() == '.exe'))

    if not permitted(path) or not path.is_file() or not os.access(path, os.X_OK) or not permitted(path.resolve()):
        raise SamError(_UNSAFE_WORKER, 'environment')
    # Resolving the final symlink here would bypass a POSIX virtual environment.
    return path


def _spawn_sam(python, directory, *, log=None):
    root = Path(__file__).resolve().parents[2]
    environment = {k: v for k, v in os.environ.items() if not k.upper().startswith('PYTHON')}
    environment.update(PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8',
                       HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    # Conda environments need their DLL search paths without conda activation.
    prefix = str(python.parent)
    environment['PATH'] = os.pathsep.join((prefix, str(Path(prefix) / 'Library/bin'),
                                         environment.get('PATH', '')))
    command = [str(python), '-E', '-s', '-X', 'utf8', '-B', '-u', '-m', 'src.desktop.sam_worker']
    if log is None:
        command.append('--session')
    command.append(str(directory))
    return subprocess.Popen(  # noqa: S603 - Validated absolute interpreter, fixed application module and argument vector without a shell.
        command, shell=False, cwd=root, env=environment,
        stdin=subprocess.PIPE if log is None else subprocess.DEVNULL,
        stdout=subprocess.PIPE if log is None else log,
        stderr=subprocess.PIPE if log is None else subprocess.STDOUT,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _stop_worker(process):
    """Stop and reap a worker with at most half a second on the caller thread."""
    if process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except OSError:
            pass
        try:
            process.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            # Keep a reaper even if the OS cannot acknowledge termination yet.
            threading.Thread(target=process.wait, daemon=True).start()
    except OSError:
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
            threading.Thread(target=process.wait, daemon=True).start()


class SamSessionJob(SamJob):
    """One request in a reusable worker, retaining the one-shot job interface."""

    def __init__(self, owner, model, request, workdir):
        self._prepare(model, request, workdir)
        self._owner = owner
        self._exit_code = None
        self._progress_event = None
        self.process = None

    @property
    def progress(self):
        with self._owner._lock:
            event = self._progress_event
        if event is None:
            return ''
        message = tr(event['message'])
        if 'current' in event and 'total' in event:
            message += f" {event['current']}/{event['total']}"
        return message

    def cancel(self):
        self.cancelled = True
        self._owner._cancel_job(self)

    def poll(self):
        if self.cancelled:
            raise SamError('SAM was cancelled; the draft is unchanged.', 'cancelled')
        if self._result is not None:
            return self._result
        with self._owner._lock:
            error, exit_code = self._error, self._exit_code
        if error is not None:
            self._owner._discard_job(self)
            raise error
        if exit_code is None:
            return None
        try:
            return self._read_response(exit_code)
        except SamError:
            self._owner._discard_job(self)
            raise


class SamWorkerSession:
    """Keep one interactive SAM 2.1 or SAM 3 model and embedding in a local worker.

    Construction is cheap. Only start() creates a process, and poll() never
    waits for inference. Prompt invalidation cancels active work only; close()
    releases even an idle process. Other backends retain one-shot behavior.
    """

    _MAX_EVENT_BYTES = 65536
    _MAX_LOG_BYTES = 2 * 1024 * 1024

    def __init__(self):
        self.process = None
        self._identity = None
        self._active = None
        self._fallback = None
        self._session_error = None
        self._threads = ()
        self._lock = threading.Lock()

    def start(self, model, request, workdir):
        with self._lock:
            active = self._active
            busy = active is not None and active._exit_code is None and active._error is None and not active.cancelled
        if busy or (self._fallback is not None and self._fallback.process.poll() is None):
            raise SamError('SAM worker failed: a request is already running.', 'busy')
        if model.backend not in ('sam2', 'sam3', 'efficient_sam') or request.mode != 'interactive':
            self.close()
            self._fallback = SamJob(model, request, workdir)
            return self._fallback
        job = SamSessionJob(self, model, request, workdir)
        python = job._python
        identity = (digest(model.identity()), str(python), file_revision(python), str(job.directory.parent))
        if (self.process is None or self.process.poll() is not None
                or self._identity != identity or self._session_error is not None):
            self.close()
            self._launch(python, job.directory, identity)
        with self._lock:
            job.process = self.process
            self._active = job
            # The reader may already have failed during process startup or
            # while the previous completed request was idle.
            if self._session_error is not None:
                job._error = self._session_error
        try:
            command = json.dumps(dict(job_directory=str(job.directory)), ensure_ascii=False).encode('utf-8') + b'\n'
            if len(command) > self._MAX_EVENT_BYTES:
                raise ValueError('SAM session command exceeds the protocol limit.')
            self.process.stdin.write(command)
            self.process.stdin.flush()
        except (OSError, ValueError) as error:
            self.close()
            raise SamError('SAM worker failed: ' + str(error), 'protocol') from error
        return job

    def _launch(self, python, directory, identity):
        try:
            process = _spawn_sam(python, directory)
        except OSError as error:
            raise SamError(str(error), 'environment') from error
        with self._lock:
            self.process, self._identity, self._session_error = process, identity, None
        reader = threading.Thread(target=self._read_events, args=(process,), daemon=True)
        logger = threading.Thread(target=self._read_stderr, args=(process, directory / 'session.log'), daemon=True)
        self._threads = (reader, logger)
        reader.start()
        logger.start()

    def _read_events(self, process):
        failure = None
        try:
            while True:
                line = process.stdout.readline(self._MAX_EVENT_BYTES + 1)
                if not line:
                    break
                if len(line) > self._MAX_EVENT_BYTES or not line.endswith(b'\n'):
                    raise ValueError('Invalid SAM session event size.')
                event = json.loads(line.decode('utf-8'), parse_constant=_reject_json_constant)
                if not isinstance(event, dict):
                    raise ValueError('Invalid SAM session event.')
                with self._lock:
                    if self.process is not process:
                        return
                    if event.get('type') == 'ready':
                        if type(event.get('schema_version')) is not int or event['schema_version'] != 1:
                            raise ValueError('Unsupported SAM session protocol.')
                        continue
                    active = self._active
                    if (active is None or not isinstance(event.get('job_directory'), str)
                            or Path(event['job_directory']) != active.directory or active._exit_code is not None):
                        raise ValueError('SAM session returned an unexpected job identity.')
                    if event.get('type') == 'progress' and isinstance(event.get('message'), str):
                        active._progress_event = event
                    elif event.get('type') == 'complete' and type(event.get('ok')) is bool:
                        active._exit_code = 0 if event['ok'] else 1
                    else:
                        raise ValueError('Invalid SAM session event.')
        except (OSError, ValueError, UnicodeError) as error:
            failure = SamError('SAM worker failed: ' + str(error), 'protocol')
        finally:
            with self._lock:
                if self.process is process:
                    failure = failure or SamError('SAM worker failed: session ended unexpectedly.', 'protocol')
                    self._session_error = failure
                    if self._active is not None and self._active._exit_code is None:
                        self._active._error = failure

    def _read_stderr(self, process, path):
        try:
            with path.open('wb') as log:
                while True:
                    block = process.stderr.read(4096)
                    if not block:
                        break
                    if log.tell() + len(block) > self._MAX_LOG_BYTES:
                        log.seek(0)
                        log.truncate()
                    log.write(block)
                    log.flush()
        except (OSError, ValueError):
            pass

    def _cancel_job(self, job):
        with self._lock:
            is_active = self._active is job and job._exit_code is None
        if is_active:
            self.close()

    def _discard_job(self, job):
        with self._lock:
            is_active = self._active is job
        if is_active:
            self.close()

    def cancel(self):
        """Cancel active work while preserving an already idle model cache."""
        with self._lock:
            job = self._active
            active = job is not None and job._exit_code is None and job._error is None
        if active:
            job.cancel()
        if self._fallback is not None and self._fallback.process.poll() is None:
            self._fallback.cancel()

    def close(self):
        with self._lock:
            process, threads = self.process, self._threads
            if (self._active is not None and self._active._exit_code is None
                    and self._active._error is None):
                self._active.cancelled = True
            self.process, self._active, self._identity = None, None, None
            self._session_error, self._threads = None, ()
        if self._fallback is not None:
            if self._fallback.process.poll() is None:
                self._fallback.cancel()
            else:
                self._fallback._log.close()
            self._fallback = None
        if process is not None:
            _stop_worker(process)

            def release():
                process.wait()
                for thread in threads:
                    thread.join(timeout=0.1)
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass

            if process.poll() is None:
                threading.Thread(target=release, daemon=True).start()
            else:
                release()
