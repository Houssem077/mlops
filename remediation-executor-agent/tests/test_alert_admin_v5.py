"""ALERT_ADMIN: fixed admin webhook, fail closed, idempotent history, no Docker calls."""
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import httpx

from app.admin_notifier import AdminWebhookNotifier, NotificationResult
from app.config import settings
from app.executor_service import RemediationExecutorService
from app.history_executor import HistoryAwareExecutor
from app.remediation_history import Reservation
from app.schemas import RemediationRequest, RemediationResponse


def request(**kwargs):
    data = dict(incident_id="alert-test-001", service_name="full-stack-fastapi-template-backend-1",
                recommended_action="ALERT_ADMIN", confidence=0.21, decision_status="LOW_CONFIDENCE",
                model_name="ExtraTrees", model_version="5.0.0", worker_id="worker", source="SERVER")
    data.update(kwargs)
    return RemediationRequest(**data)


class NotificationTransportTests(unittest.TestCase):
    def setUp(self):
        self.p1 = patch.object(settings, "alert_webhook_url", "http://aiops-alert-sink:8081/notify")
        self.p2 = patch.object(settings, "alert_allow_http_for_lab", True)
        self.p1.start(); self.p2.start()
        self.addCleanup(self.p2.stop); self.addCleanup(self.p1.stop)

    def test_missing_destination_refuses(self):
        with patch.object(settings, "alert_webhook_url", ""):
            self.assertEqual(AdminWebhookNotifier().configuration_error(), "WEBHOOK_NOT_CONFIGURED")

    def test_http_rejected_by_default(self):
        with patch.object(settings, "alert_allow_http_for_lab", False):
            self.assertEqual(AdminWebhookNotifier().configuration_error(), "HTTPS_REQUIRED")

    def test_query_credentials_and_fragment_rejected(self):
        for url in ("https://u:p@example.org/notify", "https://example.org/notify?token=secret",
                    "https://example.org/notify#x", "file:///etc/passwd", "not-a-url"):
            with self.subTest(url=url), patch.object(settings, "alert_webhook_url", url):
                self.assertEqual(AdminWebhookNotifier().configuration_error(), "WEBHOOK_URL_INVALID")

    def test_success_payload_uses_idempotency_header(self):
        captured = {}
        def sender(url, **kwargs):
            captured.update({"url": url, **kwargs})
            return httpx.Response(202, json={"accepted": True})
        res = AdminWebhookNotifier(sender).notify(request())
        self.assertEqual(res.status, "DELIVERED")
        self.assertEqual(res.http_status, 202)
        self.assertEqual(captured["json"]["event"]["recommended_action"], "ALERT_ADMIN")
        self.assertEqual(captured["json"]["event"]["decision_status"], "LOW_CONFIDENCE")
        self.assertTrue(captured["headers"]["X-Idempotency-Key"].startswith("aiops-v5-"))
        self.assertFalse(captured["follow_redirects"])
        self.assertFalse(captured["trust_env"])
        self.assertNotIn("url", captured["json"]["event"])

    def test_failed_http_status_is_not_success(self):
        res = AdminWebhookNotifier(lambda *a, **k: httpx.Response(403, text="secret diagnostic")).notify(request())
        self.assertEqual(res.status, "FAILED")
        self.assertEqual(res.http_status, 403)
        self.assertNotIn("secret diagnostic", str(res.details()))

    def test_network_failure_is_uncertain_and_not_retried(self):
        sender = MagicMock(side_effect=httpx.ReadTimeout("timeout"))
        res = AdminWebhookNotifier(sender).notify(request())
        self.assertEqual(res.reason, "WEBHOOK_DELIVERY_UNCERTAIN")
        sender.assert_called_once()

    def test_bearer_token_not_in_saved_details(self):
        with patch.object(settings, "alert_webhook_token", "not-for-logs"):
            data = {}
            def sender(*args, **kwargs):
                data.update(kwargs)
                return httpx.Response(201)
            res = AdminWebhookNotifier(sender).notify(request())
            self.assertEqual(data["headers"]["Authorization"], "Bearer not-for-logs")
            self.assertNotIn("not-for-logs", str(res.details()))


