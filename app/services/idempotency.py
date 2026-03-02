import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import IdempotencyRecord


def normalize_idempotency_key(organisation_id: str, endpoint: str, key: str) -> str:
    return f"{organisation_id}:{endpoint}:{key.strip()}"


async def begin_idempotent_request(
    db: AsyncSession,
    organisation_id,
    endpoint: str,
    key: str | None,
) -> str | None:
    if not key:
        return None
    return normalize_idempotency_key(str(organisation_id), endpoint, key)


async def complete_idempotent_request(
    db: AsyncSession,
    record: IdempotencyRecord | None,
    response_status: int,
    response_body: dict,
) -> None:
    if record is None:
        return
    record.status = "completed"
    record.response_status = response_status
    record.response_body = response_body
    await db.flush()


async def wait_for_idempotent_result(
    db: AsyncSession,
    normalized_key: str,
    timeout_seconds: float = 2.0,
) -> tuple[int, dict] | None:
    elapsed = 0.0
    interval = 0.1
    while elapsed < timeout_seconds:
        record = (
            await db.execute(
                select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == normalized_key)
            )
        ).scalar_one_or_none()
        if record and record.status == "completed" and record.response_status is not None and record.response_body is not None:
            return record.response_status, record.response_body
        await asyncio.sleep(interval)
        elapsed += interval
    return None
