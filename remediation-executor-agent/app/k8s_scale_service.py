"""Laboratory-only, bounded horizontal scaling of a Kubernetes Deployment.

SCALE_SERVICE is intentionally distinct from adding vCPU/RAM to a VMware VM.
Only the operator-approved Deployment aiops-restart-demo may be scaled, from
one ready replica to two; never scale a different target or from zero.
No kubectl subprocess, Docker socket, admin kubeconfig or shell is needed.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException

from app.config import settings

_NAMESPACE = 'aiops-remediation-lab'
_DEPLOYMENT = 'aiops-restart-demo'


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ScaleResult:
    status: str
    executed: bool
    message: str
    details: dict[str, Any]


class K8sServiceScaler:
    def __init__(self, apps=None, *, sleeper=None, clock=None):
        self.apps = apps
        self.sleeper = sleeper if sleeper is not None else time.sleep
        self.clock = clock if clock is not None else time.monotonic

    @staticmethod
    def _target(service_name: str) -> dict[str, str]:
        try:
            targets = json.loads(settings.k8s_scale_targets_json)
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid K8S_SCALE_TARGETS_JSON') from exc
        if not isinstance(targets, dict) or not isinstance(targets.get(service_name), dict):
            raise ValueError('No approved scale target')
        target = targets[service_name]
        if target.get('namespace') != _NAMESPACE or target.get('deployment') != _DEPLOYMENT:
            raise ValueError('SCALE_SERVICE is restricted to the dedicated laboratory Deployment')
        return {'namespace': _NAMESPACE, 'deployment': _DEPLOYMENT}

    def _apps(self):
        if self.apps is None:
            config.load_incluster_config()  # ServiceAccount only; no kubeconfig fallback.
            self.apps = client.AppsV1Api()
        return self.apps

    def _snapshot(self, target: dict[str, str]) -> tuple[Any, Any]:
        apps = self._apps()
        dep = apps.read_namespaced_deployment(target['deployment'], target['namespace'], _request_timeout=5)
        scale = apps.read_namespaced_deployment_scale(target['deployment'], target['namespace'], _request_timeout=5)
        if (getattr(dep.metadata, 'name', None) != target['deployment'] or
                getattr(dep.metadata, 'namespace', None) != target['namespace']):
            raise ValueError('Deployment identity mismatch')
        if (getattr(scale.metadata, 'name', None) != target['deployment'] or
                getattr(scale.metadata, 'namespace', None) != target['namespace']):
            raise ValueError('Scale resource identity mismatch')
        if (getattr(dep.spec.selector, 'match_labels', None) != {'app': _DEPLOYMENT} or
                (getattr(dep.spec.template.metadata, 'labels', None) or {}).get('aiops.lab/remediation-allowed') != 'true'):
            raise ValueError('Deployment selector or approval label mismatch')
        if int(getattr(dep.status, 'observed_generation', 0) or 0) < int(getattr(dep.metadata, 'generation', 0) or 0):
            raise ValueError('Deployment rollout is not observed yet')
        desired = int(getattr(dep.spec, 'replicas', -1))
        scale_desired = int(getattr(scale.spec, 'replicas', -1))
        if desired != scale_desired:
            raise ValueError('Deployment and scale subresource disagree')
        return dep, scale

    def _wait_ready(self, target: dict[str, str], desired: int) -> dict[str, Any]:
        deadline = self.clock() + settings.k8s_scale_verify_timeout_seconds
        count = 0
        error = None
        while True:
            count += 1
            try:
                dep, scale = self._snapshot(target)
                available = int(getattr(dep.status, 'available_replicas', 0) or 0)
                ready = int(getattr(dep.status, 'ready_replicas', 0) or 0)
                updated = int(getattr(dep.status, 'updated_replicas', 0) or 0)
                if (int(dep.spec.replicas) == desired and int(scale.spec.replicas) == desired and
                        ready >= desired and available >= desired and updated >= desired):
                    return {'status': 'HEALTHY', 'observed_at': _now(), 'desired_replicas': desired,
                            'ready_replicas': ready, 'available_replicas': available,
                            'updated_replicas': updated, 'attempts': count,
                            'reason': 'DESIRED_REPLICAS_READY_AND_AVAILABLE'}
            except Exception as exc:
                error = type(exc).__name__
            if self.clock() >= deadline:
                return {'status': 'UNHEALTHY', 'observed_at': _now(), 'desired_replicas': desired,
                        'attempts': count, 'reason': 'SCALE_NOT_READY_BEFORE_TIMEOUT',
                        'last_error': error}
            self.sleeper(settings.k8s_scale_poll_seconds)

    def run(self, service_name: str, *, active: bool) -> ScaleResult:
        if not settings.k8s_scale_enabled:
            return ScaleResult('REJECTED', False, 'SCALE_SERVICE is disabled', {'reason': 'SCALE_DISABLED'})
        try:
            target = self._target(service_name)
        except ValueError as exc:
            return ScaleResult('REJECTED', False, str(exc), {'reason': 'TARGET_NOT_APPROVED'})
        try:
            dep, scale = self._snapshot(target)
        except Exception as exc:
            return ScaleResult('REJECTED', False, 'Kubernetes scaling preflight failed; no change requested',
                               {**target, 'reason': 'PREFLIGHT_FAILED', 'error_type': type(exc).__name__})
        current = int(dep.spec.replicas)
        before = {'status': 'HEALTHY' if current > 0 and
                  int(getattr(dep.status, 'ready_replicas', 0) or 0) >= current and
                  int(getattr(dep.status, 'available_replicas', 0) or 0) >= current
                  else 'UNHEALTHY',
                  'observed_at': _now(), 'desired_replicas': current,
                  'ready_replicas': int(getattr(dep.status, 'ready_replicas', 0) or 0),
                  'available_replicas': int(getattr(dep.status, 'available_replicas', 0) or 0)}
        desired = settings.k8s_scale_target_replicas
        details = {**target, 'from_replicas': current, 'to_replicas': desired,
                   'health_before': before, 'method': 'replace_deployment_scale_with_resource_version'}
        if current == desired:
            return ScaleResult('SKIPPED', False, 'Deployment already has the allowed replica count',
                               {**details, 'reason': 'ALREADY_AT_TARGET'})
        if current != 1 or desired != 2:
            return ScaleResult('REJECTED', False, 'Laboratory only permits scaling from exactly 1 to 2 pods',
                               {**details, 'reason': 'UNSAFE_REPLICA_CHANGE'})
        if before['status'] != 'HEALTHY' or int(getattr(dep.status, 'updated_replicas', 0) or 0) < 1:
            return ScaleResult('REJECTED', False, 'Current replica is not fully Ready and Available',
                               {**details, 'reason': 'CURRENT_DEPLOYMENT_NOT_HEALTHY'})
        version = getattr(scale.metadata, 'resource_version', None)
        if not version:
            return ScaleResult('REJECTED', False, 'Missing Kubernetes resourceVersion',
                               {**details, 'reason': 'MISSING_RESOURCE_VERSION'})
        if not active:
            return ScaleResult('DRY_RUN', False, 'Dry run: would scale approved Deployment from 1 to 2 pods; no API change sent',
                               {**details, 'planned_pod_increase': 1})
        # The resourceVersion ensures competing updates fail instead of overwriting them.
        body = client.V1Scale(
            metadata=client.V1ObjectMeta(name=target['deployment'], namespace=target['namespace'], resource_version=version),
            spec=client.V1ScaleSpec(replicas=desired),
        )
        try:
            updated = self._apps().replace_namespaced_deployment_scale(
                target['deployment'], target['namespace'], body=body, _request_timeout=5)
            if int(getattr(getattr(updated, 'spec', None), 'replicas', -1)) != desired:
                return ScaleResult('FAILED', True, 'Scale API returned an unexpected desired replica count; inspect state before retrying',
                                   {**details, 'reason': 'SCALE_RESPONSE_MISMATCH'})
        except ApiException as exc:
            return ScaleResult('FAILED', False, 'Scale API error or uncertain result; inspect Deployment before a new attempt',
                               {**details, 'reason': 'SCALE_API_FAILED_OR_UNCERTAIN', 'api_status': getattr(exc, 'status', None)})
        except Exception as exc:
            return ScaleResult('FAILED', False, 'Scale API result uncertain; do not retry with a new incident ID',
                               {**details, 'reason': 'SCALE_REQUEST_UNCERTAIN', 'error_type': type(exc).__name__})
        after = self._wait_ready(target, desired)
        details['health_after'] = after
        if after['status'] == 'HEALTHY':
            return ScaleResult('SUCCESS', True, 'Deployment scaled to 2 pods and both are Ready', details)
        return ScaleResult('FAILED', True, 'Scale requested but 2 pods did not become Ready before timeout', details)
