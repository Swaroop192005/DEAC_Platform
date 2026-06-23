# DEAC Platform — Windows Deployment Guide

> **Goal**: Get the DEAC chatbot running on the Windows production server and connected to real RIL Oracle APIs.

---

## Overview

```
YOUR MAC                          WINDOWS SERVER
─────────────────                 ─────────────────────────────
DEAC_Platform.zip  ──transfer──►  Extract → Setup → Configure → Start
(128 MB)                          
```

**Total time estimate**: 
- **Offline / Local Model Transfer (Recommended for RIL Server)**: ~15 minutes (using manual model copy)
- **Online Model Download**: ~30–45 minutes (waiting for AI model downloads over the internet)

---

## PART 1 — Transfer the ZIP to Windows Server

### Option A: USB Drive / Shared Drive
1. Copy `DEAC_Platform.zip` from your Mac:
   ```
   Location: /Users/swaroopnaik1905/DEAC_Platform.zip
   ```
2. Paste it onto the Windows server at any location, for example:
   ```
   C:\DEAC_Platform.zip
   ```

### Option B: Network Share / SCP
If both machines are on the same network, open **Terminal on Mac** and run:
```bash
scp /Users/swaroopnaik1905/DEAC_Platform.zip username@windows-server-ip:C:/
```
Replace `username` and `windows-server-ip` with actual values.

### Option C: OneDrive / SharePoint / Email
Just upload the zip to any shared location and download it on the Windows server.

---

## PART 2 — Extract the ZIP

On the **Windows Server**:

1. Right-click `DEAC_Platform.zip`
2. Click **Extract All…**
3. Choose destination: `C:\` (recommended)
4. Click **Extract**

You should now have a folder:
```
C:\RIL CHATBOT\
    ├── backend\
    ├── frontend\
    ├── mock-api\
    ├── setup.bat
    ├── start.bat
    └── stop.bat
```

---

## PART 3 — Install Prerequisites

> ⚠️ These are one-time installs. If already installed, skip.

### 3.1 — Install Python 3.11+

1. Go to: **https://www.python.org/downloads/**
2. Download the latest **Python 3.11** or **3.12** Windows installer
3. Run the installer
4. ✅ **IMPORTANT**: Check the box **"Add Python to PATH"** before clicking Install
5. Click **Install Now**

**Verify in Command Prompt or PowerShell:**
```cmd
python --version
```
Expected: `Python 3.11.x` or higher

---

### 3.2 — Install Node.js 20+

1. Go to: **https://nodejs.org/**
2. Download the **LTS version** (left button)
3. Run the installer with default settings
4. Click through all **Next** buttons and **Install**

**Verify in Command Prompt or PowerShell:**
```cmd
node --version
npm --version
```
Expected: `v20.x.x` and `10.x.x` or higher

---

## PART 4 — Run Setup Script

Open your terminal on the **Windows Server** (either **Command Prompt** or **PowerShell**):

1. **Navigate to the project folder:**
   ```powershell
   cd "C:\RIL CHATBOT"
   ```
   *(If you extracted the zip and it created a nested folder `C:\DEAC_Platform\RIL CHATBOT\`, navigate to that folder instead)*

2. **Run the setup script:**
   - **If using PowerShell:**
     ```powershell
     .\setup.bat
     ```
   - **If using Command Prompt:**
     ```cmd
     setup.bat
     ```

**What setup.bat does automatically:**
- Creates Python virtual environment (`.venv`)
- Installs `llama-cpp-python` pre-compiled CPU binaries for Windows
- Installs all other Python packages from `backend\requirements.txt`
- Creates `data\` and `exports\` folders
- Copies the production `.env` template
- Builds the frontend for production (`npm run build`)
- Attempts to download GGUF models from Hugging Face: `google_gemma-3-4b-it-Q4_K_M.gguf` and `Qwen_Qwen3-14B-Q4_K_M.gguf` into `C:\RIL CHATBOT\models\`

> ⚠️ If the server has no internet access or Hugging Face is blocked by a proxy, the automated GGUF model downloads in `setup.bat` might fail. That is fine! Proceed to **PART 5** to transfer the model files manually.

**Expected output at the end:**
```
Setup complete!
To start the platform, run:  start.bat
```

---

## PART 5 — Transfer AI Models Manually (For Offline/Firewall-Blocked Servers)

If the server is behind a corporate firewall that blocks Hugging Face, you can copy the GGUF model files directly from your Mac since they are standard files.

### 5.1 — Copy models from your Mac
On your **Mac**, navigate to the project directory:
```
/Users/swaroopnaik1905/RIL CHATBOT/models/
```
Copy these files to your USB drive or network share:
- `google_gemma-3-4b-it-Q4_K_M.gguf` (~2.5 GB)
- `Qwen_Qwen3-14B-Q4_K_M.gguf` (~9 GB)

### 5.2 — Paste models on Windows Server
1. On the Windows server, navigate to the extracted project folder.
2. If it does not exist, create a folder named `models` in the root:
   ```
   C:\RIL CHATBOT\models\
   ```
3. Paste the `.gguf` files directly into that directory.

### 5.3 — Confirm directory structure
The folder structure on Windows must look exactly like this:
```text
C:\RIL CHATBOT\models\
    ├── google_gemma-3-4b-it-Q4_K_M.gguf
    └── Qwen_Qwen3-14B-Q4_K_M.gguf
