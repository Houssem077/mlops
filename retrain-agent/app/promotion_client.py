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


def trigger_model_promotion(
    model_version: str,
    approved_by: str = "retrain-agent",
    notes: Optional[str] = None,
    activate: bool = True,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Appelle Model Promotion Agent après un retraining réussi.

    Retrain Agent entraîne et sauvegarde le candidat.
    Model Promotion Agent reste responsable de l'évaluation et de la promotion.
    """

    enabled = _get_bool_env("PROMOTION_AUTO_TRIGGER", default=True)

    if not enabled:
        return {
            "triggered": False,
            "success": False,
            "reason": "Promotion auto trigger is disabled",
        }

    base_url = os.getenv(
        "MODEL_PROMOTION_BASE_URL",
        "http://model-promotion-agent:8003",
    ).rstrip("/")

    evaluate_url = f"{base_url}/promotion/evaluate"
    promote_url = f"{base_url}/promotion/promote"

    evaluation_payload = {
        "model_version": model_version,
        "force": force,
    }

    try:
        evaluation_response = requests.post(
            evaluate_url,
            json=evaluation_payload,
            timeout=_get_timeout_seconds(),
        )

        try:
            evaluation_body = (
                evaluation_response.json()
                if evaluation_response.content
                else None
            )
        except Exception:
            evaluation_body = evaluation_response.text

        if not evaluation_response.ok:
            return {
                "triggered": True,
                "success": False,
                "stage": "evaluate",
                "evaluation": {
                    "status_code": evaluation_response.status_code,
                    "url": evaluate_url,
                    "request_body": evaluation_payload,
                    "response": evaluation_body,
                },
                "promotion": None,
                "error": "Model evaluation request failed",
            }

        approved = bool(evaluation_body.get("approved")) if isinstance(evaluation_body, dict) else False

        if not approved:
            return {
                "triggered": True,
                "success": False,
                "stage": "evaluate",
                "evaluation": {
                    "status_code": evaluation_response.status_code,
                    "url": evaluate_url,
                    "request_body": evaluation_payload,
                    "response": evaluation_body,
                },
                "promotion": None,
                "error": "Candidate model was not approved by promotion policy",
            }

        promotion_payload = {
            "model_version": model_version,
            "approved_by": approved_by,
            "notes": notes or "Automatic promotion triggered by Retrain Agent.",
            "activate": activate,
            "force": force,
        }

        promotion_response = requests.post(
            promote_url,
            json=promotion_payload,
            timeout=_get_timeout_seconds(),
        )

        try:
            promotion_body = (
                promotion_response.json()
                if promotion_response.content
                else None
            )
        except Exception:
            promotion_body = promotion_response.text

        return {
            "triggered": True,
            "success": promotion_response.ok,
            "stage": "promote",
            "evaluation": {
                "status_code": evaluation_response.status_code,
                "url": evaluate_url,
                "request_body": evaluation_payload,
                "response": evaluation_body,
            },
            "promotion": {
                "status_code": promotion_response.status_code,
                "url": promote_url,
                "request_body": promotion_payload,
                "response": promotion_body,
            },
            "error": None if promotion_response.ok else "Model promotion request failed",
        }

    except Exception as exc:
        return {
            "triggered": True,
            "success": False,
            "stage": "exception",
            "evaluation": None,
            "promotion": None,
            "error": repr(exc),
        }