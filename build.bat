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
echo Built dist\Sumo-Portable.exe and dist\Sumo\Sumo.exe

set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Inno Setup 6 not found: skipping the installer. The release workflow builds it on GitHub.
    exit /b 0
)
for /f "delims=" %%v in ('.venv\Scripts\python -c "import sumo; print(sumo.__version__)"') do set "VERSION=%%v"
"%ISCC%" /Q "/DAppVersion=%VERSION%" installer\windows\Sumo.iss
if errorlevel 1 (
    echo Inno Setup failed.
    pause
    exit /b 1
)
echo Built dist\Sumo-%VERSION%-Windows-Setup.exe
