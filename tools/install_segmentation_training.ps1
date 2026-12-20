param(
    [string]$Python = '',
    [ValidateSet('cpu', 'cuda')][string]$Device = 'cuda'
)

# SAM1 trains the candidate; the optional SAM2-small comparison uses the same environment.
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$trainingEnv = Join-Path $projectDirectory '.seg-training-env'
if (-not $Python) {
    $Python = Join-Path $projectDirectory '.venv/Scripts/python.exe'
}
& (Join-Path $PSScriptRoot 'install_sam.ps1') -Python $Python -Device $Device -Backend sam1,sam2 -EnvironmentPath $trainingEnv
$trainingPython = Join-Path $trainingEnv 'Scripts/python.exe'
& $trainingPython -c "import sys, torch; from segment_anything.modeling import MaskDecoder; x=torch.tensor([2.],device=sys.argv[1],requires_grad=True); x.square().sum().backward(); (x.grad.device==x.device and x.grad.item()==4) or sys.exit('Incorrect gradient device or value'); print('Training backward check:', x.device)" $Device
if ($LASTEXITCODE -ne 0) { throw 'SAM decoder training dependency or backward check failed.' }
Write-Output "Segmentation training Python: $trainingPython"
