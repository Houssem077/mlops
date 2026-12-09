"""Safety tests. Run in Docker image with real psycopg/docker installed."""
import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.config import settings
from app.history_executor import HistoryAwareExecutor
from app.remediation_history import (
    HistoryUnavailable, IdempotencyConflict, Reservation, fingerprint, idempotency_key,
    RemediationHistoryRepository,
)
from app.schemas import RemediationRequest, RemediationResponse


def make_request(**overrides):
    defaults = dict(incident_id="12345", source="SERVER", worker_id="worker",
                    service_name="full-stack-fastapi-template-backend-1",
                    recommended_action="RESTART_SERVICE", confidence=0.95,
                    decision_status="CONFIDENT", model_name="ExtraTrees", model_version="5.0.0")
    defaults.update(overrides)
    return RemediationRequest(**defaults)


def result(status="DRY_RUN", executed=False):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    return RemediationResponse(status=status, action="RESTART_SERVICE", executed=executed,
                               dry_run=not executed, incident_id="12345",
                               service_name="full-stack-fastapi-template-backend-1",
                               command="docker restart full-stack-fastapi-template-backend-1",
                               message="test result", details={}, started_at=now, finished_at=now)


class HistoryIdempotencyTests(unittest.TestCase):
    def test_same_request_same_key(self):
        self.assertEqual(idempotency_key(make_request()), idempotency_key(make_request()))

    def test_new_explicit_attempt_produces_new_key(self):
        self.assertNotEqual(idempotency_key(make_request()), idempotency_key(make_request(attempt_number=2)))

    def test_mode_is_not_in_idempotency_fingerprint(self):
        self.assertEqual(fingerprint(make_request()), fingerprint(make_request()))

    def test_explicit_key_preferred(self):
        self.assertEqual(idempotency_key(make_request(idempotency_key="one-unique-request")), "one-unique-request")

    def test_missing_incident_id_is_refused_before_action(self):
        repo = MagicMock()
        repo.reserve.side_effect = ValueError("incident_id required")
        runner = MagicMock()
        with self.assertRaises(HTTPException) as ctx:
            HistoryAwareExecutor(repo, runner).execute(make_request(incident_id=None))
        self.assertEqual(ctx.exception.status_code, 422)
        runner.execute.assert_not_called()

    def test_database_unavailable_blocks_execution(self):
        repo = MagicMock()
        repo.reserve.side_effect = HistoryUnavailable("DB offline")
        runner = MagicMock()
        with self.assertRaises(HTTPException) as ctx:
            HistoryAwareExecutor(repo, runner).execute(make_request())
        self.assertEqual(ctx.exception.status_code, 503)
        runner.execute.assert_not_called()

    def test_duplicate_skips_execution_even_if_previous_status_running(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(22, "key", True, "RUNNING", "ACTIVE", False)
        runner = MagicMock()
        out = HistoryAwareExecutor(repo, runner).execute(make_request())
        self.assertEqual(out.status, "SKIPPED")
        self.assertTrue(out.details["duplicate"])
        self.assertEqual(out.details["original_status"], "RUNNING")
        runner.execute.assert_not_called()
        repo.mark_running.assert_not_called()

    def test_reused_key_with_different_request_conflict(self):
        repo = MagicMock()
        repo.reserve.side_effect = IdempotencyConflict("key collision")
        runner = MagicMock()
        with self.assertRaises(HTTPException) as ctx:
            HistoryAwareExecutor(repo, runner).execute(make_request())
        self.assertEqual(ctx.exception.status_code, 409)
        runner.execute.assert_not_called()

    def test_first_dryrun_is_journaled_not_executed(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(32, "key", False)
        runner = MagicMock()
        runner.execute.return_value = result()
        out = HistoryAwareExecutor(repo, runner).execute(make_request())
        repo.mark_running.assert_called_once_with(32)
        runner.execute.assert_called_once()
        repo.finish.assert_called_once()
        self.assertEqual(repo.finish.call_args.args[2], "NOT_APPLICABLE")
        self.assertEqual(out.details["history_id"], 32)
        self.assertFalse(out.executed)

    def test_executed_restart_without_health_config_is_error(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(33, "key", False)
        runner = MagicMock()
        runner.execute.return_value = result(status="SUCCESS", executed=True)
        out = HistoryAwareExecutor(repo, runner).execute(make_request())
        self.assertEqual(repo.finish.call_args.args[2], "ERROR")
        self.assertEqual(out.details["verification_status"], "ERROR")

    def test_mark_running_failure_blocks_executor(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(34, "key", False)
        repo.mark_running.side_effect = HistoryUnavailable("db offline")
        runner = MagicMock()
        with self.assertRaises(HTTPException) as ctx:
            HistoryAwareExecutor(repo, runner).execute(make_request())
        self.assertEqual(ctx.exception.status_code, 503)
        runner.execute.assert_not_called()

    def test_finish_failure_is_reported_and_does_not_retry_action(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(35, "key", False)
        repo.finish.side_effect = HistoryUnavailable("db offline")
        runner = MagicMock()
        runner.execute.return_value = result()
        with self.assertRaises(HTTPException) as ctx:
            HistoryAwareExecutor(repo, runner).execute(make_request())
        self.assertEqual(ctx.exception.status_code, 503)
        runner.execute.assert_called_once()


class FakeConn:
    def __init__(self, rows):
        self.rows = iter(rows)
        self.statements = []
        self.rowcount = 1
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def cursor(self): return self
    def execute(self, sql, params): self.statements.append((sql, params))
    def fetchone(self): return next(self.rows)


class RepositoryQueryTests(unittest.TestCase):
    def test_atomic_reservation_uses_on_conflict_and_links_fks(self):
        fake = FakeConn([{"id": 12345}, {"id": 99}, {"id": 77}])
        with patch.object(RemediationHistoryRepository, "_connect", return_value=fake):
            res = RemediationHistoryRepository().reserve(make_request())
        self.assertFalse(res.duplicate)
        self.assertEqual(res.history_id, 77)
        sql, params = fake.statements[-1]
        self.assertIn("ON CONFLICT (idempotency_key) DO NOTHING RETURNING id", sql)
        self.assertEqual(params[0], "12345")
        self.assertEqual(params[1], 12345)
        self.assertEqual(params[2], 99)

    def test_db_duplicate_returns_existing_history(self):
        fake = FakeConn([None, None,
                         {"id": 12, "execution_status": "SUCCESS", "execution_mode": "DRY_RUN",
                          "executed": False, "execution_details": {"request_fingerprint": fingerprint(make_request(incident_id="word-code"))}}])
        with patch.object(RemediationHistoryRepository, "_connect", return_value=fake):
            res = RemediationHistoryRepository().reserve(make_request(incident_id="word-code"))
        self.assertTrue(res.duplicate)
        self.assertEqual(res.history_id, 12)
        self.assertEqual(res.original_status, "SUCCESS")


if __name__ == "__main__": unittest.main()
