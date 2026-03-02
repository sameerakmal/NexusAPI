import time

from redis.asyncio import Redis

from app.core.config import settings


async def enforce_org_rate_limit(redis: Redis | None, organisation_id: str) -> tuple[bool, int]:
    if redis is None:
        return True, 0

    current_window = int(time.time()) // 60
    key = f"ratelimit:{organisation_id}:{current_window}"

    try:
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, 60)
        if count > settings.RATE_LIMIT_PER_MINUTE:
            ttl = await redis.ttl(key)
            return False, max(ttl, 1)
        return True, 0
    except Exception:
        return True, 0
