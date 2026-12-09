from datetime import datetime
from typing import Any, Dict, Optional, List

from pydantic import BaseModel, Field


# ── Models ────────────────────────────────────────────────────

class ModelCreate(BaseModel):
    name: str
    description: Optional[str] = None


class ModelResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Model Versions ────────────────────────────────────────────

class ModelVersionCreate(BaseModel):
    model_id: int
    version: str
    is_active: bool = True


class ModelVersionResponse(BaseModel):
    id: int
    model_id: int
    version: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Metrics ───────────────────────────────────────────────────

class MetricCreate(BaseModel):
    model_version_id: int
    accuracy: Optional[float] = Field(None, ge=0.0, le=1.0)
    latency_ms: Optional[float] = Field(None, ge=0.0)
    business_errors: Optional[int] = Field(None, ge=0)
    request_count: Optional[int] = Field(None, ge=0)


class MetricResponse(BaseModel):
    id: int
    model_version_id: int
    accuracy: Optional[float]
    latency_ms: Optional[float]
    business_errors: Optional[int]
    request_count: Optional[int]
    status: str
    recorded_at: datetime
    alerts_generated: List[str] = Field(default_factory=list)

    # Nouveau : résultats des appels vers Root Cause Agent
    root_cause_triggers: List[Dict[str, Any]] = Field(default_factory=list)

    model_config = {"from_attributes": True}


# ── Alerts ────────────────────────────────────────────────────

class AlertResponse(BaseModel):
    id: int
    model_version_id: int
    metric_id: Optional[int]
    alert_type: str
    severity: str
    message: Optional[str]
    resolved: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Status ────────────────────────────────────────────────────

class ModelStatusResponse(BaseModel):
    model_id: int
    model_name: str
    active_version: Optional[str]
    latest_status: Optional[str]
    latest_accuracy: Optional[float]
    latest_latency_ms: Optional[float]
    latest_business_errors: Optional[int]
    open_alerts_count: int
    last_recorded_at: Optional[datetime]