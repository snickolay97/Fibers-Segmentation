"""Exercise only the staged interpreters with temporary settings and synthetic pixels."""
from importlib import metadata
from io import BytesIO
from pathlib import Path
import os
import sys
import tempfile

app, runtime, mode = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
if not sys.flags.isolated or any(not Path(x).resolve().is_relative_to(runtime) for x in sys.path):
    raise RuntimeError('Unexpected import location in the staged interpreter')
sys.path.insert(0, str(app))
from PIL import Image

if metadata.version('Pillow') != '13.0.0':
    raise RuntimeError('Incorrect Pillow version')
with BytesIO() as data:
    Image.new('I;16', (9, 13), 65535).save(data, format='TIFF')
    data.seek(0)
    with Image.open(data) as image:
        if image.size != (9, 13) or image.getpixel((4, 4)) != 65535:
            raise RuntimeError('The synthetic TIFF failed to round-trip')

if mode == 'desktop':
    for requirement in (app/'requirements.txt').read_text(encoding='utf-8-sig').splitlines():
        if requirement.strip() and not requirement.startswith('#'):
            name, version = requirement.split('==')
            if metadata.version(name) != version:
                raise RuntimeError('Incorrect staged version: ' + name)
    with tempfile.TemporaryDirectory(dir=app.parent.parent) as private:
        os.environ.update(SOLODATA_PILOT_USER_DATA=private, QT_QPA_PLATFORM='offscreen', MPLCONFIGDIR=private)
        from app import main
        document = Path(private)/'smoke'/'project.json'
        if main(['--smoke-test', '--project', str(document)]) or not document.is_file():
            raise RuntimeError('Staged application failed the isolated startup test.')
    print('Desktop requirements, 16-bit TIFF and offscreen startup passed.')
elif mode == 'cpu':
    import torch
    import torchvision
    import segment_anything
    if 'vit_b' not in segment_anything.sam_model_registry:
        raise RuntimeError('The embedded SAM worker cannot select the supported CPU model')
    for name, expected in [('torch', '2.14.1+cpu'), ('torchvision', '0.29.1+cpu'),
                           ('filelock', '4.7.0'), ('setuptools', '84.2.1')]:
        if metadata.version(name) != expected:
            raise RuntimeError('Incorrect worker dependency: ' + name)
    if torch.version.cuda is not None or torchvision.ops.nms(
            torch.tensor([[1., 2., 3., 4.]]), torch.tensor([1.]), 0.5).tolist() != [0]:
        raise RuntimeError('CPU operator failed')
    print('SAM CPU imports, TorchVision NMS and 16-bit TIFF passed.')
else:
    raise ValueError(mode)
