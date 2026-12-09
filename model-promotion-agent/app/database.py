import json
import re
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

from app.config import AgentConfig


_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ModelRegistryRepository:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

        self._validate_identifier(
            config.model_registry_schema,
            "MODEL_REGISTRY_SCHEMA",
        )
        self._validate_identifier(
            config.model_registry_table,
            "MODEL_REGISTRY_TABLE",
        )

        self.ensure_model_registry_table()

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

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS approved_by VARCHAR(100);

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP;

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS rejected_by VARCHAR(100);

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS rejected_at TIMESTAMP;

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS rejection_reason TEXT;

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS promoted_at TIMESTAMP;

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS promotion_notes TEXT;

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS deployment_manifest JSONB;

            ALTER TABLE {schema}.{table}
            ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP;
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        with self._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(query)

            connection.commit()

    def fetch_candidates(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        query = sql.SQL(
            """
            SELECT *
            FROM {schema}.{table}
            WHERE UPPER(COALESCE(status, '')) = 'CANDIDATE'
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        max_rows = limit or self.config.candidates_limit

        with self._get_connection() as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, (max_rows,))
                rows = cursor.fetchall()

        return [self._normalize_record(dict(row)) for row in rows]

    def fetch_model_by_version(
        self,
        model_version: str,
    ) -> Optional[Dict[str, Any]]:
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

        return self._normalize_record(dict(row))

    def fetch_active_model(self) -> Optional[Dict[str, Any]]:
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

        return self._normalize_record(dict(row))

    def promote_model(
        self,
        registry_id: int,
        activate: bool,
        approved_by: Optional[str],
        notes: Optional[str],
        deployment_manifest: Dict[str, Any],
    ) -> Dict[str, Any]:
        manifest_json = json.dumps(deployment_manifest)

        connection = None

        try:
            connection = self._get_connection()

            with connection.cursor() as cursor:
                if activate:
                    archive_query = sql.SQL(
                        """
                        UPDATE {schema}.{table}
                        SET
                            status = 'ARCHIVED',
                            updated_at = CURRENT_TIMESTAMP
                        WHERE UPPER(COALESCE(status, '')) = 'ACTIVE'
                          AND id <> %s
                        """
                    ).format(
                        schema=sql.Identifier(self.config.model_registry_schema),
                        table=sql.Identifier(self.config.model_registry_table),
                    )

                    cursor.execute(archive_query, (registry_id,))
                    archived_rows = cursor.rowcount

                    promote_query = sql.SQL(
                        """
                        UPDATE {schema}.{table}
                        SET
                            status = 'ACTIVE',
                            approved_by = %s,
                            approved_at = COALESCE(approved_at, CURRENT_TIMESTAMP),
                            promoted_at = CURRENT_TIMESTAMP,
                            promotion_notes = %s,
                            deployment_manifest = %s::jsonb,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        RETURNING id
                        """
                    ).format(
                        schema=sql.Identifier(self.config.model_registry_schema),
                        table=sql.Identifier(self.config.model_registry_table),
                    )

                    cursor.execute(
                        promote_query,
                        (
                            approved_by,
                            notes,
                            manifest_json,
                            registry_id,
                        ),
                    )
                else:
                    archived_rows = 0

                    approve_query = sql.SQL(
                        """
                        UPDATE {schema}.{table}
                        SET
                            status = 'APPROVED',
                            approved_by = %s,
                            approved_at = CURRENT_TIMESTAMP,
                            promotion_notes = %s,
                            deployment_manifest = %s::jsonb,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        RETURNING id
                        """
                    ).format(
                        schema=sql.Identifier(self.config.model_registry_schema),
                        table=sql.Identifier(self.config.model_registry_table),
                    )

                    cursor.execute(
                        approve_query,
                        (
                            approved_by,
                            notes,
                            manifest_json,
                            registry_id,
                        ),
                    )

                updated_row = cursor.fetchone()

            connection.commit()

            return {
                "updated": updated_row is not None,
                "registry_id": registry_id,
                "status": "ACTIVE" if activate else "APPROVED",
                "archived_previous_active_models": archived_rows,
            }

        except Exception:
            if connection is not None:
                connection.rollback()
            raise

        finally:
            if connection is not None:
                connection.close()

    def reject_model(
        self,
        registry_id: int,
        rejected_by: Optional[str],
        reason: str,
    ) -> Dict[str, Any]:
        query = sql.SQL(
            """
            UPDATE {schema}.{table}
            SET
                status = 'REJECTED',
                rejected_by = %s,
                rejected_at = CURRENT_TIMESTAMP,
                rejection_reason = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
            RETURNING id
            """
        ).format(
            schema=sql.Identifier(self.config.model_registry_schema),
            table=sql.Identifier(self.config.model_registry_table),
        )

        with self._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    query,
                    (
                        rejected_by,
                        reason,
                        registry_id,
                    ),
                )
                updated_row = cursor.fetchone()

            connection.commit()

        return {
            "updated": updated_row is not None,
            "registry_id": registry_id,
            "status": "REJECTED",
            "reason": reason,
        }

    @staticmethod
    def _normalize_record(record: Dict[str, Any]) -> Dict[str, Any]:
        record["artifacts"] = record.get("artifacts") or {}
        record["metadata"] = record.get("metadata") or {}
        record["deployment_manifest"] = record.get("deployment_manifest") or {}

        return record