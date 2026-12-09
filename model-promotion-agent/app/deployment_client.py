import os
from typing import Any, Dict, Optional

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


def trigger_deployment(
    model_version: str,
    deployed_by: Optional[str] = None,
    notes: Optional[str] = None,
    force: bool = False,
    verify_after_reload: bool = True,
) -> Dict[str, Any]:
    """
    Appelle Deployment Agent après une promotion réussie.

    Model Promotion Agent valide et active le modèle.
    Deployment Agent reste responsable du déploiement vers Root Cause Agent.
    """

    enabled = _get_bool_env("DEPLOYMENT_AUTO_TRIGGER", default=True)

    if not enabled:
        return {
            "triggered": False,
            "success": False,
            "reason": "Deployment auto trigger is disabled",
        }

    base_url = os.getenv(
        "DEPLOYMENT_BASE_URL",
        "http://deployment-agent:8004",
    ).rstrip("/")

    url = f"{base_url}/deployment/deploy"

    payload = {
        "model_version": model_version,
        "deployed_by": deployed_by or "model-promotion-agent",
        "notes": notes or "Automatic deployment after successful model promotion.",
        "force": force,
        "verify_after_reload": verify_after_reload,
    }

    try:
        response = requests.post(
            url,
            json=payload,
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
            "request_body": payload,
            "response": response_body,
            "error": None if response.ok else "Deployment request failed",
        }

    except Exception as exc:
        return {
            "triggered": True,
            "success": False,
            "status_code": None,
            "url": url,
            "request_body": payload,
            "response": None,
            "error": repr(exc),
        }