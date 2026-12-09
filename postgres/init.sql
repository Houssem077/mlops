-- ============================================================
-- MLOps Platform - Docker PostgreSQL initialization script
-- Option B: clean schema reconstruction
-- ============================================================

CREATE SCHEMA IF NOT EXISTS data_drift;
CREATE SCHEMA IF NOT EXISTS deployment;
CREATE SCHEMA IF NOT EXISTS learning_strategy;
CREATE SCHEMA IF NOT EXISTS mlops_core;
CREATE SCHEMA IF NOT EXISTS performance_monitor;
CREATE SCHEMA IF NOT EXISTS retraining;
CREATE SCHEMA IF NOT EXISTS root_cause;
CREATE SCHEMA IF NOT EXISTS validation;

-- ============================================================
-- DATA DRIFT SCHEMA
-- ============================================================

CREATE SEQUENCE IF NOT EXISTS data_drift.error_signatures_id_seq START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS data_drift.log_analyses_id_seq START WITH 1 INCREMENT BY 1;

CREATE TABLE IF NOT EXISTS data_drift.error_signatures (
    id INTEGER PRIMARY KEY DEFAULT nextval('data_drift.error_signatures_id_seq'::regclass),
    fingerprint VARCHAR(64) NOT NULL,
    error_type VARCHAR(255) NOT NULL,
    error_message TEXT NOT NULL,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    occurrence_count INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT uq_fingerprint UNIQUE (fingerprint),
    CONSTRAINT chk_occurrence CHECK (occurrence_count >= 1)
);

ALTER SEQUENCE data_drift.error_signatures_id_seq OWNED BY data_drift.error_signatures.id;

CREATE TABLE IF NOT EXISTS data_drift.log_analyses (
    id INTEGER PRIMARY KEY DEFAULT nextval('data_drift.log_analyses_id_seq'::regclass),
    signature_id INTEGER,
    raw_log TEXT NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    verdict VARCHAR(20) NOT NULL,
    analyzed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_verdict CHECK (verdict IN ('KNOWN_ERROR', 'NEW_ERROR')),
    CONSTRAINT log_analyses_signature_id_fkey
        FOREIGN KEY (signature_id)
        REFERENCES data_drift.error_signatures(id)
);

ALTER SEQUENCE data_drift.log_analyses_id_seq OWNED BY data_drift.log_analyses.id;

-- ============================================================
-- DEPLOYMENT SCHEMA
-- ============================================================

CREATE SEQUENCE IF NOT EXISTS deployment.deployment_history_id_seq START WITH 1 INCREMENT BY 1;

