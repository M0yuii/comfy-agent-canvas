@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ✦ Starting Comfy Agent Canvas WebUI...
python webui\server.py --open
pause
