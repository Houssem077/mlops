import re
from typing import Optional

import pandas as pd
import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

from app.config import AgentConfig


_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class PredictionHistoryRepository:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

        self._validate_identifier(
            config.postgres_schema,
            "POSTGRES_SCHEMA",
        )

        self._validate_identifier(
            config.history_table,
            "PREDICTION_HISTORY_TABLE",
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
            options="-c client_encoding=UTF8",
        )

    def fetch_prediction_history(
        self,
        max_rows: Optional[int] = None,
        model_version: Optional[str] = None,
    ) -> pd.DataFrame:
        limit = max_rows or self.config.max_history_rows
        version_filter = model_version or self.config.model_version_filter

        selected_columns = [
            "incident_id",
            "model_version",
            "predicted_action",
            "validated_action",
            "confidence",
            "decision_status",
            "second_action",
            "margin",
            "source",
            "service_name",
            "anomaly_type",
            "severity",
            "cpu_usage_percent",
            "memory_usage_percent",
            "disk_usage_percent",
            "network_in_kb",
            "network_out_kb",
            "anomaly_duration_sec",
            "created_at",
        ]

        # AIOPS_V6_STEP55: retain all predictions; mask unverified labels.
        verified_label_sql = sql.SQL(
            """CASE WHEN UPPER(TRIM(validated_action)) IN ('RESTART_SERVICE', 'RESTART_POD', 'CLEAN_DISK', 'SCALE_RESOURCES', 'SCALE_SERVICE', 'ALERT_ADMIN', 'NO_ACTION')
AND TRIM(label_provenance) IN ('HUMAN_VERIFIED', 'CONTROLLED_EXPERIMENT')
AND validated_at IS NOT NULL AND validated_at <= CURRENT_TIMESTAMP
AND COALESCE(UPPER(TRIM(incident_id)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(error_code)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(target_kind)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(target_service_name)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(evidence_reference)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(validated_by)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND NOT EXISTS (SELECT 1 FROM conflicting c WHERE c.incident_key = TRIM(history.incident_id))
THEN UPPER(TRIM(validated_action)) ELSE NULL END AS validated_action"""
        )
        select_sql = sql.SQL(", ").join(
            verified_label_sql if column == "validated_action" else sql.Identifier(column)
            for column in selected_columns
        )

        table_identifier = sql.Identifier(
            self.config.postgres_schema,
            self.config.history_table,
        )

        query = sql.SQL(
            """WITH conflicting AS (
                SELECT TRIM(incident_id) AS incident_key
                FROM {table}
                WHERE UPPER(TRIM(validated_action)) IN ('RESTART_SERVICE', 'RESTART_POD', 'CLEAN_DISK', 'SCALE_RESOURCES', 'SCALE_SERVICE', 'ALERT_ADMIN', 'NO_ACTION')
AND TRIM(label_provenance) IN ('HUMAN_VERIFIED', 'CONTROLLED_EXPERIMENT')
AND validated_at IS NOT NULL AND validated_at <= CURRENT_TIMESTAMP
AND COALESCE(UPPER(TRIM(incident_id)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(error_code)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(target_kind)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(target_service_name)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(evidence_reference)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
AND COALESCE(UPPER(TRIM(validated_by)), '') NOT IN ('', 'NULL', 'NONE', 'NAN', 'UNKNOWN', 'N/A', 'NAT')
                GROUP BY TRIM(incident_id)
                HAVING COUNT(DISTINCT UPPER(TRIM(validated_action))) > 1
            )
            SELECT {columns} FROM {table} AS history"""
        ).format(
            columns=select_sql,
            table=table_identifier,
        )

        params = []

        if version_filter:
            query += sql.SQL(" WHERE model_version = %s")
            params.append(version_filter)

        query += sql.SQL(" ORDER BY created_at DESC LIMIT %s")
        params.append(limit)

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, params)
                rows = cursor.fetchall()

        return pd.DataFrame(rows)