import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

# The production Docker image installs Docker SDK. Allow unit tests to run on a
# host without it as well; integration with the socket is intentionally mocked.
if importlib.util.find_spec('docker') is None:
    docker_stub = types.ModuleType('docker')
    errors_stub = types.ModuleType('docker.errors')
    class NotFound(Exception):
        pass
    errors_stub.NotFound = NotFound
    docker_stub.errors = errors_stub
    docker_stub.from_env = lambda: None
    sys.modules['docker'] = docker_stub
    sys.modules['docker.errors'] = errors_stub

from app.config import settings
from app.enrichment_service import WorkerEnrichmentService


class FakeImage:
    tags = ['backend:latest']


class FakeContainer:
    def __init__(self):
        self.id = 'a' * 64
        self.name = 'full-stack-fastapi-template-backend-1'
        self.status = 'running'
        self.image = FakeImage()
        self.attrs = {'NetworkSettings': {'Networks': {'app': {'IPAddress': '172.19.0.7'}}}}
        self.stats_calls = 0

    def reload(self):
        pass

    def stats(self, stream=False):
        self.stats_calls += 1
        c = self.stats_calls
        return {
            'cpu_stats': {'cpu_usage': {'total_usage': 2010}, 'system_cpu_usage': 8000, 'online_cpus': 1},
            'precpu_stats': {'cpu_usage': {'total_usage': 2000}, 'system_cpu_usage': 7000},
            'memory_stats': {'usage': 500, 'limit': 1000, 'stats': {'cache': 100}},
            'networks': {'eth0': {'rx_bytes': 77805 + (c - 1) * 2048,
                                  'tx_bytes': 75961 + (c - 1) * 1024}},
        }


class FakeDockerClient:
    def __init__(self, container):
        self.containers = self
        self.container = container

    def get(self, name):
        assert name in (self.container.name, self.container.id)
        return self.container


class WorkerServiceTests(unittest.TestCase):
    def test_first_event_incomplete_then_second_ready(self):
        with tempfile.TemporaryDirectory() as temp:
            previous_path = settings.telemetry_db_path
            settings.telemetry_db_path = str(Path(temp) / 'telemetry.sqlite')
            try:
                fake = FakeDockerClient(FakeContainer())
                with patch('app.enrichment_service.docker.from_env', return_value=fake):
                    service = WorkerEnrichmentService()
                event = {'message': 'ERROR HTTP_500 test', 'error_code': 'HTTP_500',
                         'container': {'name': fake.container.name}}
                with patch('app.enrichment_service.time.time', side_effect=[100.0, 105.0]):
                    first = service.enrich(event)
                    second = service.enrich(event)
                self.assertEqual(first.status, 'PARTIAL')
                self.assertIsNone(first.event['network_in_kb'])
                self.assertIsNone(first.event['anomaly_duration_sec'])
                self.assertEqual(second.status, 'SUCCESS')
                self.assertEqual(second.event['network_in_kb'], 2.0)
                self.assertEqual(second.event['network_out_kb'], 1.0)
                self.assertEqual(second.event['anomaly_duration_sec'], 5)
                self.assertEqual(second.event['error_code'], 'HTTP_500')
                self.assertEqual(second.event['container_name'], fake.container.name)
            finally:
                settings.telemetry_db_path = previous_path


if __name__ == '__main__':
    unittest.main()
