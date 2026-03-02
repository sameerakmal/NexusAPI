import uuid

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_access_token, TokenDecodeError
from app.db.models import User

security = HTTPBearer(auto_error=False)

async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    if not credentials:
        raise HTTPException(status_code=401, detail={"error": "missing_token", "message": "Authorization token is required"})

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except TokenDecodeError:
        raise HTTPException(status_code=401, detail={"error": "invalid_token", "message": "Token is invalid, expired, or tampered"})

    user_id = payload.get("user_id")
    organisation_id = payload.get("organisation_id")
    if not user_id or not organisation_id:
        raise HTTPException(status_code=401, detail={"error": "invalid_token", "message": "Token payload is invalid"})

    try:
        parsed_user_id = uuid.UUID(str(user_id))
        parsed_org_id = uuid.UUID(str(organisation_id))
    except ValueError:
        raise HTTPException(status_code=401, detail={"error": "invalid_token", "message": "Token payload contains invalid identifiers"})

    stmt = select(User).where(User.id == parsed_user_id, User.organisation_id == parsed_org_id)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail={"error": "user_not_found", "message": "Token user is no longer valid"})

    request.state.organisation_id = str(user.organisation_id)
    request.state.user_id = str(user.id)

    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"error": "forbidden", "message": "Admin role required"})
    return user