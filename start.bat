@echo off
rem Starts everything on this computer and your Wi-Fi.
title PropertyTour360
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\run.ps1" start
echo.
pause
