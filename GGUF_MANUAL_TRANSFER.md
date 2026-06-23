# DEAC Platform — Manual GGUF Model Transfer Guide

> **Goal**: Get the GGUF models (`gemma3:4b` and `qwen3:14b`) running on a firewall-blocked Windows server by manually downloading them on your Mac (or any internet-connected machine) and transferring them via USB, shared drive, or web browser.

---

## 1. Why GGUF Instead of Ollama?
The DEAC Platform has been upgraded to run model inference **in-process** via `llama-cpp-python`.
* **No Ollama installation** is needed on the Windows server.
* **No command-line model building/splitting** is required.
* The models are now single, standard `.gguf` files that you copy directly into a folder.

---

## 2. Model Download Links (Internet-connected Machine)
Download these two files directly from Hugging Face on your Mac:

### 1. Gemma 3:4b (Fast Model / Query Planner) — 2.5 GB
* **HF Repository**: `bartowski/google_gemma-3-4b-it-GGUF`
* **Direct Download Link**: [google_gemma-3-4b-it-Q4_K_M.gguf](https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF/resolve/main/google_gemma-3-4b-it-Q4_K_M.gguf)

### 2. Qwen 3:14b (Heavy Model / Synthesizer) — 9.3 GB
* **HF Repository**: `bartowski/Qwen_Qwen3-14B-GGUF`
* **Direct Download Link**: [Qwen_Qwen3-14B-Q4_K_M.gguf](https://huggingface.co/bartowski/Qwen_Qwen3-14B-GGUF/resolve/main/Qwen_Qwen3-14B-Q4_K_M.gguf)

---

## 3. Step-by-Step Instructions

### Step 1 — Copy from Mac Desktop or USB
On your Mac, these files are saved under the project root's models folder:
```text
/Users/swaroopnaik1905/RIL CHATBOT/models/
    ├── google_gemma-3-4b-it-Q4_K_M.gguf
    └── Qwen_Qwen3-14B-Q4_K_M.gguf (once downloaded)
```
1. Transfer these `.gguf` files to a USB drive or network share.

### Step 2 — Paste into the Windows Server
1. Navigate to the extracted project folder on the Windows server (e.g., `C:\RIL CHATBOT\`).
2. If the folder **`models`** does not exist in the root, create it:
   ```text
   C:\RIL CHATBOT\models\
   ```
3. Paste the `.gguf` files directly into that folder.

### Step 3 — Verify the Folder Structure
Ensure the folder structure on the Windows server looks exactly like this:
```text
C:\RIL CHATBOT\
    ├── backend\
    ├── frontend\
    ├── models\
    │   ├── google_gemma-3-4b-it-Q4_K_M.gguf
    │   └── Qwen_Qwen3-14B-Q4_K_M.gguf
    ├── setup.bat
    └── start.bat
```

Once files are placed, run `start.bat` on the Windows server and the backend will automatically load them in-process!
