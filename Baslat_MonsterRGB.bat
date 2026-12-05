@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "MonsterRGB.pyw"
    exit /b 0
)

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw "MonsterRGB.pyw"
    exit /b 0
)

where python >nul 2>&1
if %errorlevel%==0 (
    start "" python "app.py"
    exit /b 0
)

echo Python bulunamadı. Lütfen Python 3 kurulu olduğundan emin olun.
pause
