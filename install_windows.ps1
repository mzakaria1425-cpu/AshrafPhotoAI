# Ashraf Photo AI - installer for PowerShell (use this if double-clicking .bat files fails)
# Right-click this file -> "Run with PowerShell"
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
Write-Host "Ashraf Photo AI - installation" -ForegroundColor Yellow
try { python --version } catch { Write-Host "Python not found: install Python 3.12 64-bit from python.org with 'Add python.exe to PATH'." -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv" }
    python -m venv .venv
}
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "Library installation failed - check the internet connection and try again." -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }
& $py main.py --selftest
if ($LASTEXITCODE -ne 0) { Write-Host "Self-test failed (see messages above)." -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }
"ok" | Out-File ".venv\install_ok.txt" -Encoding ascii
# desktop shortcut
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut([Environment]::GetFolderPath("Desktop") + "\Ashraf Photo AI.lnk")
$lnk.TargetPath = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
$lnk.Arguments = '"' + (Join-Path $PSScriptRoot "main.py") + '"'
$lnk.WorkingDirectory = $PSScriptRoot
$lnk.IconLocation = Join-Path $PSScriptRoot "assets\icon.ico"
$lnk.Save()
Write-Host "Done. A shortcut 'Ashraf Photo AI' was created on the desktop." -ForegroundColor Green
Start-Process -FilePath $lnk.TargetPath -ArgumentList $lnk.Arguments -WorkingDirectory $PSScriptRoot
Read-Host "Press Enter to close"
