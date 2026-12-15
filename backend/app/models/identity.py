from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    CHAR,
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.mysql import BINARY, DATETIME, DECIMAL, INTEGER, TINYINT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

EXACT_COLLATION = "utf8mb4_0900_bin"
TABLE_OPTIONS = {"mysql_engine": "InnoDB"}
UTC_NOW = text("(UTC_TIMESTAMP(6))")


class IdentityRecord:
    id: Mapped[str] = mapped_column(CHAR(36), default=lambda: str(uuid4()))
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), server_default=UTC_NOW
    )


class UpdatedRecord(IdentityRecord):
    updated_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), server_default=UTC_NOW, onupdate=func.utc_timestamp(6)
    )


class User(UpdatedRecord, Base):
    __tablename__ = "users"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_users"),
        UniqueConstraint("email_normalized", name="uq_users_email_normalized"),
        CheckConstraint(
            "role IN ('DONOR', 'RECIPIENT', 'COLLECTOR', 'ADMIN')", name="ck_users_role"
        ),
        CheckConstraint("is_active IN (0, 1)", name="ck_users_is_active"),
        TABLE_OPTIONS,
    )

    email_normalized: Mapped[str] = mapped_column(
        String(254, collation=EXACT_COLLATION)
    )
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(9, collation=EXACT_COLLATION))
    is_active: Mapped[bool] = mapped_column(TINYINT(1), server_default=text("1"))

    memberships: Mapped[list[OrganisationMember]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    refresh_sessions: Mapped[list[RefreshSession]] = relationship(
        back_populates="user", passive_deletes="all"
    )


class Organisation(UpdatedRecord, Base):
    __tablename__ = "organisations"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_organisations"),
        CheckConstraint("type IN ('DONOR', 'RECIPIENT')", name="ck_organisations_type"),
        CheckConstraint(
            "verification_status IN ('PENDING', 'VERIFIED', 'REJECTED', 'SUSPENDED')",
            name="ck_organisations_verification_status",
        ),
        Index("ix_organisations_verified_by", "verified_by"),
        TABLE_OPTIONS,
    )

    name: Mapped[str] = mapped_column(String(160))
    pickup_contact: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True), deferred=True
    )
    type: Mapped[str] = mapped_column(String(9, collation=EXACT_COLLATION))
    verification_status: Mapped[str] = mapped_column(
        String(9, collation=EXACT_COLLATION), server_default=text("'PENDING'")
    )
    verification_version: Mapped[int] = mapped_column(
        INTEGER(unsigned=True), server_default=text("0")
    )
    verified_by: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey(
            "users.id", name="fk_organisations_verified_by", ondelete="RESTRICT"
        ),
    )
    verified_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))

    verifier: Mapped[User | None] = relationship()
    memberships: Mapped[list[OrganisationMember]] = relationship(
        back_populates="organisation", passive_deletes="all"
    )
    locations: Mapped[list[Location]] = relationship(
        back_populates="organisation", passive_deletes="all"
    )


class OrganisationMember(UpdatedRecord, Base):
    __tablename__ = "organisation_members"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_organisation_members"),
        UniqueConstraint(
            "user_id", "organisation_id", name="uq_organisation_members_user_org"
        ),
        CheckConstraint(
            "membership_role IN ('OWNER', 'MEMBER')",
            name="ck_organisation_members_role",
        ),
        Index("ix_organisation_members_organisation_id", "organisation_id"),
        TABLE_OPTIONS,
    )

    user_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "users.id", name="fk_organisation_members_user", ondelete="RESTRICT"
        ),
    )
    organisation_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "organisations.id", name="fk_organisation_members_org", ondelete="RESTRICT"
        ),
    )
    membership_role: Mapped[str] = mapped_column(String(6, collation=EXACT_COLLATION))

    user: Mapped[User] = relationship(back_populates="memberships")
    organisation: Mapped[Organisation] = relationship(back_populates="memberships")


class Location(UpdatedRecord, Base):
    __tablename__ = "locations"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_locations"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_locations_latitude"),
        CheckConstraint(
            "longitude BETWEEN -180 AND 180", name="ck_locations_longitude"
        ),
        Index("ix_locations_organisation_id", "organisation_id"),
        UniqueConstraint("organisation_id", "id", name="uq_locations_org_id"),
        Index("ix_locations_geo_site", "geo_fixture_site_id", "id"),
        CheckConstraint(
            "publish_coarse_area IN (0, 1)", name="ck_locations_publish_coarse"
        ),
        CheckConstraint(
            "publish_coarse_area = 0 OR geo_fixture_site_id IS NOT NULL",
            name="ck_locations_publish_mapped",
        ),
        TABLE_OPTIONS,
    )

    organisation_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("organisations.id", name="fk_locations_org", ondelete="RESTRICT"),
    )
    label: Mapped[str] = mapped_column(String(120))
    address_private: Mapped[str] = mapped_column(String(255))
    latitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    longitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    geo_fixture_site_id: Mapped[str | None] = mapped_column(
        String(40, collation=EXACT_COLLATION),
        ForeignKey(
            "geo_fixture_sites.id", name="fk_locations_geo_site", ondelete="RESTRICT"
        ),
    )
    publish_coarse_area: Mapped[bool] = mapped_column(
        TINYINT(1), server_default=text("0")
    )

    organisation: Mapped[Organisation] = relationship(back_populates="locations")


class RefreshSession(UpdatedRecord, Base):
    __tablename__ = "refresh_sessions"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_refresh_sessions"),
        UniqueConstraint("token_digest", name="uq_refresh_sessions_token_digest"),
        UniqueConstraint("rotated_from", name="uq_refresh_sessions_rotated_from"),
        Index("ix_refresh_sessions_user_expires_at", "user_id", "expires_at"),
        TABLE_OPTIONS,
    )

    user_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", name="fk_refresh_sessions_user", ondelete="RESTRICT"),
    )
    token_digest: Mapped[bytes] = mapped_column(BINARY(32))
    expires_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    revoked_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    rotated_from: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey(
            "refresh_sessions.id",
            name="fk_refresh_sessions_rotated_from",
            ondelete="RESTRICT",
        ),
    )

    user: Mapped[User] = relationship(back_populates="refresh_sessions")
    predecessor: Mapped[RefreshSession | None] = relationship(
        remote_side="RefreshSession.id"
    )


class AuditLog(IdentityRecord, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_audit_logs"),
        Index("ix_audit_logs_actor_user_id", "actor_user_id"),
        TABLE_OPTIONS,
    )

    actor_user_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", name="fk_audit_logs_actor", ondelete="RESTRICT"),
    )
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(CHAR(36))
    sanitized_metadata: Mapped[dict[str, Any]] = mapped_column(JSON(none_as_null=True))

    actor: Mapped[User | None] = relationship()
