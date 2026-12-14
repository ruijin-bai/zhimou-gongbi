@echo off
call "%~dp0tools\launch.bat" restore %*
exit /b %errorlevel%
