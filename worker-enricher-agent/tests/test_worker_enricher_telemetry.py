import tempfile
import unittest
from pathlib import Path

from app.telemetry_tracker import TelemetryTracker


class TelemetryTrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / 'telemetry.sqlite')
        self.tracker = TelemetryTracker(self.path, min_window_seconds=1,
                                        max_window_seconds=300, incident_gap_seconds=300)

    def tearDown(self):
        self.tmp.cleanup()

    def observe(self, now, rx, tx, container_id='c1', error_key='HTTP_500'):
        return self.tracker.observe(container_id=container_id, error_key=error_key,
                                    rx_bytes=rx, tx_bytes=tx, observed_at=now)

    def test_first_sample_is_incomplete(self):
        x = self.observe(100, 77805, 75961)
        self.assertEqual(x.status, 'FIRST_NETWORK_SAMPLE')
        self.assertIsNone(x.network_in_kb)
        self.assertIsNone(x.anomaly_duration_sec)

    def test_second_sample_calculates_deltas_and_recurrence(self):
        self.observe(100, 77805, 75961)
        x = self.observe(105, 79853, 76985)
        self.assertEqual(x.status, 'READY')
        self.assertEqual(x.network_in_kb, 2)
        self.assertEqual(x.network_out_kb, 1)
        self.assertEqual(x.network_window_seconds, 5)
        self.assertEqual(x.anomaly_duration_sec, 5)

    def test_fast_repeated_events_keep_old_baseline(self):
        self.observe(100, 100, 100)
        self.assertEqual(self.observe(100.2, 120, 140).status, 'WINDOW_TOO_SHORT')
        x = self.observe(101.1, 1124, 1124)
        self.assertEqual(x.network_in_kb, 1)
        self.assertEqual(x.network_window_seconds, 1.1)

    def test_missing_network_counters_does_not_forge_zeros(self):
        x = self.observe(100, None, None)
        self.assertEqual(x.status, 'COUNTERS_MISSING')
        self.assertIsNone(x.network_in_kb)
        x2 = self.observe(110, 1000, 1000)
        self.assertEqual(x2.status, 'FIRST_NETWORK_SAMPLE')

    def test_counter_reset_blocks_prediction(self):
        self.observe(100, 5000, 5000)
        x = self.observe(110, 1000, 1000)
        self.assertEqual(x.status, 'COUNTERS_RESET')
        self.assertIsNone(x.network_in_kb)
        self.assertEqual(self.observe(120, 2024, 2024).network_in_kb, 1)

    def test_stale_window_blocks_prediction(self):
        self.observe(100, 1000, 1000)
        x = self.observe(500, 2000, 2000)
        self.assertEqual(x.status, 'WINDOW_TOO_LONG')
        self.assertIsNone(x.network_in_kb)
        self.assertIsNone(x.anomaly_duration_sec)

    def test_new_error_code_requires_second_event(self):
        self.observe(100, 1000, 1000)
        x = self.observe(105, 2024, 2024, error_key='OOM')
        self.assertEqual(x.status, 'READY')
        self.assertIsNone(x.anomaly_duration_sec)

    def test_new_container_resets_baseline(self):
        self.observe(100, 1000, 1000)
        x = self.observe(110, 5000, 5000, container_id='c2')
        self.assertIsNone(x.network_in_kb)
        self.assertIsNone(x.anomaly_duration_sec)

    def test_db_state_survives_tracker_restart(self):
        self.observe(100, 1000, 1000)
        fresh = TelemetryTracker(self.path, min_window_seconds=1, max_window_seconds=300, incident_gap_seconds=300)
        x = fresh.observe(container_id='c1', error_key='HTTP_500', rx_bytes=2024,
                          tx_bytes=3048, observed_at=102)
        self.assertEqual(x.network_in_kb, 1)
        self.assertEqual(x.network_out_kb, 2)
        self.assertEqual(x.anomaly_duration_sec, 2)

    def test_incident_recurring_after_long_gap_is_new(self):
        self.observe(100, 1000, 1000)
        self.observe(110, 2024, 2024)
        result = self.observe(500, 3050, 3050)
        self.assertIsNone(result.anomaly_duration_sec)

    def test_clock_moved_backwards_does_not_compute_delta(self):
        self.observe(100, 1000, 1000)
        result = self.observe(90, 2024, 2024)
        self.assertEqual(result.status, 'CLOCK_MOVED_BACKWARDS')
        self.assertIsNone(result.network_in_kb)

    def test_zero_network_delta_is_valid(self):
        self.observe(100, 1000, 1000)
        x = self.observe(110, 1000, 1000)
        self.assertEqual(x.status, 'READY')
        self.assertEqual(x.network_in_kb, 0)
        self.assertEqual(x.network_out_kb, 0)


if __name__ == '__main__':
    unittest.main()
