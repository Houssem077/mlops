"""Regression tests: no network, no DB writes and no executor calls."""
import os
import unittest
from unittest.mock import patch

from app.persistence_gate import evaluate_persistence_gate
from app.remediation_client import _plan
from app.schemas import IncidentInput

ID = "safety-test-incident-001"
INC = {
    "id": ID,
    "source": "SERVER",
    "worker_id": "worker",
    "service_name": "API",
    "target_kind": "DOCKER_CONTAINER",
    "target_service_name": "full-stack-fastapi-template-backend-1",
    "anomaly_type": "APPLICATION",
    "severity": "HIGH",
    "error_code": "500",
    "cpu_usage_percent": 2.0,
    "memory_usage_percent": 5.0,
    "disk_usage_percent": 75.0,
    "network_in_kb": 1.2,
    "network_out_kb": 1.3,
    "anomaly_duration_sec": 60,
}
PRED = {
    "recommended_action": "RESTART_SERVICE",
    "confidence": 0.95,
    "decision_status": "CONFIDENT",
    "model_version": "5.0.0",
    "model_name": "ExtraTrees",
}
SAVED = {"enabled": True, "saved": True, "incident_id": ID}
INSERTED = {"enabled": True, "inserted": True, "incident_id": ID}


class PersistenceGateTests(unittest.TestCase):
    def test_both_committed(self):
        self.assertEqual(evaluate_persistence_gate(INC, SAVED, INSERTED), (True, "PERSISTENCE_CONFIRMED"))

    def test_incident_write_failed(self):
        self.assertEqual(evaluate_persistence_gate(INC, {**SAVED, "saved": False}, INSERTED)[1], "INCIDENT_OBSERVATION_NOT_SAVED")

    def test_history_write_failed(self):
        self.assertEqual(evaluate_persistence_gate(INC, SAVED, {**INSERTED, "inserted": False})[1], "PREDICTION_HISTORY_NOT_INSERTED")

    def test_database_disabled(self):
        self.assertFalse(evaluate_persistence_gate(INC, {"enabled": False, "saved": False}, INSERTED)[0])

    def test_missing_incident_id(self):
        self.assertEqual(evaluate_persistence_gate({**INC, "id": None}, SAVED, INSERTED)[1], "INCIDENT_ID_REQUIRED_FOR_REMEDIATION")

    def test_mismatched_observation_id(self):
        self.assertEqual(evaluate_persistence_gate(INC, {**SAVED, "incident_id": "other"}, INSERTED)[1], "PERSISTENCE_INCIDENT_ID_MISMATCH")

    def test_mismatched_prediction_id(self):
        self.assertEqual(evaluate_persistence_gate(INC, SAVED, {**INSERTED, "incident_id": "other"})[1], "PERSISTENCE_INCIDENT_ID_MISMATCH")

    def test_non_dict_persistence_result(self):
        self.assertFalse(evaluate_persistence_gate(INC, None, INSERTED)[0])


class ConfigurableThresholdTests(unittest.TestCase):
    def test_stricter_threshold_blocks_below_90(self):
        with patch.dict(os.environ, {"REMEDIATION_MIN_CONFIDENCE": "0.90"}):
            result = _plan(INC, {**PRED, "confidence": 0.85})
        self.assertEqual(result["reason"], "LOW_OR_AMBIGUOUS_CONFIDENCE")

    def test_stricter_threshold_allows_above_90(self):
        with patch.dict(os.environ, {"REMEDIATION_MIN_CONFIDENCE": "0.90"}):
            result = _plan(INC, {**PRED, "confidence": 0.95})
        self.assertEqual(result["route"], "docker")
        self.assertIsNone(result["reason"])

    def test_invalid_thresholds_fail_closed(self):
        for value in ("0.20", "1.01", "nan", "not-a-number", "inf"):
            with self.subTest(value=value), patch.dict(os.environ, {"REMEDIATION_MIN_CONFIDENCE": value}):
                self.assertEqual(_plan(INC, PRED)["reason"], "INVALID_MIN_CONFIDENCE_CONFIG")


class PredictIntegrationTests(unittest.TestCase):
    def run_predict_with(self, incident_result, history_result):
        from app import main
        with (patch.object(main, "predict_action", return_value=dict(PRED)),
              patch.object(main.database_manager, "save_incident_observation", return_value=incident_result),
              patch.object(main.database_manager, "insert_prediction_history", return_value=history_result),
              patch.object(main, "trigger_remediation") as dispatch,
              patch.object(main, "trigger_learning_strategy", return_value={"triggered": False, "success": False})):
            dispatch.return_value = {"triggered": False, "success": False, "reason": "AUTO_TRIGGER_DISABLED"}
            response = main.predict(IncidentInput(**INC))
            return response["remediation_result"], dispatch.call_count

    def test_main_never_dispatches_if_incident_save_failed(self):
        response, count = self.run_predict_with({**SAVED, "saved": False}, INSERTED)
        self.assertEqual(count, 0)
        self.assertEqual(response["reason"], "INCIDENT_OBSERVATION_NOT_SAVED")

    def test_main_never_dispatches_if_history_insert_failed(self):
        response, count = self.run_predict_with(SAVED, {**INSERTED, "inserted": False})
        self.assertEqual(count, 0)
        self.assertEqual(response["reason"], "PREDICTION_HISTORY_NOT_INSERTED")

    def test_main_dispatches_to_router_only_when_both_persisted(self):
        response, count = self.run_predict_with(SAVED, INSERTED)
        self.assertEqual(count, 1)
        self.assertEqual(response["reason"], "AUTO_TRIGGER_DISABLED")


if __name__ == "__main__":
    unittest.main()
