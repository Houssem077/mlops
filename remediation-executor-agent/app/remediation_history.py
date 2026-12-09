"""Journal PostgreSQL de remédiation. Les insertions idempotentes précèdent toute action.

Aucun chemin de repli non journalisé: une erreur DB => aucun effet Docker.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import psycopg
from psycopg.rows import dict_row

from app.config import settings
from app.schemas import RemediationRequest


class HistoryUnavailable(RuntimeError):
    pass


class IdempotencyConflict(RuntimeError):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def canonical_request(request: RemediationRequest) -> dict[str, Any]:
    """Signature stable d'une tentative, sans inclure le mode DRY_RUN/ACTIVE."""
    return {
        "incident_id": str(request.incident_id or "").strip(),
        "service_name": request.service_name.strip(),
        "recommended_action": request.recommended_action.strip().upper(),
        "attempt_number": request.attempt_number,
        "model_version": request.model_version or "",
    }


def fingerprint(request: RemediationRequest) -> str:
    encoded = json.dumps(canonical_request(request), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def idempotency_key(request: RemediationRequest) -> str:
    if request.idempotency_key is not None:
        return request.idempotency_key.strip()
    return "aiops-v5-" + fingerprint(request)


@dataclass(frozen=True)
class Reservation:
    history_id: int
    key: str
    duplicate: bool
    original_status: str | None = None
    original_mode: str | None = None
    original_executed: bool = False


class RemediationHistoryRepository:
    def _connect(self):
        if not settings.postgres_password:
            raise HistoryUnavailable("POSTGRES_PASSWORD is missing; refusing remediation")
        try:
            return psycopg.connect(
                host=settings.postgres_host,
                port=settings.postgres_port,
                dbname=settings.postgres_db,
                user=settings.postgres_user,
                password=settings.postgres_password,
                connect_timeout=settings.postgres_connect_timeout,
                row_factory=dict_row,
            )
        except psycopg.Error as exc:
            raise HistoryUnavailable("Cannot reach remediation history database") from exc

    def reserve(self, request: RemediationRequest) -> Reservation:
        incident_id = str(request.incident_id or "").strip()
        if not incident_id:
            raise ValueError("incident_id is required for idempotent remediation")
        key = idempotency_key(request)
        signature = fingerprint(request)
        details = json.dumps({"request_fingerprint": signature}, separators=(",", ":"))
        action = request.recommended_action.strip().upper()
        service_name = request.service_name.strip()
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    # FK linkage is best-effort. A textual incident_id may not be
                    # the numeric PK, and manual requests might lack a prediction.
                    observation_id = None
                    if incident_id.isdecimal() and len(incident_id) <= 19:
                        numeric_id = int(incident_id)
                        if numeric_id <= 9223372036854775807:
                            cur.execute("SELECT id FROM mlops_core.incident_observations WHERE id = %s", (numeric_id,))
                            found = cur.fetchone()
                            observation_id = found["id"] if found else None
                    cur.execute(
                        "SELECT id FROM learning_strategy.prediction_history WHERE incident_id = %s ORDER BY id DESC LIMIT 1",
                        (incident_id,),
                    )
                    prediction = cur.fetchone()
                    prediction_id = prediction["id"] if prediction else None
                    cur.execute(
                        """
                        INSERT INTO mlops_core.remediation_history (
                            incident_id, incident_observation_id, prediction_history_id,
                            idempotency_key, attempt_number, source, worker_id,
                            service_name, ml_service_type, target_kind, model_name,
                            model_version, recommended_action, confidence,
                            decision_status, execution_mode, execution_status,
                            execution_details
                        ) VALUES (
                            %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING',%s::jsonb
                        ) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id
                        """,
                        (
                            incident_id, observation_id, prediction_id, key,
                            request.attempt_number, request.source, request.worker_id,
                            service_name, request.ml_service_type, request.target_kind,
                            request.model_name, request.model_version, action,
                            request.confidence, request.decision_status,
                            "ACTIVE" if settings.is_active_mode else "DRY_RUN", details,
                        ),
                    )
                    inserted = cur.fetchone()
                    if inserted:
                        return Reservation(history_id=inserted["id"], key=key, duplicate=False)
                    cur.execute(
                        "SELECT id, execution_status, execution_mode, executed, execution_details "
                        "FROM mlops_core.remediation_history WHERE idempotency_key = %s",
                        (key,),
                    )
                    existing = cur.fetchone()
                    if not existing:
                        raise HistoryUnavailable("Idempotency state inconsistent; refusing remediation")
                    stored = existing["execution_details"] or {}
                    if stored.get("request_fingerprint") != signature:
                        raise IdempotencyConflict("Idempotency key already used for a different attempt")
                    return Reservation(
                        history_id=existing["id"], key=key, duplicate=True,
                        original_status=existing["execution_status"],
                        original_mode=existing["execution_mode"],
                        original_executed=existing["executed"],
                    )
        except (HistoryUnavailable, IdempotencyConflict):
            raise
        except psycopg.Error as exc:
            raise HistoryUnavailable("Failed to reserve remediation in PostgreSQL") from exc

    def mark_running(self, history_id: int) -> None:
        self._update(
            "UPDATE mlops_core.remediation_history SET execution_status = 'RUNNING', "
            "started_at = now(), updated_at = now() WHERE id = %s AND execution_status = 'PENDING'",
            (history_id,),
        )

    def finish(self, history_id: int, response, verification_status: str,
               health_before=None, health_after=None, verification_details=None) -> None:
        result = json.dumps({
            "result": {
                "command": response.command,
                "details": response.details,
                "dry_run": response.dry_run,
            }
        }, default=str, ensure_ascii=False)
        self._update(
            """
            UPDATE mlops_core.remediation_history
            SET execution_status = %s, executed_action = %s,
                executed = %s, execution_message = %s,
                execution_details = execution_details || %s::jsonb,
                error_message = %s,
                verification_status = %s,
                health_before = %s::jsonb, health_after = %s::jsonb,
                verification_details = %s::jsonb,
                verified_at = CASE WHEN %s THEN now() ELSE NULL END,
                finished_at = now(), updated_at = now()
            WHERE id = %s AND execution_status = 'RUNNING'
            """,
            (
                response.status, response.action if response.executed else None,
                response.executed, response.message, result,
                response.details.get("error") if response.status == "FAILED" else None,
                verification_status,
                json.dumps(health_before, default=str) if health_before is not None else None,
                json.dumps(health_after, default=str) if health_after is not None else None,
                json.dumps(verification_details or {}, default=str),
                health_after is not None, history_id,
            ),
        )

    def _update(self, query: str, params: tuple) -> None:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                    if cur.rowcount != 1:
                        raise HistoryUnavailable("History state transition refused; no remediation can be retried automatically")
        except HistoryUnavailable:
            raise
        except psycopg.Error as exc:
            raise HistoryUnavailable("Failed to update remediation history in PostgreSQL") from exc
