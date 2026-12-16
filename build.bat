@echo off
cd /d "%~dp0"
.venv\Scripts\python -m unittest discover -s tests -t .
if errorlevel 1 (
    echo Tests failed. Build aborted.
    pause
    exit /b 1
)
.venv\Scripts\pyinstaller --noconfirm --clean sumo.spec
if errorlevel 1 (
    echo PyInstaller failed.
    pause
    exit /b 1
)
echo Built dist\Sumo.exe
