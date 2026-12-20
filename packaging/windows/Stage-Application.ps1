param(
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{40}$')][string]$Revision,
    [Parameter(Mandatory)][string]$Build,
    [Parameter(Mandatory)][string]$Wheels,
    [Parameter(Mandatory)][string]$BaseRuntime
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath "$PSScriptRoot/../..").Path
if (!(Test-Path -LiteralPath $Build)) { New-Item -ItemType Directory -Path $Build | Out-Null }
$Build = (Resolve-Path -LiteralPath $Build).Path
$requirements = git -C $repoRoot rev-parse --verify "${Revision}:requirements.txt"
if ($LASTEXITCODE -or $requirements -ne '0483bb0a7ab1be182fcd9aed3914621511b3ac0b') {
    throw 'Review runtime compatibility before packaging changed application requirements.'
}
$stage = Join-Path $Build 'stage'
$app = Join-Path $stage 'app'
foreach ($name in 'stage','app-source.zip','verification.zip','verification','revision.txt','launcher.cs','version.txt') {
    if (Test-Path -LiteralPath (Join-Path $Build $name)) { throw 'Use a fresh build directory.' }
}

$archive = Join-Path $Build 'app-source.zip'
$inputs = @('app.py', 'main.py', 'src', 'requirements.txt', 'tools/segmentation_training.py', 'tools/imagej_mask_reference.ijm')
git -C $repoRoot archive --format=zip --output=$archive $Revision -- @inputs
if ($LASTEXITCODE -ne 0) { throw 'Could not export the pinned source snapshot.' }
Expand-Archive -LiteralPath $archive -DestinationPath $app
$versionFile = Get-Content -LiteralPath "$app/src/__init__.py" -Raw
if ($versionFile -notmatch "(?m)^__version__ = '(\d+\.\d+\.\d+)'\s*$") { throw 'Missing release version.' }
$version = $Matches[1]

$testArchive = Join-Path $Build 'verification.zip'
git -C $repoRoot archive --format=zip --output=$testArchive $Revision -- test
if ($LASTEXITCODE -ne 0) { throw 'Could not export the tests from the same revision.' }
Expand-Archive -LiteralPath $testArchive -DestinationPath (Join-Path $Build 'verification')

$buildPython = Join-Path $repoRoot '.venv/Scripts/python.exe'
& $buildPython -B (Join-Path $PSScriptRoot 'Adapt-Pilot.py') $app
if ($LASTEXITCODE -ne 0) { throw 'Could not adapt staged paths for the Windows installer.' }

$compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$exe = Join-Path $stage 'SoLoData.exe'
$icon = Join-Path $app 'src/desktop/assets/solodata.ico'
$source = Join-Path $Build 'launcher.cs'
$launcher = Get-Content -LiteralPath "$PSScriptRoot/SoLoDataLauncher.cs" -Raw -Encoding UTF8
[IO.File]::WriteAllText($source, $launcher.Replace('@@VERSION@@', $version).Replace('@@RUNTIME@@', 'rt-d04c03038bcbb9d1'))
& $compiler /nologo /target:winexe /platform:x64 /optimize+ "/win32icon:$icon" "/out:$exe" /reference:System.Windows.Forms.dll $source
if ($LASTEXITCODE -ne 0) { throw 'The Windows GUI launcher build failed.' }

@(
    "SoLoData $version | Windows x64"
    "Source revision: $Revision"
    'Windows packaging adapts startup, taskbar relaunch and the project paths in dialogs and help.'
    'Runtime rt-d04c03038bcbb9d1. Isolated runtime with Pillow 13.0.0, filelock 4.7.0, setuptools 84.2.1, PyTorch 2.14.1 and torchvision 0.29.1.'
    'SAM 1 CPU runtime included. Optional CUDA 13.0 downloads about 2.0 GB from PyTorch.'
    'Windows profile v1: 1024 px, gamma disabled. Automatic tube protection is optional.'
    'Model weights: none bundled. Download weights from SoLoData on request.'
    'User projects and preferences: %LOCALAPPDATA%\SoLoData\UserData'
) | Set-Content -LiteralPath (Join-Path $stage 'BUILD-INFO.txt') -Encoding UTF8

$runtime = Join-Path $PSScriptRoot 'Build-Runtime.py'
if (!(Test-Path -LiteralPath "$Build/shared")) {
    & $buildPython -B $runtime $Build --base $BaseRuntime --wheels $Wheels
    if ($LASTEXITCODE -ne 0) { throw 'Could not prepare an isolated runtime.' }
}
$version | Set-Content -LiteralPath "$Build/version.txt" -Encoding ASCII
& (Join-Path $PSScriptRoot 'Test-Payload.ps1') -Stage $stage
$Revision | Set-Content -LiteralPath (Join-Path $Build 'revision.txt') -Encoding ASCII
