from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProductJob
from app.services.credits import refund_credits_for_job


async def create_job(
    db: AsyncSession,
    organisation_id,
    user_id,
    endpoint: str,
    text: str,
    credits_charged: int,
    idempotency_key: str | None,
) -> ProductJob:
    job = ProductJob(
        organisation_id=organisation_id,
        user_id=user_id,
        endpoint=endpoint,
        input_text=text,
        status="pending",
        credits_charged=credits_charged,
        idempotency_key=idempotency_key,
    )
    db.add(job)
    await db.flush()
    return job


async def get_org_job(db: AsyncSession, organisation_id, job_id: UUID) -> ProductJob | None:
    stmt = select(ProductJob).where(
        ProductJob.id == job_id,
        ProductJob.organisation_id == organisation_id,
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def mark_stale_job_failed_and_refund(db: AsyncSession, job: ProductJob) -> None:
    stale_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
    if job.status in {"pending", "running"} and job.created_at <= stale_cutoff:
        async with db.begin():
            job.status = "failed"
            job.error = "Background processing timeout exceeded 5 minutes"
            await db.flush()
        await refund_credits_for_job(db, job, reason=f"Auto-refund for timed out job {job.id}")


async def fail_job_and_refund(db: AsyncSession, job: ProductJob, error_message: str) -> None:
    async with db.begin():
        job.status = "failed"
        job.error = error_message
        await db.flush()
    await refund_credits_for_job(db, job, reason=f"Auto-refund for failed job {job.id}")
