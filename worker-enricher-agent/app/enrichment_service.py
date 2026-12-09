import hashlib
import shutil
import time
from datetime import datetime
from typing import Any, Dict, Optional

import docker
from docker.errors import NotFound

from app.config import settings
from app.schemas import EnrichmentResponse
from app.telemetry_tracker import TelemetryTracker


class WorkerEnrichmentService:
    def __init__(self) -> None:
        self.docker_client = docker.from_env()
        self.telemetry_tracker = TelemetryTracker(
            settings.telemetry_db_path,
            min_window_seconds=settings.network_min_window_seconds,
            max_window_seconds=settings.network_max_window_seconds,
            incident_gap_seconds=settings.incident_gap_seconds,
        )

    def enrich(self, event: Dict[str, Any]) -> EnrichmentResponse:
        enriched_at = datetime.utcnow()

        container_ref = self._extract_container_reference(event)

        if not container_ref:
            enriched_event = self._build_base_event(
                event=event,
                service_name="unknown-service",
                container_found=False,
                error="Container name/id not found in event.",
            )

            return EnrichmentResponse(
                status="PARTIAL",
                enriched=True,
                message="Event enriched partially without Docker container metrics.",
                event=enriched_event,
                details={"error": "Container name/id not found in event."},
                enriched_at=enriched_at,
            )

        try:
            container = self.docker_client.containers.get(container_ref)
            container.reload()

            stats = container.stats(stream=False)

            service_name = self._resolve_service_name(event, container.name)

            service_ip = self._extract_container_ip(container.attrs)

            cpu_usage = self._calculate_cpu_percent(stats)
            memory_usage = self._calculate_memory_percent(stats)
            network_bytes = self._calculate_network_bytes(stats)
            network_in, network_out = network_bytes if network_bytes is not None else (None, None)
            storage_usage = self._calculate_storage_percent()

            message = str(event.get("message", ""))
            error_type = event.get("error_type") or self._detect_error_type(message)
            code = str(event.get("error_code") or error_type).strip().upper()
            # Distinguish generic log messages so unrelated errors are not merged.
            if code in {"GENERIC_ERROR", "UNKNOWN"}:
                code = code + ":" + hashlib.sha256(message.strip().encode("utf-8")).hexdigest()[:16]
            measurement = self.telemetry_tracker.observe(
                container_id=container.id,
                error_key=code,
                rx_bytes=network_in,
                tx_bytes=network_out,
                observed_at=time.time(),
            )
            complete = (measurement.network_in_kb is not None
                        and measurement.network_out_kb is not None
                        and measurement.anomaly_duration_sec is not None)
            enriched_event = dict(event)

            enriched_event.update(
                {
                    "incident_id": event.get("incident_id") or self._build_incident_id(event, container.name),
                    "worker_id": event.get("worker_id") or settings.worker_id,
                    "worker_ip": settings.worker_ip,
                    "service_name": service_name,
                    "service_ip": service_ip,
                    "container_id": container.id,
                    "container_name": container.name,
                    "container_image": self._extract_image_name(event, container),
                    "container_status": container.status,
                    "error_type": error_type,
                    "severity": event.get("severity") or self._detect_severity(message),
                    "cpu_usage": cpu_usage,
                    "ram_usage": memory_usage,
                    "memory_usage": memory_usage,
                    "storage_usage": storage_usage,
                    "network_in": network_in,
                    "network_out": network_out,
                    "network_in_bytes": network_in,
                    "network_out_bytes": network_out,
                    "network_in_kb": measurement.network_in_kb,
                    "network_out_kb": measurement.network_out_kb,
                    "network_window_seconds": measurement.network_window_seconds,
                    "network_measurement_status": measurement.status,
                    "anomaly_duration_sec": measurement.anomaly_duration_sec,
                    "anomaly_duration_source": "observed_error_recurrence",
                    "anomaly_first_observed_at": datetime.utcfromtimestamp(measurement.first_observed_error_at).isoformat() + "Z",
                    "enrichment_status": "SUCCESS" if complete else "PARTIAL",
                    "enriched_by": settings.app_name,
                    "enriched_at": enriched_at.isoformat(),
                }
            )

            return EnrichmentResponse(
                status="SUCCESS" if complete else "PARTIAL",
                enriched=True,
                message="Telemetry window and recurrence available." if complete else "Baseline collected; waiting for a subsequent error/valid network window.",
                event=enriched_event,
                details={
                    "container_ref": container_ref,
                    "service_name": service_name,
                    "metrics_source": "docker",
                    "network_measurement_status": measurement.status,
                    "measurement_note": measurement.note,
                },
                enriched_at=enriched_at,
            )

        except NotFound:
            enriched_event = self._build_base_event(
                event=event,
                service_name=str(container_ref),
                container_found=False,
                error=f"Container {container_ref} not found.",
            )

            return EnrichmentResponse(
                status="PARTIAL",
                enriched=True,
                message=f"Container {container_ref} not found. Event enriched partially.",
                event=enriched_event,
                details={"container_ref": container_ref, "error": "container_not_found"},
                enriched_at=enriched_at,
            )

        except Exception as exc:
            enriched_event = self._build_base_event(
                event=event,
                service_name=str(container_ref),
                container_found=False,
                error=repr(exc),
            )

            return EnrichmentResponse(
                status="FAILED",
                enriched=False,
                message="Failed to enrich event.",
                event=enriched_event,
                details={"container_ref": container_ref, "error": repr(exc)},
                enriched_at=enriched_at,
            )

    def _extract_container_reference(self, event: Dict[str, Any]) -> Optional[str]:
        container = event.get("container")

        if isinstance(container, dict):
            container_id = container.get("id")
            container_name = container.get("name")

            if container_id:
                return str(container_id)

            if container_name:
                return str(container_name)

        service_name = event.get("service_name")

        if service_name:
            return str(service_name)

        return None

    def _resolve_service_name(self, event: Dict[str, Any], docker_container_name: str) -> str:
        if settings.service_name_override.strip():
            return settings.service_name_override.strip()

        existing_service_name = event.get("service_name")

        if existing_service_name:
            return str(existing_service_name)

        mapping = settings.service_name_mapping

        if docker_container_name in mapping:
            return mapping[docker_container_name]

        return docker_container_name

    def _build_base_event(
        self,
        event: Dict[str, Any],
        service_name: str,
        container_found: bool,
        error: str,
    ) -> Dict[str, Any]:
        message = str(event.get("message", ""))

        enriched_event = dict(event)

        enriched_event.update(
            {
                "incident_id": event.get("incident_id") or self._build_incident_id(event, service_name),
                "worker_id": event.get("worker_id") or settings.worker_id,
                "worker_ip": settings.worker_ip,
                "service_name": event.get("service_name") or service_name,
                "service_ip": event.get("service_ip") or settings.worker_ip,
                "error_type": event.get("error_type") or self._detect_error_type(message),
                "severity": event.get("severity") or self._detect_severity(message),
                "cpu_usage": event.get("cpu_usage", 0.0),
                "ram_usage": event.get("ram_usage", 0.0),
                "memory_usage": event.get("memory_usage", 0.0),
                "storage_usage": event.get("storage_usage", self._calculate_storage_percent()),
                "network_in": event.get("network_in", 0),
                "network_out": event.get("network_out", 0),
                "container_found": container_found,
                "enrichment_status": "PARTIAL" if container_found is False else "SUCCESS",
                "enrichment_error": error,
                "enriched_by": settings.app_name,
                "enriched_at": datetime.utcnow().isoformat(),
            }
        )

        return enriched_event

    def _build_incident_id(self, event: Dict[str, Any], service_name: str) -> str:
        timestamp = str(event.get("@timestamp") or datetime.utcnow().isoformat())
        safe_timestamp = timestamp.replace(":", "").replace("-", "").replace(".", "")
        return f"{settings.worker_id}-{service_name}-{safe_timestamp}"

    def _extract_image_name(self, event: Dict[str, Any], container: Any) -> str:
        event_container = event.get("container")

        if isinstance(event_container, dict):
            image = event_container.get("image")

            if isinstance(image, dict) and image.get("name"):
                return str(image.get("name"))

        try:
            return str(container.image.tags[0]) if container.image.tags else str(container.image.short_id)
        except Exception:
            return "unknown-image"

    def _extract_container_ip(self, attrs: Dict[str, Any]) -> str:
        networks = attrs.get("NetworkSettings", {}).get("Networks", {})

        if isinstance(networks, dict):
            for network in networks.values():
                if isinstance(network, dict):
                    ip_address = network.get("IPAddress")

                    if ip_address:
                        return str(ip_address)

        return settings.worker_ip

    def _calculate_cpu_percent(self, stats: Dict[str, Any]) -> float:
        try:
            cpu_stats = stats.get("cpu_stats", {})
            precpu_stats = stats.get("precpu_stats", {})

            cpu_usage = cpu_stats.get("cpu_usage", {})
            precpu_usage = precpu_stats.get("cpu_usage", {})

            total_usage = float(cpu_usage.get("total_usage", 0))
            previous_total_usage = float(precpu_usage.get("total_usage", 0))

            system_usage = float(cpu_stats.get("system_cpu_usage", 0))
            previous_system_usage = float(precpu_stats.get("system_cpu_usage", 0))

            cpu_delta = total_usage - previous_total_usage
            system_delta = system_usage - previous_system_usage

            online_cpus = cpu_stats.get("online_cpus")

            if not online_cpus:
                percpu_usage = cpu_usage.get("percpu_usage", [])
                online_cpus = len(percpu_usage) if isinstance(percpu_usage, list) else 1

            if cpu_delta > 0 and system_delta > 0:
                return round((cpu_delta / system_delta) * float(online_cpus) * 100.0, 2)

        except Exception:
            pass

        return 0.0

    def _calculate_memory_percent(self, stats: Dict[str, Any]) -> float:
        try:
            memory_stats = stats.get("memory_stats", {})

            usage = float(memory_stats.get("usage", 0))
            limit = float(memory_stats.get("limit", 0))

            cache = float(memory_stats.get("stats", {}).get("cache", 0))
            real_usage = max(usage - cache, 0.0)

            if limit > 0:
                return round((real_usage / limit) * 100.0, 2)

        except Exception:
            pass

        return 0.0

    def _calculate_network_bytes(self, stats: Dict[str, Any]) -> Optional[tuple[int, int]]:
        """Cumulative Docker byte counters; never treat a missing value as zero."""
        networks = stats.get("networks")
        if not isinstance(networks, dict) or not networks:
            return None
        total_in = total_out = 0
        for net_stats in networks.values():
            if (not isinstance(net_stats, dict)
                    or "rx_bytes" not in net_stats or "tx_bytes" not in net_stats):
                return None
            try:
                rx, tx = int(net_stats["rx_bytes"]), int(net_stats["tx_bytes"])
            except (ValueError, TypeError):
                return None
            if rx < 0 or tx < 0:
                return None
            total_in += rx
            total_out += tx
        return total_in, total_out

    def _calculate_storage_percent(self) -> float:
        try:
            usage = shutil.disk_usage(settings.host_storage_path)
            return round((usage.used / usage.total) * 100.0, 2)
        except Exception:
            try:
                usage = shutil.disk_usage("/")
                return round((usage.used / usage.total) * 100.0, 2)
            except Exception:
                return 0.0

    def _detect_error_type(self, message: str) -> str:
        upper_message = message.upper()

        # Explicit HTTP status takes precedence over message keywords.
        import re
        http = re.search(r"\bHTTP(?:/\d(?:\.\d)?\s+|[_ -]*)([45]\d{2})\b", upper_message)
        if http:
            return "HTTP_" + http.group(1)
        if re.search(r"\b500\b", upper_message):
            return "HTTP_500"

        if "TIMEOUT" in upper_message:
            return "TIMEOUT"

        if "CONNECTION" in upper_message:
            return "CONNECTION_ERROR"

        if "DATABASE" in upper_message or "POSTGRES" in upper_message or "SQL" in upper_message:
            return "DATABASE_ERROR"

        # In-memory application state is not by itself a memory failure.
        resource_text = re.sub(r"\bIN[-\s]+MEMORY\b", "", upper_message)
        if "MEMORY" in resource_text or "OOM" in resource_text:
            return "MEMORY_ERROR"

        if "DISK" in upper_message or "STORAGE" in upper_message:
            return "STORAGE_ERROR"

        if "ERROR" in upper_message:
            return "GENERIC_ERROR"

        return "UNKNOWN"

    def _detect_severity(self, message: str) -> str:
        upper_message = message.upper()

        if "CRITICAL" in upper_message or "FATAL" in upper_message or "OOM" in upper_message:
            return "CRITICAL"

        if "ERROR" in upper_message or "HTTP_500" in upper_message or "500" in upper_message:
            return "HIGH"

        if "WARNING" in upper_message or "WARN" in upper_message:
            return "MEDIUM"

        return "LOW"
