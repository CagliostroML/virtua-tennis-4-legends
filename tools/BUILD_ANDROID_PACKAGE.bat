@echo off
setlocal EnableExtensions

echo ======================================================================
echo   Virtua Tennis 4: Legends ^& Next-Gen Edition (WIP)
echo   All-in-One Android / Winlator / GameHub Bundle Builder
echo ======================================================================
echo.

set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

if exist "%SCRIPT_DIR%\tools\export_android_bundle.py" (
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

set "OUT_DIR=%GAME_DIR%\VT4_Legends_Android"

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
    pause
    exit /b 1
)

if not exist "%GAME_DIR%\PLAY_VT4_LEGENDS.exe" if not exist "%TOOLS_DIR%\zig\zig.exe" (
    echo [NOTE] PLAY_VT4_LEGENDS.exe was not found next to VT4.exe.
    echo Please also extract VT4_Legends-Android-Launcher.zip into "%GAME_DIR%"
    echo so the 1-tap Winlator/GameHub launcher can be included in VT4_Legends_Android.
    echo.
    pause
    exit /b 1
)

echo Source VT4 folder: "%GAME_DIR%"
echo Output bundle:     "%OUT_DIR%"
echo.
%PY_CMD% -u "%TOOLS_DIR%\export_android_bundle.py" --game-dir "%GAME_DIR%" --all-in-one --allow-missing-d3dx --output "%OUT_DIR%" %*
set "RC=%errorlevel%"

echo.
if %RC%==0 (
    echo ======================================================================
    echo   ANDROID BUNDLE READY: "%OUT_DIR%"
    echo   Copy that single folder to /storage/emulated/0/Games/ on your phone!
    echo   In Winlator: import VT4_Legends_Gamepad.icp (or KeyboardTouch.icp)
    echo   and tap PLAY_VT4_LEGENDS.exe!
    echo ======================================================================
) else (
    echo [FAILED] Bundle export exited with code %RC%.
)
echo.
pause
exit /b %RC%
