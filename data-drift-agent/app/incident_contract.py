"""Convertit un log enrichi en incident conforme au pipeline Extra Trees v5.

Aucune mesure par défaut n'est inventée. Les compteurs Docker cumulés ne sont
pas convertis arbitrairement en trafic sur une fenêtre de mesure.
"""
import hashlib
import json
import math
import os
import re
from typing import Any

SERVICE_CATEGORIES = {"API", "WEB", "DB", "CACHE", "STORAGE"}
SOURCE_CATEGORIES = {"SERVER", "FIREWALL", "CLOUD", "DATABASE", "ROUTER", "ENDPOINT"}
ANOMALY_CATEGORIES = {"APPLICATION", "NETWORK", "DATABASE", "SECURITY", "STORAGE", "SYSTEM"}
SEVERITY_CATEGORIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}


def _number(raw: dict, field: str, aliases: tuple[str, ...], issues: list[str], *, percent=False, integer=False):
    for k in (field, *aliases):
        value = raw.get(k)
        if value is None or value == "":
            continue
        try:
            v = float(value)
            if not math.isfinite(v) or v < 0 or (percent and v > 100) or (integer and not v.is_integer()):
                raise ValueError("out of range")
            return int(v) if integer else round(v, 5)
        except (ValueError, TypeError):
            issues.append(f"{field}: invalid value in {k}")
            return None
    issues.append(f"{field}: missing measurement")
    return None


def _normalize_error_code(raw: dict, fallback: str) -> str:
    code = str(raw.get("error_code") or raw.get("error_type") or fallback or "").strip().upper()
    code = re.sub(r"^HTTP[_ -]?(\d{3})$", r"\1", code)
    code = re.sub(r"^(\d+)\.0$", r"\1", code)
    return code


def _anomaly_type(raw: dict, code: str, message: str) -> str:
    candidate = str(raw.get("anomaly_type") or "").strip().upper()
    if candidate in ANOMALY_CATEGORIES:
        return candidate
    # Avoid interpreting 'in-memory state' as resource exhaustion.
    text = re.sub(r"\bIN[-\s]+MEMORY\b", "", (code + " " + message).upper())
    if any(k in text for k in ("SECURITY", "UNAUTHORIZED", "AUTHORIZATION")):
        return "SECURITY"
    if any(k in text for k in ("POSTGRES", "DATABASE", "SQL", "DB_TIMEOUT")):
        return "DATABASE"
    if any(k in text for k in ("DISK", "STORAGE", "IO_ERROR")):
        return "STORAGE"
    if any(k in text for k in ("MEMORY", "OOM", "CPU")):
        return "SYSTEM"
    if any(k in text for k in ("NETWORK", "TIMEOUT", "CONNECTION")):
        return "NETWORK"
    return "APPLICATION"


def _service_category(raw: dict, real_name: str, issues: list[str]) -> str | None:
    explicit = str(raw.get("ml_service_type") or "").strip().upper()
    if explicit:
        if explicit not in SERVICE_CATEGORIES:
            issues.append("ml_service_type: unknown ML category")
            return None
        return explicit
    if real_name.upper() in SERVICE_CATEGORIES:
        return real_name.upper()
    try:
        mapping = json.loads(os.getenv("ML_SERVICE_TYPE_MAP", "{}"))
        if not isinstance(mapping, dict):
            raise ValueError("not an object")
    except (ValueError, TypeError):
        issues.append("ML_SERVICE_TYPE_MAP: invalid JSON mapping")
        return None
    cat = str(mapping.get(real_name) or "").strip().upper()
    if cat in SERVICE_CATEGORIES:
        return cat
    issues.append(f"service_name: no ML category mapping for Docker container {real_name!r}")
    return None


def _incident_id(raw: dict, fingerprint: str) -> str:
    container = raw.get("container") if isinstance(raw.get("container"), dict) else {}
    log = raw.get("log") if isinstance(raw.get("log"), dict) else {}
    unique = "|".join(str(v) for v in (
        fingerprint, raw.get("incident_id", ""), raw.get("@timestamp", ""),
        container.get("id", ""), log.get("offset", ""), raw.get("message", "")
    ))
    number = int.from_bytes(hashlib.sha256(unique.encode()).digest()[:8], "big")
    return str(number % (2**63 - 2) + 1)


def build_incident_from_enriched_log(raw: dict[str, Any], extracted: dict[str, Any],
                                     error_type: str, normalized_message: str,
                                     fingerprint: str) -> tuple[dict[str, Any] | None, list[str]]:
    issues: list[str] = []
    if str(raw.get("enrichment_status", "")).upper() != "SUCCESS":
        issues.append("enrichment_status: SUCCESS required")

    real_name = str(raw.get("container_name") or raw.get("service_name") or extracted.get("service") or "").strip()
    if not real_name:
        issues.append("target_service_name: missing actual container name")
    service_type = _service_category(raw, real_name, issues)

    cpu = _number(raw, "cpu_usage_percent", ("cpu_usage",), issues, percent=True)
    memory = _number(raw, "memory_usage_percent", ("ram_usage", "memory_usage"), issues, percent=True)
    disk = _number(raw, "disk_usage_percent", ("storage_usage",), issues, percent=True)
    network_in = _number(raw, "network_in_kb", (), issues)
    network_out = _number(raw, "network_out_kb", (), issues)
    duration = _number(raw, "anomaly_duration_sec", (), issues, integer=True)
    if network_in is None and any(k in raw for k in ("network_in", "network_in_bytes")):
        issues.append("network_in_bytes: Docker counter is cumulative; need window-delta in KB")
    if network_out is None and any(k in raw for k in ("network_out", "network_out_bytes")):
        issues.append("network_out_bytes: Docker counter is cumulative; need window-delta in KB")

    code = _normalize_error_code(raw, error_type)
    if code in {"", "UNKNOWN", "UNKNOWNERROR", "UNKNOWN_ERROR", "NAN", "NONE", "NULL"}:
        issues.append("error_code: no usable code could be extracted")

    source = str(raw.get("ml_source_type") or "").strip().upper()
    if source and source not in SOURCE_CATEGORIES:
        issues.append("ml_source_type: unknown ML category")
    if not source:
        # Filebeat is collecting application logs on a server; worker_id is a machine, not a model source.
        source = "SERVER"

    sev = str(raw.get("severity") or "HIGH").strip().upper()
    if sev not in SEVERITY_CATEGORIES:
        issues.append("severity: not one of LOW/MEDIUM/HIGH/CRITICAL")
    anomaly = _anomaly_type(raw, code, normalized_message)

    if issues:
        return None, issues

    return {
        "id": _incident_id(raw, fingerprint),
        "source": source,
        "worker_id": str(raw.get("worker_id") or extracted.get("host") or "worker"),
        "service_name": service_type,  # Catégorie attendue par Extra Trees
        "target_service_name": real_name,  # Référence Docker, jamais une catégorie ML
        "target_kind": "DOCKER_CONTAINER",  # Source: Filebeat + Docker Enricher, not user-provided data
        "anomaly_type": anomaly,
        "severity": sev,
        "error_code": code,
        "cpu_usage_percent": cpu,
        "memory_usage_percent": memory,
        "disk_usage_percent": disk,
        "network_in_kb": network_in,
        "network_out_kb": network_out,
        "anomaly_duration_sec": duration,
    }, []
