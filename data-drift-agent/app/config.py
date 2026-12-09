from pydantic import Field, AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(
        default="Data Drift Agent",
        validation_alias=AliasChoices("APP_NAME", "app_name"),
    )
    app_host: str = Field(
        default="0.0.0.0",
        validation_alias=AliasChoices("APP_HOST", "app_host"),
    )
    app_port: int = Field(
        default=8005,
        validation_alias=AliasChoices("APP_PORT", "app_port"),
    )
    debug: bool = Field(
        default=False,
        validation_alias=AliasChoices("DEBUG", "debug"),
    )

    db_host: str = Field(
        default="postgres",
        validation_alias=AliasChoices("DB_HOST", "POSTGRES_HOST", "db_host"),
    )
    db_port: int = Field(
        default=5432,
        validation_alias=AliasChoices("DB_PORT", "POSTGRES_PORT", "db_port"),
    )
    db_name: str = Field(
        default="mlops",
        validation_alias=AliasChoices("DB_NAME", "POSTGRES_DB", "db_name"),
    )
    db_user: str = Field(
        default="postgres",
        validation_alias=AliasChoices("DB_USER", "POSTGRES_USER", "db_user"),
    )
    db_password: str = Field(
        default="postgres",
        validation_alias=AliasChoices("DB_PASSWORD", "POSTGRES_PASSWORD", "db_password"),
    )
    db_schema: str = Field(
        default="data_drift",
        validation_alias=AliasChoices("DB_SCHEMA", "POSTGRES_SCHEMA", "db_schema"),
    )

    database_url_override: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DATABASE_URL", "database_url"),
    )

    root_cause_base_url: str = Field(
        default="http://root-cause-agent:8000",
        validation_alias=AliasChoices("ROOT_CAUSE_BASE_URL", "root_cause_base_url"),
    )
    learning_strategy_base_url: str = Field(
        default="http://learning-strategy-agent:8001",
        validation_alias=AliasChoices("LEARNING_STRATEGY_BASE_URL", "learning_strategy_base_url"),
    )

    http_timeout_seconds: int = Field(
        default=30,
        validation_alias=AliasChoices("HTTP_TIMEOUT_SECONDS", "http_timeout_seconds"),
    )

    default_cpu_usage_percent: float = Field(
        default=50.0,
        validation_alias=AliasChoices("DEFAULT_CPU_USAGE_PERCENT", "default_cpu_usage_percent"),
    )
    default_memory_usage_percent: float = Field(
        default=50.0,
        validation_alias=AliasChoices("DEFAULT_MEMORY_USAGE_PERCENT", "default_memory_usage_percent"),
    )
    default_disk_usage_percent: float = Field(
        default=50.0,
        validation_alias=AliasChoices("DEFAULT_DISK_USAGE_PERCENT", "default_disk_usage_percent"),
    )
    default_network_in_kb: float = Field(
        default=1000.0,
        validation_alias=AliasChoices("DEFAULT_NETWORK_IN_KB", "default_network_in_kb"),
    )
    default_network_out_kb: float = Field(
        default=1000.0,
        validation_alias=AliasChoices("DEFAULT_NETWORK_OUT_KB", "default_network_out_kb"),
    )
    default_anomaly_duration_sec: int = Field(
        default=60,
        validation_alias=AliasChoices("DEFAULT_ANOMALY_DURATION_SEC", "default_anomaly_duration_sec"),
    )

    @property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override

        return (
            f"postgresql+psycopg2://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


settings = Settings()