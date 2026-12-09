"""Laboratory-only Kubernetes remediation safety regression tests."""
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from app.config import settings
from app.executor_service import RemediationExecutorService
from app.history_executor import HistoryAwareExecutor
from app.k8s_restart_pod import K8sPodRestarter, PodRestartResult
from app.remediation_history import Reservation
from app.schemas import RemediationRequest, RemediationResponse


MAP = '{"aiops-restart-demo":{"namespace":"aiops-remediation-lab","deployment":"aiops-restart-demo"}}'


def item(**kwargs):
    return NS(**kwargs)


def owner(kind, name, uid, controller=True):
    return item(kind=kind, name=name, uid=uid, controller=controller)


def pod(name, uid, *, ready=True, approved=True, rs="demo-rs", terminating=False):
    return item(
        metadata=item(name=name, uid=uid, namespace="aiops-remediation-lab",
                      labels={"app": "aiops-restart-demo", "aiops.lab/remediation-allowed": "true" if approved else "false"},
                      deletion_timestamp="now" if terminating else None,
                      owner_references=[owner("ReplicaSet", rs, "rs-uid")]),
        status=item(phase="Running", conditions=[item(type="Ready", status="True" if ready else "False")]))


def deployment(*, available=2, replicas=2, labels=None, selector=None, generation=1, observed=1):
    return item(
        metadata=item(name="aiops-restart-demo", namespace="aiops-remediation-lab", uid="deployment-uid", generation=generation),
        spec=item(replicas=replicas, selector=item(match_labels=selector if selector is not None else {"app":"aiops-restart-demo"}),
                  template=item(metadata=item(labels=labels if labels is not None else {"aiops.lab/remediation-allowed":"true"}))),
        status=item(available_replicas=available, observed_generation=observed))


def replicas():
    return item(metadata=item(uid="rs-uid", owner_references=[owner("Deployment", "aiops-restart-demo", "deployment-uid")]))


def request(**kwargs):
    values = dict(incident_id="k8s-lab-001", service_name="aiops-restart-demo", source="SERVER", worker_id="worker",
                  recommended_action="RESTART_POD", target_kind="K8S_DEPLOYMENT", confidence=.97,
                  decision_status="CONFIDENT", model_name="ExtraTrees", model_version="5.0.0")
    values.update(kwargs)
    return RemediationRequest(**values)


