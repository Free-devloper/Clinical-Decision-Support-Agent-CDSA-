# CDSA V1

Clinical Decision Support Agent with a FastAPI backend, React clinician console, LangGraph workflow orchestration, human review gates, checkpoint history, case forking, and AWS deployment scaffolding.

## Highlights

- LangGraph-backed workflow threads with checkpoints, interrupts, resumable review, and forked case exploration.
- Clinician-facing React UI for case intake, workflow monitoring, evidence review, approval/rejection, and report viewing.
- Configurable storage layer with in-memory mode for local demos and PostgreSQL-backed repositories for production-style persistence.
- Seeded RAG pipeline, specialist-agent synthesis, safety validation, audit logging, and structured report export.
- Terraform, Docker, and CI assets for moving the project toward deployment.

## Tech Stack

- Backend: FastAPI, Pydantic, LangGraph, SQLAlchemy, Psycopg
- Frontend: React, TypeScript, Vite
- Infra: Docker Compose, Terraform for AWS ECS/Aurora/OpenSearch/Cognito/S3

## Repository Layout

- `backend/`: API, orchestration, persistence, and tests
- `frontend/`: clinician web app
- `infra/terraform/`: AWS infrastructure templates
- `deploy/`: Dockerfiles for backend/frontend
- `.env.example`: environment variables for local and production-style setup

## Quick Start

### 1. Backend

```bash
cd backend
pip install -e .[dev]
uvicorn app.main:app --reload
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

### 3. Demo Auth

Use a dev bearer token while Cognito is still mocked:

- Clinician: `dev:clinician-1:clinician`
- Admin: `dev:admin-1:admin`

### 4. Full Local Stack with PostgreSQL

```bash
copy .env.example .env
docker compose up --build
```

Set these values in `.env` to enable the SQL-backed repositories:

```env
CDSA_STORAGE_BACKEND=postgres
CDSA_DATABASE_URL=postgresql+psycopg://cdsa:cdsa@localhost:5432/cdsa
```

## Core Workflow

1. `POST /cases`
2. `POST /cases/{case_id}/analyze`
3. `GET /cases/{case_id}/workflow`
4. `GET /cases/{case_id}/checkpoints`
5. If paused, `POST /cases/{case_id}/review`
6. `GET /cases/{case_id}/report?format=txt`
7. `GET /cases/{case_id}/reasoning`
8. Optional branch exploration with `POST /cases/{case_id}/fork`

## Environment Variables

See `.env.example` for the full template.

Important backend variables:

- `CDSA_STORAGE_BACKEND`: `memory` or `postgres`
- `CDSA_DATABASE_URL`: SQLAlchemy connection string
- `CDSA_POSTGRES_ECHO`: SQL logging toggle
- `CDSA_LOW_CONFIDENCE_THRESHOLD`: review-gate sensitivity

Important frontend variable:

- `VITE_API_BASE_URL`: backend base URL

## Current State

Implemented:

- LangGraph checkpointing, interrupt-driven human review, workflow history, and forked case creation
- PostgreSQL-ready persistence layer for cases, reports, reasoning traces, and audit events
- Seeded literature retrieval, specialist synthesis, safety gating, and structured report rendering
- Clinician UI for workflow supervision and explainability

Still mocked or partial:

- Real Cognito JWKS verification
- Live PubMed/OpenSearch document ingestion
- Production-grade EHR/FHIR integration
- Database-backed LangGraph checkpoint persistence

## Testing

Backend:

```bash
cd backend
pytest
```

Frontend:

```bash
cd frontend
npm run build
```

## Notes for GitHub

- The repo is ready for feature work and demos without cloud infrastructure by using the default in-memory backend.
- For a more production-like setup, switch to PostgreSQL via `.env` and Docker Compose.
- Terraform assets intentionally assume an existing AWS landing zone and secure networking baseline.
