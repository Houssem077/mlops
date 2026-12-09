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


def trigger_learning_strategy(
    model_version: Optional[str] = None,
    max_rows: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Appelle Learning Strategy Agent après une prédiction Root Cause.

    Root Cause ne décide pas le retraining.
    Il informe seulement Learning Strategy qu'une nouvelle prédiction existe.
    """

    enabled = _get_bool_env("LEARNING_STRATEGY_AUTO_TRIGGER", default=True)

    if not enabled:
        return {
            "triggered": False,
            "success": False,
            "reason": "Learning Strategy auto trigger is disabled",
        }

    base_url = os.getenv(
        "LEARNING_STRATEGY_BASE_URL",
        "http://learning-strategy-agent:8001",
    ).rstrip("/")

    url = f"{base_url}/strategy/analyze"

    payload: Dict[str, Any] = {}

    # Par défaut on n'envoie pas model_version pour garder le comportement actuel.
    # Si tu veux filtrer plus tard par version, on pourra l'activer.
    if model_version:
        payload["model_version"] = model_version

    if max_rows:
        payload["max_rows"] = max_rows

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
            "error": None,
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