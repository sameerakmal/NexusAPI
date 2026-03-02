import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    String,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    Index,
    func,
)

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class Organisation(Base):
    __tablename__ = "organisations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    slug = Column(String(255), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    users = relationship("User", back_populates="organisation")
    credit_transactions = relationship("CreditTransaction", back_populates="organisation")
    jobs = relationship("ProductJob", back_populates="organisation")
    idempotency_records = relationship("IdempotencyRecord", back_populates="organisation")

    __table_args__ = (
        Index("ix_organisation_slug", "slug"),
    )

class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    google_id = Column(String(255), nullable=False, unique=True)

    organisation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    role = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    
    organisation = relationship("Organisation", back_populates="users")


class CreditTransaction(Base):
    __tablename__ = "credit_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    organisation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    amount = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)

    idempotency_key = Column(String(255), nullable=True, unique=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    organisation = relationship("Organisation", back_populates="credit_transactions")
    user = relationship("User")

    __table_args__ = (
        Index("ix_credit_transactions_org_created", "organisation_id", "created_at"),
    )


class ProductJob(Base):
    __tablename__ = "product_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organisation_id = Column(UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    endpoint = Column(String(50), nullable=False)
    input_text = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    result = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    credits_charged = Column(Integer, nullable=False)
    refunded = Column(Boolean, nullable=False, default=False)
    idempotency_key = Column(String(255), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=func.now(), nullable=False)

    organisation = relationship("Organisation", back_populates="jobs")
    user = relationship("User")

    __table_args__ = (
        Index("ix_product_jobs_org_status_created", "organisation_id", "status", "created_at"),
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organisation_id = Column(UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint = Column(String(50), nullable=False)
    idempotency_key = Column(String(255), nullable=False, unique=True)
    status = Column(String(20), nullable=False, default="processing")
    response_status = Column(Integer, nullable=True)
    response_body = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    organisation = relationship("Organisation", back_populates="idempotency_records")

    __table_args__ = (
        Index("ix_idempotency_org_endpoint_created", "organisation_id", "endpoint", "created_at"),
    )