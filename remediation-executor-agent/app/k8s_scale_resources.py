"""Bounded vertical CPU/RAM update for one *lab* Kubernetes Deployment.

This intentionally changes a Deployment pod template, so Kubernetes rolls out
replacement Pods. It does not resize VMware, node memory or vCPU, or execute
arbitrary kubectl commands. The incident cannot provide resource quantities.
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
_CONTAINER = 'web'
_IMAGE = 'nginx:stable-alpine'
_NODE = {'kubernetes.io/hostname': 'worker'}
_SELECTOR = {'app': _DEPLOYMENT}
_APPROVAL_LABEL = 'aiops.lab/remediation-allowed'

# A single, deliberately small, administrator-reviewed CPU+RAM increase.
_BASELINE = {'requests': {'cpu': '10m', 'memory': '16Mi'},
             'limits': {'cpu': '100m', 'memory': '64Mi'}}
_TARGET = {'requests': {'cpu': '20m', 'memory': '32Mi'},
           'limits': {'cpu': '200m', 'memory': '128Mi'}}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ResourceScaleResult:
    status: str
    executed: bool
    message: str
    details: dict[str, Any]


def _resource_dict(container: Any) -> dict[str, dict[str, str]]:
    resources = getattr(container, 'resources', None)
    return {
        'requests': dict(getattr(resources, 'requests', None) or {}),
        'limits': dict(getattr(resources, 'limits', None) or {}),
    }


class K8sResourceScaler:
    def __init__(self, apps=None, *, sleeper=None, clock=None):
        self.apps = apps
        self.sleeper = sleeper if sleeper is not None else time.sleep
        self.clock = clock if clock is not None else time.monotonic

    @staticmethod
    def _target(service_name: str) -> dict[str, str]:
        try:
            targets = json.loads(settings.k8s_resources_targets_json)
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid K8S_RESOURCES_TARGETS_JSON') from exc
        if not isinstance(targets, dict) or not isinstance(targets.get(service_name), dict):
            raise ValueError('No approved resource target')
        target = targets[service_name]
        if target.get('namespace') != _NAMESPACE or target.get('deployment') != _DEPLOYMENT:
            raise ValueError('SCALE_RESOURCES is restricted to the laboratory Deployment')
        return {'namespace': _NAMESPACE, 'deployment': _DEPLOYMENT, 'container': _CONTAINER}

    def _apps(self):
        if self.apps is None:
            config.load_incluster_config()  # ServiceAccount only; no admin kubeconfig.
            self.apps = client.AppsV1Api()
        return self.apps

    def _snapshot(self, target: dict[str, str]) -> tuple[Any, dict[str, dict[str, str]]]:
        dep = self._apps().read_namespaced_deployment(target['deployment'], target['namespace'], _request_timeout=5)
        meta, spec, status = dep.metadata, dep.spec, dep.status
        if (getattr(meta, 'name', None) != _DEPLOYMENT or
                getattr(meta, 'namespace', None) != _NAMESPACE or
                getattr(spec.selector, 'match_labels', None) != _SELECTOR or
                (getattr(spec.template.metadata, 'labels', None) or {}).get(_APPROVAL_LABEL) != 'true'):
            raise ValueError('Deployment name, selector or approval label mismatch')
        if getattr(spec.template.spec, 'node_selector', None) != _NODE:
            raise ValueError('Deployment must be pinned to worker node')
        containers = getattr(spec.template.spec, 'containers', None) or []
        if len(containers) != 1 or getattr(containers[0], 'name', None) != _CONTAINER or getattr(containers[0], 'image', None) != _IMAGE:
            raise ValueError('Only the single approved nginx/web container may be changed')
        if (int(getattr(spec, 'replicas', -1) or 0) != 1 or
                int(getattr(status, 'ready_replicas', 0) or 0) != 1 or
                int(getattr(status, 'available_replicas', 0) or 0) != 1 or
                int(getattr(status, 'updated_replicas', 0) or 0) != 1 or
                int(getattr(status, 'replicas', 0) or 0) != 1):
            raise ValueError('Exactly one updated, Ready, Available pod is required')
        if (int(getattr(status, 'observed_generation', 0) or 0) <
                int(getattr(meta, 'generation', 0) or 0)):
            raise ValueError('Deployment generation is not observed')
        version = getattr(meta, 'resource_version', None)
        if not version:
            raise ValueError('Deployment resourceVersion missing')
        current = _resource_dict(containers[0])
        return dep, current

    def _wait_ready(self, target: dict[str, str], expected_generation: int) -> dict[str, Any]:
        deadline = self.clock() + settings.k8s_resources_verify_timeout_seconds
        attempts, error = 0, None
        while True:
            attempts += 1
            try:
                dep, resources = self._snapshot(target)
                if (resources == _TARGET and
                        int(dep.metadata.generation) >= expected_generation and
                        int(getattr(dep.status, 'observed_generation', 0) or 0) >= expected_generation):
                    return {
                        'status': 'HEALTHY', 'observed_at': _now(),
                        'generation': int(dep.metadata.generation),
                        'ready_replicas': 1, 'updated_replicas': 1,
                        'resources': resources, 'attempts': attempts,
                        'reason': 'NEW_DEPLOYMENT_TEMPLATE_READY_AND_AVAILABLE',
                    }
            except Exception as exc:
                error = type(exc).__name__
            if self.clock() >= deadline:
                return {
                    'status': 'UNHEALTHY', 'observed_at': _now(), 'attempts': attempts,
                    'reason': 'RESOURCE_ROLLOUT_NOT_READY_BEFORE_TIMEOUT',
                    'last_error_type': error,
                }
            self.sleeper(settings.k8s_resources_poll_seconds)

    def run(self, service_name: str, *, active: bool) -> ResourceScaleResult:
        if not settings.k8s_resources_enabled:
            return ResourceScaleResult('REJECTED', False, 'SCALE_RESOURCES is disabled', {'reason': 'RESOURCES_DISABLED'})
        try:
            target = self._target(service_name)
        except ValueError as exc:
            return ResourceScaleResult('REJECTED', False, str(exc), {'reason': 'TARGET_NOT_APPROVED'})
        try:
            dep, current = self._snapshot(target)
        except Exception as exc:
            return ResourceScaleResult('REJECTED', False, 'Kubernetes resources preflight failed; no change requested',
                                       {**target, 'reason': 'PREFLIGHT_FAILED', 'error_type': type(exc).__name__})

        details = {**target, 'from_resources': current, 'to_resources': _TARGET,
                   'method': 'replace_deployment_pod_template_with_resource_version',
                   'health_before': {
                       'status': 'HEALTHY', 'observed_at': _now(),
                       'ready_replicas': 1, 'available_replicas': 1,
                       'resources': current,
                   }}
        if current == _TARGET:
            return ResourceScaleResult('SKIPPED', False, 'Deployment already has target CPU/RAM resources',
                                       {**details, 'reason': 'ALREADY_AT_TARGET'})
        if current != _BASELINE:
            return ResourceScaleResult('REJECTED', False, 'Current resources differ from approved baseline',
                                       {**details, 'reason': 'UNAPPROVED_RESOURCE_BASELINE'})
        if not active:
            return ResourceScaleResult('DRY_RUN', False, 'Dry run: would update approved CPU/RAM limits; no API change sent',
                                       {**details, 'pod_replacement_required': True})

        # Preserve complete Deployment and its resourceVersion. Kubernetes rejects
        # stale whole-object updates (HTTP 409), preventing silent overwrites.
        container = dep.spec.template.spec.containers[0]
        container.resources.requests = dict(_TARGET['requests'])
        container.resources.limits = dict(_TARGET['limits'])
        old_generation = int(getattr(dep.metadata, 'generation', 0) or 0)
        try:
            updated = self._apps().replace_namespaced_deployment(
                target['deployment'], target['namespace'], body=dep, _request_timeout=5)
        except ApiException as exc:
            return ResourceScaleResult('FAILED', False,
                                       'Kubernetes update error or uncertain result; inspect Deployment before a new attempt',
                                       {**details, 'reason': 'UPDATE_FAILED_OR_UNCERTAIN',
                                        'api_status': getattr(exc, 'status', None)})
        except Exception as exc:
            return ResourceScaleResult('FAILED', False,
                                       'Kubernetes update result uncertain; do not retry with a new incident ID',
                                       {**details, 'reason': 'UPDATE_RESULT_UNCERTAIN',
                                        'error_type': type(exc).__name__})

        if getattr(getattr(updated, 'metadata', None), 'name', None) != _DEPLOYMENT:
            return ResourceScaleResult('FAILED', True, 'Kubernetes accepted update but returned unexpected Deployment',
                                       {**details, 'reason': 'UPDATE_RESPONSE_MISMATCH'})
        expected_generation = max(old_generation + 1, int(getattr(updated.metadata, 'generation', 0) or 0))
        after = self._wait_ready(target, expected_generation)
        details['health_after'] = after
        if after['status'] == 'HEALTHY':
            return ResourceScaleResult('SUCCESS', True, 'Deployment CPU/RAM increased and replacement Pod is Ready', details)
        return ResourceScaleResult('FAILED', True,
                                   'Resources update accepted but Pod replacement not confirmed healthy', details)
