from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class RemediationRequest(BaseModel):
    incident_id: Optional[str] = None
    source: Optional[str] = None
    worker_id: Optional[str] = None
    service_name: str

    recommended_action: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    decision_status: str

    model_version: Optional[str] = None
    model_name: Optional[str] = None

    # Stable across retries. Increment attempt_number ONLY for an explicit new attempt.
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=160)
    attempt_number: int = Field(default=1, ge=1)
    ml_service_type: Optional[str] = None
    target_kind: str = Field(default="DOCKER_CONTAINER", pattern=r"^(DOCKER_CONTAINER|K8S_POD|K8S_DEPLOYMENT|HOST|UNKNOWN)$")


class RemediationResponse(BaseModel):
    status: str
    action: str
    executed: bool
    dry_run: bool

    incident_id: Optional[str] = None
    service_name: Optional[str] = None

    command: Optional[str] = None
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    
    started_at: datetime
    finished_at: datetime
