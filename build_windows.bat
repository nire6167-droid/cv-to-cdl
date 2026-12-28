@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo ==========================================
echo   CV to Cdl - Windows EXE Builder
echo ==========================================

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating Python virtual environment...
    py -3.10 -m venv .venv
    if errorlevel 1 (
        echo Python 3.10 launcher not found. Trying default python...
        python -m venv .venv
        if errorlevel 1 goto :error
    )
)

echo [2/3] Installing dependencies...
".venv\Scripts\python.exe" -c "import sys; print(sys.version); raise SystemExit(0 if (3,10) <= sys.version_info[:2] < (3,12) else 1)"
if errorlevel 1 (
    echo This project build is pinned for Python 3.10 or 3.11. Install Python 3.10/3.11 and rerun.
    goto :error
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error
".venv\Scripts\python.exe" -m pip install pyinstaller==6.11.1
if errorlevel 1 goto :error

echo [3/4] Building folder version (fast start)...
echo   Note: output names are FIXED (no version suffix). Close any running
echo         CVtoCdl.exe first, or PyInstaller cannot overwrite it.
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --collect-all tkinterdnd2 ^
  --hidden-import matplotlib.backends.backend_pdf --hidden-import matplotlib.backends.backend_svg ^
  --hidden-import matplotlib.backends.backend_agg --icon app.ico --add-data "app.ico;." --name CVtoCdl app.py
if errorlevel 1 goto :error

echo [4/4] Building single-file version (easy to copy)...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onefile --collect-all tkinterdnd2 ^
  --hidden-import matplotlib.backends.backend_pdf --hidden-import matplotlib.backends.backend_svg ^
  --hidden-import matplotlib.backends.backend_agg --icon app.ico --add-data "app.ico;." --name CVtoCdl_portable app.py
if errorlevel 1 goto :error

echo.
echo BUILD SUCCESSFUL!
echo Folder version : dist\CVtoCdl\CVtoCdl.exe         (keep the whole folder)
echo Single-file    : dist\CVtoCdl_portable.exe        (copy this one file)
pause
exit /b 0

:error
echo.
echo BUILD FAILED. Please copy the error text and send it for diagnosis.
pause
exit /b 1
