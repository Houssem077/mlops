import os
import re
from typing import Any, Dict, Optional

import psycopg2
from psycopg2 import sql


_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DatabaseManager:
    """
    Handles database operations for the Root Cause Agent.

    Responsibilities:
    1. Update the predicted action in the operational incidents table.
    2. Insert prediction audit records into the MLOps prediction history table.
    """

    def __init__(self) -> None:
        self.enabled = self._get_database_enabled()

        self.host = os.getenv("POSTGRES_HOST", "localhost")
        self.port = os.getenv("POSTGRES_PORT", "5432")
        self.database = os.getenv("POSTGRES_DB", "mlops")
        self.user = os.getenv("POSTGRES_USER", "postgres")
        self.password = os.getenv("POSTGRES_PASSWORD", "postgres")
        self.connect_timeout = int(os.getenv("POSTGRES_CONNECT_TIMEOUT", "5"))

        # Operational incidents table
        self.incident_schema = os.getenv("POSTGRES_SCHEMA", "mlops_core")
        self.incident_table = os.getenv("POSTGRES_TABLE", "incident_observations")
        self.incident_id_column = os.getenv("POSTGRES_ID_COLUMN", "id")
        self.incident_action_column = os.getenv("POSTGRES_ACTION_COLUMN", "action_type")

        # MLOps prediction history table
        self.history_schema = os.getenv(
            "PREDICTION_HISTORY_SCHEMA",
            "learning_strategy",
        )
        self.history_table = os.getenv(
            "PREDICTION_HISTORY_TABLE",
            "prediction_history",
        )

        self._validate_identifier(self.incident_schema, "POSTGRES_SCHEMA")
        self._validate_identifier(self.incident_table, "POSTGRES_TABLE")
        self._validate_identifier(self.incident_id_column, "POSTGRES_ID_COLUMN")
        self._validate_identifier(self.incident_action_column, "POSTGRES_ACTION_COLUMN")

        self._validate_identifier(self.history_schema, "PREDICTION_HISTORY_SCHEMA")
        self._validate_identifier(self.history_table, "PREDICTION_HISTORY_TABLE")

    @staticmethod
    def _get_database_enabled() -> bool:
        """
        Supports both DB_ENABLED and DATABASE_ENABLED for compatibility.
        DB_ENABLED is preferred in the Root Cause Agent.
        """
        value = os.getenv("DB_ENABLED")

        if value is None:
            value = os.getenv("DATABASE_ENABLED", "false")

        return value.strip().lower() in {"true", "1", "yes", "y"}

    @staticmethod
    def _validate_identifier(value: str, name: str) -> None:
        if not _IDENTIFIER_PATTERN.match(value):
            raise ValueError(f"Invalid SQL identifier for {name}: {value}")

    def _get_connection(self):
        return psycopg2.connect(
            host=self.host,
            port=self.port,
            database=self.database,
            user=self.user,
            password=self.password,
            connect_timeout=self.connect_timeout,
            options="-c client_encoding=UTF8",
        )

    def update_incident_action(
        self,
        incident_id: Optional[str],
        action: str,
    ) -> Dict[str, Any]:
        """
        Updates the operational incident action.

        This method updates only the configured action column in the incident table.
        It does not raise database errors to the API layer.
        """

        if not self.enabled:
            return {
                "enabled": False,
                "updated": False,
                "reason": "Database update is disabled",
            }

        if incident_id is None or str(incident_id).strip() == "":
            return {
                "enabled": True,
                "updated": False,
                "reason": "No incident id provided",
            }

        query = sql.SQL(
            """
            UPDATE {schema}.{table}
            SET {action_column} = %s
            WHERE {id_column} = %s
            """
        ).format(
            schema=sql.Identifier(self.incident_schema),
            table=sql.Identifier(self.incident_table),
            action_column=sql.Identifier(self.incident_action_column),
            id_column=sql.Identifier(self.incident_id_column),
        )

        connection = None

        try:
            connection = self._get_connection()

            with connection.cursor() as cursor:
                cursor.execute(query, (action, incident_id))
                affected_rows = cursor.rowcount

            connection.commit()

            return {
                "enabled": True,
                "updated": affected_rows > 0,
                "schema": self.incident_schema,
                "table": self.incident_table,
                "incident_id": incident_id,
                "action": action,
                "affected_rows": affected_rows,
            }

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            return {
                "enabled": True,
                "updated": False,
                "schema": self.incident_schema,
                "table": self.incident_table,
                "incident_id": incident_id,
                "action": action,
                "error": repr(exc),
            }

        finally:
            if connection is not None:
                connection.close()

    def insert_prediction_history(
        self,
        incident_data: Dict[str, Any],
        prediction_result: Dict[str, Any],
        validated_action: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Inserts a prediction audit record into prediction_history.

        validated_action is intentionally optional.
        It should remain None until a human or another validation process confirms
        the correct action.
        """

        if not self.enabled:
            return {
                "enabled": False,
                "inserted": False,
                "reason": "Database update is disabled",
            }

        query = sql.SQL(
            """
            INSERT INTO {schema}.{table} (
                incident_id,
                model_version,
                model_name,
                predicted_action,
                validated_action,
                confidence,
                decision_status,
                second_action,
                second_probability,
                margin,
                explanation,
                source,
                service_name,
                anomaly_type,
                severity,
                error_code,
                target_kind,
                target_service_name,
                cpu_usage_percent,
                memory_usage_percent,
                disk_usage_percent,
                network_in_kb,
                network_out_kb,
                anomaly_duration_sec
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s
            )
            """
        ).format(
            schema=sql.Identifier(self.history_schema),
            table=sql.Identifier(self.history_table),
        )

        connection = None

        try:
            connection = self._get_connection()

            with connection.cursor() as cursor:
                cursor.execute(
                    query,
                    (
                        incident_data.get("id"),
                        prediction_result.get("model_version"),
                        prediction_result.get("model_name"),
                        prediction_result.get("recommended_action"),
                        validated_action,
                        prediction_result.get("confidence"),
                        prediction_result.get("decision_status"),
                        prediction_result.get("second_action"),
                        prediction_result.get("second_probability"),
                        prediction_result.get("margin"),
                        prediction_result.get("explanation"),
                        incident_data.get("source"),
                        incident_data.get("service_name"),
                        incident_data.get("anomaly_type"),
                        incident_data.get("severity"),
                        incident_data.get("error_code"),
                        incident_data.get("target_kind"),
                        incident_data.get("target_service_name"),
                        incident_data.get("cpu_usage_percent"),
                        incident_data.get("memory_usage_percent"),
                        incident_data.get("disk_usage_percent"),
                        incident_data.get("network_in_kb"),
                        incident_data.get("network_out_kb"),
                        incident_data.get("anomaly_duration_sec"),
                    ),
                )

            connection.commit()

            return {
                "enabled": True,
                "inserted": True,
                "schema": self.history_schema,
                "table": self.history_table,
                "incident_id": incident_data.get("id"),
                "predicted_action": prediction_result.get("recommended_action"),
            }

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            return {
                "enabled": True,
                "inserted": False,
                "schema": self.history_schema,
                "table": self.history_table,
                "incident_id": incident_data.get("id"),
                "error": repr(exc),
            }

        finally:
            if connection is not None:
                connection.close()
    def save_incident_observation(
        self,
        incident_data: Dict[str, Any],
        predicted_action: str,
    ) -> Dict[str, Any]:
        """
        Inserts a new incident observation or updates it if the incident id already exists.

        This is used when the Root Cause Agent receives a new log from the Data Drift Agent.
        """

        if not self.enabled:
            return {
                "enabled": False,
                "saved": False,
                "reason": "Database update is disabled",
            }

        incident_id = incident_data.get("id")

        if incident_id is None or str(incident_id).strip() == "":
            return self._insert_incident_without_id(
                incident_data=incident_data,
                predicted_action=predicted_action,
            )

        return self._upsert_incident_with_id(
            incident_data=incident_data,
            predicted_action=predicted_action,
        )            
    def _upsert_incident_with_id(
        self,
        incident_data: Dict[str, Any],
        predicted_action: str,
    ) -> Dict[str, Any]:
        timestamp_column = os.getenv("POSTGRES_TIMESTAMP_COLUMN", "incident_timestamp")
        worker_column = os.getenv("POSTGRES_WORKER_COLUMN", "worker_id")

        self._validate_identifier(timestamp_column, "POSTGRES_TIMESTAMP_COLUMN")
        self._validate_identifier(worker_column, "POSTGRES_WORKER_COLUMN")

        query = sql.SQL(
            """
            INSERT INTO {schema}.{table} (
                {id_column},
                {timestamp_column},
                source,
                {worker_column},
                service_name,
                anomaly_type,
                severity,
                error_code,
                cpu_usage_percent,
                memory_usage_percent,
                disk_usage_percent,
                network_in_kb,
                network_out_kb,
                anomaly_duration_sec,
                {action_column}
            )
            VALUES (
                %s, COALESCE(%s, CURRENT_TIMESTAMP), %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            ON CONFLICT ({id_column})
            DO UPDATE SET
                {timestamp_column} = EXCLUDED.{timestamp_column},
                source = EXCLUDED.source,
                {worker_column} = EXCLUDED.{worker_column},
                service_name = EXCLUDED.service_name,
                anomaly_type = EXCLUDED.anomaly_type,
                severity = EXCLUDED.severity,
                error_code = EXCLUDED.error_code,
                cpu_usage_percent = EXCLUDED.cpu_usage_percent,
                memory_usage_percent = EXCLUDED.memory_usage_percent,
                disk_usage_percent = EXCLUDED.disk_usage_percent,
                network_in_kb = EXCLUDED.network_in_kb,
                network_out_kb = EXCLUDED.network_out_kb,
                anomaly_duration_sec = EXCLUDED.anomaly_duration_sec,
                {action_column} = EXCLUDED.{action_column}
            """
        ).format(
            schema=sql.Identifier(self.incident_schema),
            table=sql.Identifier(self.incident_table),
            id_column=sql.Identifier(self.incident_id_column),
            timestamp_column=sql.Identifier(timestamp_column),
            worker_column=sql.Identifier(worker_column),
            action_column=sql.Identifier(self.incident_action_column),
        )

        connection = None

        try:
            connection = self._get_connection()

            with connection.cursor() as cursor:
                cursor.execute(
                    query,
                    (
                        incident_data.get("id"),
                        incident_data.get("incident_timestamp"),
                        incident_data.get("source"),
                        incident_data.get("worker_id"),
                        incident_data.get("service_name"),
                        incident_data.get("anomaly_type"),
                        incident_data.get("severity"),
                        incident_data.get("error_code"),
                        incident_data.get("cpu_usage_percent"),
                        incident_data.get("memory_usage_percent"),
                        incident_data.get("disk_usage_percent"),
                        incident_data.get("network_in_kb"),
                        incident_data.get("network_out_kb"),
                        incident_data.get("anomaly_duration_sec"),
                        predicted_action,
                    ),
                )

            connection.commit()

            return {
                "enabled": True,
                "saved": True,
                "mode": "upsert_with_id",
                "schema": self.incident_schema,
                "table": self.incident_table,
                "incident_id": incident_data.get("id"),
                "predicted_action": predicted_action,
            }

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            return {
                "enabled": True,
                "saved": False,
                "mode": "upsert_with_id",
                "schema": self.incident_schema,
                "table": self.incident_table,
                "incident_id": incident_data.get("id"),
                "error": repr(exc),
            }

        finally:
            if connection is not None:
                connection.close()    


    def _insert_incident_without_id(
        self,
        incident_data: Dict[str, Any],
        predicted_action: str,
    ) -> Dict[str, Any]:
        timestamp_column = os.getenv("POSTGRES_TIMESTAMP_COLUMN", "incident_timestamp")
        worker_column = os.getenv("POSTGRES_WORKER_COLUMN", "worker_id")

        self._validate_identifier(timestamp_column, "POSTGRES_TIMESTAMP_COLUMN")
        self._validate_identifier(worker_column, "POSTGRES_WORKER_COLUMN")

        query = sql.SQL(
            """
            INSERT INTO {schema}.{table} (
                {timestamp_column},
                source,
                {worker_column},
                service_name,
                anomaly_type,
                severity,
                error_code,
                cpu_usage_percent,
                memory_usage_percent,
                disk_usage_percent,
                network_in_kb,
                network_out_kb,
                anomaly_duration_sec,
                {action_column}
            )
            VALUES (
                COALESCE(%s, CURRENT_TIMESTAMP), %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s
            )
            RETURNING {id_column}
            """
        ).format(
            schema=sql.Identifier(self.incident_schema),
            table=sql.Identifier(self.incident_table),
            timestamp_column=sql.Identifier(timestamp_column),
            worker_column=sql.Identifier(worker_column),
            action_column=sql.Identifier(self.incident_action_column),
            id_column=sql.Identifier(self.incident_id_column),
        )

        connection = None

        try:
            connection = self._get_connection()

            with connection.cursor() as cursor:
                cursor.execute(
                    query,
                    (
                        incident_data.get("incident_timestamp"),
                        incident_data.get("source"),
                        incident_data.get("worker_id"),
                        incident_data.get("service_name"),
                        incident_data.get("anomaly_type"),
                        incident_data.get("severity"),
                        incident_data.get("error_code"),
                        incident_data.get("cpu_usage_percent"),
                        incident_data.get("memory_usage_percent"),
                        incident_data.get("disk_usage_percent"),
                        incident_data.get("network_in_kb"),
                        incident_data.get("network_out_kb"),
                        incident_data.get("anomaly_duration_sec"),
                        predicted_action,
                    ),
                )

                generated_id = cursor.fetchone()[0]

            connection.commit()

            return {
                "enabled": True,
                "saved": True,
                "mode": "insert_without_id",
                "schema": self.incident_schema,
                "table": self.incident_table,
                "incident_id": str(generated_id),
                "predicted_action": predicted_action,
            }

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            return {
                "enabled": True,
                "saved": False,
                "mode": "insert_without_id",
                "schema": self.incident_schema,
                "table": self.incident_table,
                "error": repr(exc),
            }

        finally:
            if connection is not None:
                connection.close()            