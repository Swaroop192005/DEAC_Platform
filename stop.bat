@echo off
REM =======================================================================
REM  DEAC Platform - Stop All Services (Windows)
REM =======================================================================
echo Stopping DEAC Platform...
taskkill /f /fi "WINDOWTITLE eq DEAC Mock API*" >nul 2>&1
taskkill /f /fi "WINDOWTITLE eq DEAC Backend*" >nul 2>&1
taskkill /f /fi "WINDOWTITLE eq DEAC Frontend*" >nul 2>&1
echo Done.
pause
