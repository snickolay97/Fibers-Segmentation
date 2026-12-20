param([Parameter(Mandatory)][string]$Stage)
$ErrorActionPreference = 'Stop'

$version = (Get-Content -LiteralPath "$Stage/../version.txt" -Raw).Trim()
if ($version -cnotmatch '^\d+\.\d+\.\d+$') { throw 'Invalid application version.' }
$launcher = Join-Path $Stage 'SoLoData.exe'
$entry = Join-Path $Stage 'app/app.py'
$branding = Join-Path $Stage 'app/src/desktop/branding.py'
$versionFile = Join-Path $Stage 'app/src/__init__.py'
foreach ($path in @($launcher, $entry, $branding, $versionFile)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing payload file: $path" }
}

$pe = [IO.File]::ReadAllBytes($launcher)
if ((Get-Item -LiteralPath $launcher).VersionInfo.FileVersion -ne "$version.0") {
    throw "Unexpected version for the $version launcher."
}
$peOffset = [BitConverter]::ToInt32($pe, 0x3c)
if ([BitConverter]::ToUInt32($pe, $peOffset) -ne 0x4550 -or
    [BitConverter]::ToUInt16($pe, $peOffset + 4) -ne 0x8664 -or
    [BitConverter]::ToUInt16($pe, $peOffset + 92) -ne 2) {
    throw 'SoLoData.exe must be a Windows x64 GUI executable.'
}
$startup = Get-Content -LiteralPath $entry -Raw -Encoding UTF8
if ($startup -notmatch 'SOLODATA_PILOT_USER_DATA') {
    throw 'Installed projects and preferences must live outside the payload.'
}
if ($startup -notmatch 'application\.setApplicationVersion\(' -or
    (Get-Content -LiteralPath $versionFile -Raw -Encoding UTF8) -notmatch "(?m)^__version__ = '$([regex]::Escape($version))'\s*$") {
    throw "Application and installer versions differ."
}
foreach ($module in @('soloimage', 'dataset_controls', 'dataset_trash', 'dataset_purge', 'classic_dialog',
                      'stack_data', 'stack_dialog', 'recipe_batch', 'recipe_dialog', 'roi_histogram',
                      'mask_measurement_feret', 'segmentation_split')) {
    if (!(Test-Path -LiteralPath (Join-Path $Stage "app/src/desktop/$module.py") -PathType Leaf)) {
        throw "Missing SoLoData module: $module"
    }
}
if ((Get-Content -LiteralPath $branding -Raw) -notmatch 'SOLODATA_PILOT_LAUNCHER') {
    throw 'Taskbar relaunch must resolve the installed GUI executable.'
}
foreach ($name in @('data', 'test', 'local_runtime.json', 'launch_app.cmd', 'launch_app.ps1', '.git', '.venv', '.sam-models', '.sam-gpu-env')) {
    if (Test-Path -LiteralPath (Join-Path $Stage "app/$name")) { throw "Unexpected app payload: $name" }
}
$repo = Join-Path $PSScriptRoot '../..'
& (Join-Path $repo '.venv/Scripts/python.exe') -B (Join-Path $repo 'tools/check_openai_secrets.py') --payload $Stage
if ($LASTEXITCODE -ne 0) { throw 'Application payload failed the OpenAI secret check.' }
Write-Output 'Staged application and GUI launcher payload passed.'
$folder = Split-Path -Path $Stage -Parent
$runtime = Join-Path $folder 'shared'
$main = Join-Path $runtime 'runtime/python.exe'
$worker = Join-Path $runtime 'app/.sam-env/python.exe'
$probe = Join-Path $PSScriptRoot 'Probe-Runtime.py'
$app = Join-Path $Stage 'app'
& (Join-Path $repo '.venv/Scripts/python.exe') -B (Join-Path $PSScriptRoot 'Build-Runtime.py') $folder --verify
if ($LASTEXITCODE -ne 0) { throw 'Runtime inventory failed.' }
& $main -B $probe $app $runtime desktop
if ($LASTEXITCODE -ne 0) { throw 'Staged desktop startup failed.' }
& $worker -B $probe $app $runtime cpu
if ($LASTEXITCODE -ne 0) { throw 'Staged SAM CPU test failed.' }
