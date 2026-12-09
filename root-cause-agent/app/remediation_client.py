"""Fail-closed routing of ML recommendations to isolated lab executors.

By default the router is observation-only, and the independent
REMEDIATION_AUTO_TRIGGER=false flag also prevents any HTTP request. All target
identifiers must come from the validated incident contract, never ML classes.
"""
import os
import math
from typing import Any, Dict
from urllib.parse import urlsplit

import requests


# Each action has a fixed execution environment, not chosen by the model.
_ACTION_ROUTES: dict[str, tuple[str, str]] = {
    "RESTART_SERVICE": ("DOCKER_CONTAINER", "docker"),
    "CLEAN_DISK": ("HOST", "host"),
    "RESTART_POD": ("K8S_DEPLOYMENT", "k3s"),
    "SCALE_SERVICE": ("K8S_DEPLOYMENT", "k3s"),
    "SCALE_RESOURCES": ("K8S_DEPLOYMENT", "k3s"),
}
_ROUTE_ENV = {
    "docker": "REMEDIATION_DOCKER_EXECUTOR_BASE_URL",
    "host": "REMEDIATION_HOST_EXECUTOR_BASE_URL",
    "k3s": "REMEDIATION_K3S_EXECUTOR_BASE_URL",
    "alert": "REMEDIATION_ALERT_EXECUTOR_BASE_URL",
}
_ALLOWED_KINDS = {"DOCKER_CONTAINER", "HOST", "K8S_DEPLOYMENT", "K8S_POD"}


def _get_bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"true", "1", "yes", "y"}


def _get_timeout_seconds() -> int:
    try:
        return max(1, min(30, int(os.getenv("HTTP_TIMEOUT_SECONDS", "10"))))
    except ValueError:
        return 10


def _safe_url(base_url: str) -> str | None:
    """Allow only an operator-configured HTTP(S) origin; never a user URL."""
    if not base_url or any(c.isspace() for c in base_url):
        return None
    try:
        parsed = urlsplit(base_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            return None
        _ = parsed.port  # reject malformed ports
    except ValueError:
        return None
    return base_url.rstrip("/") + "/remediate"


def _remediation_min_confidence() -> float | None:
    """Allow operators to tighten the gate, never lower the 80% safety floor."""
    try:
        confidence = float(os.getenv("REMEDIATION_MIN_CONFIDENCE", "0.80"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(confidence) or not 0.80 <= confidence <= 1.0:
        return None
    return confidence


def _plan(incident_data: Dict[str, Any], prediction_result: Dict[str, Any]) -> Dict[str, Any]:
    action = str(prediction_result.get("recommended_action") or "").strip().upper()
    kind = str(incident_data.get("target_kind") or "").strip().upper()
    target = str(incident_data.get("target_service_name") or "").strip()
    incident_id = str(incident_data.get("id") or "").strip()
    decision = str(prediction_result.get("decision_status") or "").strip().upper()

    try:
        confidence = float(prediction_result.get("confidence"))
    except (TypeError, ValueError):
        confidence = -1.0

    payload = {
        "incident_id": incident_id or None,
        "source": incident_data.get("source"),
        "worker_id": incident_data.get("worker_id"),
        "service_name": target or None,
        "ml_service_type": incident_data.get("service_name"),
        "target_kind": kind or None,
        "recommended_action": action,
        "confidence": confidence,
        "decision_status": decision,
        "model_version": prediction_result.get("model_version"),
        "model_name": prediction_result.get("model_name"),
    }
    plan: Dict[str, Any] = {"route": None, "route_configured": False,
                            "reason": None, "request_body": payload}

    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        plan["reason"] = "INVALID_CONFIDENCE"
        return plan

    if action == "NO_ACTION":
        plan["reason"] = "NO_ACTION"
        return plan
    if action == "ALERT_ADMIN":
        if kind not in _ALLOWED_KINDS:
            plan["reason"] = "TARGET_KIND_REQUIRED"
            return plan
        route = "alert"
        if decision not in {"CONFIDENT", "LOW_CONFIDENCE", "AMBIGUOUS"}:
            plan["reason"] = "DECISION_STATUS_NOT_ALLOWED"
            return plan
    elif action in _ACTION_ROUTES:
        required_kind, route = _ACTION_ROUTES[action]
        if kind != required_kind:
            plan["reason"] = "TARGET_KIND_MISMATCH"
            return plan
        min_confidence = _remediation_min_confidence()
        if min_confidence is None:
            plan["reason"] = "INVALID_MIN_CONFIDENCE_CONFIG"
            return plan
        if decision != "CONFIDENT" or confidence < min_confidence:
            plan["reason"] = "LOW_OR_AMBIGUOUS_CONFIDENCE"
            return plan
    else:
        plan["reason"] = "UNSUPPORTED_ACTION"
        return plan

    if not incident_id:
        plan["reason"] = "INCIDENT_ID_REQUIRED"
        return plan
    if not target or target.upper() in {"API", "WEB", "DB", "CACHE", "STORAGE"}:
        plan["reason"] = "REAL_TARGET_REQUIRED"
        return plan
    if (kind == "K8S_POD" and action == "ALERT_ADMIN"):
        # For alerts, a stable Deployment target is preferred to an ephemeral Pod.
        plan["reason"] = "STABLE_TARGET_REQUIRED"
        return plan

    plan["route"] = route
    plan["route_configured"] = bool(_safe_url(os.getenv(_ROUTE_ENV[route], "")))
    return plan


def trigger_remediation(incident_data: Dict[str, Any],
                        prediction_result: Dict[str, Any]) -> Dict[str, Any]:
    plan = _plan(incident_data, prediction_result)
    response_base = {
        "triggered": False,
        "success": False,
        "route": plan["route"],
        "route_configured": plan["route_configured"],
        "request_body": plan["request_body"],
    }
    if plan["reason"]:
        return {**response_base, "reason": plan["reason"]}

    if not _get_bool_env("REMEDIATION_AUTO_TRIGGER", default=False):
        return {**response_base, "reason": "AUTO_TRIGGER_DISABLED"}

    if os.getenv("REMEDIATION_ROUTING_MODE", "observe").strip().lower() != "dispatch":
        return {**response_base, "reason": "ROUTING_OBSERVATION_ONLY"}

    route = plan["route"]
    url = _safe_url(os.getenv(_ROUTE_ENV[route], ""))
    if not url:
        return {**response_base, "reason": "EXECUTOR_URL_NOT_CONFIGURED"}

    try:
        response = requests.post(url, json=plan["request_body"], timeout=_get_timeout_seconds())
        try:
            response_body = response.json() if response.content else None
        except ValueError:
            response_body = response.text

        # Executor can return HTTP 200 with a domain-level REJECTED/FAILED.
        accepted = isinstance(response_body, dict) and response_body.get("status") in {
            "SUCCESS", "DRY_RUN", "SKIPPED"
        }
        success = response.ok and accepted
        return {
            **response_base,
            "triggered": True,
            "success": success,
            "status_code": response.status_code,
            "url": url,
            "response": response_body,
            "error": None if success else "EXECUTOR_REJECTED_OR_FAILED",
        }
    except requests.RequestException as exc:
        # Unknown delivery state: never retry automatically with a fresh incident_id.
        return {
            **response_base,
            "triggered": True,
            "success": False,
            "status_code": None,
            "url": url,
            "response": None,
            "error": type(exc).__name__,
            "reason": "DELIVERY_OUTCOME_UNKNOWN_NO_AUTO_RETRY",
        }
