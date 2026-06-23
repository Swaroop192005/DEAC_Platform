@echo off
REM =======================================================================
REM  DEAC Platform - Windows Setup Script
REM  Run this ONCE after extracting the zip on the Windows server.
REM =======================================================================

echo.
echo ========================================================
echo  DEAC Platform - Windows Setup
echo ========================================================

REM === 1. Python venv =====================================================
echo.
echo [1/5] Creating Python virtual environment...
python -m venv .venv
if errorlevel 1 (
    echo ERROR: Python not found. Install from https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [2/5] Installing backend dependencies...
call .venv\Scripts\activate
python -m pip install --upgrade pip
if errorlevel 1 (
    echo WARNING: Failed to upgrade pip. Continuing anyway...
)

echo Installing llama-cpp-python CPU pre-compiled wheel for Windows...
pip install llama-cpp-python --prefer-binary --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
if errorlevel 1 (
    echo WARNING: Failed to install pre-compiled CPU wheel. Will attempt compiling from source...
)

pip install -r backend\requirements.txt
if errorlevel 1 (
    echo ERROR: pip install failed. Check backend\requirements.txt
    pause
    exit /b 1
)

REM === 2. Data directories ================================================
echo.
echo [3/5] Creating data directories...
if not exist data mkdir data
if not exist exports mkdir exports

REM === 3. Copy .env for production ========================================
if not exist backend\.env (
    echo Copying production .env template...
    copy backend\.env.production backend\.env
    echo.
    echo  *** IMPORTANT ***
    echo  Edit backend\.env before starting:
    echo    - Set JWT_SECRET_KEY to a random string
    echo    - Set ALLOWED_ORIGINS to your server IP
    echo    - USE_MOCK_API=false  (already set)
    echo  ****
)

REM === 4. Node / Frontend =================================================
echo.
echo [4/5] Installing frontend dependencies...
cd frontend
call npm install
if errorlevel 1 (
    echo ERROR: npm install failed. Install Node.js from https://nodejs.org/
    pause
    exit /b 1
)

echo Building frontend for production...
call npm run build
cd ..

REM === 5. Download GGUF models ============================================
echo.
echo [5/5] Downloading local GGUF models from Hugging Face...
python download_models.py
if errorlevel 1 (
    echo WARNING: Failed to download GGUF models automatically.
    echo Please run 'python download_models.py' manually inside virtual env.
)

echo.
echo ========================================================
echo  Setup complete!
echo  To start the platform, run:  start.bat
echo ========================================================
pause
