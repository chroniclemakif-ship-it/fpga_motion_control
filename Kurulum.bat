@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || goto error
set "PYTHONUTF8=1"
set "UV_PROJECT_ENVIRONMENT=%CD%\.venv"

rem Install from the same lockfile even on a machine without Python or uv.
set "ML_BOOT=%TEMP%\MotionLab-%RANDOM%-%RANDOM%"
mkdir "%ML_BOOT%" || goto error
set "ML_WHEEL=https://files.pythonhosted.org/packages/dd/ef/ceeabf3631117f7354787d9fb1ffe943899e59ed4b887a696ed547e47e76/uv-0.13.9-py3-none-win_amd64.whl"
set "ML_SHA256=6a44b2ed8111d2f60d2b92627c5dccda3f7ed7570b18ce115e569cd68c28246b"
echo MotionLab kurulum aracı indiriliyor ve doğrulanıyor...
powershell.exe -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';" ^
  "$zip=Join-Path $env:ML_BOOT 'uv.zip';" ^
  "Invoke-WebRequest -UseBasicParsing -Uri $env:ML_WHEEL -OutFile $zip;" ^
  "if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $env:ML_SHA256) {throw 'uv SHA-256 doğrulaması başarısız.'};" ^
  "Expand-Archive -LiteralPath $zip -DestinationPath $env:ML_BOOT"
if errorlevel 1 goto cleanup_error

echo Python 3.12.14 ve uygulama paketleri hazırlanıyor...
"%ML_BOOT%\uv-0.13.9.data\scripts\uv.exe" sync --frozen --no-dev --python 3.12.14
if errorlevel 1 goto cleanup_error
rmdir /s /q "%ML_BOOT%"
".venv\Scripts\python.exe" -c "import av, manim, plotly; from motion.server import app; av.codec.Codec('libx264', 'w')"
if errorlevel 1 goto error
echo Kurulum tamamlandı.
if /i "%~1"=="auto" exit /b 0
echo Uygulamayı açmak için Baslat.bat dosyasına çift tıklayın.
pause
exit /b 0

:cleanup_error
rmdir /s /q "%ML_BOOT%"
:error
echo Kurulum tamamlanamadı. Yukarıdaki hatayı kontrol edip Kurulum.bat dosyasını yeniden çalıştırın.
pause
exit /b 1
