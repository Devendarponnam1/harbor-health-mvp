# Harbor Health — Healthcare Portal Demo

A full-stack healthcare portal demo for organizing appointments and personal records. Built with React, TypeScript, FastAPI, SQLAlchemy, and PostgreSQL, it includes account-scoped data, live appointment updates, mobile-number verification, and a non-diagnostic wellness guide.

> **Demo only:** This project is not a medical device or a production healthcare system. Do not enter real patient information. It has not been assessed for HIPAA or other regulatory compliance, and it does not replace professional medical advice, diagnosis, or treatment.

## Screenshots

These screenshots were captured from the running app. Dashboard content is synthetic demo data; no real patient information or credentials are shown.

| Sign in | Registration |
|:--:|:--:|
| ![Harbor Health sign-in screen](docs/screenshots/01-sign-in.png) | ![Registration form with country calling-code selector](docs/screenshots/02-registration.png) |

**Dashboard with synthetic demo data**

![Harbor Health dashboard showing sample appointments and records](docs/screenshots/03-dashboard-demo.png)

## What’s included

- Registration with first/last name, searchable country/calling-code selection, E.164 mobile validation, password confirmation, and AWS SNS SMS OTP verification.
- OTP codes are HMAC-hashed at rest, expire after five minutes, are single-use, and have resend cooldown, hourly send limits, and attempt lockout.
- Sign-in uses scrypt password hashes and signed, expiring JWTs.
- Personal dashboard with upcoming appointments, record counts, and recent notes.
- Create and view appointments and personal medical-record notes.
- Authenticated WebSocket notifications that refresh the dashboard when an appointment is added.
- Wellness guide with an optional OpenAI-compatible chat-completions integration, a no-credential general-wellness fallback, and urgent-symptom escalation language.
- Docker Compose services for PostgreSQL, API, and web app.
- Focused API tests for verified registration, OTP expiry/cooldown/lockout, phone validation, user data isolation, appointments, and wellness safety language.

## Run locally with Docker Compose

Requirements: Docker Desktop (or Docker Engine) with Compose. On Windows, Docker Desktop commonly needs WSL 2 or Hyper-V enabled; enabling these Windows features may require administrator rights and a restart.

```powershell
Copy-Item .env.example .env
# Generate OTP_SECRET with: python -c "import secrets; print(secrets.token_urlsafe(32))"
# Edit .env, set OTP_SECRET and AWS SNS credentials, and use unique application/database secrets.
# Keep the PostgreSQL password URL-safe (letters/numbers).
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

### SMS verification setup

Registration sends a six-digit verification code through Amazon SNS. Set `AWS_REGION` and provide AWS credentials through environment variables in `.env`; never commit `.env` or paste credentials into source control. The API requires a unique `OTP_SECRET` of at least 32 characters to HMAC-hash codes at rest. Codes expire after five minutes, are single-use, allow five verification attempts, and have a 60-second resend cooldown with a maximum of three sends per phone number or email address per hour. Test-only fake SMS delivery exists only in the automated test suite.

New SNS accounts commonly start in the SMS sandbox. Verify each permitted recipient number in the SNS console before testing delivery. Production SMS requires requesting production access and setting appropriate spending limits, origination identity, and regional permissions. A successful local API startup does not guarantee AWS accepted a message; if credentials, region, account access, or destination eligibility is wrong, registration reports an SMS configuration/delivery error. For deployed AWS workloads, prefer a scoped IAM role over long-lived access keys.

## Run without Docker

You need Python 3.12+ and Node.js 20+. PostgreSQL is optional for local development; without `DATABASE_URL`, the API uses a local SQLite file. To use the Compose-style PostgreSQL database, provide a running PostgreSQL instance and its connection URL. Configure the environment and start the API:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example ..\.env
# Set unique JWT_SECRET and OTP_SECRET values in ..\.env; add AWS credentials for SNS.
# Optional PostgreSQL; omit to use local SQLite:
# $env:DATABASE_URL = "postgresql+psycopg://harbor:your-password@localhost:5432/harbor"
uvicorn app.main:app --reload --env-file ..\.env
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

The API tests use an isolated in-memory SQLite database and a fake SMS provider; they never send messages. The Docker Compose stack uses PostgreSQL. A local run without `DATABASE_URL` uses `backend\healthcare.db`.

## Security and production notes

- Use unique, high-entropy values for `POSTGRES_PASSWORD` and `JWT_SECRET`. Do not deploy the example defaults.
- This MVP uses a browser-stored bearer token and has no refresh flow, MFA, audit log, general login/API rate limiting, account recovery, encryption-at-rest configuration, clinical review workflow, or production secret manager. OTP sending is rate-limited separately.
- The WebSocket event manager is process-local; use a shared pub/sub service if deploying multiple API workers or replicas.
- Apply migrations, privacy/security review, compliance controls, backups, monitoring, and deployment hardening before any real-world use.
