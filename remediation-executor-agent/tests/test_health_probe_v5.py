"""Read-only health verification and orchestration regression tests."""
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import httpx

from app.config import settings
from app.health_probe import TargetHealthProbe
from app.history_executor import HistoryAwareExecutor
from app.remediation_history import Reservation
from app.schemas import RemediationRequest, RemediationResponse

TARGET = 'full-stack-fastapi-template-backend-1'
URL = 'http://192.168.56.11:8000/api/v1/utils/health-check/'


def request():
    return RemediationRequest(incident_id='manual-health-unique-001', service_name=TARGET,
                              recommended_action='RESTART_SERVICE', confidence=.98,
                              decision_status='CONFIDENT', model_name='ExtraTrees',
                              model_version='5.0.0')


def response(executed=False):
    now = datetime.now(timezone.utc)
    return RemediationResponse(status='SUCCESS' if executed else 'DRY_RUN', action='RESTART_SERVICE',
                               executed=executed, dry_run=not executed, incident_id='manual-health-unique-001',
                               service_name=TARGET, command='docker restart ...', message='test', details={},
                               started_at=now, finished_at=now)


class HealthProbeTests(unittest.TestCase):
    def test_boolean_true_200_is_healthy(self):
        probe = TargetHealthProbe(targets={TARGET:URL}, getter=lambda *args, **kwargs: httpx.Response(200, json=True))
        result = probe.probe(TARGET)
        self.assertEqual(result['status'], 'HEALTHY')

    def test_http_200_with_false_is_unhealthy(self):
        probe = TargetHealthProbe(targets={TARGET:URL}, getter=lambda *args, **kwargs: httpx.Response(200, json=False))
        self.assertEqual(probe.probe(TARGET)['status'], 'UNHEALTHY')

    def test_http_500_is_unhealthy(self):
        probe = TargetHealthProbe(targets={TARGET:URL}, getter=lambda *args, **kwargs: httpx.Response(500, json=True))
        self.assertEqual(probe.probe(TARGET)['status'], 'UNHEALTHY')

    def test_connection_error_not_marked_healthy(self):
        def fail(*a, **kw):
            raise httpx.ConnectError('refused')
        probe = TargetHealthProbe(targets={TARGET: URL}, getter=fail, sleeper=lambda _: None)
        self.assertEqual(probe.after_action(TARGET)['status'], 'ERROR')

    def test_unconfigured_target_is_error(self):
        probe = TargetHealthProbe(targets={})
        self.assertFalse(probe.configured(TARGET))
        self.assertEqual(probe.probe(TARGET)['reason'], 'TARGET_NOT_CONFIGURED')

    def test_retry_until_healthy(self):
        values = iter([httpx.Response(500), httpx.Response(200, json=True)])
        probe = TargetHealthProbe(targets={TARGET:URL}, getter=lambda *a, **kw: next(values),
                                  sleeper=lambda _: None)
        out = probe.after_action(TARGET)
        self.assertEqual(out['status'], 'HEALTHY')
        self.assertEqual(out['attempts'], 2)

    def test_reject_embedded_credentials_in_config(self):
        with self.assertRaises(ValueError):
            TargetHealthProbe(targets={TARGET:'http://user:password@192.168.56.11/health'})


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.repo=MagicMock()
        self.repo.reserve.return_value=Reservation(777, 'health-key', False)
        self.runner=MagicMock()
        self.probe=MagicMock()
        self.probe.configured.return_value=True
        self.probe.probe.return_value={'status':'HEALTHY','observed_at':'t0'}
        self.probe.after_action.return_value={'status':'HEALTHY','observed_at':'t1'}

    def test_dryrun_only_records_before(self):
        self.runner.execute.return_value=response(False)
        with patch.object(type(settings), 'is_active_mode', new_callable=lambda: property(lambda self: False)):
            out=HistoryAwareExecutor(self.repo, self.runner, self.probe).execute(request())
        self.assertEqual(out.details['verification_status'], 'NOT_APPLICABLE')
        self.probe.after_action.assert_not_called()
        self.assertIsNone(self.repo.finish.call_args.kwargs['health_after'])
        self.assertEqual(self.repo.finish.call_args.kwargs['health_before']['status'],'HEALTHY')

    def test_successful_action_requires_real_after_probe(self):
        self.runner.execute.return_value=response(True)
        out=HistoryAwareExecutor(self.repo, self.runner, self.probe).execute(request())
        self.probe.after_action.assert_called_once_with(TARGET)
        self.assertEqual(out.details['verification_status'], 'HEALTHY')
        self.assertEqual(out.details['incident_resolution'], 'NOT_ASSESSED')

    def test_unhealthy_after_keeps_execution_success_separate(self):
        self.runner.execute.return_value=response(True)
        self.probe.after_action.return_value={'status':'UNHEALTHY','http_status':503}
        out=HistoryAwareExecutor(self.repo, self.runner, self.probe).execute(request())
        self.assertEqual(out.status, 'SUCCESS')
        self.assertEqual(out.details['verification_status'], 'UNHEALTHY')

    def test_missing_probe_blocks_active_restart(self):
        self.probe.configured.return_value=False
        with patch.object(type(settings), 'is_active_mode', new_callable=lambda: property(lambda self: True)):
            out=HistoryAwareExecutor(self.repo, self.runner, self.probe).execute(request())
        self.assertEqual(out.status, 'REJECTED')
        self.runner.execute.assert_not_called()


if __name__=='__main__': unittest.main()
