# Harbor Health

Harbor Health is a standalone healthcare MVP for personal appointment and record organization. It includes a React + TypeScript web app, FastAPI service, PostgreSQL database, JWT authentication, account-scoped data, WebSocket appointment notifications, and an optional AI-backed general-wellness guide.

> **Demo only:** This project is not a medical device or a production healthcare system. Do not enter real patient information. It has not been assessed for HIPAA or other regulatory compliance, and it does not replace professional medical advice, diagnosis, or treatment.

## What’s included

- Account registration and sign-in with scrypt password hashes and signed, expiring JWTs.
- Personal dashboard with upcoming appointments, record counts, and recent notes.
- Create and view appointments and personal medical-record notes.
- Authenticated WebSocket notifications that refresh the dashboard when an appointment is added.
- Wellness guide with an optional OpenAI-compatible chat-completions integration, a no-credential general-wellness fallback, and urgent-symptom escalation language.
- Docker Compose services for PostgreSQL, API, and web app.
- Focused API tests for authentication, user data isolation, appointment validation, and wellness safety language.

## Run locally with Docker Compose

Requirements: Docker Desktop (or Docker Engine) with Compose.

```powershell
Copy-Item .env.example .env
# Edit .env and use unique secrets; keep the PostgreSQL password URL-safe (letters/numbers).
docker compose up --build
```

Open [http://localhost:5173](http://localhost:5173). The API health check is at [http://localhost:5173/health](http://localhost:5173/health), and interactive API docs are at [http://localhost:8000/docs](http://localhost:8000/docs). The database data is stored in the `postgres_data` named volume.

To stop the services:

```powershell
docker compose down
```

To remove the local database volume as well (this permanently deletes demo data):

```powershell
docker compose down --volumes
```

## Run without Docker

You need Python 3.12+, Node.js 20+, and PostgreSQL. From the project root, configure the backend environment, install dependencies, and start the API:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql+psycopg://harbor:your-password@localhost:5432/harbor"
$env:JWT_SECRET = "replace-with-a-long-random-secret"
uvicorn app.main:app --reload
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

The frontend is served at `http://localhost:5173`; Vite proxies `/api` and `/ws` to the local API at `http://localhost:8000`.

## Optional AI wellness service

Without `OPENAI_API_KEY`, the guide uses a built-in, non-diagnostic general-wellness response. To enable the chat-completions integration, set `OPENAI_API_KEY` in `.env` and optionally set `AI_MODEL` and `AI_API_URL`. Messages sent to that configured provider leave this local app; review its data-handling terms before enabling it. The interface advises users not to share identifying information. The API adds a medical-safety reminder to responses and routes common emergency terms to urgent-help language. These safeguards are not a substitute for clinical review or emergency services.

## Tests

With Python dependencies installed:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

The API tests use an isolated in-memory SQLite database. SQLite is test-only; the Compose stack and documented local run use PostgreSQL.

## Security and production notes

- Use unique, high-entropy values for `POSTGRES_PASSWORD` and `JWT_SECRET`. Do not deploy the example defaults.
- This MVP uses a browser-stored bearer token and has no refresh flow, MFA, audit log, rate limiting, account recovery, encryption-at-rest configuration, clinical review workflow, or production secret manager.
- The WebSocket event manager is process-local; use a shared pub/sub service if deploying multiple API workers or replicas.
- Apply migrations, privacy/security review, compliance controls, backups, monitoring, and deployment hardening before any real-world use.
