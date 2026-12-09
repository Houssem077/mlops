import os
import unittest
from unittest.mock import patch
from app.incident_contract import build_incident_from_enriched_log


class DockerTargetContractTest(unittest.TestCase):
    def test_docker_enricher_category_is_separate_from_target(self):
        raw = {
            'enrichment_status':'SUCCESS',
            'container_name':'full-stack-fastapi-template-backend-1',
            'cpu_usage_percent':2.2,
            'memory_usage_percent':3.1,
            'disk_usage_percent':70.1,
            'network_in_kb':1.5,
            'network_out_kb':1.5,
            'anomaly_duration_sec':45,
            'error_code':'HTTP_500',
            '@timestamp':'2026-12-02T12:00:00Z',
        }
        with patch.dict(os.environ, {'ML_SERVICE_TYPE_MAP':'{"full-stack-fastapi-template-backend-1":"API"}'}):
            incident, issues = build_incident_from_enriched_log(
                raw, {}, 'HTTP_500', 'synthetic application error', 'abc-123'
            )
        self.assertEqual(issues, [])
        self.assertEqual(incident['service_name'],'API')
        self.assertEqual(incident['target_service_name'],'full-stack-fastapi-template-backend-1')
        self.assertEqual(incident['target_kind'],'DOCKER_CONTAINER')

if __name__ == '__main__':
    unittest.main()
