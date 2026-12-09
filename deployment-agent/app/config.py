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

    deployment_schema: str
    deployment_history_table: str

    shared_artifacts_root: str
    deployment_manifest_path: str

    root_cause_base_url: str
    root_cause_timeout_seconds: int

    history_limit: int

    @staticmethod
    def from_env() -> "AgentConfig":
        return AgentConfig(
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=os.getenv("POSTGRES_PORT", "5432"),
            postgres_db=os.getenv("POSTGRES_DB", "mlops"),
            postgres_user=os.getenv("POSTGRES_USER", "postgres"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", "postgres"),
            postgres_connect_timeout=_get_int("POSTGRES_CONNECT_TIMEOUT", 5),

            model_registry_schema=os.getenv("MODEL_REGISTRY_SCHEMA", "retraining"),
            model_registry_table=os.getenv("MODEL_REGISTRY_TABLE", "model_registry"),

            deployment_schema=os.getenv("DEPLOYMENT_SCHEMA", "deployment"),
            deployment_history_table=os.getenv(
                "DEPLOYMENT_HISTORY_TABLE",
                "deployment_history",
            ),

            shared_artifacts_root=os.getenv(
                "SHARED_ARTIFACTS_ROOT",
                ".",
            ),
            deployment_manifest_path=os.getenv(
                "DEPLOYMENT_MANIFEST_PATH",
                "models/deployment_manifest.json",
            ),

            root_cause_base_url=os.getenv(
                "ROOT_CAUSE_BASE_URL",
                "http://localhost:8000",
            ).rstrip("/"),
            root_cause_timeout_seconds=_get_int(
                "ROOT_CAUSE_TIMEOUT_SECONDS",
                20,
            ),

            history_limit=_get_int("DEPLOYMENT_HISTORY_LIMIT", 20),
        )