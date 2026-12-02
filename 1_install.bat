@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo ==============================================
echo  Install packages (requests, beautifulsoup4, playwright)
echo ==============================================
python -m pip install --upgrade requests beautifulsoup4 playwright
if errorlevel 1 (
  echo.
  echo [ERROR] Python not found or install failed. See the guide.
  pause
  exit /b 1
)
echo.
echo ==============================================
echo  Install Chromium for screenshots (about 150MB)
echo ==============================================
python -m playwright install chromium
echo.
echo Done. Now run 2_???.bat
pause
