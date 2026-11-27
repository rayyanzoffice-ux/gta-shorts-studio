@echo off
cd /d "%~dp0"
start "GTA Shorts Local Studio" /min python gta_dashboard.py
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:8766"
