# DevPilot: one container running the FastAPI backend (internal :8000) and the Next.js app (public $PORT).
# The browser only talks to Next.js, which proxies /api/* to the backend, so the session cookie stays first-party.

FROM node:22-bookworm-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production
# Node runtime for `next start` (needs the C++ runtime library)
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=web /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY --from=web /app/frontend /app/frontend
COPY deploy/start.sh /app/start.sh
RUN chmod +x /app/start.sh && mkdir -p /data

# Keep the database and backups on a mounted volume at /data.
ENV DEVPILOT_DATABASE_URL=sqlite:////data/devpilot.db \
    DEVPILOT_COOKIE_SECURE=true \
    PORT=3000
EXPOSE 3000
CMD ["/app/start.sh"]
