"""QuotationCounter ORM model for transaction-safe quotation numbering."""

from sqlalchemy import CheckConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class QuotationCounter(Base):
    """Stores the last issued sequence number per prefix/year."""

    __tablename__ = "quotation_counters"
    __table_args__ = (
        CheckConstraint("last_number >= 0", name="ck_quotation_counters_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    counter_key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
