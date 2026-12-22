# Build standalone single-file GrindOS.exe using PyInstaller
$ErrorActionPreference = "Stop"
$py = "C:\Users\Tirth\AppData\Local\Programs\Python\Python311\python.exe"

Push-Location $PSScriptRoot
& $py make_icon.py
& $py -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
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
Pop-Location
Write-Host "`nDone! Standalone executable ready at: $PSScriptRoot\dist\GrindOS.exe" -ForegroundColor Cyan
