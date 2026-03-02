# Failure Mode Test Checklist

This file is a quick execution guide for assignment failure scenarios.

## Prerequisites

1. API is running on `http://127.0.0.1:8000`.
2. (Optional) Worker is running for async path checks.
3. You have at least one valid JWT for tenant A and optionally another JWT for tenant B.

## Run the scripted checklist

```powershell
.\scripts\failure_mode_checklist.ps1 -BaseUrl "http://127.0.0.1:8000" -JwtA "<TENANT_A_JWT>"
```

Extra suites:

```powershell
.\scripts\failure_mode_checklist.ps1 -BaseUrl "http://127.0.0.1:8000" -JwtA "<TENANT_A_JWT>" -RunRateLimit
.\scripts\failure_mode_checklist.ps1 -BaseUrl "http://127.0.0.1:8000" -JwtA "<TENANT_A_JWT>" -RunConcurrentCreditRace
.\scripts\failure_mode_checklist.ps1 -BaseUrl "http://127.0.0.1:8000" -JwtA "<TENANT_A_JWT>" -JwtB "<TENANT_B_JWT>" -RunCrossTenantCheck
```

## Manual checks to finish full assignment coverage

1. **Expired token**: use an expired JWT and verify `401` with structured error.
2. **User removed from DB**: delete token user row, call `/me`, verify `401`.
3. **Exactly 0 and 24 credits for analyse**: prepare org balance, call `/api/analyse`, verify `402` with `required: 25`.
4. **Redis unavailable behavior**: stop Redis, call product endpoints, verify API still serves requests (fail-open limiter policy).
5. **DB unavailable health**: stop Postgres or break DB URL and verify `/health` returns `503`.
6. **Background worker fail/refund**: submit `/api/summarise` and stop worker; verify job eventually `failed` and credits refunded.
7. **Pending > 5 minutes rule**: keep job pending/running past 5 min and poll `/api/jobs/{job_id}`; verify `failed` and refund path.

## Evidence for submission

Capture terminal output of script runs and keep short notes for each manual check in your demo/readme or interview prep.