"""Import from a verified read-only Windows volume once it is clean after a resize."""

import json
import os
import pwd
import signal
import stat
import subprocess
import sys
from pathlib import Path

from apps.appbridge import TRANSFERS, atomic_record, migrate, selection
from installer.assessment.live import mounted_volume
from installer.assessment.runtime import valid_identity, verified_volume, verify_share_access
from installer.assessment.windows import EvidenceError


CONFIG = Path("/etc/debian-move/import.json")
MAX_BYTES = 4 * 1024 * 1024


def pending_request(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid or metadata.st_mode & 0o077
                or not 0 < metadata.st_size <= MAX_BYTES):
            raise EvidenceError("The saved data request is not private.")
        data = json.loads(stream.read(MAX_BYTES + 1))
    if (set(data) != {"uid", "identity", "appbridge"} or not valid_identity(data["identity"])
            or type(data["uid"]) is not int or data["uid"] < 1000 or not selection(data)):
        raise EvidenceError("The app data request is incomplete.")
    return data


def worker(source, destination):
    # The target account does not necessarily exist in the live system.
    # Both directories are pinned before dropping privileges. The logical
    # home is used only for references in settings, never to open files.
    uid, gid = os.getuid(), os.getgid()
    home = Path(f"/proc/self/fd/{destination}")
    installed = Path(os.environ["HOME"])
    metadata = os.fstat(destination)
    if (uid < 1000 or not gid or metadata.st_uid != uid or not stat.S_ISDIR(metadata.st_mode)
            or installed.parent != Path("/home") or installed.name in (".", "..")
            or not stat.S_ISDIR(os.fstat(source).st_mode) or not os.fstatvfs(source).f_flag & os.ST_RDONLY):
        raise EvidenceError("The app data source or destination is unavailable.")
    request = selection({"appbridge": json.loads(sys.stdin.buffer.read(MAX_BYTES + 1))})
    os.umask(0o077)
    results = migrate(source, home, uid, gid, request, installed_home=installed)
    print(json.dumps(results))


def as_account(source, home, uid, gid, installed_home, choices):
    """Use the same unprivileged data path in Calamares and after a resize."""
    if uid < 1000 or not gid or os.geteuid() != 0:
        raise EvidenceError("AppBridge could not verify the Debian account.")
    destination = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC)
    try:
        result = subprocess.run(
            ["/usr/bin/python3", "-E", "-s", "-m", "apps.deferred", "--reader", str(source), str(destination)],
            cwd=Path(__file__).resolve().parents[1], pass_fds=(source, destination),
            user=uid, group=gid, extra_groups=(),
            env={"PATH": "/usr/sbin:/usr/bin", "HOME": str(installed_home), "LANG": "C.UTF-8"},
            input=json.dumps(choices), capture_output=True, check=True, text=True,
        )
    finally:
        os.close(destination)
    report = json.loads(result.stdout)
    if (not isinstance(report, dict) or len(report) > 64
            or not all(isinstance(k, str) and k.isprintable() and 0 < len(k) <= 80 and "/" not in k
                       and k not in (".", "..") and v in (
                           "copied", "copy_failed", "no_data", "imported", "preserved") for k, v in report.items())):
        raise EvidenceError("The app data result could not be verified.")
    return report


def perform():
    if not CONFIG.exists():
        return
    if os.geteuid() != 0:
        raise EvidenceError("Use the AppBridge import service.")
    value = pending_request(CONFIG)
    account = pwd.getpwuid(value["uid"])
    gid = account.pw_gid
    try:
        device = verified_volume(value["identity"])
        verify_share_access(device)
        atomic_record(TRANSFERS, {"Windows app data": "copying"}, gid)
        with mounted_volume(device, "ntfs", uid=account.pw_uid, gid=gid) as source:
            report = as_account(source, account.pw_dir, account.pw_uid, gid, account.pw_dir, value["appbridge"])
        atomic_record(TRANSFERS, report, gid)
        CONFIG.unlink()
    except (EvidenceError, KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError):
        atomic_record(TRANSFERS, {"Windows app data": "source_unavailable"}, gid)
        raise


def import_if_ready():
    try:
        perform()
    except (EvidenceError, KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError):
        print("AppBridge will check the selected Windows data again at the next boot.", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--reader":
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT, signal.SIGTERM})
        worker(int(sys.argv[2]), int(sys.argv[3]))
    else:
        raise SystemExit(import_if_ready())
