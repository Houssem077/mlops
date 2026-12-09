import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()


def get_env(primary_name: str, fallback_name: str | None = None, default: str | None = None) -> str:
    value = os.getenv(primary_name)

    if value is None and fallback_name is not None:
        value = os.getenv(fallback_name)

    if value is None or str(value).strip() == "":
        if default is not None:
            return default

        raise RuntimeError(
            f"Missing required database environment variable: {primary_name}"
        )

    return str(value).strip()


DB_USER = get_env("DB_USER", "POSTGRES_USER", "postgres")
DB_PASSWORD = get_env("DB_PASSWORD", "POSTGRES_PASSWORD", "postgres")
DB_HOST = get_env("DB_HOST", "POSTGRES_HOST", "postgres")
DB_PORT = get_env("DB_PORT", "POSTGRES_PORT", "5432")
DB_NAME = get_env("DB_NAME", "POSTGRES_DB", "mlops")

DB_SCHEMA = get_env("DB_SCHEMA", default="performance_monitor")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

engine = create_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    connect_args={
        "options": f"-c search_path={DB_SCHEMA}"
    },
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()