@echo off
REM =======================================================================
REM  DEAC Platform - Start All Services (Windows)
REM =======================================================================

echo.
echo ========================================================
echo  Starting DEAC Platform...
echo ========================================================

REM === Activate venv =====================================================
call .venv\Scripts\activate

REM === Start Mock API ====================================================
echo [1/3] Starting mock-api (port 8001)...
if not exist logs mkdir logs
start "DEAC Mock API" /min cmd /c "call .venv\Scripts\activate && python -m uvicorn mock-api.main:app --host 0.0.0.0 --port 8001 > logs\mock-api.log 2>&1"

REM === Start Backend =====================================================
echo [2/3] Starting backend (port 8005)...
start "DEAC Backend" /min cmd /c "call .venv\Scripts\activate && python -m uvicorn backend.main:app --host 0.0.0.0 --port 8005 > logs\backend.log 2>&1"

REM === Start Frontend ====================================================
echo [3/3] Starting frontend (port 3001)...
cd frontend
start "DEAC Frontend" /min cmd /c "npm start > ..\logs\frontend.log 2>&1"
cd ..

timeout /t 3 /nobreak > nul

echo.
echo ========================================================
echo  DEAC Platform is running!
echo.
echo    Frontend  :  http://localhost:3001
echo    Backend   :  http://localhost:8005
echo    Mock API  :  http://localhost:8001
echo    API docs  :  http://localhost:8005/api/docs
echo.
echo    Logs folder: logs\
echo ========================================================
echo.
pause
