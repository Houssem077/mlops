from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Remediation Executor Agent"

    execution_mode: str = Field(default="DRY_RUN", validation_alias="EXECUTION_MODE")
    min_confidence: float = Field(default=0.80, validation_alias="REMEDIATION_MIN_CONFIDENCE")

    allowed_actions: str = Field(
        default="NO_ACTION,ALERT_ADMIN,RESTART_SERVICE,CLEAN_DISK",
        validation_alias="ALLOWED_ACTIONS",
    )

    allowed_services: str = Field(
        default="full-stack-fastapi-template-backend-1",
        validation_alias="ALLOWED_SERVICES",
    )

    docker_timeout_seconds: int = Field(
        default=20,
        validation_alias="DOCKER_TIMEOUT_SECONDS",
    )

    postgres_host: str = Field(default="192.168.56.12", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, validation_alias="POSTGRES_PORT")
    postgres_db: str = Field(default="mlops", validation_alias="POSTGRES_DB")
    postgres_user: str = Field(default="postgres", validation_alias="POSTGRES_USER")
    postgres_password: str = Field(default="", validation_alias="POSTGRES_PASSWORD", repr=False)
    postgres_connect_timeout: int = Field(default=5, validation_alias="POSTGRES_CONNECT_TIMEOUT")
    remediation_history_required: bool = Field(default=True, validation_alias="REMEDIATION_HISTORY_REQUIRED")

    # Mapping configured by administrator, not by the incident or the model.
    healthcheck_targets_json: str = Field(default="{}", validation_alias="HEALTHCHECK_TARGETS_JSON")
    healthcheck_timeout_seconds: float = Field(default=2.0, ge=0.1, le=30, validation_alias="HEALTHCHECK_TIMEOUT_SECONDS")
    healthcheck_attempts: int = Field(default=5, ge=1, le=20, validation_alias="HEALTHCHECK_ATTEMPTS")
    healthcheck_interval_seconds: float = Field(default=1.0, ge=0, le=30, validation_alias="HEALTHCHECK_INTERVAL_SECONDS")

    # Administrator-managed webhook; never provided in the incident API payload.
    alert_webhook_url: str = Field(default="", validation_alias="ALERT_WEBHOOK_URL")
    alert_webhook_token: str = Field(default="", validation_alias="ALERT_WEBHOOK_TOKEN", repr=False)
    alert_webhook_timeout_seconds: float = Field(default=5.0, ge=0.2, le=30.0, validation_alias="ALERT_WEBHOOK_TIMEOUT_SECONDS")
    # HTTP is permitted ONLY in a disposable, isolated lab Docker network.
    alert_allow_http_for_lab: bool = Field(default=False, validation_alias="ALERT_ALLOW_HTTP_FOR_LAB")

    # CLEAN_DISK is disabled unless the administrator explicitly enables it.
    # The implementation only operates inside a dedicated /cleanup/<target> volume.
    clean_disk_enabled: bool = Field(default=False, validation_alias="CLEAN_DISK_ENABLED")
    clean_disk_targets_json: str = Field(default="{}", validation_alias="CLEAN_DISK_TARGETS_JSON")
    clean_disk_min_age_seconds: int = Field(default=60, ge=60, le=2592000,
                                             validation_alias="CLEAN_DISK_MIN_AGE_SECONDS")
    clean_disk_max_files: int = Field(default=20, ge=1, le=100,
                                      validation_alias="CLEAN_DISK_MAX_FILES")
    clean_disk_max_file_bytes: int = Field(default=1048576, ge=1, le=10485760,
                                           validation_alias="CLEAN_DISK_MAX_FILE_BYTES")
    clean_disk_max_total_bytes: int = Field(default=5242880, ge=1, le=52428800,
                                            validation_alias="CLEAN_DISK_MAX_TOTAL_BYTES")

    # Dedicated lab-only RESTART_POD. In-cluster ServiceAccount authentication only.
    k8s_restart_enabled: bool = Field(default=False, validation_alias="K8S_RESTART_ENABLED")
    k8s_restart_targets_json: str = Field(default="{}", validation_alias="K8S_RESTART_TARGETS_JSON")
    k8s_restart_min_ready_replicas: int = Field(default=2, ge=2, le=10,
                                                validation_alias="K8S_RESTART_MIN_READY_REPLICAS")
    k8s_restart_verify_timeout_seconds: int = Field(default=120, ge=5, le=300,
                                                     validation_alias="K8S_RESTART_VERIFY_TIMEOUT_SECONDS")
    k8s_restart_poll_seconds: float = Field(default=2.0, ge=0.1, le=10,
                                            validation_alias="K8S_RESTART_POLL_SECONDS")
    k8s_restart_grace_seconds: int = Field(default=10, ge=1, le=60,
                                           validation_alias="K8S_RESTART_GRACE_SECONDS")

    # Bounded horizontal scaling on the existing laboratory K3s Deployment only.
    k8s_scale_enabled: bool = Field(default=False, validation_alias="K8S_SCALE_ENABLED")
    k8s_scale_targets_json: str = Field(default="{}", validation_alias="K8S_SCALE_TARGETS_JSON")
    k8s_scale_target_replicas: int = Field(default=2, ge=2, le=2, validation_alias="K8S_SCALE_TARGET_REPLICAS")
    k8s_scale_verify_timeout_seconds: int = Field(default=120, ge=5, le=300, validation_alias="K8S_SCALE_VERIFY_TIMEOUT_SECONDS")
    k8s_scale_poll_seconds: float = Field(default=2.0, ge=0.1, le=10, validation_alias="K8S_SCALE_POLL_SECONDS")

    # Limited vertical CPU/RAM scaling for a single approved lab Deployment.
    k8s_resources_enabled: bool = Field(default=False, validation_alias="K8S_RESOURCES_ENABLED")
    k8s_resources_targets_json: str = Field(default="{}", validation_alias="K8S_RESOURCES_TARGETS_JSON")
    k8s_resources_verify_timeout_seconds: int = Field(default=120, ge=5, le=300,
                                                      validation_alias="K8S_RESOURCES_VERIFY_TIMEOUT_SECONDS")
    k8s_resources_poll_seconds: float = Field(default=2.0, ge=0.1, le=10,
                                              validation_alias="K8S_RESOURCES_POLL_SECONDS")

    @property
    def is_active_mode(self) -> bool:
        return self.execution_mode.strip().upper() == "ACTIVE"

    @property
    def allowed_action_set(self) -> set[str]:
        return {item.strip().upper() for item in self.allowed_actions.split(",") if item.strip()}

    @property
    def allowed_service_set(self) -> set[str]:
        return {item.strip() for item in self.allowed_services.split(",") if item.strip()}


settings = Settings()

# Les variables ci-dessous sont lues via BaseSettings (env / --env-file Docker).
# DB obligatoire : si PostgreSQL est inaccessible, aucune action n'est lancee.
