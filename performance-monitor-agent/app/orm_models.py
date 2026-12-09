from datetime import datetime
from typing import Optional, List
from sqlalchemy import String, Float, Boolean, Text, ForeignKey, DateTime, Integer
from sqlalchemy.orm import relationship, Mapped, mapped_column
from session import Base, DB_SCHEMA


class Model(Base):
    __tablename__  = "models"
    __table_args__ = {"schema": DB_SCHEMA}  # ← schéma explicite

    id:          Mapped[int]           = mapped_column(Integer, primary_key=True, index=True)
    name:        Mapped[str]           = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at:  Mapped[datetime]      = mapped_column(DateTime, default=datetime.utcnow)

    versions: Mapped[List["ModelVersion"]] = relationship(
        "ModelVersion", back_populates="model", cascade="all, delete"
    )


class ModelVersion(Base):
    __tablename__  = "model_versions"
    __table_args__ = {"schema": DB_SCHEMA}

    id:         Mapped[int]      = mapped_column(Integer, primary_key=True, index=True)
    model_id:   Mapped[int]      = mapped_column(Integer, ForeignKey(f"{DB_SCHEMA}.models.id"), nullable=False)
    version:    Mapped[str]      = mapped_column(String(50), nullable=False)
    is_active:  Mapped[bool]     = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    model:   Mapped["Model"]        = relationship("Model", back_populates="versions")
    metrics: Mapped[List["Metric"]] = relationship("Metric", back_populates="model_version", cascade="all, delete")
    alerts:  Mapped[List["Alert"]]  = relationship("Alert",  back_populates="model_version", cascade="all, delete")


class Metric(Base):
    __tablename__  = "metrics"
    __table_args__ = {"schema": DB_SCHEMA}

    id:               Mapped[int]             = mapped_column(Integer, primary_key=True, index=True)
    model_version_id: Mapped[int]             = mapped_column(Integer, ForeignKey(f"{DB_SCHEMA}.model_versions.id"), nullable=False)
    accuracy:         Mapped[Optional[float]] = mapped_column(Float,   nullable=True)
    latency_ms:       Mapped[Optional[float]] = mapped_column(Float,   nullable=True)
    business_errors:  Mapped[Optional[int]]   = mapped_column(Integer, nullable=True)
    request_count:    Mapped[Optional[int]]   = mapped_column(Integer, nullable=True)
    status:           Mapped[str]             = mapped_column(String(20), nullable=False, default="HEALTHY")
    recorded_at:      Mapped[datetime]        = mapped_column(DateTime, default=datetime.utcnow)

    model_version: Mapped["ModelVersion"] = relationship("ModelVersion", back_populates="metrics")
    alerts:        Mapped[List["Alert"]]  = relationship("Alert", back_populates="metric")


class Alert(Base):
    __tablename__  = "alerts"
    __table_args__ = {"schema": DB_SCHEMA}

    id:               Mapped[int]             = mapped_column(Integer, primary_key=True, index=True)
    model_version_id: Mapped[int]             = mapped_column(Integer, ForeignKey(f"{DB_SCHEMA}.model_versions.id"), nullable=False)
    metric_id:        Mapped[Optional[int]]   = mapped_column(Integer, ForeignKey(f"{DB_SCHEMA}.metrics.id"), nullable=True)
    alert_type:       Mapped[str]             = mapped_column(String(50), nullable=False)
    severity:         Mapped[str]             = mapped_column(String(20), nullable=False)
    message:          Mapped[Optional[str]]   = mapped_column(Text, nullable=True)
    resolved:         Mapped[bool]            = mapped_column(Boolean, default=False)
    created_at:       Mapped[datetime]        = mapped_column(DateTime, default=datetime.utcnow)

    model_version: Mapped["ModelVersion"]    = relationship("ModelVersion", back_populates="alerts")
    metric:        Mapped[Optional["Metric"]] = relationship("Metric", back_populates="alerts")