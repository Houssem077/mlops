import os
from dataclasses import dataclass
from typing import List, Optional


def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {"true", "1", "yes", "y"}


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _get_list(name: str, default: Optional[List[str]] = None) -> List[str]:
    value = os.getenv(name)

    if value is None or value.strip() == "":
        return default or []

    return [
        item.strip().upper()
        for item in value.split(",")
        if item.strip()
    ]


@dataclass(frozen=True)
class AgentConfig:
    postgres_host: str
    postgres_port: str
    postgres_db: str
    postgres_user: str
    postgres_password: str
    postgres_schema: str

    history_table: str

    current_model_version: str
    model_version_filter: Optional[str]

    max_history_rows: int

    min_validated_samples: int
    min_confusion_errors: int

    error_rate_threshold: float
    high_error_rate_threshold: float
    low_confidence_rate_threshold: float
    ambiguous_rate_threshold: float
    dominant_confusion_threshold: float
    numeric_shift_threshold: float

    expected_actions: List[str]
    known_sources: List[str]
    known_services: List[str]
    known_anomaly_types: List[str]
    known_severities: List[str]

    retrain_base_url: str
    retrain_auto_trigger: bool
    http_timeout_seconds: int

    @staticmethod
    def from_env() -> "AgentConfig":
        model_version_filter = os.getenv("MODEL_VERSION_FILTER")

        if model_version_filter is not None and model_version_filter.strip() == "":
            model_version_filter = None

        return AgentConfig(
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=os.getenv("POSTGRES_PORT", "5432"),
            postgres_db=os.getenv("POSTGRES_DB", "postgres"),
            postgres_user=os.getenv("POSTGRES_USER", "postgres"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", "password"),
            postgres_schema=os.getenv("POSTGRES_SCHEMA", "public"),

            history_table=os.getenv("PREDICTION_HISTORY_TABLE", "prediction_history"),

            current_model_version=os.getenv("CURRENT_MODEL_VERSION", "4.0.0"),
            model_version_filter=model_version_filter,

            max_history_rows=_get_int("MAX_HISTORY_ROWS", 1000),

            min_validated_samples=_get_int("MIN_VALIDATED_SAMPLES", 50),
            min_confusion_errors=_get_int("MIN_CONFUSION_ERRORS", 5),

            error_rate_threshold=_get_float("ERROR_RATE_THRESHOLD", 0.15),
            high_error_rate_threshold=_get_float("HIGH_ERROR_RATE_THRESHOLD", 0.25),
            low_confidence_rate_threshold=_get_float("LOW_CONFIDENCE_RATE_THRESHOLD", 0.20),
            ambiguous_rate_threshold=_get_float("AMBIGUOUS_RATE_THRESHOLD", 0.20),
            dominant_confusion_threshold=_get_float("DOMINANT_CONFUSION_THRESHOLD", 0.30),
            numeric_shift_threshold=_get_float("NUMERIC_SHIFT_THRESHOLD", 0.30),

            expected_actions=_get_list(
                "EXPECTED_ACTIONS",
                [
                    "ALERT_ADMIN",
                    "CLEAN_DISK",
                    "NO_ACTION",
                    "RESTART_POD",
                    "RESTART_SERVICE",
                    "SCALE_RESOURCES",
                    "SCALE_SERVICE",
                ],
            ),
            known_sources=_get_list("KNOWN_SOURCES"),
            known_services=_get_list("KNOWN_SERVICES"),
            known_anomaly_types=_get_list("KNOWN_ANOMALY_TYPES"),
            known_severities=_get_list(
                "KNOWN_SEVERITIES",
                ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
            ),
            retrain_base_url=os.getenv("RETRAIN_BASE_URL", "http://retrain-agent:8002"),
            retrain_auto_trigger=_get_bool("RETRAIN_AUTO_TRIGGER", True),
            http_timeout_seconds=_get_int("HTTP_TIMEOUT_SECONDS", 30),
        )