class PodRestartTests(unittest.TestCase):
    def setUp(self):
        self.patches = [
            patch.object(settings, "k8s_restart_enabled", True),
            patch.object(settings, "k8s_restart_targets_json", MAP),
            patch.object(settings, "k8s_restart_min_ready_replicas", 2),
            patch.object(settings, "k8s_restart_verify_timeout_seconds", 2),
            patch.object(settings, "k8s_restart_poll_seconds", .1),
            patch.object(settings, "k8s_restart_grace_seconds", 10),
        ]
        for p in self.patches:
            p.start(); self.addCleanup(p.stop)
        self.core = MagicMock()
        self.apps = MagicMock()
        self.apps.read_namespaced_deployment.return_value = deployment()
        self.apps.read_namespaced_replica_set.return_value = replicas()
        self.core.list_namespaced_pod.return_value = item(items=[pod("pod-a", "u-a"), pod("pod-b", "u-b")])
        self.runner = K8sPodRestarter(core=self.core, apps=self.apps, sleeper=lambda _: None)

    def test_dryrun_selects_one_pod_but_never_deletes(self):
        result = self.runner.run("aiops-restart-demo", active=False)
        self.assertEqual(result.status, "DRY_RUN")
        self.assertEqual(result.details["planned_pod_count"], 1)
        self.assertEqual(result.details["selected_pod"], "pod-a")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_denies_unconfigured_service(self):
        result = self.runner.run("kube-dns", active=True)
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_denies_non_lab_namespace_even_when_configured(self):
        with patch.object(settings, "k8s_restart_targets_json", '{"aiops-restart-demo":{"namespace":"kube-system","deployment":"coredns"}}'):
            result = self.runner.run("aiops-restart-demo", active=True)
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_disabled_blocks_everything(self):
        with patch.object(settings, "k8s_restart_enabled", False):
            result = self.runner.run("aiops-restart-demo", active=True)
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_requires_2_replicas(self):
        self.apps.read_namespaced_deployment.return_value = deployment(replicas=1, available=1)
        self.assertEqual(self.runner.run("aiops-restart-demo", active=True).status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_requires_two_ready_pods(self):
        self.core.list_namespaced_pod.return_value = item(items=[pod("a", "ua"), pod("b", "ub", ready=False)])
        self.assertEqual(self.runner.run("aiops-restart-demo", active=True).status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_non_matching_selector_is_rejected(self):
        self.apps.read_namespaced_deployment.return_value = deployment(selector={"app":"other"})
        self.assertEqual(self.runner.run("aiops-restart-demo", active=True).status, "REJECTED")

    def test_template_without_approval_is_rejected(self):
        self.apps.read_namespaced_deployment.return_value = deployment(labels={"app":"aiops-restart-demo"})
        self.assertEqual(self.runner.run("aiops-restart-demo", active=True).status, "REJECTED")

    def test_deployment_not_yet_observed_is_rejected(self):
        self.apps.read_namespaced_deployment.return_value = deployment(generation=2, observed=1)
        self.assertEqual(self.runner.run("aiops-restart-demo", active=True).status, "REJECTED")

    def test_foreign_replicaset_is_excluded(self):
        self.apps.read_namespaced_replica_set.return_value = item(metadata=item(uid="rs-uid", owner_references=[owner("Deployment", "unrelated", "not-deployment-uid")]))
        result = self.runner.run("aiops-restart-demo", active=True)
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_active_restarts_one_pod_uses_uid_precondition(self):
        def list_pods(*args, **kwargs):
            if self.core.delete_namespaced_pod.called:
                return item(items=[pod("pod-b", "u-b"), pod("pod-c", "u-c")])
            return item(items=[pod("pod-a", "u-a"), pod("pod-b", "u-b")])
        self.core.list_namespaced_pod.side_effect = list_pods
        result = self.runner.run("aiops-restart-demo", active=True)
        self.assertEqual(result.status, "SUCCESS")
        self.assertTrue(result.executed)
        self.assertEqual(result.details["health_after"]["status"], "HEALTHY")
        self.assertEqual(result.details["replacement_pod"], "pod-c")
        self.core.delete_namespaced_pod.assert_called_once()
        args, kwargs = self.core.delete_namespaced_pod.call_args
        self.assertEqual(args[:2], ("pod-a", "aiops-remediation-lab"))
        self.assertEqual(kwargs["body"].preconditions.uid, "u-a")
        self.assertEqual(kwargs["body"].grace_period_seconds, 10)

    def test_timeout_reports_executed_but_not_healthy(self):
        times = iter([0, 100])
        self.runner.clock = lambda: next(times)
        result = self.runner.run("aiops-restart-demo", active=True)
        self.assertEqual(result.status, "FAILED")
        self.assertTrue(result.executed)
        self.assertEqual(result.details["health_after"]["status"], "UNHEALTHY")
        self.core.delete_namespaced_pod.assert_called_once()

    def test_delete_api_error_is_not_success(self):
        from kubernetes.client.exceptions import ApiException
        self.core.delete_namespaced_pod.side_effect = ApiException(status=403, reason="Forbidden")
        result = self.runner.run("aiops-restart-demo", active=True)
        self.assertEqual(result.status, "FAILED")
        self.assertFalse(result.executed)

    def test_unsafe_target_kind_is_rejected_in_executor(self):
        with patch.object(settings, "allowed_actions", "RESTART_POD"), patch.object(settings, "allowed_services", "aiops-restart-demo"):
            service = RemediationExecutorService(pod_restarter=self.runner)
            result = service.execute(request(target_kind="DOCKER_CONTAINER"))
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_service_allowlist_is_rejected_in_executor(self):
        with patch.object(settings, "allowed_actions", "RESTART_POD"), patch.object(settings, "allowed_services", "aiops-restart-demo"):
            service = RemediationExecutorService(pod_restarter=self.runner)
            result = service.execute(request(service_name="coredns"))
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_low_confidence_is_rejected(self):
        with patch.object(settings, "allowed_actions", "RESTART_POD"), patch.object(settings, "allowed_services", "aiops-restart-demo"):
            service = RemediationExecutorService(pod_restarter=self.runner)
            result = service.execute(request(confidence=0.20))
        self.assertEqual(result.status, "REJECTED")
        self.core.delete_namespaced_pod.assert_not_called()

    def test_history_records_kubernetes_health_proof(self):
        repository = MagicMock()
        repository.reserve.return_value = Reservation(99, "key", False)
        execution = MagicMock()
        now = datetime.now(timezone.utc)
        execution.execute.return_value = RemediationResponse(
            status="SUCCESS", action="RESTART_POD", executed=True, dry_run=False,
            incident_id="k8s-lab-001", service_name="aiops-restart-demo",
            message="replaced", started_at=now, finished_at=now,
            details={"namespace":"aiops-remediation-lab","deployment":"aiops-restart-demo",
                     "selected_pod":"pod-a", "selected_uid":"u-a", "replacement_pod":"pod-c",
                     "health_before":{"status":"HEALTHY"}, "health_after":{"status":"HEALTHY", "replacement_uid":"u-c"}})
        outcome = HistoryAwareExecutor(repository, execution).execute(request())
        self.assertEqual(outcome.details["verification_status"], "HEALTHY")
        self.assertEqual(repository.finish.call_args.args[2], "HEALTHY")
        self.assertEqual(repository.finish.call_args.kwargs["health_after"]["replacement_uid"], "u-c")

    def test_database_duplicate_prevents_new_executor_action(self):
        repository = MagicMock()
        repository.reserve.return_value = Reservation(99, "key", True, "SUCCESS", "ACTIVE", True)
        execution = MagicMock()
        outcome = HistoryAwareExecutor(repository, execution).execute(request())
        self.assertTrue(outcome.details["duplicate"])
        execution.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
