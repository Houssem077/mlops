from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.models import ErrorSignature, LogAnalysis


def find_signature(db: Session, fingerprint: str) -> ErrorSignature | None:
    return db.query(ErrorSignature).filter(
        ErrorSignature.fingerprint == fingerprint
    ).first()


def create_signature(
    db: Session, fingerprint: str, error_type: str, error_message: str
) -> ErrorSignature:
    sig = ErrorSignature(
        fingerprint=fingerprint,
        error_type=error_type,
        error_message=error_message,
    )
    db.add(sig)
    db.commit()
    db.refresh(sig)
    return sig


def update_signature_occurrence(db: Session, sig: ErrorSignature) -> ErrorSignature:
    sig.occurrence_count += 1
    sig.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(sig)
    return sig


def create_log_analysis(
    db: Session,
    raw_log: str,
    fingerprint: str,
    verdict: str,
    signature_id: int | None,
) -> LogAnalysis:
    analysis = LogAnalysis(
        raw_log=raw_log,
        fingerprint=fingerprint,
        verdict=verdict,
        signature_id=signature_id,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis