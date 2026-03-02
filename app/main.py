import re
import uuid
from urllib.parse import urlencode

import httpx
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import engine, get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.error_handlers import register_error_handlers
from app.core.errors import (
    DuplicateIdempotencyRequestError,
    IdempotencyInProgressError,
    InsufficientCreditsError,
)
from app.core.logging import configure_logging
from app.core.security import create_access_token
from app.db.models import Organisation, User
from app.middleware.request_context import RequestContextMiddleware
from app.schemas import (
    AnalyseRequest,
    AnalyseResponse,
    CreditBalanceResponse,
    CreditTransactionOut,
    GrantCreditsRequest,
    JobStatusResponse,
    MeResponse,
    OrganisationOut,
    SummariseRequest,
    SummariseResponse,
    TokenResponse,
    UserOut,
)
from app.services.credits import deduct_credits, get_organisation_balance, grant_credits, list_recent_transactions
from app.services.idempotency import (
    begin_idempotent_request,
    complete_idempotent_request,
    wait_for_idempotent_result,
)
from app.services.jobs import create_job, fail_job_and_refund, get_org_job, mark_stale_job_failed_and_refund
from app.services.rate_limit import enforce_org_rate_limit


def slugify_domain(domain: str) -> str:
    slug = re.sub(r"[^a-z0-9-]", "-", domain.lower())
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug or "org"


def analyse_text(text_value: str) -> str:
    words = re.findall(r"\b\w+\b", text_value.lower())
    unique_words = len(set(words))
    return f"Analysis complete. Word count: {len(words)}. Unique words: {unique_words}."


app = FastAPI(title=settings.APP_NAME)
configure_logging()
register_error_handlers(app)
app.add_middleware(RequestContextMiddleware)


@app.on_event("startup")
async def startup_event():
    app.state.redis = None
    app.state.arq_pool = None
    try:
        app.state.redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)
        await app.state.redis.ping()
    except Exception:
        app.state.redis = None

    try:
        app.state.arq_pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    except Exception:
        app.state.arq_pool = None


@app.on_event("shutdown")
async def shutdown_event():
    if app.state.redis is not None:
        await app.state.redis.close()
    if app.state.arq_pool is not None:
        await app.state.arq_pool.close()


@app.get("/health")
async def health_check():
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "reachable"}
    except Exception:
        raise HTTPException(status_code=503, detail={"error": "database_unreachable", "message": "Database unreachable"})


@app.get("/auth/google")
async def auth_google():
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_REDIRECT_URI:
        raise HTTPException(status_code=500, detail={"error": "oauth_not_configured", "message": "Google OAuth is not configured"})

    query = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    return Response(status_code=307, headers={"Location": f"https://accounts.google.com/o/oauth2/v2/auth?{query}"})


@app.get("/auth/callback", response_model=TokenResponse)
async def auth_callback(code: str | None = None, id_token: str | None = None, db: AsyncSession = Depends(get_db)):
    google_token = id_token

    if not google_token and code:
        if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET or not settings.GOOGLE_REDIRECT_URI:
            raise HTTPException(status_code=401, detail={"error": "oauth_failed", "message": "OAuth callback configuration incomplete"})
        async with httpx.AsyncClient(timeout=10.0) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
            )
        if token_resp.status_code != 200:
            raise HTTPException(status_code=401, detail={"error": "oauth_failed", "message": "Google token exchange failed"})
        google_token = token_resp.json().get("id_token")

    if not google_token:
        raise HTTPException(status_code=401, detail={"error": "oauth_failed", "message": "Missing Google token or code"})

    async with httpx.AsyncClient(timeout=10.0) as client:
        token_info = await client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": google_token})

    if token_info.status_code != 200:
        raise HTTPException(status_code=401, detail={"error": "oauth_failed", "message": "Google auth token is invalid"})

    info = token_info.json()
    email = info.get("email")
    name = info.get("name") or "Unknown"
    google_id = info.get("sub")

    if not email or not google_id:
        raise HTTPException(status_code=401, detail={"error": "oauth_failed", "message": "Google auth response missing required fields"})

    domain = email.split("@")[-1].lower()
    org_slug = slugify_domain(domain)

    async with db.begin():
        org = (await db.execute(select(Organisation).where(Organisation.slug == org_slug))).scalar_one_or_none()
        if not org:
            org = Organisation(name=domain, slug=org_slug)
            db.add(org)
            await db.flush()

        user = (await db.execute(select(User).where(User.google_id == google_id))).scalar_one_or_none()
        if not user:
            existing_count = (
                await db.execute(select(User).where(User.organisation_id == org.id))
            ).scalars().all()
            role = "admin" if len(existing_count) == 0 else "member"
            user = User(
                email=email,
                name=name,
                google_id=google_id,
                organisation_id=org.id,
                role=role,
            )
            db.add(user)
            await db.flush()

    token = create_access_token(
        {
            "user_id": str(user.id),
            "organisation_id": str(user.organisation_id),
            "role": user.role,
        }
    )
    return TokenResponse(access_token=token, token_type="bearer", expires_in=24 * 60 * 60)


@app.get("/me", response_model=MeResponse)
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    org = await db.get(Organisation, user.organisation_id)
    return MeResponse(
        user=UserOut(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            organisation_id=user.organisation_id,
        ),
        organisation=OrganisationOut(id=org.id, name=org.name, slug=org.slug),
    )


