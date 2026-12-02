param([string]$StatusFile, [int]$LauncherProcessId)
# This lightweight window starts before Python's scientific imports.
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = New-Object System.Windows.Forms.Form
$form.Text = 'SoLoData'
$form.ClientSize = New-Object System.Drawing.Size(420,145)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.ControlBox = $false
$form.BackColor = [System.Drawing.Color]::FromArgb(242,248,247)
$iconPath = Join-Path $PSScriptRoot '..\src\desktop\assets\solodata.ico'
if (Test-Path -LiteralPath $iconPath) { $form.Icon = New-Object System.Drawing.Icon($iconPath) }
$title = New-Object System.Windows.Forms.Label
$title.Text = 'SoLoData'
$title.Font = New-Object System.Drawing.Font('Segoe UI',19,[System.Drawing.FontStyle]::Bold)
$title.ForeColor = [System.Drawing.Color]::FromArgb(20,125,113)
$title.SetBounds(20,12,380,38)
$label = New-Object System.Windows.Forms.Label
$label.Text = 'Starting SoLoData...'
$label.SetBounds(20,57,380,30)
$progress = New-Object System.Windows.Forms.ProgressBar
$progress.SetBounds(20,101,380,18)
$form.Controls.AddRange(@($title,$label,$progress))
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 120
$timer.Add_Tick({
    if (-not (Get-Process -Id $LauncherProcessId -ErrorAction SilentlyContinue)) { $form.Close(); return }
    try {
        $state = Get-Content -LiteralPath $StatusFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $progress.Value = [Math]::Max(0,[Math]::Min(100,[int]$state.percent))
        $label.Text = [string]$state.message + '   ' + $progress.Value + '%'
        if ($state.done) { $form.Close() }
    } catch { } # A writer may briefly hold the status file.
})
$timer.Start()
try { [System.Windows.Forms.Application]::Run($form) }
finally {
    $timer.Stop(); $timer.Dispose(); $form.Dispose()
    Remove-Item -LiteralPath $StatusFile -Force -ErrorAction SilentlyContinue
}
