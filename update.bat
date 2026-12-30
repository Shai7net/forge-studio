@echo off
rem Updates Forge Studio: the newest code from GitHub, then the setup again (it keeps your settings, models and
rem extensions' data, and only adds what changed).
chcp 65001 >nul
title Forge Studio - Update
cd /d "%~dp0"
call "%~dp0installer\env.bat"
git pull --ff-only
if errorlevel 1 (
    rem Keep every line above this one as it is: cmd reads this file on from the same place after the pull replaced it.
    if exist "%~dp0.git" (
        echo.
        echo The update could not be pulled. If you changed files of Forge Studio itself, see README, "Updating".
        pause
        exit /b 1
    )
    rem a copy from "Download ZIP" has no git folder yet
    if not exist "%~dp0forge\webui\venv\Scripts\python.exe" (
        echo.
        echo Forge Studio is not installed in this folder yet: run install.bat first.
        pause
        exit /b 1
    )
    "%~dp0forge\webui\venv\Scripts\python.exe" "%~dp0installer\connect_github.py" || (
        pause
        exit /b 1
    )
    rem from inside this block: it is read whole before the file is replaced
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1" -Models none %*
    pause
    exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1" -Models none %*
pause
