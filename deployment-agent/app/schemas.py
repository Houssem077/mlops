from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


DeploymentAction = Literal["DEPLOY", "ROLLBACK"]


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
    deployment_manifest: Dict[str, Any] = Field(default_factory=dict)

    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None

    promoted_at: Optional[datetime] = None
    promotion_notes: Optional[str] = None

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ArtifactValidation(BaseModel):
    valid: bool
    missing_keys: List[str] = Field(default_factory=list)
    missing_paths: List[str] = Field(default_factory=list)
    resolved_paths: Dict[str, str] = Field(default_factory=dict)


class RootCauseCallResult(BaseModel):
    success: bool
    status_code: Optional[int] = None
    response: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


class DeploymentRequest(BaseModel):
    model_version: Optional[str] = None
    deployed_by: Optional[str] = None
    notes: Optional[str] = None

    force: bool = False
    verify_after_reload: bool = True


class RollbackRequest(BaseModel):
    model_version: Optional[str] = None
    deployed_by: Optional[str] = None
    notes: Optional[str] = None

    force: bool = False
    verify_after_reload: bool = True


class DeploymentHistoryRecord(BaseModel):
    id: int

    model_version: str
    model_name: Optional[str] = None
    registry_id: Optional[int] = None

    deployment_status: str
    deployment_action: str

    root_cause_reload_success: bool
    root_cause_health_success: bool

    root_cause_reported_version: Optional[str] = None
    root_cause_reported_model_name: Optional[str] = None

    manifest_path: Optional[str] = None
    error_message: Optional[str] = None

    artifacts: Dict[str, Any] = Field(default_factory=dict)
    reload_response: Dict[str, Any] = Field(default_factory=dict)
    health_response: Dict[str, Any] = Field(default_factory=dict)

    deployed_by: Optional[str] = None
    notes: Optional[str] = None

    created_at: Optional[datetime] = None


class DeploymentResponse(BaseModel):
    status: str
    message: str

    action: DeploymentAction

    model_version: Optional[str] = None
    model_name: Optional[str] = None

    registry_record: Optional[ModelRegistryRecord] = None

    artifact_validation: Optional[ArtifactValidation] = None

    manifest_written: Dict[str, Any] = Field(default_factory=dict)

    root_cause_reload: RootCauseCallResult
    root_cause_health: RootCauseCallResult

    deployment_log: Dict[str, Any] = Field(default_factory=dict)