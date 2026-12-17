#!/usr/bin/env bash
# Start DevPilot (API on 8000, UI on 3000). Works in Codespaces, Linux and macOS.
cd "$(dirname "$0")"

# In Codespaces the browser reaches the app through a forwarded URL; Gmail's OAuth redirect must use it.
if [ -n "$CODESPACE_NAME" ]; then
  export DEVPILOT_FRONTEND_ORIGIN="https://${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}"
  export DEVPILOT_BACKEND_PUBLIC_URL="$DEVPILOT_FRONTEND_ORIGIN"
  export DEVPILOT_COOKIE_SECURE=true
fi

(cd backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000) &
API=$!
trap 'kill $API 2>/dev/null' EXIT
cd frontend && npm run dev