CREATE TABLE IF NOT EXISTS deployment.deployment_history (
    id INTEGER PRIMARY KEY DEFAULT nextval('deployment.deployment_history_id_seq'::regclass),
    model_version VARCHAR(50) NOT NULL,
    model_name VARCHAR(100),
    registry_id INTEGER,
    deployment_status VARCHAR(50) NOT NULL,
    deployment_action VARCHAR(50) NOT NULL,
    root_cause_reload_success BOOLEAN DEFAULT false,
    root_cause_health_success BOOLEAN DEFAULT false,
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

ALTER SEQUENCE deployment.deployment_history_id_seq OWNED BY deployment.deployment_history.id;

-- ============================================================
-- LEARNING STRATEGY SCHEMA
-- ============================================================

CREATE SEQUENCE IF NOT EXISTS learning_strategy.prediction_history_id_seq START WITH 1 INCREMENT BY 1;

CREATE TABLE IF NOT EXISTS learning_strategy.prediction_history (
    id INTEGER PRIMARY KEY DEFAULT nextval('learning_strategy.prediction_history_id_seq'::regclass),
    incident_id VARCHAR(100),
    model_version VARCHAR(50),
    predicted_action VARCHAR(100),
    validated_action VARCHAR(100),
    confidence DOUBLE PRECISION,
    decision_status VARCHAR(50),
    second_action VARCHAR(100),
    margin DOUBLE PRECISION,
    source VARCHAR(100),
    service_name VARCHAR(100),
    anomaly_type VARCHAR(100),
    severity VARCHAR(100),
    cpu_usage_percent DOUBLE PRECISION,
    memory_usage_percent DOUBLE PRECISION,
    disk_usage_percent DOUBLE PRECISION,
    network_in_kb DOUBLE PRECISION,
    network_out_kb DOUBLE PRECISION,
    anomaly_duration_sec INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    model_name VARCHAR(100),
    second_probability DOUBLE PRECISION,
    explanation TEXT
);

ALTER SEQUENCE learning_strategy.prediction_history_id_seq OWNED BY learning_strategy.prediction_history.id;

-- ============================================================
-- MLOPS CORE SCHEMA
-- ============================================================

CREATE SEQUENCE IF NOT EXISTS mlops_core.incident_observations_id_seq START WITH 1 INCREMENT BY 1;

CREATE TABLE IF NOT EXISTS mlops_core.incident_observations (
    id BIGINT PRIMARY KEY DEFAULT nextval('mlops_core.incident_observations_id_seq'::regclass),
    observed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    source VARCHAR(100) NOT NULL,
    worker_id VARCHAR(100),
    service_name VARCHAR(150),
    anomaly_type VARCHAR(100) NOT NULL,
    severity VARCHAR(30) NOT NULL,
    error_code VARCHAR(100),
    cpu_usage_percent NUMERIC(5,2),
    memory_usage_percent NUMERIC(5,2),
    disk_usage_percent NUMERIC(5,2),
    network_in_kb NUMERIC(12,2),
    network_out_kb NUMERIC(12,2),
    anomaly_duration_sec INTEGER,
    action_type VARCHAR(100),
    resolved BOOLEAN,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER SEQUENCE mlops_core.incident_observations_id_seq OWNED BY mlops_core.incident_observations.id;

CREATE TABLE IF NOT EXISTS mlops_core.logging_monitoring_raw (
    "timestamp" TIMESTAMP,
    anomaly_id BIGINT,
    anomaly_type VARCHAR(100),
    severity VARCHAR(30),
    status VARCHAR(50),
    source VARCHAR(100),
    alert_method VARCHAR(100),
    response_time_ms INTEGER,
    resolution_time_min INTEGER,
    affected_services INTEGER,
    user_role VARCHAR(100),
    host_ip VARCHAR(100),
    process_id BIGINT,
    error_code VARCHAR(100),
    cpu_usage_percent NUMERIC(5,2),
    memory_usage_mb NUMERIC(10,2),
    disk_usage_percent NUMERIC(5,2),
    network_in_kb NUMERIC(12,2),
    network_out_kb NUMERIC(12,2),
    login_attempts INTEGER,
    failed_transactions INTEGER,
    anomaly_duration_sec INTEGER,
    timezone VARCHAR(50),
    user_id BIGINT,
    location VARCHAR(100),
    patch_level INTEGER,
    service_type VARCHAR(100),
    transaction_id BIGINT,
    alert_count INTEGER,
    retry_count INTEGER,
    escalation_level INTEGER
);

-- ============================================================
-- PERFORMANCE MONITOR SCHEMA
-- ============================================================

CREATE SEQUENCE IF NOT EXISTS performance_monitor.models_id_seq START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS performance_monitor.model_versions_id_seq START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS performance_monitor.metrics_id_seq START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS performance_monitor.alerts_id_seq START WITH 1 INCREMENT BY 1;

CREATE TABLE IF NOT EXISTS performance_monitor.models (
    id INTEGER PRIMARY KEY DEFAULT nextval('performance_monitor.models_id_seq'::regclass),
    name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP NOT NULL
);

ALTER SEQUENCE performance_monitor.models_id_seq OWNED BY performance_monitor.models.id;

CREATE TABLE IF NOT EXISTS performance_monitor.model_versions (
    id INTEGER PRIMARY KEY DEFAULT nextval('performance_monitor.model_versions_id_seq'::regclass),
    model_id INTEGER NOT NULL,
    version VARCHAR(50) NOT NULL,
    is_active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL,
    CONSTRAINT model_versions_model_id_fkey
        FOREIGN KEY (model_id)
        REFERENCES performance_monitor.models(id)
);

ALTER SEQUENCE performance_monitor.model_versions_id_seq OWNED BY performance_monitor.model_versions.id;

CREATE TABLE IF NOT EXISTS performance_monitor.metrics (
    id INTEGER PRIMARY KEY DEFAULT nextval('performance_monitor.metrics_id_seq'::regclass),
    model_version_id INTEGER NOT NULL,
    accuracy DOUBLE PRECISION,
    latency_ms DOUBLE PRECISION,
    business_errors INTEGER,
    request_count INTEGER,
    status VARCHAR(20) NOT NULL,
    recorded_at TIMESTAMP NOT NULL,
    CONSTRAINT metrics_model_version_id_fkey
        FOREIGN KEY (model_version_id)
        REFERENCES performance_monitor.model_versions(id)
);

ALTER SEQUENCE performance_monitor.metrics_id_seq OWNED BY performance_monitor.metrics.id;

CREATE TABLE IF NOT EXISTS performance_monitor.alerts (
    id INTEGER PRIMARY KEY DEFAULT nextval('performance_monitor.alerts_id_seq'::regclass),
    model_version_id INTEGER NOT NULL,
    metric_id INTEGER,
    alert_type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL,
    message TEXT,
    resolved BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL,
    CONSTRAINT alerts_model_version_id_fkey
        FOREIGN KEY (model_version_id)
        REFERENCES performance_monitor.model_versions(id),
    CONSTRAINT alerts_metric_id_fkey
        FOREIGN KEY (metric_id)
        REFERENCES performance_monitor.metrics(id)
);

ALTER SEQUENCE performance_monitor.alerts_id_seq OWNED BY performance_monitor.alerts.id;

-- ============================================================
-- RETRAINING SCHEMA
-- ============================================================

CREATE SEQUENCE IF NOT EXISTS retraining.model_registry_id_seq START WITH 1 INCREMENT BY 1;

CREATE TABLE IF NOT EXISTS retraining.model_registry (
    id INTEGER PRIMARY KEY DEFAULT nextval('retraining.model_registry_id_seq'::regclass),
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
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    approved_by VARCHAR(100),
    approved_at TIMESTAMP,
    rejected_by VARCHAR(100),
    rejected_at TIMESTAMP,
    rejection_reason TEXT,
    promoted_at TIMESTAMP,
    promotion_notes TEXT,
    deployment_manifest JSONB,
    updated_at TIMESTAMP
);

ALTER SEQUENCE retraining.model_registry_id_seq OWNED BY retraining.model_registry.id;

-- ============================================================
-- USEFUL INDEXES
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_prediction_history_created_at
    ON learning_strategy.prediction_history(created_at);

CREATE INDEX IF NOT EXISTS idx_prediction_history_model_version
    ON learning_strategy.prediction_history(model_version);

CREATE INDEX IF NOT EXISTS idx_prediction_history_validated_action
    ON learning_strategy.prediction_history(validated_action);

CREATE INDEX IF NOT EXISTS idx_incident_observations_created_at
    ON mlops_core.incident_observations(created_at);

CREATE INDEX IF NOT EXISTS idx_incident_observations_action_type
    ON mlops_core.incident_observations(action_type);

CREATE INDEX IF NOT EXISTS idx_model_registry_status
    ON retraining.model_registry(status);

CREATE INDEX IF NOT EXISTS idx_model_registry_model_version
    ON retraining.model_registry(model_version);

CREATE INDEX IF NOT EXISTS idx_deployment_history_created_at
    ON deployment.deployment_history(created_at);

-- ============================================================
-- SEQUENCE ALIGNMENT SAFETY
-- ============================================================

SELECT setval('data_drift.error_signatures_id_seq', COALESCE((SELECT MAX(id) FROM data_drift.error_signatures), 1), false);
SELECT setval('data_drift.log_analyses_id_seq', COALESCE((SELECT MAX(id) FROM data_drift.log_analyses), 1), false);
SELECT setval('deployment.deployment_history_id_seq', COALESCE((SELECT MAX(id) FROM deployment.deployment_history), 1), false);
SELECT setval('learning_strategy.prediction_history_id_seq', COALESCE((SELECT MAX(id) FROM learning_strategy.prediction_history), 1), false);
SELECT setval('mlops_core.incident_observations_id_seq', COALESCE((SELECT MAX(id) FROM mlops_core.incident_observations), 1), false);
SELECT setval('performance_monitor.models_id_seq', COALESCE((SELECT MAX(id) FROM performance_monitor.models), 1), false);
SELECT setval('performance_monitor.model_versions_id_seq', COALESCE((SELECT MAX(id) FROM performance_monitor.model_versions), 1), false);
SELECT setval('performance_monitor.metrics_id_seq', COALESCE((SELECT MAX(id) FROM performance_monitor.metrics), 1), false);
SELECT setval('performance_monitor.alerts_id_seq', COALESCE((SELECT MAX(id) FROM performance_monitor.alerts), 1), false);
SELECT setval('retraining.model_registry_id_seq', COALESCE((SELECT MAX(id) FROM retraining.model_registry), 1), false);


-- ============================================================
-- AIOPS V6 - PREDICTION CONTEXT AND VERIFIED LABEL PROVENANCE
-- ============================================================

ALTER TABLE learning_strategy.prediction_history
    ADD COLUMN IF NOT EXISTS error_code VARCHAR(100),
    ADD COLUMN IF NOT EXISTS target_kind VARCHAR(50),
    ADD COLUMN IF NOT EXISTS target_service_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS label_provenance VARCHAR(50),
    ADD COLUMN IF NOT EXISTS evidence_reference TEXT,
    ADD COLUMN IF NOT EXISTS validated_by VARCHAR(150),
    ADD COLUMN IF NOT EXISTS validated_at TIMESTAMPTZ;