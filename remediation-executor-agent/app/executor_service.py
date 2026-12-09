from datetime import datetime
from typing import Any, Dict

import docker

from app.admin_notifier import AdminWebhookNotifier
from app.clean_disk import CleanDiskService
from app.k8s_restart_pod import K8sPodRestarter
from app.k8s_scale_service import K8sServiceScaler
from app.k8s_scale_resources import K8sResourceScaler
from app.config import settings
from app.schemas import RemediationRequest, RemediationResponse


class RemediationExecutorService:
    def __init__(self, notifier=None, cleaner=None, pod_restarter=None, service_scaler=None, resource_scaler=None):
        self.notifier = notifier if notifier is not None else AdminWebhookNotifier()
        self.cleaner = cleaner if cleaner is not None else CleanDiskService()
        self.pod_restarter = pod_restarter if pod_restarter is not None else K8sPodRestarter()
        self.service_scaler = service_scaler if service_scaler is not None else K8sServiceScaler()
        self.resource_scaler = resource_scaler if resource_scaler is not None else K8sResourceScaler()

    def execute(self, request: RemediationRequest) -> RemediationResponse:
        started_at = datetime.utcnow()

        action = request.recommended_action.strip().upper()
        service_name = request.service_name.strip()

        validation_error = self._validate_request(
            action=action,
            service_name=service_name,
            confidence=request.confidence,
            decision_status=request.decision_status,
            target_kind=request.target_kind,
        )

        if validation_error:
            return self._response(
                status="REJECTED",
                action=action,
                executed=False,
                dry_run=not settings.is_active_mode,
                incident_id=request.incident_id,
                service_name=service_name,
                command=None,
                message=validation_error,
                details={},
                started_at=started_at,
            )

        if action == "NO_ACTION":
            return self._response(
                status="SKIPPED",
                action=action,
                executed=False,
                dry_run=not settings.is_active_mode,
                incident_id=request.incident_id,
                service_name=service_name,
                command=None,
                message="No remediation action required.",
                details={},
                started_at=started_at,
            )

        if action == "ALERT_ADMIN":
            return self._alert_admin(request, started_at)

        if action == "RESTART_SERVICE":
            return self._restart_docker_container(request, started_at)

        if action == "RESTART_POD":
            result = self.pod_restarter.run(service_name, active=settings.is_active_mode)
            return self._response(
                status=result.status, action=action, executed=result.executed,
                dry_run=not settings.is_active_mode,
                incident_id=request.incident_id, service_name=service_name,
                command=None, message=result.message, details=result.details,
                started_at=started_at,
            )

        if action == "SCALE_SERVICE":
            result = self.service_scaler.run(service_name, active=settings.is_active_mode)
            return self._response(
                status=result.status, action=action, executed=result.executed,
                dry_run=not settings.is_active_mode,
                incident_id=request.incident_id, service_name=service_name,
                command=None, message=result.message, details=result.details,
                started_at=started_at,
            )

        if action == "SCALE_RESOURCES":
            result = self.resource_scaler.run(service_name, active=settings.is_active_mode)
            return self._response(
                status=result.status, action=action, executed=result.executed,
                dry_run=not settings.is_active_mode,
                incident_id=request.incident_id, service_name=service_name,
                command=None, message=result.message, details=result.details,
                started_at=started_at,
            )

        if action == "CLEAN_DISK":
            result = self.cleaner.run(service_name, active=settings.is_active_mode)
            return self._response(
                status=result.status,
                action=action,
                executed=result.executed,
                dry_run=not settings.is_active_mode,
                incident_id=request.incident_id,
                service_name=service_name,
                command=None,
                message=result.message,
                details=result.details,
                started_at=started_at,
            )

        return self._response(
            status="NOT_IMPLEMENTED",
            action=action,
            executed=False,
            dry_run=not settings.is_active_mode,
            incident_id=request.incident_id,
            service_name=service_name,
            command=None,
            message=f"Action {action} is allowed but not implemented yet.",
            details={},
            started_at=started_at,
        )

    def _validate_request(
        self,
        action: str,
        service_name: str,
        confidence: float,
        decision_status: str,
        target_kind: str,
    ) -> str | None:
        if action not in settings.allowed_action_set:
            return f"Action {action} is not allowed."

        if action in ("RESTART_SERVICE", "RESTART_POD", "ALERT_ADMIN", "CLEAN_DISK", "SCALE_SERVICE", "SCALE_RESOURCES") and service_name not in settings.allowed_service_set:
            return f"Service {service_name} is not allowed for {action}."

        if action in ("SCALE_SERVICE", "SCALE_RESOURCES") and target_kind != "K8S_DEPLOYMENT":
            return f"{action} requires target_kind=K8S_DEPLOYMENT."

        if action == "RESTART_POD" and target_kind != "K8S_DEPLOYMENT":
            return "RESTART_POD requires target_kind=K8S_DEPLOYMENT (the agent selects one Pod)."

        # Explicit host-scope required: never treat a Docker/K8s target as a disk.
        if action == "CLEAN_DISK" and target_kind != "HOST":
            return "CLEAN_DISK requires target_kind=HOST with a configured private cleanup volume."

        # An explicit ALERT_ADMIN request is permitted for LOW_CONFIDENCE and
        # AMBIGUOUS decisions. It never changes the target service.
        if action == "ALERT_ADMIN":
            if decision_status.strip().upper() not in {"CONFIDENT", "LOW_CONFIDENCE", "AMBIGUOUS"}:
                return "Unsupported decision status for ALERT_ADMIN."
            return None

        if confidence < settings.min_confidence:
            return f"Confidence {confidence} is below minimum {settings.min_confidence}."

        if decision_status.strip().upper() != "CONFIDENT":
            return f"Decision status must be CONFIDENT, found {decision_status}."

        return None

    def _alert_admin(self, request: RemediationRequest, started_at: datetime) -> RemediationResponse:
        action = "ALERT_ADMIN"
        target = request.service_name.strip()
        configuration_error = self.notifier.configuration_error()
        if configuration_error:
            return self._response(
                status="REJECTED", action=action, executed=False,
                dry_run=not settings.is_active_mode, incident_id=request.incident_id,
                service_name=target, command=None,
                message="Admin notification destination is not safely configured.",
                details={"notification_status": "CONFIG_ERROR", "notification_reason": configuration_error},
                started_at=started_at,
            )
        if not settings.is_active_mode:
            return self._response(
                status="DRY_RUN", action=action, executed=False, dry_run=True,
                incident_id=request.incident_id, service_name=target,
                command=None, message="Dry run: would send an administrator alert.",
                details={"notification_status": "DRY_RUN", "transport": "http_webhook"},
                started_at=started_at,
            )
        result = self.notifier.notify(request)
        delivered = result.status == "DELIVERED"
        return self._response(
            status="SUCCESS" if delivered else "FAILED",
            action=action, executed=delivered, dry_run=False,
            incident_id=request.incident_id, service_name=target,
            command=None,
            message="Administrator alert accepted by webhook." if delivered else "Administrator alert delivery failed or is uncertain.",
            details=result.details(), started_at=started_at,
        )

    def _restart_docker_container(
        self,
        request: RemediationRequest,
        started_at: datetime,
    ) -> RemediationResponse:
        service_name = request.service_name.strip()
        command_display = f"docker restart {service_name}"

        if not settings.is_active_mode:
            return self._response(
                status="DRY_RUN",
                action="RESTART_SERVICE",
                executed=False,
                dry_run=True,
                incident_id=request.incident_id,
                service_name=service_name,
                command=command_display,
                message=f"Dry run: would restart Docker container {service_name}.",
                details={},
                started_at=started_at,
            )

        try:
            client = docker.from_env()
            container = client.containers.get(service_name)
            container.restart(timeout=settings.docker_timeout_seconds)
            container.reload()

            return self._response(
                status="SUCCESS",
                action="RESTART_SERVICE",
                executed=True,
                dry_run=False,
                incident_id=request.incident_id,
                service_name=service_name,
                command=command_display,
                message=f"Docker container {service_name} restarted successfully.",
                details={
                    "container_id": container.id,
                    "container_status": container.status,
                },
                started_at=started_at,
            )

        except Exception as exc:
            return self._response(
                status="FAILED",
                action="RESTART_SERVICE",
                executed=False,
                dry_run=False,
                incident_id=request.incident_id,
                service_name=service_name,
                command=command_display,
                message=f"Failed to restart Docker container {service_name}.",
                details={
                    "error": repr(exc),
                },
                started_at=started_at,
            )

    @staticmethod
    def _response(
        status: str,
        action: str,
        executed: bool,
        dry_run: bool,
        incident_id: str | None,
        service_name: str | None,
        command: str | None,
        message: str,
        details: Dict[str, Any],
        started_at: datetime,
    ) -> RemediationResponse:
        return RemediationResponse(
            status=status,
            action=action,
            executed=executed,
            dry_run=dry_run,
            incident_id=incident_id,
            service_name=service_name,
            command=command,
            message=message,
            details=details,
            started_at=started_at,
            finished_at=datetime.utcnow(),
        )
