#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# DEAC Platform — Server Setup Script
# Run this ONCE on the deployment server after extracting the zip.
# Tested on: Ubuntu 22.04 / RHEL 8 / macOS
# ─────────────────────────────────────────────────────────────────────────────

set -e

echo "════════════════════════════════════════════════════════"
echo " DEAC Platform — Setup"
echo "════════════════════════════════════════════════════════"

# ── 1. Python venv + backend deps ────────────────────────────────────────────
echo ""
echo "▶  Setting up Python virtual environment..."
python3 -m venv .venv
source .venv/bin/activate

echo "▶  Installing backend dependencies..."
pip install --upgrade pip
pip install -r backend/requirements.txt

# ── 2. Create data dirs ───────────────────────────────────────────────────────
echo "▶  Creating data directories..."
mkdir -p data exports

# ── 3. Copy production .env ───────────────────────────────────────────────────
if [ ! -f backend/.env ]; then
    echo "▶  Copying production .env template..."
    cp backend/.env.production backend/.env
    echo ""
    echo "  ⚠️  Edit backend/.env and set your values before starting!"
    echo "      Especially: JWT_SECRET_KEY, ALLOWED_ORIGINS"
fi

# ── 4. Node / Frontend ────────────────────────────────────────────────────────
echo ""
echo "▶  Installing frontend dependencies..."
cd frontend
npm install
echo "▶  Building frontend for production..."
npm run build
cd ..

# ── 5. Download GGUF models ───────────────────────────────────────────────────
echo ""
echo "▶  Downloading local GGUF models from Hugging Face..."
python3 download_models.py

echo ""
echo "════════════════════════════════════════════════════════"
echo " Setup complete!"
echo ""
echo " To start the platform, run:"
echo "   ./start.sh"
echo "════════════════════════════════════════════════════════"
