param(
    [string]$Python = '',
    [ValidateSet('all', 'sam1', 'micro_sam', 'sam2', 'efficient_sam')][string[]]$Backend = @('all'),
    [ValidateSet('cpu', 'cuda')][string]$Device = 'cpu',
    [string]$EnvironmentPath = ''
)

# Keep heavy optional packages out of the application's scientific interpreter.
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
if (-not $EnvironmentPath) {
    $environmentName = if ($Device -eq 'cuda') { '.sam-gpu-env' } else { '.sam-env' }
    $EnvironmentPath = Join-Path $projectDirectory $environmentName
}
$EnvironmentPath = [System.IO.Path]::GetFullPath($EnvironmentPath)
$samPython = Join-Path $EnvironmentPath 'Scripts/python.exe'
if (Test-Path -LiteralPath (Join-Path $EnvironmentPath 'python.exe')) {
    $samPython = Join-Path $EnvironmentPath 'python.exe'
}
if (-not (Test-Path -LiteralPath $samPython)) {
    if (-not $Python) { throw 'Supply -Python with a Python 3.11 interpreter. The application interpreter remains unchanged.' }
    & $Python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3,11) else 'The tested SAM environment needs Python 3.11')"
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 is required by this reproducible installer.' }
    & $Python -m venv $EnvironmentPath
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create the optional SAM environment.' }
}
& $samPython -c "import sys; sys.exit(0 if sys.version_info[:2] == (3,11) else 'The tested SAM environment needs Python 3.11')"
if ($LASTEXITCODE -ne 0) { throw 'The tested optional environment requires Python 3.11.' }
if ($Device -eq 'cuda') {
    $torchIndex = 'https://download.pytorch.org/whl/cu130'
    $torchPackages = @('torch==2.14.1+cu130', 'torchvision==0.29.1+cu130')
    $requirements = Join-Path $PSScriptRoot 'sam-requirements-cuda.txt'
    $constraints = Join-Path $PSScriptRoot 'sam-tested-lock-cuda-win-py311.txt'
}
else {
    $torchIndex = 'https://download.pytorch.org/whl/cpu'
    $torchPackages = @('torch==2.14.1+cpu', 'torchvision==0.29.1+cpu')
    $requirements = Join-Path $PSScriptRoot 'sam-requirements.txt'
    $constraints = Join-Path $PSScriptRoot 'sam-tested-lock-cpu-win-py311.txt'
}
# Fetch only the two platform wheels here. Resolve their dependencies on PyPI below.
& $samPython -m pip install --no-deps @torchPackages --index-url $torchIndex -c $constraints
if ($LASTEXITCODE -ne 0) { throw 'PyTorch installation failed.' }
& $samPython -m pip install -r $requirements -c $constraints
if ($LASTEXITCODE -ne 0) { throw 'SAM common dependency installation failed.' }
if ('all' -in $Backend -or 'sam1' -in $Backend -or 'micro_sam' -in $Backend) {
    & $samPython -m pip install 'segment-anything-py==1.0.1' -c $constraints
    if ($LASTEXITCODE -ne 0) { throw 'SAM1 installation failed.' }
    & $samPython -c "import sys; from segment_anything import SamPredictor, sam_model_registry; sys.exit(0 if {'vit_b', 'vit_l', 'vit_h'} <= sam_model_registry.keys() else 'Incomplete SAM1 model registry')"
    if ($LASTEXITCODE -ne 0) { throw 'SAM1 import check failed.' }
}
if ('all' -in $Backend -or 'micro_sam' -in $Backend) {
    & $samPython -m pip install 'micro_sam==1.8.14' -c $constraints
    if ($LASTEXITCODE -ne 0) { throw 'micro_sam installation failed.' }
}
if ('all' -in $Backend -or 'sam2' -in $Backend) {
    # The optional connected-components extension needs a CUDA compiler. The
    # official image predictor works without it when hole/sprinkle filling is off.
    $priorCudaBuild = $env:SAM2_BUILD_CUDA
    try {
        $env:SAM2_BUILD_CUDA = '0'
        & $samPython -m pip install --no-build-isolation 'https://github.com/facebookresearch/sam2/archive/2b90b9f5ceec907a1c18123530e92e794ad901a4.zip#sha256=fe93082a71a885a427894b1eab76341768781b6b58a298a0717e03862097d137' -c $constraints
        if ($LASTEXITCODE -ne 0) { throw 'SAM2 installation failed. Official Windows guidance recommends WSL; manual annotation remains available.' }
    }
    finally { $env:SAM2_BUILD_CUDA = $priorCudaBuild }
}
& $samPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Optional environment dependency check failed.' }
if ($Device -eq 'cuda') {
    & $samPython (Join-Path $PSScriptRoot 'sam_gpu_probe.py')
    if ($LASTEXITCODE -ne 0) { throw 'CUDA execution check failed. Inspect the GPU name, driver and PyTorch build above.' }
}
Write-Output "SAM Python: $samPython"
Write-Output 'No model weights were downloaded. Download official weights explicitly with tools/sam_models.py or choose local checkpoints in the editor.'
