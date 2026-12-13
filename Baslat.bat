@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || goto error
if exist ".venv\Scripts\python.exe" goto launch
call Kurulum.bat auto
if errorlevel 1 exit /b 1

:launch
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m motion
if not errorlevel 1 exit /b 0

:error
echo MotionLab başlatılamadı. Kurulum.bat ile kurulumu yenileyebilirsiniz.
pause
exit /b 1
