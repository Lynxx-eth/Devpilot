#!/bin/sh
# Starts the DevPilot backend (internal) and the Next.js app (public) in one container.
set -e

# Public URL of this deployment: explicit setting, else what the host platform tells us.
if [ -z "$DEVPILOT_PUBLIC_URL" ]; then
  if [ -n "$RAILWAY_PUBLIC_DOMAIN" ]; then DEVPILOT_PUBLIC_URL="https://$RAILWAY_PUBLIC_DOMAIN"
  elif [ -n "$RENDER_EXTERNAL_URL" ]; then DEVPILOT_PUBLIC_URL="$RENDER_EXTERNAL_URL"
  elif [ -n "$FLY_APP_NAME" ]; then DEVPILOT_PUBLIC_URL="https://$FLY_APP_NAME.fly.dev"
  else DEVPILOT_PUBLIC_URL="http://localhost:${PORT:-3000}"; DEVPILOT_COOKIE_SECURE=false
  fi
fi
export DEVPILOT_FRONTEND_ORIGIN="${DEVPILOT_FRONTEND_ORIGIN:-$DEVPILOT_PUBLIC_URL}"
export DEVPILOT_BACKEND_PUBLIC_URL="${DEVPILOT_BACKEND_PUBLIC_URL:-$DEVPILOT_PUBLIC_URL}"
export DEVPILOT_COOKIE_SECURE

# The secret key signs sessions and encrypts stored API keys. If none is configured,
# create one once and keep it on the persistent volume so it survives restarts.
if [ -z "$DEVPILOT_SECRET_KEY" ]; then
  echo "WARNING: DEVPILOT_SECRET_KEY is not set. Using a key stored in /data. If /data is not a persistent"
  echo "         volume, every restart signs you out and makes saved API keys unreadable."
  mkdir -p /data
  if [ ! -s /data/.secret_key ]; then
    python -c "import secrets; print(secrets.token_urlsafe(48))" > /data/.secret_key
    chmod 600 /data/.secret_key
  fi
  DEVPILOT_SECRET_KEY="$(cat /data/.secret_key)"
fi
export DEVPILOT_SECRET_KEY

echo "DevPilot starting at $DEVPILOT_PUBLIC_URL"

cd /app/backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!

cd /app/frontend
node node_modules/next/dist/bin/next start -H 0.0.0.0 -p "${PORT:-3000}" &
WEB_PID=$!

# If either process exits, stop the container so the platform restarts it.
while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null; do sleep 5; done
echo "A DevPilot process stopped; exiting so the platform restarts the container."
kill "$API_PID" "$WEB_PID" 2>/dev/null || true
exit 1
