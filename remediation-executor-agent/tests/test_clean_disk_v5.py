"""CLEAN_DISK: only private /cleanup service directories; never user-selected paths."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.config import settings
from app.clean_disk import CleanDiskService, ROOT
from app.executor_service import RemediationExecutorService
from app.schemas import RemediationRequest


def request(**kwargs):
    value = dict(incident_id="clean-sandbox-001", source="SERVER", worker_id="worker",
                 service_name="aiops-health-demo", target_kind="HOST",
                 recommended_action="CLEAN_DISK", confidence=.96, decision_status="CONFIDENT",
                 model_name="ExtraTrees", model_version="5.0.0")
    value.update(kwargs)
    return RemediationRequest(**value)


class CleanDiskTests(unittest.TestCase):
    def setUp(self):
        # Recreate the production structure under a private temp root;
        # tests never access the real /cleanup path.
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "cleanup"
        self.root.mkdir()
        self.target = self.root / "aiops-health-demo"
        self.target.mkdir()
        self.patches = [
            patch("app.clean_disk.ROOT", str(self.root)),
            patch.object(settings, "clean_disk_enabled", True),
            patch.object(settings, "clean_disk_targets_json", '{"aiops-health-demo":"/cleanup/aiops-health-demo"}'),
            patch.object(settings, "clean_disk_min_age_seconds", 60),
            patch.object(settings, "clean_disk_max_files", 20),
            patch.object(settings, "clean_disk_max_file_bytes", 1024 * 1024),
            patch.object(settings, "clean_disk_max_total_bytes", 5 * 1024 * 1024),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        # During tests, map the known literal production target to our temp
        # dir, without weakening the production code's path validation.
        self.cleaner = CleanDiskService()
        self.real_target = self.cleaner._target
        self.mock_target = patch.object(self.cleaner, "_target", return_value=str(self.target))
        self.mock_target.start()
        self.addCleanup(self.mock_target.stop)

    def make(self, name, *, age=180, size=1024):
        p = self.target / name
        p.write_bytes(b"T" * size)
        stamp = time.time() - age
        os.utime(p, (stamp, stamp))
        return p

    def test_dry_run_does_not_delete(self):
        p = self.make("aiops-tmp-old.tmp")
        result = self.cleaner.run("aiops-health-demo", active=False)
        self.assertEqual(result.status, "DRY_RUN")
        self.assertFalse(result.executed)
        self.assertEqual(result.details["planned_bytes"], 1024)
        self.assertTrue(p.exists())

    def test_active_only_deletes_matching_old_direct_files(self):
        old = self.make("aiops-tmp-old.tmp")
        recent = self.make("aiops-tmp-new.tmp", age=2)
        other = self.make("keep-me.txt")
        folder = self.target / "nested"; folder.mkdir()
        nested = folder / "aiops-tmp-nested.tmp"; nested.write_bytes(b"keep")
        symlink = self.target / "aiops-tmp-symlink.tmp"; symlink.symlink_to(other)
        result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "SUCCESS")
        self.assertTrue(result.executed)
        self.assertEqual(result.details["deleted_count"], 1)
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(other.exists())
        self.assertTrue(nested.exists())
        self.assertTrue(symlink.is_symlink())

    def test_hardlinks_are_not_removed(self):
        p = self.make("aiops-tmp-hardlink.tmp")
        os.link(p, self.target / "file-with-second-link")
        result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "SKIPPED")
        self.assertTrue(p.exists())

    def test_file_size_limits(self):
        p = self.make("aiops-tmp-too-large.tmp", size=10_000)
        with patch.object(settings, "clean_disk_max_file_bytes", 100):
            result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "SKIPPED")
        self.assertTrue(p.exists())

    def test_file_count_limit(self):
        self.make("aiops-tmp-a.tmp")
        self.make("aiops-tmp-b.tmp")
        with patch.object(settings, "clean_disk_max_files", 1):
            result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.details["deleted_count"], 1)
        self.assertEqual(sum(p.exists() for p in self.target.glob("aiops-tmp-*.tmp")), 1)

    def test_failure_not_reported_success(self):
        self.make("aiops-tmp-a.tmp")
        with patch("app.clean_disk.os.unlink", side_effect=PermissionError("no")):
            result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "FAILED")
        self.assertFalse(result.executed)


    def test_partial_deletion_is_failure_not_success(self):
        self.make("aiops-tmp-a.tmp")
        self.make("aiops-tmp-b.tmp")
        original_unlink = os.unlink
        count = [0]
        def unlink_one_then_fail(*args, **kwargs):
            count[0] += 1
            if count[0] == 2:
                raise PermissionError("blocked")
            return original_unlink(*args, **kwargs)
        with patch("app.clean_disk.os.unlink", side_effect=unlink_one_then_fail):
            result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "FAILED")
        self.assertTrue(result.executed)
        self.assertEqual(result.details["deleted_count"], 1)
        self.assertEqual(result.details["failed_count"], 1)

    def test_new_file_not_eligible(self):
        recent = self.make("aiops-tmp-recent.tmp", age=10)
        out = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(out.status, "SKIPPED")
        self.assertTrue(recent.exists())

    def test_cleanup_disabled_rejects(self):
        self.mock_target.stop()
        with patch.object(settings, "clean_disk_enabled", False):
            result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "REJECTED")
        self.assertEqual(result.details["cleanup_reason"], "CLEAN_DISK_DISABLED")
        self.mock_target.start()

    def test_no_target_mapping_rejects(self):
        self.mock_target.stop()
        with patch.object(settings, "clean_disk_targets_json", "{}"):
            result = self.cleaner.run("aiops-health-demo", active=True)
        self.assertEqual(result.status, "REJECTED")
        self.mock_target.start()

    def test_unsafe_config_paths_rejected(self):
        self.mock_target.stop()
        for path in ["/", "/etc", "/cleanup", "/cleanup/../etc", "/tmp/mine", "/cleanup/demo/sub"]:
            with self.subTest(path=path), patch.object(settings, "clean_disk_targets_json", '{"aiops-health-demo":"' + path + '"}'):
                result = self.cleaner.run("aiops-health-demo", active=True)
            self.assertEqual(result.status, "REJECTED")
        self.mock_target.start()

    def test_service_allowlist_and_host_kind_mandatory(self):
        service = RemediationExecutorService(cleaner=self.cleaner)
        with patch.object(settings, "allowed_actions", "CLEAN_DISK"), patch.object(settings, "allowed_services", "aiops-health-demo"):
            wrong_kind = service.execute(request(target_kind="DOCKER_CONTAINER"))
            wrong_service = service.execute(request(service_name="production-db"))
        self.assertEqual(wrong_kind.status, "REJECTED")
        self.assertEqual(wrong_service.status, "REJECTED")

    def test_low_confidence_rejected(self):
        service = RemediationExecutorService(cleaner=self.cleaner)
        with patch.object(settings, "allowed_actions", "CLEAN_DISK"), patch.object(settings, "allowed_services", "aiops-health-demo"):
            out = service.execute(request(confidence=.2))
        self.assertEqual(out.status, "REJECTED")


if __name__ == "__main__":
    unittest.main()