@app.get("/credits/balance", response_model=CreditBalanceResponse)
async def credits_balance(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    balance = await get_organisation_balance(db, user.organisation_id)
    transactions = await list_recent_transactions(db, user.organisation_id, limit=10)
    return CreditBalanceResponse(
        balance=balance,
        transactions=[
            CreditTransactionOut(
                id=tx.id,
                amount=tx.amount,
                reason=tx.reason,
                idempotency_key=tx.idempotency_key,
                created_at=tx.created_at,
            )
            for tx in transactions
        ],
    )


@app.post("/credits/grant")
async def credits_grant(
    payload: GrantCreditsRequest,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    balance = await grant_credits(
        db,
        organisation_id=admin_user.organisation_id,
        user_id=admin_user.id,
        amount=payload.amount,
        reason=payload.reason,
    )
    return {"status": "granted", "balance": balance}


async def enforce_product_rate_limit(request: Request, organisation_id: str):
    allowed, retry_after = await enforce_org_rate_limit(getattr(request.app.state, "redis", None), organisation_id)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail={"error": "rate_limit_exceeded", "message": "Rate limit exceeded"},
            headers={"Retry-After": str(retry_after)},
        )


@app.post("/api/analyse", response_model=AnalyseResponse)
async def analyse(
    payload: AnalyseRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    await enforce_product_rate_limit(request, str(user.organisation_id))

    normalized_key = await begin_idempotent_request(db, user.organisation_id, "analyse", idempotency_key)

    try:
        deduction = await deduct_credits(
            db,
            organisation_id=user.organisation_id,
            user_id=user.id,
            amount=25,
            reason="analyse",
            idempotency_key=normalized_key,
        )
    except DuplicateIdempotencyRequestError as exc:
        return JSONResponse(status_code=exc.response_status, content=exc.response_body)
    except IdempotencyInProgressError:
        if normalized_key:
            existing = await wait_for_idempotent_result(db, normalized_key, timeout_seconds=2.0)
            if existing:
                status_code, body = existing
                return JSONResponse(status_code=status_code, content=body)
        raise HTTPException(status_code=409, detail={"error": "idempotency_in_progress", "message": "Request with this Idempotency-Key is still processing"})
    except InsufficientCreditsError as exc:
        response_body = {
            "error": "insufficient_credits",
            "message": "Insufficient credits",
            "balance": exc.balance,
            "required": exc.required,
            "request_id": getattr(request.state, "request_id", ""),
        }
        return JSONResponse(status_code=402, content=response_body)

    try:
        result_text = analyse_text(payload.text)
    except Exception:
        await grant_credits(
            db,
            organisation_id=user.organisation_id,
            user_id=user.id,
            amount=25,
            reason="Auto-refund for failed analyse processing",
        )
        raise HTTPException(status_code=500, detail={"error": "analysis_failed", "message": "Analysis failed after deduction; credits refunded"})

    response_payload = AnalyseResponse(result=result_text, credits_remaining=deduction.balance_after).model_dump()

    async with db.begin():
        await complete_idempotent_request(db, deduction.idempotency_record, 200, response_payload)

    return AnalyseResponse(**response_payload)


@app.post("/api/summarise", response_model=SummariseResponse)
async def summarise(
    payload: SummariseRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    await enforce_product_rate_limit(request, str(user.organisation_id))

    normalized_key = await begin_idempotent_request(db, user.organisation_id, "summarise", idempotency_key)

    try:
        deduction = await deduct_credits(
            db,
            organisation_id=user.organisation_id,
            user_id=user.id,
            amount=10,
            reason="summarise",
            idempotency_key=normalized_key,
        )
    except DuplicateIdempotencyRequestError as exc:
        return JSONResponse(status_code=exc.response_status, content=exc.response_body)
    except IdempotencyInProgressError:
        if normalized_key:
            existing = await wait_for_idempotent_result(db, normalized_key, timeout_seconds=2.0)
            if existing:
                status_code, body = existing
                return JSONResponse(status_code=status_code, content=body)
        raise HTTPException(status_code=409, detail={"error": "idempotency_in_progress", "message": "Request with this Idempotency-Key is still processing"})
    except InsufficientCreditsError as exc:
        response_body = {
            "error": "insufficient_credits",
            "message": "Insufficient credits",
            "balance": exc.balance,
            "required": exc.required,
            "request_id": getattr(request.state, "request_id", ""),
        }
        return JSONResponse(status_code=402, content=response_body)

    async with db.begin():
        job = await create_job(
            db,
            organisation_id=user.organisation_id,
            user_id=user.id,
            endpoint="summarise",
            text=payload.text,
            credits_charged=10,
            idempotency_key=normalized_key,
        )

    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is None:
        await fail_job_and_refund(db, job, "Background queue unavailable")
        raise HTTPException(status_code=503, detail={"error": "queue_unavailable", "message": "Background queue unavailable"})

    enqueue_result = await arq_pool.enqueue_job("process_summarise", str(job.id), _job_id=str(job.id))
    if enqueue_result is None:
        await fail_job_and_refund(db, job, "Background queue rejected job")
        raise HTTPException(status_code=503, detail={"error": "queue_unavailable", "message": "Could not queue job"})

    response_payload = SummariseResponse(job_id=job.id, status="pending", credits_remaining=deduction.balance_after).model_dump()
    async with db.begin():
        await complete_idempotent_request(db, deduction.idempotency_record, 200, response_payload)

    return SummariseResponse(**response_payload)


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
async def job_status(job_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        parsed_job_id = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error": "job_not_found", "message": "Job not found"})

    job = await get_org_job(db, user.organisation_id, parsed_job_id)
    if not job:
        raise HTTPException(status_code=404, detail={"error": "job_not_found", "message": "Job not found"})

    await mark_stale_job_failed_and_refund(db, job)
    await db.refresh(job)

    return JobStatusResponse(job_id=job.id, status=job.status, result=job.result, error=job.error)