@echo off
REM SmartCart: Mehadrin Online prices, every evening from the home computer (Task Scheduler).
REM The store's site blocks cloud servers, so this runs at home. Writes data\web\mehadrin_online.json;
REM Claude's daily upload task copies it to GitHub (server/extra/) and the Jerusalem server loads it.
cd /d "%~dp0"
if not exist logs mkdir logs
if not exist data\web mkdir data\web
set PYTHONIOENCODING=utf-8
echo ===== %date% %time% >> logs\mehadrin.log
.venv\Scripts\python -m smartcart_parser online-snapshot --store mehadrin_online --out data\web\mehadrin_online.json >> logs\mehadrin.log 2>&1
