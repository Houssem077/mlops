from typing import Any, Dict

import requests

from app.config import AgentConfig
from app.schemas import RootCauseCallResult


class RootCauseClient:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.base_url = config.root_cause_base_url
        self.timeout = config.root_cause_timeout_seconds

    def reload_model(self) -> RootCauseCallResult:
        try:
            response = requests.post(
                f"{self.base_url}/model/reload",
                timeout=self.timeout,
            )

            data = self._safe_json(response)

            return RootCauseCallResult(
                success=response.ok,
                status_code=response.status_code,
                response=data,
                error=None if response.ok else response.text,
            )

        except Exception as exc:
            return RootCauseCallResult(
                success=False,
                status_code=None,
                response={},
                error=repr(exc),
            )

    def health(self) -> RootCauseCallResult:
        try:
            response = requests.get(
                f"{self.base_url}/health",
                timeout=self.timeout,
            )

            data = self._safe_json(response)

            return RootCauseCallResult(
                success=response.ok,
                status_code=response.status_code,
                response=data,
                error=None if response.ok else response.text,
            )

        except Exception as exc:
            return RootCauseCallResult(
                success=False,
                status_code=None,
                response={},
                error=repr(exc),
            )

    @staticmethod
    def _safe_json(response: requests.Response) -> Dict[str, Any]:
        try:
            data = response.json()

            if isinstance(data, dict):
                return data

            return {"value": data}

        except Exception:
            return {"raw_response": response.text}