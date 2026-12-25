@echo off
rem Starts everything and makes a free public link.
title PropertyTour360
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\run.ps1" share
echo.
pause