```

---

## PART 6 — Configure Production Environment

This is the **most important step** — switching from mock data to real RIL Oracle APIs.

1. Navigate to the backend folder:
   ```powershell
   cd "C:\RIL CHATBOT\backend"
   ```

2. Open `.env` in Notepad:
   ```powershell
   notepad .env
   ```

3. Find this line:
   ```
   USE_MOCK_API=true
   ```

4. Change it to:
   ```
   USE_MOCK_API=false
   ```

5. Verify these lines are present and correct:
   ```
   RIL_MENU_API_URL=https://apigwhcdev.ril.com/CentralRWorks_NC_CommonService/1.0.0/api/CommonService/GetMenuDetails
   RIL_REPORT_API_URL=https://apigwhcdev.ril.com/CentralRWorks_NC_CommonService/1.0.0/api/CommonService/GetReportDetails
   RIL_API_BEARER_TOKEN=01a76dec-6fab-331c-80ed-6c6c01843ad0
   ```

6. Also update `ALLOWED_ORIGINS` if accessing from another machine:
   ```
   ALLOWED_ORIGINS=["http://localhost:3000","http://YOUR_SERVER_IP:3000"]
   ```
   Replace `YOUR_SERVER_IP` with the actual IP of the Windows server.

7. Save and close Notepad (`Ctrl+S`, then close)

---

## PART 7 — Start the Application

### Method A: Double-click (easiest)
Navigate to the root project folder `C:\RIL CHATBOT\` in File Explorer and double-click `start.bat`.

This opens 3 background windows:
- **Ollama** (AI engine)
- **DEAC Backend** (port 8000)
- **DEAC Frontend** (port 3000)

### Method B: PowerShell / Command Line

Run the startup script:
- **If using PowerShell:**
  ```powershell
  .\start.bat
  ```
- **If using Command Prompt:**
  ```cmd
  start.bat
  ```

---

## PART 8 — Open the Application

Open any browser and go to:
```
http://localhost:3000
```

If accessing from **another machine on the network**:
```
http://WINDOWS_SERVER_IP:3000
```

---

## PART 9 — Verify Everything is Working

### 9.1 — Check Backend is Running
Open browser and visit:
```
http://localhost:8000/docs
```
You should see the DEAC API documentation page (Swagger UI).

### 9.2 — Check API Health
Open browser and visit:
```
http://localhost:8000/api/health
```
Expected response:
```json
{"status":"healthy","timestamp":"...","components":{"api":"ok","llm":"ok","database":"ok"},"version":"1.0.0"}
```

### 9.3 — Test the Application
1. Open `http://localhost:3000`
2. In the left sidebar, type a report name (e.g., `MTO` or `Instrument`)
3. Reports from the real RIL system should appear
4. Click a report → select it
5. Ask a question like: **"How many records are there?"**
6. Wait ~15–20 seconds → the chatbot should answer

---

## PART 10 — Stopping the Application
- **If using double-click / scripts**: Run `stop.bat` (or `.\stop.bat` in PowerShell).
- **If using manual Command Prompt windows**: Simply close the terminal windows.

---

## Troubleshooting

### ❌ Command is "not recognized as the name of a cmdlet, function..."
You are using PowerShell. You **must** prefix local scripts with `.\`. 
For example: run `.\setup.bat` instead of `setup.bat`.

### ❌ "python is not recognized"
Python is not in PATH. Re-install Python and check **"Add Python to PATH"** during install.

### ❌ "npm is not recognized"
Node.js is not installed. Install from https://nodejs.org/

### ❌ Backend starts but returns errors about API
Check that `USE_MOCK_API=false` is set in `backend\.env` and the server has internet access to reach `apigwhcdev.ril.com`.

### ❌ AI models fail to download (Connection refused or Timeout)
You are behind a corporate firewall that blocks Hugging Face. Follow the manual transfer instructions in **PART 5** to copy the `.gguf` files directly from your Mac to `C:\RIL CHATBOT\models\`.

### ❌ Port 3000 or 8000 already in use
Find and kill the process using the port:
```cmd
netstat -ano | findstr :3000
taskkill /PID <PID_NUMBER> /F
```

### ❌ Frontend shows "Cannot connect to backend"
Make sure the backend is running on port 8000. Check `logs\backend.log` for errors.

---

## Quick Reference — All Commands

```cmd
REM Navigate to project
cd "C:\RIL CHATBOT"

REM Activate Python environment
.venv\Scripts\activate

REM Start backend manually
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

REM Start frontend manually
cd frontend
npm start

REM Check what's running on port 8000
netstat -ano | findstr :8000

REM View backend logs
type logs\backend.log
```

---

## Summary Checklist

- [ ] ZIP transferred to Windows server
- [ ] ZIP extracted to `C:\RIL CHATBOT\`
- [ ] Python 3.11+ installed (with PATH checked)
- [ ] Node.js 20+ installed
- [ ] `setup.bat` run successfully (using `.\setup.bat` in PowerShell)
- [ ] GGUF models loaded in `models\` folder (either automatically or manually copied)
- [ ] `backend\.env` edited: `USE_MOCK_API=false`
- [ ] `start.bat` running
- [ ] `http://localhost:3000` opens in browser
- [ ] Report search returns real RIL data
- [ ] Chatbot answers questions correctly
