@echo off
chcp 65001 >nul
title T3 Code - Restore Pristine Official app.asar
python "%~dp0..\patch_t3_panel.py" --status
echo.
echo Press any key to close T3 Code and restore official pristine app.asar...
pause >nul
python "%~dp0..\patch_t3_panel.py" --restore --restart-t3
timeout /t 4
