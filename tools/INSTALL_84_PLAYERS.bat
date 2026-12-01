@echo off
setlocal EnableExtensions

echo ======================================================================
echo   Virtua Tennis 4: Legends ^& Next-Gen Edition (WIP)
echo   1-Click Installer: 84 Players + 4 Grand Slams + Madrid + EE-3
echo ======================================================================
echo.

set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

if exist "%SCRIPT_DIR%\tools\install_full_84.py" (
    set "TOOLS_DIR=%SCRIPT_DIR%\tools"
    if exist "%SCRIPT_DIR%\resource.bin" (
        set "GAME_DIR=%SCRIPT_DIR%"
    ) else if exist "%SCRIPT_DIR%\game\resource.bin" (
        set "GAME_DIR=%SCRIPT_DIR%\game"
    ) else (
        set "GAME_DIR=%SCRIPT_DIR%"
    )
) else (
    set "TOOLS_DIR=%SCRIPT_DIR%"
    for %%I in ("%SCRIPT_DIR%\..") do set "PARENT_DIR=%%~fI"
    if exist "%PARENT_DIR%\game\resource.bin" (
        set "GAME_DIR=%PARENT_DIR%\game"
    ) else (
        set "GAME_DIR=%PARENT_DIR%"
    )
)

set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys" >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=python"
)
if not defined PY_CMD (
    where python3 >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=python3"
)

if not defined PY_CMD (
    echo [ERROR] Python 3 was not found in PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo IMPORTANT: Check "Add Python to PATH" during setup, then double-click this script again.
    echo.
    pause
    exit /b 1
)

set "EXTRA_FLAGS=%*"
if "%~1"=="" (
    echo Choose action ^(auto-starts Full 84-Player Offline Install in 5 seconds^):
    echo   [1] Install Full 84-Player Pack + 59 Studio Portraits + 4 Grand Slams + EE-3 ^(100%% Offline, Recommended^)
    echo   [2] Run Diagnostics Only ^(SHA-256 + Setup Check^)
    echo.
    choice /C 12 /N /T 5 /D 1 /M "Press 1 or 2: "
    if errorlevel 2 (
        set "EXTRA_FLAGS=--diagnose"
    )
)

echo.
echo Using Python: %PY_CMD%
echo Target VT4 folder: "%GAME_DIR%"
echo.
%PY_CMD% -u "%TOOLS_DIR%\install_full_84.py" --game-dir "%GAME_DIR%" --auto-pip %EXTRA_FLAGS%
set "RC=%errorlevel%"

echo.
if %RC%==0 (
    echo ======================================================================
    echo   READY! You can launch VT4.exe now. ^(Safe Core Mode still works^)
    echo ======================================================================
) else (
    echo [FAILED] Installer exited with code %RC%. See messages above.
)
echo.
pause
exit /b %RC%
