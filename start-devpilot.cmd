@echo off
rem Starts the DevPilot backend and frontend in two windows.
cd /d "%~dp0"
start "DevPilot API" cmd /k "cd backend && .venv\Scripts\python -m uvicorn app.main:app --port 8000"
start "DevPilot UI" cmd /k "cd frontend && npm run dev"
timeout /t 6 >nul
start "" http://localhost:3000
