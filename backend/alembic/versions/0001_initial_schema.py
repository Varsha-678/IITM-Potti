"""Initial PostgreSQL schema for IIT Madras WhatsApp Portal.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "registrations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ldap_username", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("designation", sa.String(length=150), nullable=False),
        sa.Column("whatsapp_number", sa.String(length=20), nullable=False),
        sa.Column("registration_status", sa.String(length=32), nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_registrations_id", "registrations", ["id"], unique=False)
    op.create_index(
        "ix_registrations_ldap_username", "registrations", ["ldap_username"], unique=True
    )
    op.create_index("ix_registrations_email", "registrations", ["email"], unique=True)
    op.create_index(
        "ix_registrations_whatsapp_number",
        "registrations",
        ["whatsapp_number"],
        unique=True,
    )

    op.create_table(
        "otp_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("registration_id", sa.Integer(), nullable=True),
        sa.Column("ldap_username", sa.String(length=100), nullable=False),
        sa.Column("whatsapp_number", sa.String(length=20), nullable=False),
        sa.Column("otp_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_for_registration", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["registration_id"], ["registrations.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_otp_sessions_id", "otp_sessions", ["id"], unique=False)
    op.create_index(
        "ix_otp_sessions_registration_id",
        "otp_sessions",
        ["registration_id"],
        unique=False,
    )
    op.create_index(
        "ix_otp_sessions_ldap_username", "otp_sessions", ["ldap_username"], unique=False
    )
    op.create_index(
        "ix_otp_sessions_whatsapp_number",
        "otp_sessions",
        ["whatsapp_number"],
        unique=False,
    )
    op.create_index(
        "ix_otp_sessions_user_active",
        "otp_sessions",
        ["ldap_username", "whatsapp_number", "is_active"],
        unique=False,
    )

    op.create_table(
        "user_attempts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ldap_username", sa.String(length=100), nullable=False),
        sa.Column("whatsapp_number", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("designation", sa.String(length=150), nullable=True),
        sa.Column("otp_attempt_count", sa.Integer(), nullable=False),
        sa.Column("reset_attempt_count", sa.Integer(), nullable=False),
        sa.Column("is_blocked", sa.Boolean(), nullable=False),
        sa.Column("blocked_reason", sa.String(length=255), nullable=True),
        sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_attempts_id", "user_attempts", ["id"], unique=False)
    op.create_index(
        "ix_user_attempts_ldap_username", "user_attempts", ["ldap_username"], unique=False
    )
    op.create_index(
        "ix_user_attempts_whatsapp_number",
        "user_attempts",
        ["whatsapp_number"],
        unique=True,
    )

    op.create_table(
        "admins",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admins_id", "admins", ["id"], unique=False)
    op.create_index("ix_admins_username", "admins", ["username"], unique=True)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=True),
        sa.Column("admin_username", sa.String(length=100), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_user", sa.String(length=150), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["admin_id"], ["admins.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_id", "audit_logs", ["id"], unique=False)
    op.create_index("ix_audit_logs_admin_id", "audit_logs", ["admin_id"], unique=False)
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_admin_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("ix_admins_username", table_name="admins")
    op.drop_index("ix_admins_id", table_name="admins")
    op.drop_table("admins")

    op.drop_index("ix_user_attempts_whatsapp_number", table_name="user_attempts")
    op.drop_index("ix_user_attempts_ldap_username", table_name="user_attempts")
    op.drop_index("ix_user_attempts_id", table_name="user_attempts")
    op.drop_table("user_attempts")

    op.drop_index("ix_otp_sessions_user_active", table_name="otp_sessions")
    op.drop_index("ix_otp_sessions_whatsapp_number", table_name="otp_sessions")
    op.drop_index("ix_otp_sessions_ldap_username", table_name="otp_sessions")
    op.drop_index("ix_otp_sessions_registration_id", table_name="otp_sessions")
    op.drop_index("ix_otp_sessions_id", table_name="otp_sessions")
    op.drop_table("otp_sessions")

    op.drop_index("ix_registrations_whatsapp_number", table_name="registrations")
    op.drop_index("ix_registrations_email", table_name="registrations")
    op.drop_index("ix_registrations_ldap_username", table_name="registrations")
    op.drop_index("ix_registrations_id", table_name="registrations")
    op.drop_table("registrations")
