"""Persisted Docker network deltas and observed error recurrence, without invented samples.

The metrics are *window deltas*, NOT rates. 'anomaly_duration_sec' is the
elapsed time between the FIRST and a LATER observed error of the same key;
it is not a measured application downtime or a confirmed anomaly duration.
"""
import sqlite3
from contextlib import closing
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class TelemetryMeasurement:
    status: str
    network_in_kb: Optional[float]
    network_out_kb: Optional[float]
    network_window_seconds: Optional[float]
    anomaly_duration_sec: Optional[int]
    first_observed_error_at: float
    note: str


class TelemetryTracker:
    def __init__(self, db_path: str, *, min_window_seconds: float = 1.0,
                 max_window_seconds: float = 300.0, incident_gap_seconds: float = 300.0):
        if min_window_seconds <= 0 or max_window_seconds <= min_window_seconds:
            raise ValueError("Invalid network sampling window")
        if incident_gap_seconds <= 0:
            raise ValueError("Invalid incident gap")
        self.db_path = db_path
        self.min_window_seconds = min_window_seconds
        self.max_window_seconds = max_window_seconds
        self.incident_gap_seconds = incident_gap_seconds
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path, timeout=10)) as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("CREATE TABLE IF NOT EXISTS samples (container_id TEXT PRIMARY KEY, rx_bytes INTEGER NOT NULL, tx_bytes INTEGER NOT NULL, sampled_at REAL NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS incidents (container_id TEXT NOT NULL, error_key TEXT NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL, PRIMARY KEY(container_id,error_key))")
            con.commit()

    def observe(self, *, container_id: str, error_key: str, rx_bytes: Optional[int],
                tx_bytes: Optional[int], observed_at: Optional[float] = None) -> TelemetryMeasurement:
        now = time.time() if observed_at is None else float(observed_at)
        if not container_id or not error_key:
            raise ValueError("container_id and error_key required")
        valid_counters = (isinstance(rx_bytes, int) and isinstance(tx_bytes, int)
                          and rx_bytes >= 0 and tx_bytes >= 0)
        network_in = network_out = network_window = None
        network_status = "COUNTERS_MISSING" if not valid_counters else "FIRST_NETWORK_SAMPLE"
        first_seen = now
        duration = None
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level=None)) as con:
            # One atomic transaction, even when requests arrive from different threads.
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT rx_bytes, tx_bytes, sampled_at FROM samples WHERE container_id=?", (container_id,)).fetchone()
            update_sample = valid_counters
            if row and valid_counters:
                previous_rx, previous_tx, previous_time = row
                delta_time = now - previous_time
                if delta_time < 0:
                    network_status = "CLOCK_MOVED_BACKWARDS"
                elif delta_time < self.min_window_seconds:
                    network_status = "WINDOW_TOO_SHORT"
                    update_sample = False  # Keep old baseline until sufficient time passes.
                elif delta_time > self.max_window_seconds:
                    network_status = "WINDOW_TOO_LONG"
                elif rx_bytes < previous_rx or tx_bytes < previous_tx:
                    network_status = "COUNTERS_RESET"
                else:
                    network_in = round((rx_bytes - previous_rx) / 1024.0, 5)
                    network_out = round((tx_bytes - previous_tx) / 1024.0, 5)
                    network_window = round(delta_time, 3)
                    network_status = "READY"
            if update_sample:
                con.execute("INSERT INTO samples(container_id,rx_bytes,tx_bytes,sampled_at) VALUES(?,?,?,?) ON CONFLICT(container_id) DO UPDATE SET rx_bytes=excluded.rx_bytes,tx_bytes=excluded.tx_bytes,sampled_at=excluded.sampled_at", (container_id, rx_bytes, tx_bytes, now))

            existing = con.execute("SELECT first_seen,last_seen FROM incidents WHERE container_id=? AND error_key=?", (container_id, error_key)).fetchone()
            if existing and 0 <= now - existing[1] <= self.incident_gap_seconds:
                first_seen = existing[0]
                duration = max(0, int(now - first_seen))
            con.execute("INSERT INTO incidents(container_id,error_key,first_seen,last_seen) VALUES(?,?,?,?) ON CONFLICT(container_id,error_key) DO UPDATE SET first_seen=excluded.first_seen,last_seen=excluded.last_seen", (container_id, error_key, first_seen, now))
            # Keep incident recurrence tracking bounded; samples are limited by container count.
            con.execute("DELETE FROM incidents WHERE last_seen < ?", (now - self.incident_gap_seconds * 2,))
            con.execute("COMMIT")

        note = ("network_in_kb/network_out_kb are KiB transferred between two Docker stats samples; "
                "anomaly_duration_sec is time since first observed recurring error, NOT confirmed downtime")
        return TelemetryMeasurement(status=network_status, network_in_kb=network_in,
                                    network_out_kb=network_out, network_window_seconds=network_window,
                                    anomaly_duration_sec=duration, first_observed_error_at=first_seen, note=note)
