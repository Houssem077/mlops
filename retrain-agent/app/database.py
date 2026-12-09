import re
from typing import Any, Dict, Optional

import pandas as pd
import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

from app.config import AgentConfig


_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DatabaseRepository:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

        self._validate_identifier(
            config.prediction_history_schema,
            "PREDICTION_HISTORY_SCHEMA",
        )
        self._validate_identifier(
            config.prediction_history_table,
            "PREDICTION_HISTORY_TABLE",
        )
        self._validate_identifier(
            config.model_registry_schema,
            "MODEL_REGISTRY_SCHEMA",
        )
        self._validate_identifier(
            config.model_registry_table,
            "MODEL_REGISTRY_TABLE",
        )

    @staticmethod
    def _validate_identifier(value: str, name: str) -> None:
        if not _IDENTIFIER_PATTERN.match(value):
            raise ValueError(f"Invalid SQL identifier for {name}: {value}")

    def _get_connection(self):
        return psycopg2.connect(
            host=self.config.postgres_host,
            port=self.config.postgres_port,
            database=self.config.postgres_db,
            user=self.config.postgres_user,
            password=self.config.postgres_password,
            connect_timeout=self.config.postgres_connect_timeout,
            options="-c client_encoding=UTF8",
        )

    def fetch_validated_training_data(
        self,
        max_rows: Optional[int] = None,
    ) -> pd.DataFrame:
        limit = max_rows or self.config.max_training_rows

        selected_columns = [
            "incident_id",
            "model_version",
            "predicted_action",
            "validated_action",
            "confidence",
            "decision_status",
            "second_action",
            "second_probability",
            "margin",
            "source",
            "service_name",
            "anomaly_type",
            "severity",
            "error_code",
            "target_kind",
            "target_service_name",
            "cpu_usage_percent",
            "memory_usage_percent",
            "disk_usage_percent",
            "network_in_kb",
            "network_out_kb",
            "anomaly_duration_sec",
            "created_at",
            "label_provenance",
            "evidence_reference",
            "validated_by",
            "validated_at",
        ]

        select_sql = sql.SQL(", ").join(
            sql.Identifier(column)
            for column in selected_columns
        )

        query = sql.SQL(
            """
            -- AIOPS_V6_STEP56
            WITH eligible AS (
                SELECT *, TRIM(incident_id) AS incident_key,
                       UPPER(TRIM(validated_action)) AS action_key
                FROM {schema}.{table}
                WHERE UPPER(TRIM(validated_action)) IN ('RESTART_SERVICE', 'RESTART_POD', 'CLEAN_DISK', 'SCALE_RESOURCES', 'SCALE_SERVICE', 'ALERT_ADMIN', 'NO_ACTION')
AND TRIM(label_provenance) IN ('HUMAN_VERIFIED', 'CONTROLLED_EXPERIMENT')
AND validated_at IS NOT NULL AND validated_at <= CURRENT_TIMESTAMP
AND COALESCE(UPPER(TRIM(incident_id)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(error_code)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(target_kind)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(target_service_name)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(evidence_reference)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(validated_by)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
            ), consistent AS (
                SELECT incident_key
                FROM eligible
                GROUP BY incident_key
                HAVING COUNT(DISTINCT action_key) = 1
            ), unique_incidents AS (
                SELECT DISTINCT ON (e.incident_key) e.*
                FROM eligible e
                INNER JOIN consistent c USING (incident_key)
                ORDER BY e.incident_key, e.validated_at DESC,
                         e.created_at DESC NULLS LAST, e.id DESC
            )
            SELECT {columns}
            FROM unique_incidents
            ORDER BY created_at DESC NULLS LAST, id DESC
            LIMIT %s
            """
        ).format(
            columns=select_sql,
            schema=sql.Identifier(self.config.prediction_history_schema),
            table=sql.Identifier(self.config.prediction_history_table),
        )

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, (limit,))
                rows = cursor.fetchall()

        return pd.DataFrame(rows)

    def ensure_model_registry_table(self) -> None:
        query = sql.SQL(
            """
            CREATE SCHEMA IF NOT EXISTS {schema};

            CREATE TABLE IF NOT EXISTS {schema}.{table} (
                id SERIAL PRIMARY KEY,
                model_version VARCHAR(50) NOT NULL,
                model_name VARCHAR(100) NOT NULL,
                strategy VARCHAR(100),
                status VARCHAR(50),
                accuracy DOUBLE PRECISION,
                macro_f1 DOUBLE PRECISION,
                weighted_f1 DOUBLE PRECISION,
                dataset_rows INTEGER,
                artifacts JSONB,
                metadata JSONB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        with self._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(query)

            connection.commit()

    def insert_model_registry_record(
        self,
        model_version: str,
        model_name: str,
        strategy: str,
        status: str,
        accuracy: float,
        macro_f1: float,
        weighted_f1: float,
        dataset_rows: int,
        artifacts: Dict[str, Any],
        metadata: Dict[str, Any],
    ) -> Dict[str, Any]:
        self.ensure_model_registry_table()

        query = sql.SQL(
            """
            INSERT INTO {schema}.{table} (
                model_version,
                model_name,
                strategy,
                status,
                accuracy,
                macro_f1,
                weighted_f1,
                dataset_rows,
                artifacts,
                metadata
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s::jsonb, %s::jsonb
            )
            RETURNING id
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        import json

        with self._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    query,
                    (
                        model_version,
                        model_name,
                        strategy,
                        status,
                        accuracy,
                        macro_f1,
                        weighted_f1,
                        dataset_rows,
                        json.dumps(artifacts),
                        json.dumps(metadata),
                    ),
                )
                registry_id = cursor.fetchone()[0]

            connection.commit()

        return {
            "inserted": True,
            "registry_id": registry_id,
            "schema": self.config.model_registry_schema,
            "table": self.config.model_registry_table,
            "model_version": model_version,
            "model_name": model_name,
        }