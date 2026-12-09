import os
from typing import Any, Dict, Optional

import requests

from app.config import AgentConfig
from app.schemas import LearningStrategyResult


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


def should_trigger_retraining(result: LearningStrategyResult) -> bool:
    return result.strategy in {
        "RETRAIN_WITH_UPDATED_DATASET",
        "HYPERPARAMETER_TUNING_REQUIRED",
        "TRAIN_FROM_SCRATCH",
        "MODEL_COMPARISON_REQUIRED",
    }


def trigger_retraining(
    result: LearningStrategyResult,
    config: AgentConfig,
    max_rows: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Appelle Retrain Agent quand Learning Strategy décide qu'un retraining est nécessaire.
    Learning Strategy décide, mais Retrain Agent reste responsable de l'entraînement.
    """

    enabled = _get_bool_env("RETRAIN_AUTO_TRIGGER", default=False)

    if not enabled:
        return {
            "triggered": False,
            "success": False,
            "reason": "Retrain auto trigger is disabled",
        }

    if not should_trigger_retraining(result):
        return {
            "triggered": False,
            "success": False,
            "reason": f"Strategy {result.strategy} does not require retraining.",
        }

    base_url = os.getenv("RETRAIN_BASE_URL", "http://retrain-agent:8002").rstrip("/")
    url = f"{base_url}/retrain/run"

    payload = {
        "strategy": result.strategy,
        "current_model_version": config.current_model_version,
        "next_model_version": result.recommended_next_model_version,
        "max_rows": max_rows or config.max_history_rows,
        "min_validated_samples": config.min_validated_samples,
        "test_size": 0.2,
        "random_state": 42,
        "enable_model_comparison": result.requires_model_comparison,
        "save_artifacts": True,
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