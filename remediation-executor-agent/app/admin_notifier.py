"""ADMIN alert transport. No caller-controlled URL, no retry after ambiguous delivery.

The receiver must deduplicate X-Idempotency-Key if delivery may be retried manually.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from app.config import settings
from app.remediation_history import idempotency_key
from app.schemas import RemediationRequest


@dataclass(frozen=True)
class NotificationResult:
    status: str  # DELIVERED, FAILED, CONFIG_ERROR
    reason: str
    http_status: int | None = None

    def details(self) -> dict:
        return {
            "notification_status": self.status,
            "notification_reason": self.reason,
            "http_status": self.http_status,
            "transport": "http_webhook",
        }


class AdminWebhookNotifier:
    def __init__(self, sender=None):
        self.sender = sender or httpx.post

    def configuration_error(self) -> str | None:
        url = settings.alert_webhook_url.strip()
        if not url:
            return "WEBHOOK_NOT_CONFIGURED"
        try:
            parsed = urlsplit(url)
            # Disallow URL credentials, query tokens, fragments, and non-http(s) transports.
            if parsed.username or parsed.password or parsed.query or parsed.fragment:
                return "WEBHOOK_URL_INVALID"
            if not parsed.hostname or parsed.scheme not in ("http", "https"):
                return "WEBHOOK_URL_INVALID"
            if parsed.scheme == "http" and not settings.alert_allow_http_for_lab:
                return "HTTPS_REQUIRED"
        except ValueError:
            return "WEBHOOK_URL_INVALID"
        return None

    def notify(self, request: RemediationRequest) -> NotificationResult:
        error = self.configuration_error()
        if error:
            return NotificationResult("CONFIG_ERROR", error)

        # Deliberately small, structured payload. Avoid raw log contents, passwords and tokens.
        payload = {
            "text": (f"AIOps alert: {request.service_name[:180]} / "
                     f"incident {str(request.incident_id)[:100]} / "
                     f"decision {request.decision_status[:50]}"),
            "event": {
                "type": "AIOPS_ADMIN_ALERT",
                "incident_id": request.incident_id,
                "service_name": request.service_name,
                "worker_id": request.worker_id,
                "source": request.source,
                "recommended_action": "ALERT_ADMIN",
                "confidence": request.confidence,
                "decision_status": request.decision_status,
                "model_name": request.model_name,
                "model_version": request.model_version,
                "emitted_at": datetime.now(timezone.utc).isoformat(),
            },
        }
        headers = {
            "Content-Type": "application/json",
            "X-Idempotency-Key": idempotency_key(request),
        }
        if settings.alert_webhook_token:
            headers["Authorization"] = f"Bearer {settings.alert_webhook_token}"
        try:
            response = self.sender(
                settings.alert_webhook_url,
                json=payload,
                headers=headers,
                timeout=settings.alert_webhook_timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            )
            if 200 <= response.status_code < 300:
                return NotificationResult("DELIVERED", "WEBHOOK_ACCEPTED", response.status_code)
            # No response body included: could contain credentials or arbitrary text.
            return NotificationResult("FAILED", "WEBHOOK_HTTP_ERROR", response.status_code)
        except (httpx.TimeoutException, httpx.RequestError, TimeoutError, OSError):
            # Outcome might be unknown (receiver accepted before response was lost).
            # Caller must not automatically create a second attempt.
            return NotificationResult("FAILED", "WEBHOOK_DELIVERY_UNCERTAIN")
