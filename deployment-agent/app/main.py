import logging
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException

try:
    from dotenv import load_dotenv

    load_dotenv(encoding="utf-8")
except ImportError:
    pass

from app.artifact_manager import ArtifactManager
from app.config import AgentConfig
from app.database import DeploymentRepository
from app.deployment_service import DeploymentService
from app.root_cause_client import RootCauseClient
from app.schemas import (
    DeploymentHistoryRecord,
    DeploymentRequest,
    DeploymentResponse,
    ModelRegistryRecord,
    RollbackRequest,
)


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

config = AgentConfig.from_env()

repository = DeploymentRepository(config)
artifact_manager = ArtifactManager(config)
root_cause_client = RootCauseClient(config)

deployment_service = DeploymentService(
    repository=repository,
    artifact_manager=artifact_manager,
    root_cause_client=root_cause_client,
)

app = FastAPI(
    title="Deployment Agent",
    description="Agent responsible for deploying active ML models into the Root Cause Agent.",
    version="1.0.0",
)


@app.get("/health")
def health() -> Dict[str, Any]:
    root_cause_health = root_cause_client.health()

    return {
        "status": "ok",
        "agent": "deployment-agent",
        "model_registry_table": {
            "schema": config.model_registry_schema,
            "table": config.model_registry_table,
        },
        "deployment_history_table": {
            "schema": config.deployment_schema,
            "table": config.deployment_history_table,
        },
        "deployment_manifest_path": config.deployment_manifest_path,
        "root_cause_base_url": config.root_cause_base_url,
        "root_cause_health": {
            "success": root_cause_health.success,
            "status_code": root_cause_health.status_code,
            "response": root_cause_health.response,
            "error": root_cause_health.error,
        },
    }


@app.get("/deployment/active", response_model=Optional[ModelRegistryRecord])
def get_active_model() -> Optional[ModelRegistryRecord]:
    return deployment_service.get_active_model()


@app.post("/deployment/deploy", response_model=DeploymentResponse)
def deploy_model(request: DeploymentRequest) -> DeploymentResponse:
    try:
        return deployment_service.deploy(request)

    except Exception as exc:
        logger.exception("Deployment failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc


@app.post("/deployment/rollback", response_model=DeploymentResponse)
def rollback_model(request: RollbackRequest) -> DeploymentResponse:
    try:
        return deployment_service.rollback(request)

    except Exception as exc:
        logger.exception("Rollback failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc


@app.get("/deployment/history", response_model=List[DeploymentHistoryRecord])
def get_deployment_history(
    limit: Optional[int] = None,
) -> List[DeploymentHistoryRecord]:
    rows = repository.fetch_deployment_history(limit=limit)

    return [
        DeploymentHistoryRecord(**row)
        for row in rows
    ]