from datetime import datetime, timezone
from sqlalchemy import Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base

class ErrorSignature(Base):
    __tablename__ = "error_signatures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    error_type: Mapped[str] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1)

    analyses: Mapped[list["LogAnalysis"]] = relationship(back_populates="signature")


class LogAnalysis(Base):
    __tablename__ = "log_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signature_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("error_signatures.id"), nullable=True
    )
    raw_log: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    verdict: Mapped[str] = mapped_column(String(20), nullable=False)  # KNOWN_ERROR | NEW_ERROR
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    signature: Mapped["ErrorSignature | None"] = relationship(back_populates="analyses")