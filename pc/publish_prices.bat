@echo off
REM SmartCart: sends today's prices (data\web) to the SmartCart site, so the phone app sees them.
REM Called at the end of run_daily.bat. Needs Git for Windows; the first run asks once to sign in to GitHub.
cd /d "%~dp0"
set REPO=https://github.com/a0527182632-byte/expert-potato.git
if not exist data\web\index.json (echo no prices in data\web & exit /b 1)
set PUB=%~dp0data\publish
if exist "%PUB%" rmdir /s /q "%PUB%"
mkdir "%PUB%"
copy /y data\web\*.json "%PUB%\" >nul
cd /d "%PUB%"
git init -q -b data
git add -A
git -c user.name=SmartCart -c user.email=smartcart@users.noreply.github.com commit -q -m "prices %date%"
git push -q -f %REPO% data
if errorlevel 1 (echo publish failed & exit /b 1)
echo prices published
