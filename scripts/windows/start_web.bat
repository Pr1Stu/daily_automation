@echo off
chcp 65001 >nul
title Daily Automation Local UI

set PROJECT_DIR=%~dp0..\..
cd /d "%PROJECT_DIR%"

echo =========================================
echo    Daily Automation - Local UI
echo =========================================
echo.
echo Starting local browser UI.
echo Keep this window open while using the app.
echo.

python launcher.py start

echo.
echo Local UI stopped.
pause
