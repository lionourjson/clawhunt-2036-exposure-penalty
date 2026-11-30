"""Daily idempotent recommendation exposure events."""
from datetime import date
from uuid import UUID

from sqlalchemy import Date, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuditMixin, Base, new_uuid


class ExposureBucket(AuditMixin, Base):
    __tablename__ = "match_exposure_buckets"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "site_id", "company_id", "recommendation_id",
            name="uq_exposure_org_site_company_recommendation",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recommendation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    bucket_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    exposure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


__all__ = ["ExposureBucket"]
