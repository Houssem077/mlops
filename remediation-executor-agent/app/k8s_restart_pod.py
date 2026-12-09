"""Restart exactly one Deployment-owned laboratory Pod via the Kubernetes API.

Scope of this implementation:
- In-cluster ServiceAccount only (never an administrator kubeconfig).
- Administrator-configured Deployment/namespace, no pod or namespace from user input.
- Requires 2 Ready replicas before deleting a Pod; no force deletion.
- Uses UID preconditions and verifies a distinct replacement UID becomes Ready.
- Logs before/after through the existing HistoryAwareExecutor/PG reservation.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException

from app.config import settings

_DNS_LABEL = re.compile(r"^[a-z0-9](?:[-a-z0-9]*[a-z0-9])?$")
_LAB_NAMESPACE = "aiops-remediation-lab"
_LAB_APP = "aiops-restart-demo"


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class PodRestartResult:
    status: str
    executed: bool
    message: str
    details: dict[str, Any]


class K8sPodRestarter:
    """Read-only preflight and optional single-pod deletion with bounded verification."""

    def __init__(self, core=None, apps=None, *, sleeper=None, clock=None):
        self.core = core
        self.apps = apps
        self.sleeper = sleeper or time.sleep
        self.clock = clock or time.monotonic

    @staticmethod
    def _target(service_name: str) -> dict[str, str]:
        try:
            mapping = json.loads(settings.k8s_restart_targets_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("K8S_RESTART_TARGETS_JSON must be valid JSON") from exc
        if not isinstance(mapping, dict) or not isinstance(mapping.get(service_name), dict):
            raise ValueError("No administrator-approved Kubernetes Deployment for this service")
        entry = mapping[service_name]
        namespace, deployment = entry.get("namespace"), entry.get("deployment")
        if namespace != _LAB_NAMESPACE or deployment != _LAB_APP:
            raise ValueError("RESTART_POD currently restricted to the dedicated laboratory Deployment")
        if not all(isinstance(x, str) and 0 < len(x) <= 63 and _DNS_LABEL.fullmatch(x) for x in (namespace, deployment)):
            raise ValueError("Invalid Kubernetes target configuration")
        return {"namespace": namespace, "deployment": deployment}

    def _clients(self):
        if self.core is None or self.apps is None:
            # No kubeconfig fallback: only the projected identity of an in-cluster Pod.
            config.load_incluster_config()
            self.core = client.CoreV1Api()
            self.apps = client.AppsV1Api()
        return self.core, self.apps

    @staticmethod
    def _is_ready(pod) -> bool:
        meta, status = pod.metadata, pod.status
        if getattr(meta, "deletion_timestamp", None) is not None or getattr(status, "phase", "") != "Running":
            return False
        return any(c.type == "Ready" and c.status == "True" for c in (getattr(status, "conditions", None) or []))

    def _inventory(self, *, namespace: str, deployment: str):
        core, apps = self._clients()
        dep = apps.read_namespaced_deployment(deployment, namespace, _request_timeout=5)
        if getattr(dep.metadata, "name", None) != deployment or getattr(dep.metadata, "namespace", None) != namespace:
            raise RuntimeError("Deployment identity mismatch")
        desired = int(getattr(dep.spec, "replicas", 0) or 0)
        if desired < settings.k8s_restart_min_ready_replicas:
            raise RuntimeError("Deployment has fewer replicas than the required safe minimum")
        match_labels = getattr(getattr(dep.spec, "selector", None), "match_labels", None) or {}
        if match_labels != {"app": _LAB_APP}:
            raise RuntimeError("Unexpected selector; refusing action")
        template_labels = getattr(getattr(dep.spec, "template", None).metadata, "labels", {}) or {}
        if template_labels.get("aiops.lab/remediation-allowed") != "true":
            raise RuntimeError("Deployment template lacks laboratory approval label")
        if int(getattr(dep.status, "observed_generation", 0) or 0) < int(getattr(dep.metadata, "generation", 0) or 0):
            raise RuntimeError("Deployment controller has not observed current generation")
        if int(getattr(dep.status, "available_replicas", 0) or 0) < settings.k8s_restart_min_ready_replicas:
            raise RuntimeError("Too few available replicas before pod replacement")
        listed = core.list_namespaced_pod(namespace, label_selector=f"app={_LAB_APP}", _request_timeout=5).items
        owned = []
        replicasets: dict[str, bool] = {}
        for pod in listed:
            if (getattr(pod.metadata, "labels", {}) or {}).get("aiops.lab/remediation-allowed") != "true":
                continue
            owner = next((r for r in (pod.metadata.owner_references or []) if r.kind == "ReplicaSet" and r.controller), None)
            if owner is None:
                continue
            if owner.name not in replicasets:
                rs = apps.read_namespaced_replica_set(owner.name, namespace, _request_timeout=5)
                refs = (getattr(rs.metadata, "owner_references", None) or [])
                replicasets[owner.name] = (
                    rs.metadata.uid == owner.uid and
                    any(r.kind == "Deployment" and r.name == deployment and r.uid == dep.metadata.uid and r.controller for r in refs)
                )
            if replicasets[owner.name]:
                owned.append(pod)
        ready = [p for p in owned if self._is_ready(p)]
        return dep, owned, ready

    def _verify_replacement(self, target, old_uid, old_uids):
        deadline = self.clock() + settings.k8s_restart_verify_timeout_seconds
        observations = 0
        last_error = None
        while True:
            observations += 1
            try:
                dep, pods, ready = self._inventory(**target)
                new = [p for p in ready if p.metadata.uid not in old_uids]
                old_active = any(p.metadata.uid == old_uid and p.metadata.deletion_timestamp is None for p in pods)
                if (
                    new and not old_active and
                    len(ready) >= settings.k8s_restart_min_ready_replicas and
                    int(getattr(dep.status, "available_replicas", 0) or 0) >= settings.k8s_restart_min_ready_replicas
                ):
                    return {"status": "HEALTHY", "observed_at": _stamp(),
                            "namespace": target["namespace"], "deployment": target["deployment"],
                            "replacement_pod": new[0].metadata.name, "replacement_uid": new[0].metadata.uid,
                            "ready_replicas": len(ready), "attempts": observations,
                            "reason": "NEW_UID_READY_AND_MIN_REPLICAS_AVAILABLE"}
            except (ApiException, RuntimeError, ValueError) as exc:
                last_error = type(exc).__name__
            if self.clock() >= deadline:
                return {"status": "UNHEALTHY", "observed_at": _stamp(),
                        "namespace": target["namespace"], "deployment": target["deployment"],
                        "attempts": observations, "reason": "REPLACEMENT_NOT_READY_BEFORE_TIMEOUT",
                        "last_error": last_error}
            self.sleeper(settings.k8s_restart_poll_seconds)

    def run(self, service_name: str, *, active: bool) -> PodRestartResult:
        try:
            target = self._target(service_name)
        except ValueError as exc:
            return PodRestartResult("REJECTED", False, str(exc), {"reason": "TARGET_NOT_ALLOWLISTED"})
        if not settings.k8s_restart_enabled:
            return PodRestartResult("REJECTED", False, "Kubernetes pod restart is disabled", {"reason": "K8S_RESTART_DISABLED"})
        try:
            dep, pods, ready = self._inventory(**target)
        except Exception as exc:
            return PodRestartResult("REJECTED", False, "Kubernetes preflight failed; no Pod deleted",
                                    {**target, "reason": "PREFLIGHT_FAILED", "error_type": type(exc).__name__})
        if len(ready) < settings.k8s_restart_min_ready_replicas:
            return PodRestartResult("REJECTED", False, "Insufficient Ready replicas; no Pod deleted",
                                    {**target, "ready_replicas": len(ready), "reason": "INSUFFICIENT_READY_REPLICAS"})
        # Select one Deployment-owned pod deterministically; the caller never names a Pod.
        selected = sorted(ready, key=lambda p: p.metadata.name)[0]
        before = {"status": "HEALTHY", "observed_at": _stamp(),
                  "ready_replicas": len(ready), "required_ready_replicas": settings.k8s_restart_min_ready_replicas,
                  "deployment": target["deployment"], "namespace": target["namespace"]}
        details = {**target, "selected_pod": selected.metadata.name,
                   "selected_uid": selected.metadata.uid, "health_before": before,
                   "method": "delete_one_pod_with_uid_precondition_and_grace_period"}
        if not active:
            return PodRestartResult("DRY_RUN", False, "Dry run: one approved Pod would be replaced; no API deletion sent",
                                    {**details, "planned_pod_count": 1})
        try:
            # UID precondition refuses a name-reused or changed Pod.
            options = client.V1DeleteOptions(
                grace_period_seconds=settings.k8s_restart_grace_seconds,
                preconditions=client.V1Preconditions(uid=selected.metadata.uid),
            )
            self.core.delete_namespaced_pod(selected.metadata.name, target["namespace"], body=options,
                                            _request_timeout=5)
        except ApiException as exc:
            return PodRestartResult("FAILED", False, "Kubernetes did not confirm the Pod deletion request",
                                    {**details, "reason": "DELETE_REQUEST_FAILED_OR_UNCERTAIN", "api_status": getattr(exc, "status", None)})
        except Exception as exc:
            return PodRestartResult("FAILED", False, "Pod deletion result is uncertain; inspect the namespace before retrying",
                                    {**details, "reason": "DELETE_REQUEST_UNCERTAIN", "error_type": type(exc).__name__})
        old_uids = {p.metadata.uid for p in pods}
        after = self._verify_replacement(target, selected.metadata.uid, old_uids)
        details["health_after"] = after
        details["deleted_pod"] = selected.metadata.name
        details["replacement_pod"] = after.get("replacement_pod")
        if after["status"] == "HEALTHY":
            return PodRestartResult("SUCCESS", True, "Pod deletion accepted and replacement is Ready", details)
        return PodRestartResult("FAILED", True,
                                "Pod deletion accepted but replacement did not become Ready before timeout", details)
