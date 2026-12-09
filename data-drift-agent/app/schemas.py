from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class LogInput(BaseModel):
    # Accepte un log JSON structuré Filebeat enveloppé dans {"log": {...}}
    log: dict


class FilebeatLogInput(BaseModel):
    # Accepte directement le JSON brut Filebeat/Kafka sans enveloppe
    model_config = {"extra": "allow"}

    timestamp: str | None = Field(None, alias="@timestamp")
    message: str | None = None
    host: dict | None = None
    container: dict | None = None
    stream: str | None = None


class AnalysisResult(BaseModel):
    verdict: str
    fingerprint: str
    error_type: str | None
    normalized_message: str
    service: str | None
    host: str | None
    timestamp: str | None
    occurrence_count: int | None
    first_seen_at: datetime | None
    message: str

    # Nouveau : résultat de l'appel vers Root Cause Agent
    root_cause_triggered: bool = False
    root_cause_incident: dict[str, Any] | None = None
    root_cause_result: dict[str, Any] | None = None