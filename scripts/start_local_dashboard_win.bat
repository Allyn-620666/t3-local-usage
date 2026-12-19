@echo off
chcp 65001 >nul
title T3 Antigravity Local Usage Dashboard (127.0.0.1:18791)
echo Starting loopback-only dashboard at http://127.0.0.1:18791 ...
python "%~dp0..\agy_local_usage.py" --serve --port 18791 --open
