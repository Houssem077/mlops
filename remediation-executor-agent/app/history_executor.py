"""Orchestration idempotente, avec journal obligatoire avant effet Docker."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import HTTPException

from app.config import settings
from app.executor_service import RemediationExecutorService
from app.health_probe import TargetHealthProbe
from app.remediation_history import (
    HistoryUnavailable, IdempotencyConflict, RemediationHistoryRepository,
)
from app.schemas import RemediationRequest, RemediationResponse

logger = logging.getLogger(__name__)


class HistoryAwareExecutor:
    def __init__(self, repository=None, executor=None, health_probe=None):
        self.repository = repository if repository is not None else RemediationHistoryRepository()
        self.executor = executor if executor is not None else RemediationExecutorService()
        self.health_probe = health_probe if health_probe is not None else TargetHealthProbe()

    def execute(self, request: RemediationRequest) -> RemediationResponse:
        if not settings.remediation_history_required:
            # Fail closed even if someone accidentally sets the flag false.
            raise HTTPException(status_code=503, detail="Remediation history is mandatory")
        try:
            reservation = self.repository.reserve(request)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except HistoryUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        if reservation.duplicate:
            now = datetime.now(timezone.utc)
            return RemediationResponse(
                status="SKIPPED",
                action=request.recommended_action.strip().upper(),
                executed=False,
                dry_run=reservation.original_mode == "DRY_RUN",
                incident_id=request.incident_id,
                service_name=request.service_name,
                command=None,
                message="Duplicate remediation request: no action executed again.",
                details={
                    "duplicate": True, "history_id": reservation.history_id,
                    "idempotency_key": reservation.key,
                    "original_status": reservation.original_status,
                    "original_mode": reservation.original_mode,
                    "original_executed": reservation.original_executed,
                },
                started_at=now, finished_at=now,
            )

        try:
            self.repository.mark_running(reservation.history_id)
        except HistoryUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        # The health target must be preconfigured before any ACTIVE restart.
        action = request.recommended_action.strip().upper()
        target = request.service_name.strip()
        health_before = None
        health_after = None
        verification_details = {
            "probe": "not_applicable" if action in ("ALERT_ADMIN", "CLEAN_DISK", "NO_ACTION") else "fixed_http_health_endpoint",
            "incident_resolved": "NOT_ASSESSED",
        }
        if action == "RESTART_SERVICE":
            health_before = self.health_probe.probe(target)

        if action == "RESTART_SERVICE" and settings.is_active_mode and not self.health_probe.configured(target):
            now = datetime.now(timezone.utc)
            response = RemediationResponse(
                status="REJECTED", action=action, executed=False, dry_run=False,
                incident_id=request.incident_id, service_name=target, command=None,
                message="No registered health probe for target: ACTIVE restart refused.",
                details={}, started_at=now, finished_at=now,
            )
        else:
            try:
                response = self.executor.execute(request)
            except Exception as exc:
                logger.exception("Executor internal failure, history_id=%s", reservation.history_id)
                now = datetime.now(timezone.utc)
                response = RemediationResponse(
                    status="FAILED", action=action,
                    executed=False, dry_run=not settings.is_active_mode,
                    incident_id=request.incident_id, service_name=target,
                    command=None,
                    message="Executor raised an exception; verify container state manually.",
                    details={"error": type(exc).__name__}, started_at=now, finished_at=now,
                )

        # Execution success != health success != incident resolution.
        verification = "NOT_APPLICABLE"
        if action in ("RESTART_POD", "SCALE_SERVICE", "SCALE_RESOURCES"):
            # The Kubernetes agent reports real Deployment/Pod readiness, not an HTTP probe.
            health_before = response.details.get("health_before")
            health_after = response.details.get("health_after")
            if health_after is not None:
                verification = health_after.get("status", "ERROR")
            elif response.executed:
                verification = "ERROR"  # Kubernetes action accepted but no verified outcome.
            else:
                verification = "NOT_APPLICABLE"
            verification_details["kubernetes"] = {
                key: response.details.get(key) for key in
                ("namespace", "deployment", "selected_pod", "selected_uid", "replacement_pod", "from_replicas", "to_replicas", "from_resources", "to_resources")
            }
        elif response.executed and action == "RESTART_SERVICE":
            health_after = self.health_probe.after_action(target)
            verification = health_after["status"]
        elif response.executed and action in ("ALERT_ADMIN", "CLEAN_DISK"):
            # An alert or file cleanup does not prove that the incident is resolved.
            verification = "NOT_APPLICABLE"
            if action == "CLEAN_DISK":
                verification_details["cleanup"] = {
                    name: response.details.get(name) for name in
                    ("deleted_count", "deleted_bytes", "free_delta_bytes")
                }
        elif response.executed:
            verification = "NOT_STARTED"

        try:
            self.repository.finish(reservation.history_id, response, verification,
                                   health_before=health_before, health_after=health_after,
                                   verification_details=verification_details)
        except HistoryUnavailable as exc:
            # Side effects might already have happened. Reservation stays in DB.
            # Subsequent retries are blocked by the unique idempotency key.
            logger.exception("Execution outcome might not be journaled, history_id=%s", reservation.history_id)
            raise HTTPException(status_code=503, detail="Execution result could not be persisted. Inspect history and service state; do not retry with a new attempt number automatically.") from exc
        response.details = {**response.details, "history_id": reservation.history_id, "idempotency_key": reservation.key, "duplicate": False, "verification_status": verification,
                              "health_before": health_before, "health_after": health_after,
                              "incident_resolution": "NOT_ASSESSED"}
        return response
