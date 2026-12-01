from datetime import datetime

from sqlalchemy import (
    CHAR,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import BINARY, DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.identity import TABLE_OPTIONS, IdentityRecord


class IdempotencyKey(IdentityRecord, Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_idempotency_keys"),
        UniqueConstraint(
            "user_id",
            "operation",
            "key",
            name="uq_idempotency_keys_actor_operation_key",
        ),
        Index(
            "ix_idempotency_keys_actor_operation_expiry",
            "user_id",
            "operation",
            "expires_at",
        ),
        TABLE_OPTIONS,
    )

    user_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", name="fk_idempotency_keys_user", ondelete="RESTRICT"),
    )
    operation: Mapped[str] = mapped_column(String(64))
    key: Mapped[bytes] = mapped_column(BINARY(32))
    request_digest: Mapped[bytes] = mapped_column(BINARY(32))
    safe_result_reference: Mapped[str] = mapped_column(CHAR(36))
    expires_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
