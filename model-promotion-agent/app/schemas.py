from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ModelRegistryRecord(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: int

    model_version: str
    model_name: str

    strategy: Optional[str] = None
    status: Optional[str] = None

    accuracy: Optional[float] = None
    macro_f1: Optional[float] = None
    weighted_f1: Optional[float] = None

    dataset_rows: Optional[int] = None

    artifacts: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None

    rejected_by: Optional[str] = None
    rejected_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None

    promoted_at: Optional[datetime] = None
    promotion_notes: Optional[str] = None

    deployment_manifest: Dict[str, Any] = Field(default_factory=dict)

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ArtifactValidation(BaseModel):
    valid: bool
    missing_keys: List[str]
    missing_paths: List[str]
    resolved_paths: Dict[str, str]


class PromotionEvaluationRequest(BaseModel):
    model_version: str
    baseline_model_version: Optional[str] = None
    force: bool = False


class PromotionRequest(BaseModel):
    model_version: str
    baseline_model_version: Optional[str] = None

    approved_by: Optional[str] = None
    notes: Optional[str] = None

    activate: bool = True
    force: bool = False


class RejectionRequest(BaseModel):
    model_version: str
    rejected_by: Optional[str] = None
    reason: str = Field(..., min_length=3)


class PromotionEvaluation(BaseModel):
    approved: bool
    force_used: bool

    candidate: ModelRegistryRecord
    baseline: Optional[ModelRegistryRecord]

    artifact_validation: ArtifactValidation

    metrics_delta: Dict[str, Optional[float]]
    reasons: List[str]
    warnings: List[str]


class PromotionActionResponse(BaseModel):
    status: str
    message: str

    evaluation: Optional[PromotionEvaluation] = None

    registry_update: Dict[str, Any] = Field(default_factory=dict)
    deployment_manifest: Dict[str, Any] = Field(default_factory=dict)
    deployment_trigger_result: Optional[Dict[str, Any]] = None