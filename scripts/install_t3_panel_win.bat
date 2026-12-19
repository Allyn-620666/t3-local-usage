@echo off
chcp 65001 >nul
title T3 Code - Install Native Multi-Account Usage Panel
echo ================================================================
echo   T3 Code Native Multi-Account Usage Panel - One-Click Installer
echo   * Modifies the installed T3 desktop app. Save your work first.
echo   * Auto-backups pristine official app.asar before patching
echo ================================================================
echo.
python "%~dp0..\patch_t3_panel.py" --status
echo.
echo Press any key to gracefully close T3 Code, inject panel, and relaunch...
pause >nul
python "%~dp0..\patch_t3_panel.py" --apply --restart-t3
echo.
if errorlevel 1 (pause & exit /b 1)
echo Done! Press Alt+U inside T3 Code (or open Ctrl+U Usage page) to view.
timeout /t 4
