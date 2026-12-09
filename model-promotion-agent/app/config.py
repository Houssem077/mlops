import os
from dataclasses import dataclass


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)

    if value is None:
        return default

    try:
        return int(value)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    value = os.getenv(name)

    if value is None:
        return default

    try:
        return float(value)
    except ValueError:
        return default

        
def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {"true", "1", "yes", "y"}

@dataclass(frozen=True)
class AgentConfig:
    postgres_host: str
    postgres_port: str
    postgres_db: str
    postgres_user: str
    postgres_password: str
    postgres_connect_timeout: int

    model_registry_schema: str
    model_registry_table: str

    shared_artifacts_root: str
    deployment_manifest_path: str

    min_acceptable_accuracy: float
    min_acceptable_macro_f1: float
    max_allowed_macro_f1_drop: float
    max_allowed_weighted_f1_drop: float

    candidates_limit: int

    deployment_base_url: str
    deployment_auto_trigger: bool
    http_timeout_seconds: int
    @staticmethod
    def from_env() -> "AgentConfig":
        return AgentConfig(
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=os.getenv("POSTGRES_PORT", "5432"),
            postgres_db=os.getenv("POSTGRES_DB", "mlops"),
            postgres_user=os.getenv("POSTGRES_USER", "postgres"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", "postgres"),
            postgres_connect_timeout=_get_int("POSTGRES_CONNECT_TIMEOUT", 5),

            model_registry_schema=os.getenv(
                "MODEL_REGISTRY_SCHEMA",
                "retraining",
            ),
            model_registry_table=os.getenv(
                "MODEL_REGISTRY_TABLE",
                "model_registry",
            ),

            shared_artifacts_root=os.getenv(
                "SHARED_ARTIFACTS_ROOT",
                ".",
            ),
            deployment_manifest_path=os.getenv(
                "DEPLOYMENT_MANIFEST_PATH",
                "models/deployment_manifest.json",
            ),

            min_acceptable_accuracy=_get_float(
                "MIN_ACCEPTABLE_ACCURACY",
                0.70,
            ),
            min_acceptable_macro_f1=_get_float(
                "MIN_ACCEPTABLE_MACRO_F1",
                0.70,
            ),
            max_allowed_macro_f1_drop=_get_float(
                "MAX_ALLOWED_MACRO_F1_DROP",
                0.02,
            ),
            max_allowed_weighted_f1_drop=_get_float(
                "MAX_ALLOWED_WEIGHTED_F1_DROP",
                0.02,
            ),

            candidates_limit=_get_int("CANDIDATES_LIMIT", 20),
            deployment_base_url=os.getenv(
                "DEPLOYMENT_BASE_URL",
                "http://deployment-agent:8004",
            ),
            deployment_auto_trigger=_get_bool("DEPLOYMENT_AUTO_TRIGGER", True),
            http_timeout_seconds=_get_int("HTTP_TIMEOUT_SECONDS", 30),
        )
