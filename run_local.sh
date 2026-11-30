#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PYTHON=".venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3"
fi

API_PORT="${API_PORT:-8008}"
DASHBOARD_PORT="${DASHBOARD_PORT:-8501}"

echo "Starting FastAPI + Vertical Demo at http://127.0.0.1:${API_PORT} ..."
"$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" &
API_PID=$!

echo "Starting Streamlit Clinical Dashboard at http://127.0.0.1:${DASHBOARD_PORT} ..."
API_BASE_URL="http://127.0.0.1:${API_PORT}" "$PYTHON" -m streamlit run dashboard/streamlit_app.py --server.port "$DASHBOARD_PORT" --server.headless true &
DASH_PID=$!

trap 'echo "Stopping servers..."; kill $API_PID $DASH_PID 2>/dev/null || true' EXIT INT TERM

wait
