import requests

from app.config import settings


def send_incident_to_root_cause(incident: dict) -> dict:
    """
    Envoie l'incident structuré vers Root Cause Agent.
    Data Drift prépare l'incident, mais Root Cause reste responsable de la prédiction.
    """
    url = f"{settings.root_cause_base_url.rstrip('/')}/predict"

    try:
        response = requests.post(
            url,
            json=incident,
            timeout=settings.http_timeout_seconds,
        )

        try:
            response_body = response.json() if response.content else None
        except Exception:
            response_body = response.text

        return {
            "sent": True,
            "success": response.ok,
            "status_code": response.status_code,
            "url": url,
            "response": response_body,
            "error": None,
        }

    except Exception as exc:
        return {
            "sent": True,
            "success": False,
            "status_code": None,
            "url": url,
            "response": None,
            "error": str(exc),
        }