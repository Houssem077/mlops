from typing import Any, Dict

from fastapi import FastAPI, HTTPException

from app.config import settings
from app.history_executor import HistoryAwareExecutor
from app.health_probe import TargetHealthProbe
from app.schemas import RemediationRequest, RemediationResponse


executor_service = HistoryAwareExecutor()

app = FastAPI(
    title=settings.app_name,
    description="Executes safe remediation actions on the local worker VM.",
    version="1.0.0",
)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "agent": settings.app_name,
        "execution_mode": settings.execution_mode,
        "allowed_actions": sorted(settings.allowed_action_set),
        "allowed_services": sorted(settings.allowed_service_set),
        "min_confidence": settings.min_confidence,
        "history_required": settings.remediation_history_required,
        "database_configured": bool(settings.postgres_password),
    }


@app.post("/remediate", response_model=RemediationResponse)
def remediate(request: RemediationRequest) -> RemediationResponse:
    return executor_service.execute(request)


@app.get("/target-health/{service_name}")
def target_health(service_name: str) -> Dict[str, Any]:
    """Read-only probe against an administrator-configured health URL only."""
    if service_name not in settings.allowed_service_set:
        raise HTTPException(status_code=404, detail="Service not allowlisted")
    probe = TargetHealthProbe()
    if not probe.configured(service_name):
        raise HTTPException(status_code=404, detail="No configured probe for service")
    return {"service_name": service_name, **probe.probe(service_name)}
