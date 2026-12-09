from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from session import get_db
from monitor_repository import MonitorRepository
from monitoring_service import analyze_metrics
from root_cause_client import trigger_root_cause_from_alert
from schemas import (
    ModelCreate,
    ModelResponse,
    ModelVersionCreate,
    ModelVersionResponse,
    MetricCreate,
    MetricResponse,
    AlertResponse,
    ModelStatusResponse,
)

router = APIRouter()
repo = MonitorRepository()


# ── Health ────────────────────────────────────────────────────

@router.get("/health")
def health():
    return {"status": "ok", "agent": "Performance Monitor Agent"}


# ── Thresholds ────────────────────────────────────────────────

@router.get("/thresholds")
def get_thresholds():
    from settings import THRESHOLDS

    return {
        "source": "YAML + ENV overrides",
        "accuracy": {
            "warning": THRESHOLDS.accuracy_warning,
            "critical": THRESHOLDS.accuracy_critical,
        },
        "latency_ms": {
            "warning": THRESHOLDS.latency_ms_warning,
            "critical": THRESHOLDS.latency_ms_critical,
        },
        "business_errors": {
            "warning": THRESHOLDS.business_errors_warning,
            "critical": THRESHOLDS.business_errors_critical,
        },
    }


# ── Models ────────────────────────────────────────────────────

@router.post("/models", response_model=ModelResponse, status_code=201)
def create_model(payload: ModelCreate, db: Session = Depends(get_db)):
    model = repo.create_model(db, payload.name, payload.description)
    return model


@router.get("/models", response_model=List[ModelResponse])
def list_models(db: Session = Depends(get_db)):
    return repo.get_all_models(db)


@router.get("/models/{model_id}/status", response_model=ModelStatusResponse)
def get_model_status(model_id: int, db: Session = Depends(get_db)):
    model = repo.get_model_by_id(db, model_id)

    if not model:
        raise HTTPException(status_code=404, detail="Model not found")

    active_version = repo.get_active_version(db, model_id)
    latest_metric = None
    open_alerts = 0

    if active_version is not None:
        latest_metric = repo.get_latest_metric(db, active_version.id)
        open_alerts = repo.count_open_alerts(db, active_version.id)

    return ModelStatusResponse(
        model_id=model.id,
        model_name=model.name,
        active_version=active_version.version if active_version is not None else None,
        latest_status=latest_metric.status if latest_metric is not None else None,
        latest_accuracy=latest_metric.accuracy if latest_metric is not None else None,
        latest_latency_ms=latest_metric.latency_ms if latest_metric is not None else None,
        latest_business_errors=latest_metric.business_errors if latest_metric is not None else None,
        open_alerts_count=open_alerts,
        last_recorded_at=latest_metric.recorded_at if latest_metric is not None else None,
    )


# ── Model Versions ────────────────────────────────────────────

@router.post("/model-versions", response_model=ModelVersionResponse, status_code=201)
def create_version(payload: ModelVersionCreate, db: Session = Depends(get_db)):
    model = repo.get_model_by_id(db, payload.model_id)

    if not model:
        raise HTTPException(status_code=404, detail="Model not found")

    version = repo.create_version(
        db,
        model_id=payload.model_id,
        version=payload.version,
        is_active=payload.is_active,
    )

    return version


# ── Metrics ───────────────────────────────────────────────────

@router.post("/metrics", response_model=MetricResponse, status_code=201)
def receive_metrics(payload: MetricCreate, db: Session = Depends(get_db)):
    version = repo.get_version_by_id(db, payload.model_version_id)

    if not version:
        raise HTTPException(status_code=404, detail="Model version not found")

    global_status, alerts_to_create = analyze_metrics(
        payload.accuracy,
        payload.latency_ms,
        payload.business_errors,
    )

    metric = repo.save_metric(
        db,
        {
            "model_version_id": payload.model_version_id,
            "accuracy": payload.accuracy,
            "latency_ms": payload.latency_ms,
            "business_errors": payload.business_errors,
            "request_count": payload.request_count,
            "status": global_status,
        },
    )

    generated_messages: List[str] = []
    root_cause_triggers = []

    for alert_data in alerts_to_create:
        alert = repo.save_alert(
            db,
            {
                "model_version_id": payload.model_version_id,
                "metric_id": metric.id,
                **alert_data,
            },
        )

        generated_messages.append(
            f"[{alert_data['severity']}] {alert_data['alert_type']}: {alert_data['message']}"
        )

        root_cause_result = trigger_root_cause_from_alert(
            alert=alert,
            metric=metric,
            model_version=version,
        )

        root_cause_triggers.append(root_cause_result)

    return MetricResponse(
        id=metric.id,
        model_version_id=metric.model_version_id,
        accuracy=metric.accuracy,
        latency_ms=metric.latency_ms,
        business_errors=metric.business_errors,
        request_count=metric.request_count,
        status=metric.status,
        recorded_at=metric.recorded_at,
        alerts_generated=generated_messages,
        root_cause_triggers=root_cause_triggers,
    )


# ── Alerts ────────────────────────────────────────────────────

@router.get("/alerts", response_model=List[AlertResponse])
def list_alerts(
    resolved: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    return repo.get_all_alerts(db, resolved=resolved)


@router.patch("/alerts/{alert_id}/resolve", response_model=AlertResponse)
def resolve_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = repo.resolve_alert(db, alert_id)

    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    return alert