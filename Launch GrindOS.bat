@echo off
cd /d "%~dp0"
set "PYW=C:\Users\Tirth\AppData\Local\Programs\Python\Python311\pythonw.exe"
if exist "%PYW%" (
    start "" "%PYW%" app.py
) else (
    start "" pythonw app.py
)
