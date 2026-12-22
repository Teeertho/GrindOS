# Build GrindOS with PyInstaller (--onedir + Admin UAC manifest) + Inno Setup installer
$ErrorActionPreference = "Stop"
$py = "C:\Users\Tirth\AppData\Local\Programs\Python\Python311\python.exe"
$iscc = "C:\Users\Tirth\AppData\Local\Programs\Inno Setup 6\ISCC.exe"

Push-Location $PSScriptRoot
& $py make_icon.py

Write-Host "`n[1/2] Building GrindOS (--onedir, Admin UAC)..." -ForegroundColor Cyan
& $py -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --uac-admin `
    --name "GrindOS" `
    --icon "assets\grindos.ico" `
    --add-data "ui;ui" `
    --add-data "assets;assets" `
    --collect-all "webview" `
    --collect-all "clr_loader" `
    --collect-all "pythonnet" `
    --exclude-module "PySide6" `
    --exclude-module "shiboken6" `
    --exclude-module "mpv" `
    --exclude-module "tkinter" `
    app.py

Write-Host "`n[2/2] Compiling Inno Setup installer..." -ForegroundColor Cyan
if (-not (Test-Path $iscc)) {
    throw "Inno Setup compiler not found at $iscc"
}
New-Item -ItemType Directory -Force -Path "$PSScriptRoot\release" | Out-Null
& $iscc "$PSScriptRoot\installer\GrindOS.iss"

Pop-Location
Write-Host "`nDone! Installer ready at: $PSScriptRoot\release\GrindOS-Setup-v1.2.0.exe" -ForegroundColor Green
