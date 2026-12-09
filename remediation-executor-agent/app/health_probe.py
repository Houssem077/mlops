"""Whitelisted HTTP health probes (never accepts an arbitrary URL from a request).

A 200 response with the JSON boolean true from FastAPI /health-check/ is healthy.
HEALTHY is not proof that the triggering incident's root cause is resolved.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from app.config import settings


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class TargetHealthProbe:
    def __init__(self, targets=None, getter=None, sleeper=None):
        if targets is None:
            try:
                targets = json.loads(settings.healthcheck_targets_json)
            except json.JSONDecodeError as exc:
                raise ValueError("HEALTHCHECK_TARGETS_JSON must contain a JSON object") from exc
        if not isinstance(targets, dict):
            raise ValueError("HEALTHCHECK_TARGETS_JSON must contain a JSON object")
        for service, url in targets.items():
            if not isinstance(service, str) or not isinstance(url, str):
                raise ValueError("Healthcheck target mapping must be string:string")
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                raise ValueError("Healthcheck URL must be HTTP(S) without credentials or fragments")
        self.targets = targets
        self.getter = getter or httpx.get
        self.sleeper = sleeper or time.sleep

    def configured(self, service_name: str) -> bool:
        return service_name in self.targets

    def probe(self, service_name: str) -> dict:
        url = self.targets.get(service_name)
        stamp = now_utc()
        if not url:
            return {"status": "ERROR", "observed_at": stamp, "reason": "TARGET_NOT_CONFIGURED"}
        try:
            # No redirect following, no environment proxy, bounded timeout.
            response = self.getter(url, timeout=settings.healthcheck_timeout_seconds,
                                   follow_redirects=False, trust_env=False)
        except (httpx.RequestError, TimeoutError, OSError) as exc:
            return {"status": "ERROR", "observed_at": stamp, "reason": type(exc).__name__}
        try:
            json_is_true = response.json() is True
        except (ValueError, TypeError):
            json_is_true = False
        healthy = response.status_code == 200 and json_is_true
        return {"status": "HEALTHY" if healthy else "UNHEALTHY", "observed_at": stamp,
                "http_status": response.status_code,
                "reason": "HTTP_200_JSON_TRUE" if healthy else "EXPECTED_HTTP_200_JSON_TRUE"}

    def after_action(self, service_name: str) -> dict:
        attempts = max(1, min(settings.healthcheck_attempts, 20))
        last = None
        all_errors = True
        for i in range(attempts):
            if i:
                self.sleeper(max(0.0, settings.healthcheck_interval_seconds))
            current = self.probe(service_name)
            current["attempts"] = i + 1
            if current["status"] == "HEALTHY":
                return current
            if current["status"] != "ERROR":
                all_errors = False
            last = current
        if last is None:
            return {"status": "ERROR", "reason": "NO_PROBES"}
        # A mixture of connection failures and non-healthy responses is not healthy.
        last["status"] = "ERROR" if all_errors else "UNHEALTHY"
        return last