class AlertExecutorTests(unittest.TestCase):
    def setUp(self):
        self.notifier = MagicMock()
        self.notifier.configuration_error.return_value = None
        self.notifier.notify.return_value = NotificationResult("DELIVERED", "WEBHOOK_ACCEPTED", 202)
        self.service = RemediationExecutorService(notifier=self.notifier)

    def test_dry_run_does_not_send(self):
        with patch.object(type(settings), "is_active_mode", new_callable=lambda: property(lambda _self: False)):
            result = self.service.execute(request())
        self.assertEqual(result.status, "DRY_RUN")
        self.assertFalse(result.executed)
        self.notifier.notify.assert_not_called()

    def test_active_low_confidence_sends_alert(self):
        with patch.object(type(settings), "is_active_mode", new_callable=lambda: property(lambda _self: True)):
            with patch("app.executor_service.docker.from_env") as docker_client:
                result = self.service.execute(request())
        self.assertEqual(result.status, "SUCCESS")
        self.assertTrue(result.executed)
        self.assertEqual(result.details["notification_status"], "DELIVERED")
        self.notifier.notify.assert_called_once()
        docker_client.assert_not_called()

    def test_active_http_failure_not_marked_sent(self):
        self.notifier.notify.return_value = NotificationResult("FAILED", "WEBHOOK_HTTP_ERROR", 503)
        with patch.object(type(settings), "is_active_mode", new_callable=lambda: property(lambda self: True)):
            result = self.service.execute(request())
        self.assertEqual(result.status, "FAILED")
        self.assertFalse(result.executed)

    def test_missing_configuration_rejected(self):
        self.notifier.configuration_error.return_value = "WEBHOOK_NOT_CONFIGURED"
        result = self.service.execute(request())
        self.assertEqual(result.status, "REJECTED")
        self.notifier.notify.assert_not_called()

    def test_service_not_on_allowlist_refused(self):
        result = self.service.execute(request(service_name="unauthorized-service"))
        self.assertEqual(result.status, "REJECTED")
        self.notifier.notify.assert_not_called()

    def test_invalid_decision_refused(self):
        result = self.service.execute(request(decision_status="UNKNOWN"))
        self.assertEqual(result.status, "REJECTED")
        self.notifier.notify.assert_not_called()

    def test_ambiguous_decision_can_alert(self):
        with patch.object(type(settings), "is_active_mode", new_callable=lambda: property(lambda self: True)):
            out = self.service.execute(request(decision_status="AMBIGUOUS", confidence=0.01))
        self.assertEqual(out.status, "SUCCESS")

    def test_postgres_orchestrator_no_health_check_for_alert(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(55, "my-alert-key", False)
        notifier_service = MagicMock()
        now = datetime.now(timezone.utc)
        notifier_service.execute.return_value = RemediationResponse(
            status="SUCCESS", action="ALERT_ADMIN", executed=True, dry_run=False,
            incident_id="alert-test-001", service_name="full-stack-fastapi-template-backend-1",
            command=None, message="sent", details={"notification_status":"DELIVERED"},
            started_at=now, finished_at=now)
        probe = MagicMock()
        result = HistoryAwareExecutor(repo, notifier_service, probe).execute(request())
        self.assertEqual(result.details["verification_status"], "NOT_APPLICABLE")
        repo.finish.assert_called_once()
        probe.probe.assert_not_called()
        probe.after_action.assert_not_called()

    def test_orchestrator_duplicate_never_sends_again(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(44, "my-alert-key", True, "SUCCESS", "ACTIVE", True)
        notifier_service = MagicMock()
        result = HistoryAwareExecutor(repo, notifier_service).execute(request())
        self.assertEqual(result.status, "SKIPPED")
        notifier_service.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
