param(
    [Parameter(Mandatory)][string]$Build,
    [Parameter(Mandatory)][string]$Compiler,
    [switch]$PatchOnly,
    [switch]$TestChannel,
    [switch]$FaultTest,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$buildRoot = (Resolve-Path -LiteralPath $Build).Path
$stage = (Resolve-Path -LiteralPath "$buildRoot/stage").Path
$compiler = (Resolve-Path -LiteralPath $Compiler).Path
if ($FaultTest -and (!$TestChannel -or !$PatchOnly)) { throw 'Fault injection requires an isolated update test.' }
$version = (Get-Content -LiteralPath "$buildRoot/version.txt" -Raw).Trim()
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid version.' }
if (!$TestChannel -and (Test-Path -LiteralPath "$buildRoot/trial-only")) { throw 'Test build only.' }
$revision = (Get-Content -LiteralPath "$buildRoot/revision.txt" -Raw).Trim()
if ($revision -cnotmatch '^[a-f0-9]{40}$' -or !(Select-String -LiteralPath "$stage/BUILD-INFO.txt" -SimpleMatch $revision -Quiet)) {
    throw 'Revision mismatch'
}
& "$PSScriptRoot/Test-Payload.ps1" -Stage $stage
$kind = if ($PatchOnly) { 'patch' } else { 'package' }
$label = if ($PatchOnly) { 'Update' } else { 'Setup' }
$filename = "SoLoData-$label-$version-x64"
if ($TestChannel) {
    $kind = if ($FaultTest) { 'trial-fault' } elseif ($PatchOnly) { 'trial-patch' } else { 'trial-full' }
    $filename = "Test-$filename"
}
if ($CheckOnly) { $kind = 'check-' + [guid]::NewGuid().ToString('N').Substring(0,8) }
$out = (New-Item -ItemType Directory -Path "$buildRoot/$kind").FullName
$manifest = Join-Path $out 'Payload.iss'
$prefix = 'packages\rt-d04c03038bcbb9d1'
$files = @(Get-Item "$stage/SoLoData.exe","$stage/BUILD-INFO.txt") + @(Get-ChildItem "$stage/app" -Recurse -File -Force | Sort-Object FullName)
if ($files.Count -lt 190) { throw 'Incomplete application' }
$lines = foreach ($file in $files) {
    $name = $file.FullName.Substring($stage.Length + 1)
    if ($name -match "'|__pycache__|\.pyc$|\.sam-|^app\\data\\") { throw "Unexpected payload: $name" }
    if ($name.StartsWith('app\')) { $name = "$prefix\$name" }
    $hash = (Get-FileHash -LiteralPath $file.FullName).Hash
    "  PayloadFile('$name', '$hash');"
}
$shared = "$buildRoot\shared"
$lines | Set-Content -LiteralPath $manifest -Encoding utf8
$flags = @("-DPilotVersion=$version", "-DOutputName=$filename", "-DRuntimeManifest=$buildRoot\runtime-files.txt",
           "-DManifest=$manifest", "-DStageDir=$stage", "-DSharedDir=$shared", "-DBundle={app}\$prefix",
           "-DCudaFiles=$buildRoot\CudaFiles.iss", "-DCudaSizes=$buildRoot\CudaSizes.iss", "--output-dir=$out")
if ($PatchOnly) { $flags += '-DPatchOnly' }
if ($TestChannel) { $flags += '-DTestChannel' }
if ($FaultTest) { $flags += '-DFaultTest' }
if ($CheckOnly) { $flags += '--output=no' }
& $compiler @flags "$PSScriptRoot/SoLoData.iss" *> "$out/compile.log"
$code = $LASTEXITCODE
Get-Content -LiteralPath "$out/compile.log" -Tail 12
if ($code -ne 0) { throw "Inno Setup failed with exit code $code." }
if (!$CheckOnly) {
    $exe = Get-FileHash -LiteralPath "$out/$filename.exe"
    $exe.Hash | Set-Content -LiteralPath "$out/sha256.txt" -Encoding ASCII
    $exe | Format-List
}
