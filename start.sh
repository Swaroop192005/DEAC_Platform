#!/bin/bash
# -----------------------------------------------------------------------------
# DEAC Platform — Start All Services
# -----------------------------------------------------------------------------
set -e

echo "▶  Starting mock-api (port 8001)..."
source .venv/bin/activate
python3 -m uvicorn mock-api.main:app --host 0.0.0.0 --port 8001 &> /tmp/mock-api.log &
echo "   Mock API PID: $!"

echo "▶  Starting backend (port 8005)..."
python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8005 &> /tmp/backend.log &
echo "   Backend PID: $!"

echo "▶  Starting frontend (port 3001)..."
cd frontend && npm start &> /tmp/frontend.log &
echo "   Frontend PID: $!"
cd ..

echo ""
echo "════════════════════════════════════════════════════════"
echo " DEAC Platform is running!"
echo "   Frontend : http://localhost:3001"
echo "   Backend  : http://localhost:8005"
echo "   Mock API : http://localhost:8001"
echo "   API docs : http://localhost:8005/docs"
echo ""
echo " Logs:"
echo "   Mock API : tail -f /tmp/mock-api.log"
echo "   Backend  : tail -f /tmp/backend.log"
echo "   Frontend : tail -f /tmp/frontend.log"
echo "════════════════════════════════════════════════════════"
