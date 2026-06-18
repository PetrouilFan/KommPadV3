@echo off
setlocal

REM --- Check Python version ---
where python3 >nul 2>nul
if %ERRORLEVEL% equ 0 (
    set PYTHON_CMD=python3
) else (
    where python >nul 2>nul
    if %ERRORLEVEL% equ 0 (
        set PYTHON_CMD=python
    ) else (
        echo Error: Python 3 not found. Please install Python ^>=3.12 first.
        exit /b 1
    )
)

for /f "tokens=2 delims=." %%i in ('%PYTHON_CMD% -c "import sys; print(sys.version_info.minor)"') do set PY_MINOR=%%i
for /f "tokens=2 delims=." %%i in ('%PYTHON_CMD% -c "import sys; print(sys.version_info.major)"') do set PY_MAJOR=%%i

if %PY_MAJOR% lss 3 (
    echo Error: Python version is too old. ^>=3.12 is required.
    exit /b 1
)
if %PY_MAJOR% equ 3 if %PY_MINOR% lss 12 (
    echo Error: Python version is too old. ^>=3.12 is required.
    exit /b 1
)
echo Python detected.

REM --- Check/install uv ---
where uv >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo Installing uv...
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    if %ERRORLEVEL% neq 0 (
        echo Error: uv installation failed.
        exit /b 1
    )
    echo uv installed successfully.
) else (
    echo uv is already installed.
)

REM --- Sync dependencies ---
echo Syncing dependencies...
uv sync

echo.
echo Install complete! Run with: run.bat
pause
