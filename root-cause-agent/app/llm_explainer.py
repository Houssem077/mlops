import json
import logging
import os
from typing import Any, Dict

import requests


logger = logging.getLogger(__name__)


class LLMExplainer:
    """
    Generates a natural-language explanation for the ML prediction.

    Important:
    - The LLM does not decide the action.
    - The LLM does not modify the predicted action.
    - If the LLM is disabled or unavailable, the controlled fallback explanation is used.
    """

    def __init__(self) -> None:
        self.enabled = self._get_bool("LLM_ENABLED", default=False)
        self.provider = os.getenv("LLM_PROVIDER", "ollama").strip().lower()

        self.base_url = os.getenv(
            "LLM_BASE_URL",
            "http://localhost:11434",
        ).strip().rstrip("/")

        self.model = os.getenv("LLM_MODEL", "llama3.2").strip()

        self.timeout = self._get_int("LLM_TIMEOUT_SECONDS", default=20)
        self.temperature = self._get_float("LLM_TEMPERATURE", default=0.2)
        self.num_predict = self._get_int("LLM_NUM_PREDICT", default=180)

    @staticmethod
    def _get_bool(name: str, default: bool = False) -> bool:
        value = os.getenv(name)

        if value is None:
            return default

        return value.strip().lower() in {"true", "1", "yes", "y"}

    @staticmethod
    def _get_int(name: str, default: int) -> int:
        value = os.getenv(name)

        if value is None:
            return default

        try:
            return int(value)
        except ValueError:
            return default

    @staticmethod
    def _get_float(name: str, default: float) -> float:
        value = os.getenv(name)

        if value is None:
            return default

        try:
            return float(value)
        except ValueError:
            return default

    def generate(
        self,
        incident: Dict[str, Any],
        prediction: Dict[str, Any],
        fallback_explanation: str,
    ) -> str:
        if not self.enabled:
            return fallback_explanation

        if self.provider != "ollama":
            logger.warning(
                "Unsupported LLM provider '%s'. Using fallback explanation.",
                self.provider,
            )
            return fallback_explanation

        try:
            explanation = self._generate_with_ollama(
                incident=incident,
                prediction=prediction,
                fallback_explanation=fallback_explanation,
            )

            if not explanation:
                return fallback_explanation

            return explanation

        except Exception as exc:
            logger.warning(
                "LLM explanation generation failed. Using fallback explanation. Error=%r",
                exc,
            )
            return fallback_explanation

    def _generate_with_ollama(
        self,
        incident: Dict[str, Any],
        prediction: Dict[str, Any],
        fallback_explanation: str,
    ) -> str:
        prompt = self._build_prompt(
            incident=incident,
            prediction=prediction,
            fallback_explanation=fallback_explanation,
        )

        response = requests.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": self.temperature,
                    "num_predict": self.num_predict,
                },
            },
            timeout=self.timeout,
        )

        response.raise_for_status()

        data = response.json()
        explanation = str(data.get("response", "")).strip()

        if not explanation:
            return fallback_explanation

        return self._clean_explanation(explanation)

    @staticmethod
    def _clean_explanation(explanation: str) -> str:
        explanation = explanation.strip()

        # Remove common unnecessary prefixes if the model adds them.
        unwanted_prefixes = [
            "Final explanation:",
            "Explanation:",
            "Response:",
        ]

        for prefix in unwanted_prefixes:
            if explanation.lower().startswith(prefix.lower()):
                explanation = explanation[len(prefix):].strip()

        return explanation

    @staticmethod
    def _build_prompt(
        incident: Dict[str, Any],
        prediction: Dict[str, Any],
        fallback_explanation: str,
    ) -> str:
        incident_context = {
            "source": incident.get("source"),
            "service_name": incident.get("service_name"),
            "anomaly_type": incident.get("anomaly_type"),
            "severity": incident.get("severity"),
            "cpu_usage_percent": incident.get("cpu_usage_percent"),
            "memory_usage_percent": incident.get("memory_usage_percent"),
            "disk_usage_percent": incident.get("disk_usage_percent"),
            "network_in_kb": incident.get("network_in_kb"),
            "network_out_kb": incident.get("network_out_kb"),
            "anomaly_duration_sec": incident.get("anomaly_duration_sec"),
        }

        prediction_context = {
            "recommended_action": prediction.get("recommended_action"),
            "confidence": prediction.get("confidence"),
            "decision_status": prediction.get("decision_status"),
            "second_action": prediction.get("second_action"),
            "second_probability": prediction.get("second_probability"),
            "margin": prediction.get("margin"),
            "probabilities": prediction.get("probabilities"),
        }

        return f"""
You are an AIOps assistant.

Your task is to explain the ML model prediction clearly.
The ML model has already made the decision.
You are NOT allowed to change the predicted action.
You are NOT allowed to recommend another action.
Do not invent information.
Use only the provided incident metrics and prediction result.
Write a short explanation in English with 2 or 3 sentences maximum.

Prediction result:
{json.dumps(prediction_context, indent=2)}

Incident metrics:
{json.dumps(incident_context, indent=2)}

Controlled fallback explanation:
{fallback_explanation}

Final explanation:
""".strip()