from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas import LogInput, FilebeatLogInput, AnalysisResult
from app.service import (
    extract_from_filebeat_log,
    extract_error_info,
    normalize_message,
    compute_fingerprint,
)
from app.repository import (
    find_signature,
    create_signature,
    update_signature_occurrence,
    create_log_analysis,
)
from app.root_cause_client import send_incident_to_root_cause
from app.incident_contract import build_incident_from_enriched_log


router = APIRouter(prefix="/agent", tags=["Error Detection Agent"])




def analyze_and_store_error(raw_log: dict, db: Session) -> AnalysisResult:
    extracted = extract_from_filebeat_log(raw_log)

    error_type, error_message = extract_error_info(extracted["raw_message"])

    normalized = normalize_message(error_message)
    fingerprint = compute_fingerprint(error_type, normalized)

    existing = find_signature(db, fingerprint)

    if existing:
        update_signature_occurrence(db, existing)
        create_log_analysis(db, str(raw_log), fingerprint, "KNOWN_ERROR", existing.id)

        return AnalysisResult(
            verdict="KNOWN_ERROR",
            fingerprint=fingerprint,
            error_type=existing.error_type,
            normalized_message=normalized,
            service=extracted["service"],
            host=extracted["host"],
            timestamp=extracted["timestamp"],
            occurrence_count=existing.occurrence_count,
            first_seen_at=existing.first_seen_at,
            message=f"Error already known. Seen {existing.occurrence_count} time(s).",
        )

    new_sig = create_signature(db, fingerprint, error_type, normalized)
    create_log_analysis(db, str(raw_log), fingerprint, "NEW_ERROR", new_sig.id)

    return AnalysisResult(
        verdict="NEW_ERROR",
        fingerprint=fingerprint,
        error_type=error_type,
        normalized_message=normalized,
        service=extracted["service"],
        host=extracted["host"],
        timestamp=extracted["timestamp"],
        occurrence_count=None,
        first_seen_at=new_sig.first_seen_at,
        message="New error detected and stored.",
    )


@router.post("/analyze", response_model=AnalysisResult)
def analyze_log(payload: LogInput, db: Session = Depends(get_db)):
    return analyze_and_store_error(payload.log, db)


@router.post("/analyze/kafka", response_model=AnalysisResult)
def analyze_kafka_log(payload: FilebeatLogInput, db: Session = Depends(get_db)):
    # Garde les champs fournis par l'Enricher (Pydantic extra=allow),
    # au lieu de reconstruire un sous-ensemble qui perd les métriques.
    raw = payload.model_dump(by_alias=True, exclude_none=True)

    result = analyze_and_store_error(raw, db)

    incident, problems = build_incident_from_enriched_log(
        raw=raw,
        extracted={
            "service": result.service,
            "host": result.host,
            "timestamp": result.timestamp,
        },
        error_type=result.error_type or "UnknownError",
        normalized_message=result.normalized_message,
        fingerprint=result.fingerprint,
    )

    if problems:
        # Pas de prédiction ni de remédiation avec des métriques inventées
        # ou des catégories incompatibles avec l'entraînement.
        result.root_cause_triggered = False
        result.root_cause_incident = None
        result.root_cause_result = {
            "sent": False,
            "success": False,
            "reason": "INCOMPATIBLE_OR_INCOMPLETE_FEATURES",
            "problems": problems,
        }
        return result

    root_cause_result = send_incident_to_root_cause(incident)
    result.root_cause_triggered = bool(root_cause_result.get("sent"))
    result.root_cause_incident = incident
    result.root_cause_result = root_cause_result
    return result
