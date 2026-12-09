import os
from typing import Any, Dict

import requests


def _get_bool_env(name: str, default: bool = True) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {"true", "1", "yes", "y"}


def _get_timeout_seconds() -> int:
    value = os.getenv("HTTP_TIMEOUT_SECONDS", "30")

    try:
        return int(value)
    except ValueError:
        return 30


def _safe_float(value: Any, default: float) -> float:
    if value is None:
        return default

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _map_severity(severity: str) -> str:
    normalized = (severity or "").upper()

    if normalized == "CRITICAL":
        return "Critical"

    if normalized == "WARNING":
        return "High"

    return "Medium"


def build_root_cause_incident_from_alert(
    alert: Any,
    metric: Any,
    model_version: Any,
) -> Dict[str, Any]:
    """
    Transforme une alerte Performance Monitor en incident Root Cause.

    Ici, l'incident ne vient pas d'une VM mais d'une dégradation de performance modèle.
    Les valeurs numériques sont donc des valeurs représentatives.
    Plus tard, on peut les remplacer par des métriques réelles.
    """
    alert_id = getattr(alert, "id", None)
    alert_type = getattr(alert, "alert_type", "performance_alert")
    severity = getattr(alert, "severity", "WARNING")
    message = getattr(alert, "message", "")

    metric_id = getattr(metric, "id", None)
    latency_ms = getattr(metric, "latency_ms", None)
    business_errors = getattr(metric, "business_errors", None)
    request_count = getattr(metric, "request_count", None)

    version_value = getattr(model_version, "version", "unknown")

    if alert_id is not None:
        incident_id = str(900000000 + int(alert_id))
    elif metric_id is not None:
        incident_id = str(800000000 + int(metric_id))
    else:
        incident_id = None

    anomaly_type = "Performance"
    error_code = f"PERF_{str(alert_type).upper()}"

    if alert_type == "business_errors":
        anomaly_type = "Application"
    elif alert_type == "latency":
        anomaly_type = "Network"
    elif alert_type == "accuracy":
        anomaly_type = "ModelPerformance"

    return {
        "id": incident_id,
        "source": "PerformanceMonitor",
        "worker_id": f"model_version_{version_value}",
        "service_name": "ModelPerformance",
        "anomaly_type": anomaly_type,
        "severity": _map_severity(severity),
        "error_code": error_code,
        "cpu_usage_percent": 70.0 if alert_type == "business_errors" else 50.0,
        "memory_usage_percent": 50.0,
        "disk_usage_percent": 50.0,
        "network_in_kb": _safe_float(request_count, 1000.0),
        "network_out_kb": _safe_float(latency_ms, 1000.0),
        "anomaly_duration_sec": 60,
    }


def trigger_root_cause_from_alert(
    alert: Any,
    metric: Any,
    model_version: Any,
) -> Dict[str, Any]:
    """
    Envoie une alerte Performance Monitor vers Root Cause Agent.
    Root Cause fera ensuite la prédiction et déclenchera Learning Strategy.
    """
    enabled = _get_bool_env("ROOT_CAUSE_AUTO_TRIGGER", default=True)

    incident = build_root_cause_incident_from_alert(
        alert=alert,
        metric=metric,
        model_version=model_version,
    )

    if not enabled:
        return {
            "triggered": False,
            "success": False,
            "reason": "Root Cause auto trigger is disabled",
            "incident": incident,
        }

    base_url = os.getenv(
        "ROOT_CAUSE_BASE_URL",
        "http://root-cause-agent:8000",
    ).rstrip("/")

    url = f"{base_url}/predict"

    try:
        response = requests.post(
            url,
            json=incident,
            timeout=_get_timeout_seconds(),
        )

        try:
            response_body = response.json() if response.content else None
        except Exception:
            response_body = response.text

        return {
            "triggered": True,
            "success": response.ok,
            "status_code": response.status_code,
            "url": url,
            "incident": incident,
            "response": response_body,
            "error": None if response.ok else "Root Cause request failed",
        }

    except Exception as exc:
        return {
            "triggered": True,
            "success": False,
            "status_code": None,
            "url": url,
            "incident": incident,
            "response": None,
            "error": repr(exc),
        }