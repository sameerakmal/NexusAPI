from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class UserOut(BaseModel):
    id: UUID
    email: str
    name: str
    role: str
    organisation_id: UUID


class OrganisationOut(BaseModel):
    id: UUID
    name: str
    slug: str


class MeResponse(BaseModel):
    user: UserOut
    organisation: OrganisationOut


class GrantCreditsRequest(BaseModel):
    amount: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)


class CreditTransactionOut(BaseModel):
    id: UUID
    amount: int
    reason: str
    idempotency_key: str | None
    created_at: datetime


class CreditBalanceResponse(BaseModel):
    balance: int
    transactions: list[CreditTransactionOut]


class AnalyseRequest(BaseModel):
    text: str = Field(min_length=10, max_length=2000)


class AnalyseResponse(BaseModel):
    result: str
    credits_remaining: int


class SummariseRequest(BaseModel):
    text: str = Field(min_length=10, max_length=2000)


class SummariseResponse(BaseModel):
    job_id: UUID
    status: str
    credits_remaining: int


class JobStatusResponse(BaseModel):
    job_id: UUID
    status: str
    result: str | None = None
    error: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
