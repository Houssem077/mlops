import os
import unittest
from unittest.mock import Mock, patch

from app.remediation_client import _plan, trigger_remediation
from app.schemas import IncidentInput

INC = {
    'id': 'sample-1001', 'source': 'SERVER', 'worker_id': 'worker',
    'service_name': 'API',
    'target_service_name': 'full-stack-fastapi-template-backend-1',
    'target_kind': 'DOCKER_CONTAINER',
}
PRED = {
    'recommended_action': 'RESTART_SERVICE', 'confidence': 0.95,
    'decision_status': 'CONFIDENT', 'model_version': '5.0.0', 'model_name': 'ExtraTrees',
}


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            'REMEDIATION_AUTO_TRIGGER': 'false',
            'REMEDIATION_ROUTING_MODE': 'observe',
            'REMEDIATION_DOCKER_EXECUTOR_BASE_URL': 'http://192.168.56.11:8010',
            'REMEDIATION_K3S_EXECUTOR_BASE_URL': 'http://192.168.56.11:8088',
            'REMEDIATION_HOST_EXECUTOR_BASE_URL': 'http://192.168.56.11:8089',
            'REMEDIATION_ALERT_EXECUTOR_BASE_URL': 'http://192.168.56.11:8090',
        }, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def call(self, inc=None, pred=None):
        return trigger_remediation(INC if inc is None else inc, PRED if pred is None else pred)

    @patch('app.remediation_client.requests.post')
    def test_disabled_does_not_post(self, post):
        result = self.call()
        self.assertFalse(result['triggered'])
        self.assertEqual(result['reason'], 'AUTO_TRIGGER_DISABLED')
        self.assertEqual(result['route'], 'docker')
        self.assertEqual(result['request_body']['service_name'], INC['target_service_name'])
        self.assertEqual(result['request_body']['ml_service_type'], 'API')
        post.assert_not_called()

    @patch('app.remediation_client.requests.post')
    def test_observe_even_when_auto_flag_enabled_does_not_post(self, post):
        os.environ['REMEDIATION_AUTO_TRIGGER'] = 'true'
        self.assertEqual(self.call()['reason'], 'ROUTING_OBSERVATION_ONLY')
        post.assert_not_called()

    @patch('app.remediation_client.requests.post')
    def test_no_action_does_not_post_even_dispatch(self, post):
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch')
        self.assertEqual(self.call(pred={**PRED,'recommended_action':'NO_ACTION'})['reason'], 'NO_ACTION')
        post.assert_not_called()

    def test_requires_kind(self):
        self.assertEqual(self.call(inc={**INC, 'target_kind':None})['reason'], 'TARGET_KIND_MISMATCH')

    def test_target_not_ml_category(self):
        self.assertEqual(self.call(inc={**INC, 'target_service_name':'API'})['reason'], 'REAL_TARGET_REQUIRED')

    def test_nan_confidence_is_refused(self):
        self.assertEqual(self.call(pred={**PRED, "confidence":float("nan")})["reason"], "INVALID_CONFIDENCE")

    def test_missing_id(self):
        self.assertEqual(self.call(inc={**INC, 'id': None})['reason'], 'INCIDENT_ID_REQUIRED')

    def test_wrong_kind_rejected(self):
        self.assertEqual(self.call(inc={**INC, 'target_kind':'K8S_DEPLOYMENT'})['reason'], 'TARGET_KIND_MISMATCH')

    def test_low_confidence_blocked_even_when_auto_true(self):
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch')
        self.assertEqual(self.call(pred={**PRED, 'confidence':0.47, 'decision_status':'LOW_CONFIDENCE'})['reason'], 'LOW_OR_AMBIGUOUS_CONFIDENCE')

    def test_ambiguous_blocked(self):
        self.assertEqual(self.call(pred={**PRED,'decision_status':'AMBIGUOUS'})['reason'], 'LOW_OR_AMBIGUOUS_CONFIDENCE')

    def test_alert_low_confidence_explicit_only(self):
        p = {**PRED, 'recommended_action':'ALERT_ADMIN', 'confidence':0.47, 'decision_status':'LOW_CONFIDENCE'}
        self.assertEqual(self.call(pred=p)['route'], 'alert')

    def test_alert_pod_target_is_refused(self):
        p = {**PRED,'recommended_action':'ALERT_ADMIN'}
        self.assertEqual(self.call(inc={**INC,'target_kind':'K8S_POD'}, pred=p)['reason'], 'STABLE_TARGET_REQUIRED')

    def test_host_route(self):
        p = {**PRED,'recommended_action':'CLEAN_DISK'}
        inc = {**INC, 'target_kind':'HOST','target_service_name':'aiops-health-demo'}
        self.assertEqual(self.call(inc=inc, pred=p)['route'], 'host')

    def test_k3s_routes(self):
        inc = {**INC,'target_kind':'K8S_DEPLOYMENT','target_service_name':'aiops-restart-demo'}
        for action in ['RESTART_POD','SCALE_SERVICE','SCALE_RESOURCES']:
            with self.subTest(action=action):
                self.assertEqual(self.call(inc=inc,pred={**PRED,'recommended_action':action})['route'],'k3s')

    def test_unsupported(self):
        self.assertEqual(self.call(pred={**PRED,'recommended_action':'DELETE_VOLUME'})['reason'], 'UNSUPPORTED_ACTION')

    @patch('app.remediation_client.requests.post')
    def test_no_url_fail_closed(self, post):
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch')
        os.environ.pop('REMEDIATION_DOCKER_EXECUTOR_BASE_URL')
        self.assertEqual(self.call()['reason'], 'EXECUTOR_URL_NOT_CONFIGURED')
        post.assert_not_called()

    @patch('app.remediation_client.requests.post')
    def test_refuses_embedded_url_credentials(self, post):
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch',
                          REMEDIATION_DOCKER_EXECUTOR_BASE_URL='http://user:pw@192.168.56.11:8010')
        self.assertEqual(self.call()['reason'], 'EXECUTOR_URL_NOT_CONFIGURED')
        post.assert_not_called()

    @patch('app.remediation_client.requests.post')
    def test_dispatch_success(self, post):
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch')
        response = Mock(ok=True, status_code=200, content=b'{}')
        response.json.return_value = {'status':'DRY_RUN', 'executed':False}
        post.return_value = response
        res = self.call()
        self.assertTrue(res['triggered'])
        self.assertTrue(res['success'])
        args,kwargs = post.call_args
        self.assertEqual(args[0], 'http://192.168.56.11:8010/remediate')
        self.assertEqual(kwargs['json']['target_kind'], 'DOCKER_CONTAINER')

    @patch('app.remediation_client.requests.post')
    def test_http_200_rejected_is_not_success(self, post):
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch')
        response = Mock(ok=True, status_code=200, content=b'{}')
        response.json.return_value = {'status':'REJECTED'}
        post.return_value = response
        res = self.call()
        self.assertTrue(res['triggered'])
        self.assertFalse(res['success'])

    @patch('app.remediation_client.requests.post')
    def test_timeout_no_automatic_retry(self, post):
        import requests
        os.environ.update(REMEDIATION_AUTO_TRIGGER='true', REMEDIATION_ROUTING_MODE='dispatch')
        post.side_effect = requests.Timeout('test')
        res = self.call()
        self.assertEqual(res['reason'],'DELIVERY_OUTCOME_UNKNOWN_NO_AUTO_RETRY')
        self.assertEqual(post.call_count, 1)

    def test_schema_preserves_infrastructure_target(self):
        data = {**INC,'anomaly_type':'APPLICATION','severity':'HIGH','error_code':'500',
                'cpu_usage_percent':2.0,'memory_usage_percent':5.0,'disk_usage_percent':75.0,
                'network_in_kb':1.2,'network_out_kb':1.2,'anomaly_duration_sec':90}
        model = IncidentInput(**data)
        self.assertEqual(model.target_kind, 'DOCKER_CONTAINER')
        self.assertEqual(model.target_service_name, INC['target_service_name'])


if __name__ == '__main__':
    unittest.main()
