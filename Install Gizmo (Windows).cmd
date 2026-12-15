@echo off
title Installing Gizmo
echo Installing Gizmo. The first time it downloads about 2 GB, so keep this window open.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\install.ps1" -Source "%~dp0app"
if errorlevel 1 (
  echo.
  echo Gizmo did not finish installing. Copy the lines above into Claude to get help.
  pause
  exit /b 1
)
timeout /t 5 >nul
