@echo off
rem Stops everything. Your projects are kept.
title PropertyTour360
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\run.ps1" stop
echo.
pause
