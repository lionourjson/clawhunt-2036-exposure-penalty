"""Add daily recommendation exposure buckets.

Revision ID: 0002_exposure
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_exposure"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "match_exposure_buckets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.String(length=64), nullable=False),
        sa.Column("recommendation_id", sa.String(length=128), nullable=False),
        sa.Column("bucket_date", sa.Date(), nullable=False),
        sa.Column("exposure_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.CheckConstraint("exposure_count > 0", name="ck_exposure_count_positive"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "site_id", "company_id", "recommendation_id", name="uq_exposure_org_site_company_recommendation"),
    )
    op.create_index("ix_match_exposure_company_id", "match_exposure_buckets", ["company_id"])
    op.create_index("ix_match_exposure_bucket_date", "match_exposure_buckets", ["bucket_date"])
    op.create_index("ix_match_exposure_tenant_window", "match_exposure_buckets", ["org_id", "site_id", "company_id", "bucket_date"])


def downgrade() -> None:
    op.drop_index("ix_match_exposure_tenant_window", table_name="match_exposure_buckets")
    op.drop_index("ix_match_exposure_bucket_date", table_name="match_exposure_buckets")
    op.drop_index("ix_match_exposure_company_id", table_name="match_exposure_buckets")
    op.drop_table("match_exposure_buckets")
