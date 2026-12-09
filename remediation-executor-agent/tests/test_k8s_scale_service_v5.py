"""SCALE_SERVICE security and behavior tests. API calls are mocked, no cluster access."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from kubernetes.client.exceptions import ApiException

from app.config import settings
from app.k8s_scale_service import K8sServiceScaler
from app.executor_service import RemediationExecutorService
from app.history_executor import HistoryAwareExecutor
from app.remediation_history import Reservation
from app.schemas import RemediationRequest

TARGETS = '{"aiops-restart-demo":{"namespace":"aiops-remediation-lab","deployment":"aiops-restart-demo"}}'


def obj(**k): return NS(**k)


def deployment(desired=1, ready=1, available=1, updated=1, *, labels=None, selector=None, gen=1, observed=1):
    return obj(metadata=obj(name='aiops-restart-demo',namespace='aiops-remediation-lab', generation=gen),
               spec=obj(replicas=desired,selector=obj(match_labels=selector if selector is not None else {'app':'aiops-restart-demo'}),
                        template=obj(metadata=obj(labels=labels if labels is not None else {'aiops.lab/remediation-allowed':'true'}))),
               status=obj(ready_replicas=ready,available_replicas=available,updated_replicas=updated,observed_generation=observed))


def scale(desired=1, version='101'):
    return obj(metadata=obj(name='aiops-restart-demo',namespace='aiops-remediation-lab',resource_version=version),
               spec=obj(replicas=desired))


def request(**values):
    d=dict(incident_id='scale-test-001',source='SERVER',worker_id='worker',service_name='aiops-restart-demo',
           recommended_action='SCALE_SERVICE',confidence=.95,decision_status='CONFIDENT',
           target_kind='K8S_DEPLOYMENT',model_name='ExtraTrees',model_version='5.0.0')
    d.update(values)
    return RemediationRequest(**d)


class ScaleServiceTests(unittest.TestCase):
    def setUp(self):
        self.patches=[patch.object(settings,'k8s_scale_enabled',True),
                      patch.object(settings,'k8s_scale_targets_json',TARGETS),
                      patch.object(settings,'k8s_scale_target_replicas',2),
                      patch.object(settings,'k8s_scale_verify_timeout_seconds',2),
                      patch.object(settings,'k8s_scale_poll_seconds',.1)]
        for p in self.patches: p.start();self.addCleanup(p.stop)
        self.apps=MagicMock()
        self.apps.read_namespaced_deployment.return_value=deployment()
        self.apps.read_namespaced_deployment_scale.return_value=scale()
        self.apps.replace_namespaced_deployment_scale.return_value=scale(2)
        self.scaler=K8sServiceScaler(apps=self.apps,sleeper=lambda _:None)

    def test_dry_run_no_update(self):
        result=self.scaler.run('aiops-restart-demo',active=False)
        self.assertEqual((result.status,result.executed),('DRY_RUN',False))
        self.assertEqual(result.details['planned_pod_increase'],1)
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

    def test_disabled_prevents_api(self):
        with patch.object(settings,'k8s_scale_enabled',False):
            self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')
        self.apps.read_namespaced_deployment.assert_not_called()

    def test_unapproved_service_rejected(self):
        self.assertEqual(self.scaler.run('coredns',active=True).status,'REJECTED')
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

    def test_other_namespace_rejected(self):
        with patch.object(settings,'k8s_scale_targets_json','{"aiops-restart-demo":{"namespace":"kube-system","deployment":"coredns"}}'):
            self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_invalid_json_rejected(self):
        with patch.object(settings,'k8s_scale_targets_json','no'):
            self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_scaled_from_zero_rejected(self):
        self.apps.read_namespaced_deployment.return_value=deployment(0,0,0,0)
        self.apps.read_namespaced_deployment_scale.return_value=scale(0)
        self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

    def test_already_two_is_skipped(self):
        self.apps.read_namespaced_deployment.return_value=deployment(2,2,2,2)
        self.apps.read_namespaced_deployment_scale.return_value=scale(2)
        result=self.scaler.run('aiops-restart-demo',active=True)
        self.assertEqual(result.status,'SKIPPED')
        self.assertFalse(result.executed)
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

    def test_unhealthy_current_pod_rejected(self):
        self.apps.read_namespaced_deployment.return_value=deployment(1,0,0,1)
        self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_unexpected_selector_rejected(self):
        self.apps.read_namespaced_deployment.return_value=deployment(selector={'app':'coredns'})
        self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_missing_approval_label_rejected(self):
        self.apps.read_namespaced_deployment.return_value=deployment(labels={'app':'aiops-restart-demo'})
        self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_generation_not_observed_rejected(self):
        self.apps.read_namespaced_deployment.return_value=deployment(gen=2,observed=1)
        self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_missing_version_rejected(self):
        self.apps.read_namespaced_deployment_scale.return_value=scale(version='')
        self.assertEqual(self.scaler.run('aiops-restart-demo',active=True).status,'REJECTED')

    def test_active_scale_with_precondition_and_ready_verification(self):
        def read_deployment(*args,**kwargs):
            return deployment(2,2,2,2,gen=2,observed=2) if self.apps.replace_namespaced_deployment_scale.called else deployment()
        def read_scale(*args,**kwargs):
            return scale(2,'102') if self.apps.replace_namespaced_deployment_scale.called else scale()
        self.apps.read_namespaced_deployment.side_effect=read_deployment
        self.apps.read_namespaced_deployment_scale.side_effect=read_scale
        result=self.scaler.run('aiops-restart-demo',active=True)
        self.assertEqual((result.status,result.executed),('SUCCESS',True))
        self.assertEqual(result.details['health_after']['status'],'HEALTHY')
        self.assertEqual(result.details['health_after']['ready_replicas'],2)
        a,kw=self.apps.replace_namespaced_deployment_scale.call_args
        self.assertEqual(a[:2],('aiops-restart-demo','aiops-remediation-lab'))
        self.assertEqual(kw['body'].metadata.resource_version,'101')
        self.assertEqual(kw['body'].spec.replicas,2)

    def test_api_conflict_is_failure(self):
        self.apps.replace_namespaced_deployment_scale.side_effect=ApiException(status=409,reason='Conflict')
        result=self.scaler.run('aiops-restart-demo',active=True)
        self.assertEqual((result.status,result.executed),('FAILED',False))

    def test_timeout_reports_executed_not_healthy(self):
        times=iter([0,10]);self.scaler.clock=lambda:next(times)
        result=self.scaler.run('aiops-restart-demo',active=True)
        self.assertEqual((result.status,result.executed),('FAILED',True))
        self.assertEqual(result.details['health_after']['status'],'UNHEALTHY')

    def test_reject_wrong_target_kind_before_api(self):
        with patch.object(settings,'allowed_actions','SCALE_SERVICE'),patch.object(settings,'allowed_services','aiops-restart-demo'):
            result=RemediationExecutorService(service_scaler=self.scaler).execute(request(target_kind='HOST'))
        self.assertEqual(result.status,'REJECTED')
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

    def test_reject_low_confidence_before_api(self):
        with patch.object(settings,'allowed_actions','SCALE_SERVICE'),patch.object(settings,'allowed_services','aiops-restart-demo'):
            result=RemediationExecutorService(service_scaler=self.scaler).execute(request(confidence=.1))
        self.assertEqual(result.status,'REJECTED')
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

    def test_reject_non_confident_before_api(self):
        with patch.object(settings,'allowed_actions','SCALE_SERVICE'),patch.object(settings,'allowed_services','aiops-restart-demo'):
            result=RemediationExecutorService(service_scaler=self.scaler).execute(request(decision_status='AMBIGUOUS'))
        self.assertEqual(result.status,'REJECTED')

    def test_scaling_history_health_proof(self):
        repo=MagicMock()
        repo.reserve.return_value=Reservation(history_id=101,key='key',duplicate=False)
        self.scaler.apps.read_namespaced_deployment.side_effect=lambda *a,**k: deployment(2,2,2,2,gen=2,observed=2) if self.apps.replace_namespaced_deployment_scale.called else deployment()
        self.scaler.apps.read_namespaced_deployment_scale.side_effect=lambda *a,**k: scale(2,'102') if self.apps.replace_namespaced_deployment_scale.called else scale()
        with patch.object(settings,'allowed_actions','SCALE_SERVICE'),patch.object(settings,'allowed_services','aiops-restart-demo'),patch.object(settings,'execution_mode','ACTIVE'):
            response=HistoryAwareExecutor(repository=repo,executor=RemediationExecutorService(service_scaler=self.scaler)).execute(request())
        self.assertEqual(response.status,'SUCCESS')
        self.assertEqual(response.details['verification_status'],'HEALTHY')
        self.assertEqual(repo.finish.call_args.args[2],'HEALTHY')
        self.assertEqual(repo.finish.call_args.kwargs['health_after']['ready_replicas'],2)

    def test_duplicate_history_blocks_scale(self):
        repo=MagicMock()
        repo.reserve.return_value=Reservation(history_id=101,key='key',duplicate=True,original_status='SUCCESS',original_mode='ACTIVE',original_executed=True)
        response=HistoryAwareExecutor(repository=repo,executor=RemediationExecutorService(service_scaler=self.scaler)).execute(request())
        self.assertEqual(response.status,'SKIPPED')
        self.assertTrue(response.details['duplicate'])
        self.apps.read_namespaced_deployment.assert_not_called()
        self.apps.replace_namespaced_deployment_scale.assert_not_called()

if __name__=='__main__':unittest.main()
