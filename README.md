# Harbor Health

A polished, responsive healthcare portal demo for organizing appointments and personal records. Built as a full-stack project with a React interface, FastAPI service, live updates, and an AI wellness guide.

> **Portfolio demo:** All dashboard content shown below is synthetic. Do not enter real patient information. Harbor Health is not a medical device or a substitute for professional medical advice, diagnosis, or treatment.

## Project preview

| Sign in | Create an account |
|:--:|:--:|
| ![Harbor Health sign-in](docs/screenshots/01-sign-in.png) | ![Harbor Health registration with country calling codes](docs/screenshots/02-registration.png) |

**Personal health dashboard**

![Harbor Health dashboard with synthetic demo data](docs/screenshots/03-dashboard-demo.png)

## Highlights

- Account registration with first and last name, email, password confirmation, and country-aware mobile-number entry.
- Country selector lists calling codes by country name; phone numbers are validated and normalized to E.164 format.
- Personal dashboard with upcoming appointments, record summaries, and wellness guidance.
- Create and view appointments and personal records.
- Live dashboard refreshes through authenticated WebSocket updates.
- AI wellness guide provides general, non-diagnostic support and urgent-symptom escalation language.

## Technology

| Area | Tools |
|---|---|
| Web | React, TypeScript, Vite |
| API | Python, FastAPI, SQLAlchemy |
| Data | PostgreSQL with Docker Compose; SQLite for a local no-Docker run |
| Authentication | Signed JWTs and scrypt password hashes |
| Realtime | Authenticated WebSockets |

## Run locally

Requirements: Python 3.12+ and Node.js 20+. From the project root, start the API:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). Without `DATABASE_URL`, the API uses a local SQLite database. To run the PostgreSQL stack instead, configure `.env` from `.env.example` with unique local secrets, then run `docker compose up --build`.

Run the API tests with:

```powershell
cd backend
python -m pytest -q
```

## Demo and safety

Use synthetic data only. The wellness guide is informational, not clinical advice. This demo has not been assessed for HIPAA or other regulatory compliance.
