import json
import re
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

from app.config import AgentConfig


_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DeploymentRepository:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

        self._validate_identifier(config.model_registry_schema, "MODEL_REGISTRY_SCHEMA")
        self._validate_identifier(config.model_registry_table, "MODEL_REGISTRY_TABLE")
        self._validate_identifier(config.deployment_schema, "DEPLOYMENT_SCHEMA")
        self._validate_identifier(
            config.deployment_history_table,
            "DEPLOYMENT_HISTORY_TABLE",
        )

        self.ensure_deployment_history_table()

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

    def ensure_deployment_history_table(self) -> None:
        query = sql.SQL(
            """
            CREATE SCHEMA IF NOT EXISTS {deployment_schema};

            CREATE TABLE IF NOT EXISTS {deployment_schema}.{history_table} (
                id SERIAL PRIMARY KEY,

                model_version VARCHAR(50) NOT NULL,
                model_name VARCHAR(100),
                registry_id INTEGER,

                deployment_status VARCHAR(50) NOT NULL,
                deployment_action VARCHAR(50) NOT NULL,

                root_cause_reload_success BOOLEAN DEFAULT FALSE,
                root_cause_health_success BOOLEAN DEFAULT FALSE,

                root_cause_reported_version VARCHAR(50),
                root_cause_reported_model_name VARCHAR(100),

                manifest_path TEXT,
                error_message TEXT,

                artifacts JSONB,
                reload_response JSONB,
                health_response JSONB,

                deployed_by VARCHAR(100),
                notes TEXT,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        ).format(
            deployment_schema=sql.Identifier(self.config.deployment_schema),
            history_table=sql.Identifier(self.config.deployment_history_table),
        )

        with self._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(query)

            connection.commit()

    def fetch_model_by_version(self, model_version: str) -> Optional[Dict[str, Any]]:
        query = sql.SQL(
            """
            SELECT *
            FROM {schema}.{table}
            WHERE model_version = %s
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, (model_version,))
                row = cursor.fetchone()

        if row is None:
            return None

        return self._normalize_registry_record(dict(row))

    def fetch_latest_active_model(self) -> Optional[Dict[str, Any]]:
        query = sql.SQL(
            """
            SELECT *
            FROM {schema}.{table}
            WHERE UPPER(COALESCE(status, '')) = 'ACTIVE'
            ORDER BY promoted_at DESC NULLS LAST, created_at DESC, id DESC
            LIMIT 1
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query)
                row = cursor.fetchone()

        if row is None:
            return None

        return self._normalize_registry_record(dict(row))

    def fetch_deployment_history(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        query = sql.SQL(
            """
            SELECT *
            FROM {schema}.{table}
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """
        ).format(
            schema=sql.Identifier(self.config.deployment_schema),
            table=sql.Identifier(self.config.deployment_history_table),
        )

        max_rows = limit or self.config.history_limit

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, (max_rows,))
                rows = cursor.fetchall()

        return [
            self._normalize_history_record(dict(row))
            for row in rows
        ]

    def fetch_previous_successful_deployment(
        self,
        current_model_version: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        if current_model_version:
            query = sql.SQL(
                """
                SELECT *
                FROM {schema}.{table}
                WHERE deployment_status = 'SUCCESS'
                  AND model_version <> %s
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """
            ).format(
                schema=sql.Identifier(self.config.deployment_schema),
                table=sql.Identifier(self.config.deployment_history_table),
            )

            parameters = (current_model_version,)
        else:
            query = sql.SQL(
                """
                SELECT *
                FROM {schema}.{table}
                WHERE deployment_status = 'SUCCESS'
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """
            ).format(
                schema=sql.Identifier(self.config.deployment_schema),
                table=sql.Identifier(self.config.deployment_history_table),
            )

            parameters = ()

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, parameters)
                row = cursor.fetchone()

        if row is None:
            return None

        return self._normalize_history_record(dict(row))

    def insert_deployment_history(
        self,
        model_version: str,
        model_name: Optional[str],
        registry_id: Optional[int],
        deployment_status: str,
        deployment_action: str,
        root_cause_reload_success: bool,
        root_cause_health_success: bool,
        root_cause_reported_version: Optional[str],
        root_cause_reported_model_name: Optional[str],
        manifest_path: Optional[str],
        error_message: Optional[str],
        artifacts: Dict[str, Any],
        reload_response: Dict[str, Any],
        health_response: Dict[str, Any],
        deployed_by: Optional[str],
        notes: Optional[str],
    ) -> Dict[str, Any]:
        query = sql.SQL(
            """
            INSERT INTO {schema}.{table} (
                model_version,
                model_name,
                registry_id,
                deployment_status,
                deployment_action,
                root_cause_reload_success,
                root_cause_health_success,
                root_cause_reported_version,
                root_cause_reported_model_name,
                manifest_path,
                error_message,
                artifacts,
                reload_response,
                health_response,
                deployed_by,
                notes
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s::jsonb, %s::jsonb, %s::jsonb,
                %s, %s
            )
            RETURNING id
            """
        ).format(
            schema=sql.Identifier(self.config.deployment_schema),
            table=sql.Identifier(self.config.deployment_history_table),
        )

        with self._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    query,
                    (
                        model_version,
                        model_name,
                        registry_id,
                        deployment_status,
                        deployment_action,
                        root_cause_reload_success,
                        root_cause_health_success,
                        root_cause_reported_version,
                        root_cause_reported_model_name,
                        manifest_path,
                        error_message,
                        json.dumps(artifacts),
                        json.dumps(reload_response),
                        json.dumps(health_response),
                        deployed_by,
                        notes,
                    ),
                )

                deployment_id = cursor.fetchone()[0]

            connection.commit()

        return {
            "inserted": True,
            "deployment_id": deployment_id,
            "schema": self.config.deployment_schema,
            "table": self.config.deployment_history_table,
            "deployment_status": deployment_status,
            "deployment_action": deployment_action,
            "model_version": model_version,
        }

    @staticmethod
    def _normalize_registry_record(record: Dict[str, Any]) -> Dict[str, Any]:
        record["artifacts"] = record.get("artifacts") or {}
        record["metadata"] = record.get("metadata") or {}
        record["deployment_manifest"] = record.get("deployment_manifest") or {}

        return record

    @staticmethod
    def _normalize_history_record(record: Dict[str, Any]) -> Dict[str, Any]:
        record["artifacts"] = record.get("artifacts") or {}
        record["reload_response"] = record.get("reload_response") or {}
        record["health_response"] = record.get("health_response") or {}

        return record