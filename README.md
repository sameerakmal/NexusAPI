# NexusAPI

NexusAPI is a multi-tenant, credit-gated backend built with FastAPI, async SQLAlchemy, PostgreSQL, ARQ, and Redis.

## Run locally

```bash
python -m venv venv
venv\\Scripts\\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Run the ARQ worker in another terminal:

```bash
venv\\Scripts\\activate
arq app.worker.WorkerSettings
```

## Required environment variables

- `DATABASE_URL`: Async SQLAlchemy PostgreSQL URL. Example: `postgresql+asyncpg://user:pass@localhost:5432/nexusapi`
- `SECRET_KEY`: JWT signing key.
- `GOOGLE_CLIENT_ID`: Google OAuth client ID.
- `GOOGLE_CLIENT_SECRET`: Google OAuth client secret.
- `GOOGLE_REDIRECT_URI`: OAuth callback URI (must match Google console).
- `REDIS_URL`: Redis connection string for ARQ and rate limiting.
- `RATE_LIMIT_PER_MINUTE`: Per-organisation product API limit, default `60`.
- `ACCESS_TOKEN_EXPIRE_HOURS`: JWT expiry duration, default `24`.

## Migrations

```bash
alembic upgrade head
```

## Example API calls

Get health:

```bash
curl -X GET http://127.0.0.1:8000/health
```

Get balance (replace JWT):

```bash
curl -X GET http://127.0.0.1:8000/credits/balance \
  -H "Authorization: Bearer <JWT>"
```

Analyse text (costs 25 credits):

```bash
curl -X POST http://127.0.0.1:8000/api/analyse \
  -H "Authorization: Bearer <JWT>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-ana-001" \
  -d '{"text":"This is a sample input text that is definitely longer than ten characters."}'
```

Summarise text (costs 10 credits):

```bash
curl -X POST http://127.0.0.1:8000/api/summarise \
  -H "Authorization: Bearer <JWT>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-sum-001" \
  -d '{"text":"This is a sample input text that is definitely longer than ten characters."}'
```

Poll job:

```bash
curl -X GET http://127.0.0.1:8000/api/jobs/<JOB_ID> \
  -H "Authorization: Bearer <JWT>"
```

## Failure mode checklist

Use the scripted checklist and companion guide:

- `scripts/failure_mode_checklist.ps1`
- `FAILURE_TESTS.md`
