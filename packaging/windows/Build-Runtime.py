"""Prepare a private, pinned Windows runtime. No pip, user environments or downloads."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
from zipfile import ZipFile

SITE = Path('Lib/site-packages')
BASE_HASH = '0c2e8069e66d700b462bc14a935c557fa2a11041b33ed867032316a1ccc301b2'
RUNTIME_HASH = 'd04c03038bcbb9d1cb1b41d34593b483a7a4de62fbea6b808a7274e67acb097b'
WHEELS = {
    'pillow-13.0.0-cp311-cp311-win_amd64.whl': 'd7710eb676e9bb68965cb045be0d333b4c0d7f9dfbaa7fbf121385b1588683d3',
    'filelock-4.7.0-py3-none-any.whl': '4683ff145006a0a568ae9ebcacedab5b7c36974ff1852beb8d24eb543b68769b',
    'setuptools-84.2.1-py3-none-any.whl': 'ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2',
    'torch-2.14.1+cpu-cp311-cp311-win_amd64.whl': 'd14b0c8a66345b7ba43adfa86fc20d89087a0a92e440004755d49d2468ddc6e0',
    'torchvision-0.29.1+cpu-cp311-cp311-win_amd64.whl': 'dc630e9aa09a8ee4497e088dfabd60dbfb3b839fa35768a4f3d07e5ebd59a632',
    'torch-2.14.1+cu130-cp311-cp311-win_amd64.whl': 'e98711737150b5a6451cbbfdb425abd5d1bea77f4a1a5d29c48d5ec41cd54949',
    'torchvision-0.29.1+cu130-cp311-cp311-win_amd64.whl': '08f02295d26ccb2054cafc8c21feacf9022384d5a0cd006fbbf1d59623af7522',
}


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def sources(base):
    # Never copy the old app or site-packages from a torch interpreter.
    for name in ('runtime', '.sam-env', '.sam-common', '.sam-gpu-env'):
        worker = name != 'runtime'
        parent = base / 'sam-workers' / name if worker else base / name
        dest = Path('app') / name if worker else Path(name)
        for source in parent.rglob('*'):
            rel = source.relative_to(parent)
            if source.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('Linked dependency file')
            if source.is_dir() or '__pycache__' in rel.parts or source.suffix in ('.pyc', '.pyo'):
                continue
            if rel.is_relative_to(SITE):
                item = rel.relative_to(SITE).parts[0].lower()
                if (name in ('.sam-env', '.sam-gpu-env') or item in ('pil', 'filelock', 'setuptools')
                        or item.startswith(('pillow-', 'filelock-', 'setuptools-'))):
                    continue
            if (source.name.lower().startswith('.env') or source.suffix.lower() in
                    ('.sqlite', '.sqlite3', '.db', '.pth', '.whl', '.pem', '.ckpt', '.pt', '.env')):
                raise ValueError('Unexpected dependency file')
            yield source, dest / rel


def fingerprint(entries):
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def inventory(root):
    return {path.relative_to(root).as_posix(): digest(path) for path in root.rglob('*') if path.is_file()}


def unpack(wheel, target):
    with ZipFile(wheel) as archive:
        for item in archive.infolist():
            rel = PurePosixPath(item.filename)
            if rel.is_absolute() or '..' in rel.parts or '\\' in item.filename or ':' in item.filename:
                raise ValueError('Invalid wheel member')
            if item.is_dir():
                continue
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, path.open('xb') as output:
                shutil.copyfileobj(source, output, 1024 * 1024)


def build(folder, base, wheels):
    stage = folder / 'shared'
    stage.mkdir()
    for source, rel in sources(base):
        target = stage / rel
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, target)
    if fingerprint(inventory(stage)) != BASE_HASH:
        raise ValueError('Base Python or the retained dependencies changed. Review the baseline before building.')
    # The 14.26 Qt runtime prevents c10.dll from loading in PyTorch 2.14.
    # Use the bundled 14.44 redistributable matching Python's vcruntime140.dll.
    msvcp = stage / 'runtime' / SITE / 'sklearn/.libs/msvcp140.dll'
    if digest(msvcp) != '0f885b509a685d2bbfa652fed26b5fb31d88fbdab0a978c641d1c7b8aa460aa9':
        raise ValueError('Unexpected MSVC runtime')
    for worker in ('.sam-env', '.sam-gpu-env'):
        shutil.copyfile(msvcp, stage / 'app' / worker / 'msvcp140.dll')
    verified = {w['file']: w for w in json.loads((wheels/'verified.json').read_bytes())}
    sizes, downloads = [], []
    for name, expected in WHEELS.items():
        wheel = wheels / name
        if digest(wheel) != expected:
            raise ValueError('Wheel checksum mismatch: ' + name)
        if name.startswith('torch'):
            record = verified[name]
            channel = 'cu130' if '+cu130' in name else 'cpu'
            url = 'https://download-r2.pytorch.org/whl/' + channel + '/' + name.replace('+', '%2B')
            if record != dict(file=name, sha256=expected, bytes=wheel.stat().st_size, url=url):
                raise ValueError('Wheel manifest mismatch: ' + name)
            if channel == 'cu130':
                # Downloaded by Inno only if the user explicitly selects the CUDA component.
                downloads.append(f'Source: "{url}"; DestDir: "{{#Bundle}}\\app\\.sam-gpu-env\\Lib\\site-packages"; '
                                 f'DestName: "{name.split("-")[0]}-cu130.zip"; ExternalSize: {record["bytes"]}; '
                                 f'Hash: "{expected}"; Components: samcuda; '
                                 'Flags: external download extractarchive ignoreversion recursesubdirs createallsubdirs')
                with ZipFile(wheel) as z:
                    for item in z.infolist():
                        if item.filename.endswith(('.pyd', '.dll', '.dist-info/METADATA')):
                            filename = item.filename.replace('/', '\\')
                            sizes.append(f"  if not FileSize(P + '{filename}', Size) or (Size <> {item.file_size}) then exit;")
                continue
            target = stage/'app'/'.sam-env'
        else:
            target = stage/'runtime' if name.startswith('pillow-') else stage/'app'/'.sam-common'
        unpack(wheel, target/SITE)
    if len(downloads) != 2 or len(sizes) < 10:
        raise ValueError('Incomplete CUDA manifest')
    (folder/'CudaSizes.iss').write_text('\n'.join(sizes)+'\n', encoding='ascii', newline='\r\n')
    (folder/'CudaFiles.iss').write_text('\n'.join(downloads)+'\n', encoding='ascii', newline='\r\n')
    record = dict(baseline=BASE_HASH, wheels=WHEELS, shared=fingerprint(inventory(stage)),
                  sizes=digest(folder/'CudaSizes.iss'), downloads=digest(folder/'CudaFiles.iss'))
    if record['shared'] != RUNTIME_HASH:
        raise ValueError('Runtime files differ from the tested standalone package.')
    (folder/'runtime.json').write_text(json.dumps(record, indent=2), encoding='utf8')
    print('Staged desktop, SAM CPU and CUDA launcher. Runtime SHA-256:', record['shared'])


def verify(folder):
    record = json.loads((folder/'runtime.json').read_bytes())
    if (record['shared'] != RUNTIME_HASH or
            record['sizes'] != 'a12994e5f5941fbde40ec3f1a91a60cc2e1ed594c49ca2758ff85f51ed8db368' or
            record['downloads'] != 'a0fd8fbbdd7452082a4456fde8b69f8e20f8b9d189ea5fd1e7b4f8346c459c97'):
        raise ValueError('Unexpected runtime or CUDA manifest.')
    files = inventory(folder/'shared')
    if record != dict(baseline=BASE_HASH, wheels=WHEELS, shared=fingerprint(files),
                      sizes=digest(folder/'CudaSizes.iss'), downloads=digest(folder/'CudaFiles.iss')):
        raise ValueError('The staged runtime or CUDA manifest changed.')

    # Verify every shared file before a compact update touches the existing app.
    rows = [value+' '+name.replace('/', '\\') for name, value in sorted(files.items())]
    (folder/'runtime-files.txt').write_text('\n'.join(rows)+'\n', encoding='utf-8-sig', newline='\r\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--base', type=Path)
    parser.add_argument('--wheels', type=Path)
    parser.add_argument('--verify', action='store_true')
    options = parser.parse_args()
    if options.verify:
        verify(options.folder)
    else:
        if not options.base or not options.wheels:
            parser.error('Supply --base and --wheels to build the runtime')
        build(options.folder, options.base, options.wheels)
