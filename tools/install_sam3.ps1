param([string]$Python = '')

# A dedicated Transformers worker keeps existing SAM2 and application packages intact.
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$environmentPath = Join-Path $projectDirectory '.sam3-env'
$samPython = Join-Path $environmentPath 'Scripts/python.exe'

if (-not (Test-Path -LiteralPath $samPython -PathType Leaf)) {
    if (-not $Python) { throw 'Supply -Python with the path to a Python 3.11 interpreter.' }
    & $Python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 11))'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 is required to create this environment.' }
    & $Python -m venv $environmentPath
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the SAM 3 environment.' }
}
& $samPython -c 'import sys; sys.exit(sys.version_info[:2] != (3, 11) or sys.prefix == sys.base_prefix)'
if ($LASTEXITCODE -ne 0) { throw 'Expected a Python 3.11 virtual environment in .sam3-env.' }

& $samPython -m pip install --no-deps 'torch==2.14.1+cu130' 'torchvision==0.29.1+cu130' --index-url 'https://download.pytorch.org/whl/cu130'
if ($LASTEXITCODE -ne 0) { throw 'SAM 3 PyTorch installation failed.' }
& $samPython -m pip install 'torch==2.14.1+cu130' 'torchvision==0.29.1+cu130' 'filelock==4.7.0' 'setuptools==84.2.1' 'transformers==5.27.1' 'huggingface_hub==2.8.0' 'safetensors==0.8.0' 'numpy==2.2.5' 'Pillow==13.0.0'
if ($LASTEXITCODE -ne 0) { throw 'SAM 3 Transformers installation failed.' }
& $samPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'SAM 3 dependency check failed.' }
& $samPython -c 'from transformers import Sam3TrackerModel, Sam3TrackerProcessor'
if ($LASTEXITCODE -ne 0) { throw 'Could not import the SAM 3 tracker and processor.' }
& $samPython (Join-Path $PSScriptRoot 'sam_gpu_probe.py')
if ($LASTEXITCODE -ne 0) { throw 'CUDA execution check failed for the SAM 3 worker.' }
Write-Output "SAM 3 worker: $samPython"
Write-Output 'To install the official weights after access is approved, run from the project folder:'
Write-Output '.\.sam3-env\Scripts\python.exe .\tools\sam3_weights.py .\.sam-models\sam3'
