@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0.." || exit /b 2
set "PY=python"
if exist "D:\anaconda\python.exe" set "PY=D:\anaconda\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -X utf8 -m tools.launch %*
set "RC=%ERRORLEVEL%"
if not defined ZB_BATCH_NO_PAUSE if not "%RC%"=="0" pause
if not defined ZB_BATCH_NO_PAUSE if "%1"=="restore" if "%RC%"=="0" pause
exit /b %RC%
