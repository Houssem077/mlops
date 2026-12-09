"""SCALE_RESOURCES unit tests: Kubernetes API and PostgreSQL are mocked."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from kubernetes.client.exceptions import ApiException

from app.config import settings
from app.executor_service import RemediationExecutorService
from app.history_executor import HistoryAwareExecutor
from app.k8s_scale_resources import K8sResourceScaler
from app.remediation_history import Reservation
from app.schemas import RemediationRequest

TARGETS = '{"aiops-restart-demo":{"namespace":"aiops-remediation-lab","deployment":"aiops-restart-demo"}}'
BEFORE = {'requests': {'cpu': '10m', 'memory': '16Mi'}, 'limits': {'cpu': '100m', 'memory': '64Mi'}}
AFTER = {'requests': {'cpu': '20m', 'memory': '32Mi'}, 'limits': {'cpu': '200m', 'memory': '128Mi'}}


def obj(**kwargs):
    return NS(**kwargs)


def deployment(*, resources=None, ready=1, available=1, updated=1, total=1,
               desired=1, generation=5, observed=5, resource_version='123',
               labels=None, selector=None, node_selector=None, image='nginx:stable-alpine',
               container_name='web'):
    resources = resources if resources is not None else BEFORE
    container = obj(name=container_name, image=image, resources=obj(
        requests=dict(resources['requests']), limits=dict(resources['limits'])))
    return obj(
        metadata=obj(name='aiops-restart-demo', namespace='aiops-remediation-lab',
                     generation=generation, resource_version=resource_version),
        spec=obj(replicas=desired,
                 selector=obj(match_labels=selector if selector is not None else {'app': 'aiops-restart-demo'}),
                 template=obj(metadata=obj(labels=labels if labels is not None else
                                            {'aiops.lab/remediation-allowed': 'true'}),
                              spec=obj(containers=[container], node_selector=node_selector if node_selector is not None else
                                       {'kubernetes.io/hostname': 'worker'}))),
        status=obj(ready_replicas=ready, available_replicas=available,
                   updated_replicas=updated, replicas=total, observed_generation=observed),
    )


def request(**kwargs):
    p = dict(incident_id='resources-test-001', source='SERVER', worker_id='worker',
             service_name='aiops-restart-demo', recommended_action='SCALE_RESOURCES',
             target_kind='K8S_DEPLOYMENT', confidence=.95, decision_status='CONFIDENT',
             model_version='5.0.0', model_name='ExtraTrees')
    p.update(kwargs)
    return RemediationRequest(**p)


class ResourcesTests(unittest.TestCase):
    def setUp(self):
        self.patches = [patch.object(settings, 'k8s_resources_enabled', True),
                        patch.object(settings, 'k8s_resources_targets_json', TARGETS),
                        patch.object(settings, 'k8s_resources_verify_timeout_seconds', 1),
                        patch.object(settings, 'k8s_resources_poll_seconds', 0.1)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.api = MagicMock()
        self.api.read_namespaced_deployment.return_value = deployment()
        self.api.replace_namespaced_deployment.return_value = obj(metadata=obj(name='aiops-restart-demo', generation=6))
        self.scaler = K8sResourceScaler(self.api, sleeper=lambda _: None, clock=MagicMock(side_effect=[0, 0, 0, 2]))

    def test_dryrun_never_updates(self):
        r = self.scaler.run('aiops-restart-demo', active=False)
        self.assertEqual(r.status, 'DRY_RUN')
        self.assertFalse(r.executed)
        self.assertEqual(r.details['from_resources'], BEFORE)
        self.assertEqual(r.details['to_resources'], AFTER)
        self.api.replace_namespaced_deployment.assert_not_called()

    def test_active_updates_with_resource_version_and_confirms_ready(self):
        old = deployment()
        new = deployment(resources=AFTER, generation=6, observed=6)
        self.api.read_namespaced_deployment.side_effect = [old, new]
        r = self.scaler.run('aiops-restart-demo', active=True)
        self.assertEqual(r.status, 'SUCCESS')
        self.assertTrue(r.executed)
        sent = self.api.replace_namespaced_deployment.call_args.kwargs['body']
        self.assertEqual(sent.metadata.resource_version, '123')
        self.assertEqual(sent.spec.template.spec.containers[0].resources.limits, AFTER['limits'])
        self.assertEqual(r.details['health_after']['status'], 'HEALTHY')
        self.assertEqual(r.details['health_after']['ready_replicas'], 1)

    def test_disabled_rejects_without_api(self):
        with patch.object(settings, 'k8s_resources_enabled', False):
            self.assertEqual(self.scaler.run('aiops-restart-demo', active=True).status, 'REJECTED')
        self.api.read_namespaced_deployment.assert_not_called()

    def test_wrong_target_rejects(self):
        self.assertEqual(self.scaler.run('other-app', active=True).status, 'REJECTED')
        self.api.read_namespaced_deployment.assert_not_called()

    def test_wrong_namespace_rejects(self):
        with patch.object(settings, 'k8s_resources_targets_json',
                          '{"aiops-restart-demo":{"namespace":"kube-system","deployment":"aiops-restart-demo"}}'):
            self.assertEqual(self.scaler.run('aiops-restart-demo', active=True).status, 'REJECTED')
        self.api.read_namespaced_deployment.assert_not_called()

    def test_invalid_json_rejects(self):
        with patch.object(settings, 'k8s_resources_targets_json', 'not json'):
            self.assertEqual(self.scaler.run('aiops-restart-demo', active=True).status, 'REJECTED')

    def _reject_if(self, **kwargs):
        self.api.read_namespaced_deployment.return_value = deployment(**kwargs)
        r = self.scaler.run('aiops-restart-demo', active=True)
        self.assertEqual(r.status, 'REJECTED')
        self.assertFalse(r.executed)
        self.api.replace_namespaced_deployment.assert_not_called()

    def test_zero_replicas_rejected(self):
        self._reject_if(desired=0, ready=0, available=0, updated=0, total=0)

    def test_two_replicas_rejected(self):
        self._reject_if(desired=2, ready=2, available=2, updated=2, total=2)

    def test_not_ready_rejected(self):
        self._reject_if(ready=0)

    def test_rollout_in_progress_rejected(self):
        self._reject_if(total=2)

    def test_generation_unobserved_rejected(self):
        self._reject_if(generation=6, observed=5)

    def test_missing_version_rejected(self):
        self._reject_if(resource_version=None)

    def test_wrong_image_rejected(self):
        self._reject_if(image='other/image')

    def test_wrong_container_rejected(self):
        self._reject_if(container_name='shell')

    def test_other_node_rejected(self):
        self._reject_if(node_selector={'kubernetes.io/hostname': 'master'})

    def test_approval_missing_rejected(self):
        self._reject_if(labels={'app': 'aiops-restart-demo'})

    def test_selector_mismatch_rejected(self):
        self._reject_if(selector={'app': 'other'})

    def test_unapproved_baseline_rejected(self):
        self.api.read_namespaced_deployment.return_value = deployment(resources={
            'requests': {'cpu': '50m', 'memory': '16Mi'}, 'limits': BEFORE['limits']})
        self.assertEqual(self.scaler.run('aiops-restart-demo', active=True).status, 'REJECTED')
        self.api.replace_namespaced_deployment.assert_not_called()

    def test_already_target_is_skipped(self):
        self.api.read_namespaced_deployment.return_value = deployment(resources=AFTER)
        r = self.scaler.run('aiops-restart-demo', active=True)
        self.assertEqual(r.status, 'SKIPPED')
        self.api.replace_namespaced_deployment.assert_not_called()

    def test_api_conflict_is_failed(self):
        self.api.replace_namespaced_deployment.side_effect = ApiException(status=409)
        r = self.scaler.run('aiops-restart-demo', active=True)
        self.assertEqual(r.status, 'FAILED')
        self.assertEqual(r.details['api_status'], 409)

    def test_api_timeout_is_uncertain_and_not_retried(self):
        self.api.replace_namespaced_deployment.side_effect = TimeoutError('simulated')
        r = self.scaler.run('aiops-restart-demo', active=True)
        self.assertEqual(r.status, 'FAILED')
        self.assertEqual(r.details['reason'], 'UPDATE_RESULT_UNCERTAIN')
        self.assertEqual(self.api.replace_namespaced_deployment.call_count, 1)

    def test_rollout_timeout_is_not_reported_healthy(self):
        self.api.read_namespaced_deployment.side_effect = lambda *a, **kw: deployment()
        self.scaler.clock = MagicMock(side_effect=[0, 2])
        r = self.scaler.run('aiops-restart-demo', active=True)
        self.assertTrue(r.executed)
        self.assertEqual(r.status, 'FAILED')
        self.assertEqual(r.details['health_after']['status'], 'UNHEALTHY')

    def test_low_confidence_is_refused_before_api(self):
        with patch.object(settings, 'allowed_actions', 'SCALE_RESOURCES'), \
             patch.object(settings, 'allowed_services', 'aiops-restart-demo'):
            resp = RemediationExecutorService(resource_scaler=self.scaler).execute(request(confidence=.3))
        self.assertEqual(resp.status, 'REJECTED')
        self.api.read_namespaced_deployment.assert_not_called()

    def test_invalid_target_kind_refused_before_api(self):
        with patch.object(settings, 'allowed_actions', 'SCALE_RESOURCES'), \
             patch.object(settings, 'allowed_services', 'aiops-restart-demo'):
            resp = RemediationExecutorService(resource_scaler=self.scaler).execute(request(target_kind='HOST'))
        self.assertEqual(resp.status, 'REJECTED')
        self.api.read_namespaced_deployment.assert_not_called()

    def test_wrong_decision_refused_before_api(self):
        with patch.object(settings, 'allowed_actions', 'SCALE_RESOURCES'), \
             patch.object(settings, 'allowed_services', 'aiops-restart-demo'):
            resp = RemediationExecutorService(resource_scaler=self.scaler).execute(request(decision_status='AMBIGUOUS'))
        self.assertEqual(resp.status, 'REJECTED')

    def test_k8s_health_saved_with_postgres(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(history_id=42, key='key', duplicate=False)
        executor = MagicMock()
        from app.schemas import RemediationResponse
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        executor.execute.return_value = RemediationResponse(
            status='SUCCESS', action='SCALE_RESOURCES', executed=True, dry_run=False,
            incident_id='resources-test-001', service_name='aiops-restart-demo',
            message='scaled', started_at=now, finished_at=now,
            details={'namespace': 'aiops-remediation-lab', 'deployment': 'aiops-restart-demo',
                     'from_resources': BEFORE, 'to_resources': AFTER,
                     'health_before': {'status': 'HEALTHY'}, 'health_after': {'status': 'HEALTHY'}})
        with patch.object(settings, 'execution_mode', 'ACTIVE'):
            response = HistoryAwareExecutor(repository=repo, executor=executor).execute(request())
        self.assertEqual(response.details['verification_status'], 'HEALTHY')
        self.assertEqual(repo.finish.call_args.args[2], 'HEALTHY')
        self.assertEqual(repo.finish.call_args.kwargs['health_after']['status'], 'HEALTHY')

    def test_duplicate_history_blocks_second_action(self):
        repo = MagicMock()
        repo.reserve.return_value = Reservation(history_id=42, key='key', duplicate=True,
                                                original_status='SUCCESS', original_mode='ACTIVE', original_executed=True)
        with patch.object(settings, 'execution_mode', 'ACTIVE'):
            response = HistoryAwareExecutor(repository=repo,
                                            executor=RemediationExecutorService(resource_scaler=self.scaler)).execute(request())
        self.assertEqual(response.status, 'SKIPPED')
        self.assertTrue(response.details['duplicate'])
        self.api.read_namespaced_deployment.assert_not_called()


if __name__ == '__main__':
    unittest.main()
