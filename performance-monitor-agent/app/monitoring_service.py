from typing import Tuple, List, Dict, Any
from settings import THRESHOLDS


def _evaluate_metric(value, warn_threshold, crit_threshold, higher_is_worse: bool) -> str:
    if value is None:
        return "HEALTHY"
    if higher_is_worse:
        if value >= crit_threshold:
            return "CRITICAL"
        if value >= warn_threshold:
            return "WARNING"
    else:
        if value <= crit_threshold:
            return "CRITICAL"
        if value <= warn_threshold:
            return "WARNING"
    return "HEALTHY"


def analyze_metrics(
    accuracy: float | None,
    latency_ms: float | None,
    business_errors: int | None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Compare les métriques aux seuils chargés depuis YAML/env.
    Plus besoin de passer un objet Threshold en paramètre.
    """
    t = THRESHOLDS  # alias court
    alerts_to_create = []
    statuses = []

    # Accuracy
    acc_status = _evaluate_metric(accuracy, t.accuracy_warning, t.accuracy_critical, higher_is_worse=False)
    statuses.append(acc_status)
    if acc_status != "HEALTHY":
        alerts_to_create.append({
            "alert_type": "accuracy",
            "severity":   acc_status,
            "message":    f"Accuracy {accuracy:.3f} — seuil {acc_status}: {t.accuracy_critical if acc_status == 'CRITICAL' else t.accuracy_warning}",
        })

    # Latency
    lat_status = _evaluate_metric(latency_ms, t.latency_ms_warning, t.latency_ms_critical, higher_is_worse=True)
    statuses.append(lat_status)
    if lat_status != "HEALTHY":
        alerts_to_create.append({
            "alert_type": "latency",
            "severity":   lat_status,
            "message":    f"Latency {latency_ms:.1f}ms — seuil {lat_status}: {t.latency_ms_critical if lat_status == 'CRITICAL' else t.latency_ms_warning}ms",
        })

    # Business errors
    be_status = _evaluate_metric(business_errors, t.business_errors_warning, t.business_errors_critical, higher_is_worse=True)
    statuses.append(be_status)
    if be_status != "HEALTHY":
        alerts_to_create.append({
            "alert_type": "business_errors",
            "severity":   be_status,
            "message":    f"Business errors {business_errors} — seuil {be_status}: {t.business_errors_critical if be_status == 'CRITICAL' else t.business_errors_warning}",
        })

    priority = {"CRITICAL": 2, "WARNING": 1, "HEALTHY": 0}
    global_status = max(statuses, key=lambda s: priority.get(s, 0))

    return global_status, alerts_to_create