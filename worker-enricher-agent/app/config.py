import json
from typing import Dict

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Worker Enricher Agent"

    worker_id: str = Field(default="worker", validation_alias="WORKER_ID")
    worker_ip: str = Field(default="192.168.56.11", validation_alias="WORKER_IP")

    host_storage_path: str = Field(default="/host", validation_alias="HOST_STORAGE_PATH")

    service_name_override: str = Field(default="", validation_alias="SERVICE_NAME_OVERRIDE")

    service_name_mapping_json: str = Field(
        default="{}",
        validation_alias="SERVICE_NAME_MAPPING_JSON",
    )

    telemetry_db_path: str = Field(default="/state/telemetry.sqlite", validation_alias="TELEMETRY_DB_PATH")
    network_min_window_seconds: float = Field(default=1.0, validation_alias="NETWORK_MIN_WINDOW_SECONDS")
    network_max_window_seconds: float = Field(default=300.0, validation_alias="NETWORK_MAX_WINDOW_SECONDS")
    incident_gap_seconds: float = Field(default=300.0, validation_alias="INCIDENT_GAP_SECONDS")

    docker_timeout_seconds: int = Field(
        default=20,
        validation_alias="DOCKER_TIMEOUT_SECONDS",
    )

    @property
    def service_name_mapping(self) -> Dict[str, str]:
        try:
            value = json.loads(self.service_name_mapping_json)
            if isinstance(value, dict):
                return {str(key): str(item) for key, item in value.items()}
        except Exception:
            pass

        return {}


settings = Settings()
