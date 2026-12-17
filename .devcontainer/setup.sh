#!/usr/bin/env bash
# One-time setup inside the cloud machine: install backend and frontend dependencies, run the tests.
set -e
cd "$(dirname "$0")/.."

python -m venv backend/.venv
backend/.venv/bin/pip install -q -r backend/requirements.txt

if [ ! -f backend/.env ]; then
  echo "DEVPILOT_SECRET_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" > backend/.env
fi

(cd frontend && npm install --no-audit --no-fund)

echo "Running backend tests..."
(cd backend && .venv/bin/python -m pytest -q) || echo "Some tests failed: see above."
