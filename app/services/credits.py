from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DuplicateIdempotencyRequestError, IdempotencyInProgressError, InsufficientCreditsError
from app.db.models import CreditTransaction, Organisation, IdempotencyRecord


@dataclass
class DeductionResult:
    balance_after: int
    transaction_id: str
    idempotency_record: IdempotencyRecord | None


async def get_organisation_balance(db: AsyncSession, organisation_id) -> int:
    stmt = select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
        CreditTransaction.organisation_id == organisation_id
    )
    return int((await db.execute(stmt)).scalar_one())


async def list_recent_transactions(db: AsyncSession, organisation_id, limit: int = 10) -> list[CreditTransaction]:
    stmt = (
        select(CreditTransaction)
        .where(CreditTransaction.organisation_id == organisation_id)
        .order_by(CreditTransaction.created_at.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


async def grant_credits(
    db: AsyncSession,
    organisation_id,
    user_id,
    amount: int,
    reason: str,
) -> int:
    async with db.begin():
        tx = CreditTransaction(
            organisation_id=organisation_id,
            user_id=user_id,
            amount=amount,
            reason=reason,
        )
        db.add(tx)
        await db.flush()
        balance = await get_organisation_balance(db, organisation_id)
    return balance


async def deduct_credits(
    db: AsyncSession,
    organisation_id,
    user_id,
    amount: int,
    reason: str,
    idempotency_key: str | None,
) -> DeductionResult:
    async with db.begin():
        record = None
        if idempotency_key:
            now = datetime.now(timezone.utc)
            existing = (
                await db.execute(
                    select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == idempotency_key)
                )
            ).scalar_one_or_none()
            if existing and existing.expires_at <= now:
                await db.delete(existing)
                await db.flush()
                existing = None

            if existing:
                if existing.status == "completed" and existing.response_status is not None and existing.response_body is not None:
                    raise DuplicateIdempotencyRequestError(existing.response_status, existing.response_body)
                raise IdempotencyInProgressError("Request with this idempotency key is still processing")

            insert_stmt = (
                insert(IdempotencyRecord)
                .values(
                    organisation_id=organisation_id,
                    endpoint=reason,
                    idempotency_key=idempotency_key,
                    status="processing",
                    expires_at=now + timedelta(hours=24),
                )
                .on_conflict_do_nothing(index_elements=[IdempotencyRecord.idempotency_key])
                .returning(IdempotencyRecord.id)
            )
            inserted_id = (await db.execute(insert_stmt)).scalar_one_or_none()
            if inserted_id is None:
                latest = (
                    await db.execute(
                        select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == idempotency_key)
                    )
                ).scalar_one_or_none()
                if latest and latest.status == "completed" and latest.response_status is not None and latest.response_body is not None:
                    raise DuplicateIdempotencyRequestError(latest.response_status, latest.response_body)
                raise IdempotencyInProgressError("Request with this idempotency key is still processing")

            record = await db.get(IdempotencyRecord, inserted_id)

        lock_stmt = select(Organisation.id).where(Organisation.id == organisation_id).with_for_update()
        await db.execute(lock_stmt)

        balance = await get_organisation_balance(db, organisation_id)
        if balance < amount:
            raise InsufficientCreditsError(balance=balance, required=amount)

        tx = CreditTransaction(
            organisation_id=organisation_id,
            user_id=user_id,
            amount=-amount,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        db.add(tx)

        await db.flush()

        balance_after = balance - amount
        return DeductionResult(balance_after=balance_after, transaction_id=str(tx.id), idempotency_record=record)


async def refund_credits_for_job(db: AsyncSession, job, reason: str) -> int:
    async with db.begin():
        if job.refunded:
            return await get_organisation_balance(db, job.organisation_id)
        tx = CreditTransaction(
            organisation_id=job.organisation_id,
            user_id=job.user_id,
            amount=job.credits_charged,
            reason=reason,
            idempotency_key=f"refund:{job.id}",
        )
        db.add(tx)
        job.refunded = True
        await db.flush()
        return await get_organisation_balance(db, job.organisation_id)
