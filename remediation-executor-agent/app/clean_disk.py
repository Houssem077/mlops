"""Conservative CLEAN_DISK implementation for a dedicated lab volume.

Never accepts a deletion path from the API request. The admin-configured target
must be a direct child of /cleanup. No recursive traversal, globs, shell,
symlinks, directories, hard links, or recently modified files are deleted.

Security boundary: /cleanup/<service> must be backed by a disposable, private
Docker volume with no untrusted concurrent writer. Do not mount a host path.
"""
from __future__ import annotations

import json
import os
import stat
import time
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.config import settings

ROOT = "/cleanup"
PREFIX = "aiops-tmp-"
SUFFIX = ".tmp"


@dataclass(frozen=True)
class CleanResult:
    status: str
    executed: bool
    message: str
    details: dict


class CleanDiskService:
    def __init__(self, *, clock=None):
        self.clock = clock or time.time

    @staticmethod
    def _target(service_name: str) -> str:
        if not settings.clean_disk_enabled:
            raise ValueError("CLEAN_DISK_DISABLED")
        try:
            targets = json.loads(settings.clean_disk_targets_json)
        except (ValueError, TypeError):
            raise ValueError("CLEAN_DISK_TARGETS_INVALID") from None
        if not isinstance(targets, dict):
            raise ValueError("CLEAN_DISK_TARGETS_INVALID")
        target = targets.get(service_name)
        if not isinstance(target, str):
            raise ValueError("CLEAN_DISK_TARGET_NOT_CONFIGURED")
        # Only /cleanup/<one-literal-directory> is accepted. In particular,
        # /cleanup itself, /tmp, /, .., and nested paths are forbidden.
        path = PurePosixPath(target)
        if (not path.is_absolute() or len(path.parts) != 3 or
                path.parts[0] != "/" or path.parts[1] != "cleanup" or
                path.parts[2] in (".", "..", "") or
                os.path.normpath(target) != target):
            raise ValueError("CLEAN_DISK_UNSAFE_TARGET")
        # Validate that both /cleanup and its child are real directories,
        # not symlinks. No further recursion occurs.
        for p in (ROOT, target):
            try:
                mode = os.lstat(p).st_mode
            except (OSError, ValueError):
                raise ValueError("CLEAN_DISK_TARGET_NOT_ACCESSIBLE") from None
            if not stat.S_ISDIR(mode):
                raise ValueError("CLEAN_DISK_TARGET_NOT_DIRECTORY")
        return target

    @staticmethod
    def _is_candidate(name: str, st: os.stat_result, now: float) -> bool:
        if not name.startswith(PREFIX) or not name.endswith(SUFFIX):
            return False
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            return False
        if st.st_size <= 0 or st.st_size > settings.clean_disk_max_file_bytes:
            return False
        if now - st.st_mtime < settings.clean_disk_min_age_seconds:
            return False
        return True

    def run(self, service_name: str, *, active: bool) -> CleanResult:
        try:
            target = self._target(service_name)
        except ValueError as exc:
            return CleanResult("REJECTED", False, "CLEAN_DISK target not safely configured.",
                               {"cleanup_reason": str(exc)})
        fd = None
        try:
            fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
            now = self.clock()
            candidates = []
            # Open directory via fd to avoid a late path traversal.
            with os.scandir(fd) as scan:
                for entry in scan:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if self._is_candidate(entry.name, st, now):
                        candidates.append((entry.name, st.st_ino, st.st_dev, st.st_size, st.st_mtime_ns))
            candidates.sort(key=lambda x: x[0])
            selected = []
            planned = 0
            for item in candidates:
                if len(selected) >= settings.clean_disk_max_files:
                    break
                if planned + item[3] > settings.clean_disk_max_total_bytes:
                    continue
                selected.append(item)
                planned += item[3]
            safe_details = {
                "cleanup_target": target,
                "eligible_count": len(candidates),
                "planned_file_count": len(selected),
                "planned_bytes": planned,
                "selection": "direct regular files named aiops-tmp-*.tmp; no symlinks or hard links",
                "min_age_seconds": settings.clean_disk_min_age_seconds,
                "limit_files": settings.clean_disk_max_files,
                "limit_bytes": settings.clean_disk_max_total_bytes,
            }
            if not active:
                return CleanResult("DRY_RUN", False, "Dry run: cleanup candidates inspected; no file removed.", safe_details)
            if not selected:
                return CleanResult("SKIPPED", False, "No eligible cleanup files.",
                                   {**safe_details, "deleted_count": 0, "deleted_bytes": 0})

            def free_bytes():
                vfs = os.fstatvfs(fd)
                return vfs.f_bavail * vfs.f_frsize

            before = free_bytes()
            deleted_files = 0
            deleted_bytes = 0
            failed = 0
            # Restrict removal to the same directory handle. We re-check each
            # inode and mtime just before removal. There must be no untrusted
            # writer in this private test volume.
            for name, inode, dev, size, mtime_ns in selected:
                item_fd = None
                try:
                    item_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                                      dir_fd=fd)
                    current = os.fstat(item_fd)
                    if (not self._is_candidate(name, current, self.clock()) or
                            (current.st_ino, current.st_dev, current.st_size, current.st_mtime_ns) !=
                            (inode, dev, size, mtime_ns)):
                        failed += 1
                        continue
                    os.unlink(name, dir_fd=fd)
                    deleted_files += 1
                    deleted_bytes += size
                except OSError:
                    failed += 1
                finally:
                    if item_fd is not None:
                        os.close(item_fd)
            after = free_bytes()
            info = {**safe_details, "deleted_count": deleted_files,
                    "deleted_bytes": deleted_bytes, "failed_count": failed,
                    "free_before_bytes": before, "free_after_bytes": after,
                    "free_delta_bytes": after - before,
                    "incident_resolution": "NOT_ASSESSED"}
            if failed:
                return CleanResult("FAILED", deleted_files > 0,
                                   "Some eligible files could not be safely removed; no automatic retry.", info)
            if deleted_files > 0:
                return CleanResult("SUCCESS", True,
                                   "Eligible temporary files removed from dedicated cleanup volume.", info)
            return CleanResult("SKIPPED", False, "No eligible files removed.", info)
        except OSError:
            return CleanResult("FAILED", False, "CLEAN_DISK could not inspect the configured target.",
                               {"cleanup_reason": "FILESYSTEM_ACCESS_ERROR"})
        finally:
            if fd is not None:
                os.close(fd)
