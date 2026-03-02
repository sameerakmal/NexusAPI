from datetime import datetime, timezone
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.db.models import ProductJob
from app.services.credits import refund_credits_for_job


def _build_summary(text: str) -> str:
    words = text.split()
    first_part = " ".join(words[: min(30, len(words))])
    return f"Summary complete. Preview: {first_part}"


async def process_summarise(ctx, job_id: str):
    async with AsyncSessionLocal() as db:
        job = await db.get(ProductJob, UUID(job_id))
        if not job:
            return

        try:
            async with db.begin():
                job.status = "running"
                job.updated_at = datetime.now(timezone.utc)
                await db.flush()

            summary = _build_summary(job.input_text)

            async with db.begin():
                job.status = "completed"
                job.result = summary
                job.updated_at = datetime.now(timezone.utc)
                await db.flush()
        except Exception:
            async with db.begin():
                job.status = "failed"
                job.error = "Background worker failed before completion"
                job.updated_at = datetime.now(timezone.utc)
                await db.flush()
            await refund_credits_for_job(db, job, reason=f"Auto-refund for failed job {job.id}")


async def startup(ctx):
    ctx["redis"] = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))


async def shutdown(ctx):
    redis = ctx.get("redis")
    if redis is not None:
        await redis.close()


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    functions = [process_summarise]
    on_startup = startup
    on_shutdown = shutdown
