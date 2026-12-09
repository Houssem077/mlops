from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


class IncidentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id: Optional[str] = None

    source: str
    worker_id: Optional[str] = None
    service_name: str
    # Docker/K3s resource to remediate (different from ML service category API/WEB/DB...)
    target_service_name: Optional[str] = None
    # Infrastructure target. Never inferred from ML category service_name.
    target_kind: Optional[str] = None
    anomaly_type: str
    severity: str
    error_code: str = Field(..., min_length=1)

    cpu_usage_percent: float = Field(..., ge=0.0, le=100.0)
    memory_usage_percent: float = Field(..., ge=0.0, le=100.0)
    disk_usage_percent: float = Field(..., ge=0.0, le=100.0)

    network_in_kb: float = Field(..., ge=0.0)
    network_out_kb: float = Field(..., ge=0.0)

    anomaly_duration_sec: int = Field(..., ge=0)


class PredictionOutput(BaseModel):
    recommended_action: str
    confidence: float
    decision_status: str

    second_action: Optional[str] = None
    second_probability: Optional[float] = None
    margin: float

    probabilities: Dict[str, float]

    model_version: str
    model_name: str

    explanation: str

    database_update: Dict[str, Any]
    history_insert: Dict[str, Any]

    remediation_result: Optional[Dict[str, Any]] = None
    learning_strategy_result: Optional[Dict[str, Any]] = None
