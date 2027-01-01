"""Add tenant-owned API keys and request logs.

Revision ID: b06e41d5f920
Revises: 851dde68b885
"""
from alembic import op
import sqlalchemy as sa

revision = "b06e41d5f920"
down_revision = "851dde68b885"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("rpm", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rpm BETWEEN 1 AND 120", name="ck_tenant_rpm"),
    )
    op.create_table(
        "tenant_api_keys",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("id", "tenant_id", name="uq_tenant_key_owner"),
    )
    op.create_index("ix_tenant_keys_owner", "tenant_api_keys", ["tenant_id", "created_at"])
    op.create_table(
        "tenant_request_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("key_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("requested_provider", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(32), nullable=True),
        sa.Column("model", sa.String(200), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("gateway_latency_ms", sa.Float(), nullable=False),
        sa.Column("cache_hit", sa.Boolean(), nullable=False),
        sa.Column("fallback_used", sa.Boolean(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost", sa.Numeric(18, 10), nullable=True),
        sa.Column("error_type", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(["key_id", "tenant_id"], ["tenant_api_keys.id", "tenant_api_keys.tenant_id"], name="fk_tenant_log_owner"),
    )
    op.create_index("ix_tenant_logs_owner_time", "tenant_request_logs", ["tenant_id", "created_at"])


def downgrade():
    op.drop_table("tenant_request_logs")
    op.drop_table("tenant_api_keys")
    op.drop_table("tenants")
