@echo off
chcp 65001 >nul
title Daily Automation 本地界面

set PROJECT_DIR=%~dp0..\..
cd /d "%PROJECT_DIR%"

echo =========================================
echo    Daily Automation - 本地界面
echo =========================================
echo.
echo 正在启动本地浏览器界面。
echo 使用期间请保持本窗口打开。
echo.

python launcher.py start

echo.
echo 本地界面已停止。
pause
