"""Fail-closed persistence gate for automated AIOps remediation.

Call only after incident observation and prediction history have been written.
Does not perform I/O and does not activate dispatch.
"""
from typing import Any, Mapping


def evaluate_persistence_gate(
    incident_data: Mapping[str, Any],
    database_update: Mapping[str, Any] | None,
    history_insert: Mapping[str, Any] | None,
) -> tuple[bool, str]:
    incident_id = incident_data.get("id")
    if incident_id is None or not str(incident_id).strip():
        return False, "INCIDENT_ID_REQUIRED_FOR_REMEDIATION"

    if not isinstance(database_update, dict) or database_update.get("saved") is not True:
        return False, "INCIDENT_OBSERVATION_NOT_SAVED"

    if not isinstance(history_insert, dict) or history_insert.get("inserted") is not True:
        return False, "PREDICTION_HISTORY_NOT_INSERTED"

    expected_id = str(incident_id).strip()
    if (str(database_update.get("incident_id") or "").strip() != expected_id or
            str(history_insert.get("incident_id") or "").strip() != expected_id):
        return False, "PERSISTENCE_INCIDENT_ID_MISMATCH"

    return True, "PERSISTENCE_CONFIRMED"
