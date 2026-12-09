import os
from dataclasses import dataclass
from typing import Optional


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


@dataclass(frozen=True)
class AgentConfig:
    postgres_host: str
    postgres_port: str
    postgres_db: str
    postgres_user: str
    postgres_password: str
    postgres_connect_timeout: int

    prediction_history_schema: str
    prediction_history_table: str

    model_registry_schema: str
    model_registry_table: str

    artifacts_dir: str

    current_model_version: str
    default_next_model_version: str

    max_training_rows: int
    min_validated_samples: int
    min_samples_per_class: int

    test_size: float
    random_state: int

    enable_model_comparison: bool

    model_promotion_base_url: str
    promotion_auto_trigger: bool
    http_timeout_seconds: int

    @staticmethod
    def from_env() -> "AgentConfig":
        current_version = os.getenv("CURRENT_MODEL_VERSION", "4.0.0")
        default_next_version = os.getenv("DEFAULT_NEXT_MODEL_VERSION", "4.1.0")

        return AgentConfig(
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=os.getenv("POSTGRES_PORT", "5432"),
            postgres_db=os.getenv("POSTGRES_DB", "mlops"),
            postgres_user=os.getenv("POSTGRES_USER", "postgres"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", "postgres"),
            postgres_connect_timeout=_get_int("POSTGRES_CONNECT_TIMEOUT", 5),

            prediction_history_schema=os.getenv(
                "PREDICTION_HISTORY_SCHEMA",
                "learning_strategy",
            ),
            prediction_history_table=os.getenv(
                "PREDICTION_HISTORY_TABLE",
                "prediction_history",
            ),

            model_registry_schema=os.getenv(
                "MODEL_REGISTRY_SCHEMA",
                "learning_strategy",
            ),
            model_registry_table=os.getenv(
                "MODEL_REGISTRY_TABLE",
                "model_registry",
            ),

            artifacts_dir=os.getenv("ARTIFACTS_DIR", "models"),

            current_model_version=current_version,
            default_next_model_version=default_next_version,

            max_training_rows=_get_int("MAX_TRAINING_ROWS", 5000),
            min_validated_samples=_get_int("MIN_VALIDATED_SAMPLES", 50),
            min_samples_per_class=_get_int("MIN_SAMPLES_PER_CLASS", 2),

            test_size=_get_float("TEST_SIZE", 0.20),
            random_state=_get_int("RANDOM_STATE", 42),

            enable_model_comparison=_get_bool(
                "ENABLE_MODEL_COMPARISON",
                default=True,
                
            ),
            model_promotion_base_url=os.getenv(
                "MODEL_PROMOTION_BASE_URL",
                "http://model-promotion-agent:8003",
            ),
            promotion_auto_trigger=_get_bool("PROMOTION_AUTO_TRIGGER", True),
            http_timeout_seconds=_get_int("HTTP_TIMEOUT_SECONDS", 30),
        )