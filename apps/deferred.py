"""Import from a verified read-only Windows volume once it is clean after a resize."""

import json
import os
import pwd
import select
import signal
import stat
import subprocess
import sys
from pathlib import Path

from apps import diagnostics, imports
from apps.appbridge import TRANSFERS, atomic_record, migrate, selection, pending_transfers
from installer.assessment.live import mounted_volume
from installer.assessment.runtime import valid_identity, verified_system, wait_for_system_volume, record_check
from installer.assessment.windows import EvidenceError, IMPORT_NTFS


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
    request = json.loads(sys.stdin.buffer.read(MAX_BYTES + 1))
    choices = selection(request)
    os.umask(0o077)
    IMPORT_NTFS.set(True)

    def notify(name, status):
        print(json.dumps([name, status]), flush=True)

    migrate(source, home, uid, gid, choices, installed_home=installed, completed=request["done"],
            running=lambda: imports.active(uid), checkpoint=notify)


def shutdown_pending():
    return bool(signal.sigpending() & {signal.SIGINT, signal.SIGTERM})


def messages(stream):
    """Allow shutdown between records, even during a large first library copy."""
    pending = b""
    while True:
        if shutdown_pending():
            raise InterruptedError("Stopping the data reader for shutdown.")
        if not select.select([stream], [], [], 0.3)[0]:
            continue
        chunk = os.read(stream.fileno(), 4096)
        if not chunk:
            if pending:
                raise EvidenceError("The data reader stopped during a checkpoint.")
            return
        lines = (pending + chunk).split(b"\n")
        if any(len(line) > 1024 for line in lines):
            raise EvidenceError("The data reader returned an unexpected result.")
        pending = lines.pop()
        yield from lines


def as_account(source, home, uid, gid, installed_home, choices, *, completed=None, checkpoint=None):
    """Use the same unprivileged data path in Calamares and after a resize."""
    if uid < 1000 or not gid or os.geteuid() != 0:
        raise EvidenceError("AppBridge could not verify the Debian account.")
    destination = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC)
    try:
        expected = pending_transfers(choices)
        report = {k: v for k, v in (completed or {}).items() if k in expected and v in imports.DONE}
        request = json.dumps({"appbridge": choices, "done": report})
        with subprocess.Popen(
            ["/usr/bin/python3", "-E", "-s", "-m", "apps.deferred", "--reader", str(source), str(destination)],
            cwd=Path(__file__).resolve().parents[1], pass_fds=(source, destination),
            user=uid, group=gid, extra_groups=(),
            env={"PATH": "/usr/sbin:/usr/bin", "HOME": str(installed_home), "LANG": "C.UTF-8"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        ) as child:
            try:
                child.stdin.write(request)
                child.stdin.close()
                for line in messages(child.stdout):
                    entry = json.loads(line)
                    if (not isinstance(entry, list) or len(entry) != 2 or not all(isinstance(s, str) for s in entry)
                            or entry[0] not in expected or entry[0] in report
                            or entry[1] not in imports.DONE | imports.RETRY):
                        raise EvidenceError("The data reader returned an unexpected result.")
                    report[entry[0]] = entry[1]
                    if checkpoint:
                        checkpoint(dict(report))
                if child.wait() != 0:
                    raise subprocess.CalledProcessError(child.returncode, "data reader")
            except Exception:
                child.terminate()
                try:
                    child.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    child.kill()
                raise
    finally:
        os.close(destination)
    if set(report) != set(expected):
        raise EvidenceError("The data reader did not finish all the selected collections.")
    return report


def transfer_progress(choices):
    previous = diagnostics.read(TRANSFERS)
    # Recheck empty results only while an approved request is outstanding.
    # Older readers skipped files with a Windows short name. Never re-copy
    # a completed collection and never recreate a consumed approval.
    finished = imports.DONE - {"no_data"}
    return {key: previous[key] for key in pending_transfers(choices) if previous.get(key) in finished}


def record_import(outcome):
    diagnostics.record("imports", outcome, directory=diagnostics.INSTALLED, device="windows")


def perform():
    if not CONFIG.exists():
        return
    if os.geteuid() != 0:
        raise EvidenceError("Use the AppBridge import service.")
    value = pending_request(CONFIG)
    account = pwd.getpwuid(value["uid"])
    gid = account.pw_gid
    choices = value["appbridge"]
    completed = transfer_progress(choices)
    status = {**pending_transfers(choices, "source_unavailable"), **completed}
    opened = False

    def checkpoint(items):
        status.update(items)
        atomic_record(TRANSFERS, status, gid)

    try:
        wait_for_system_volume(value["identity"])
        device = verified_system(value["identity"])
        opened = True
        record_import("started")
        checkpoint({name: "copying" for name in status if name not in completed})
        with mounted_volume(device, "ntfs", uid=account.pw_uid, gid=gid) as source:
            report = as_account(source, account.pw_dir, account.pw_uid, gid, account.pw_dir, choices,
                                completed=completed, checkpoint=checkpoint)
        checkpoint(report)
        if all(state in imports.DONE for state in report.values()):
            CONFIG.unlink()
            record_import("ok")
        else:
            record_import("incomplete")
    except (EvidenceError, KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError) as error:
        checkpoint({name: "copy_failed" if opened else "source_unavailable"
                    for name, result in status.items() if result not in imports.DONE})
        if shutdown_pending():
            record_import("cancelled")
            return
        record_check(str(error) if isinstance(error, EvidenceError) else "")
        record_import("failed" if opened else "blocked")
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
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
        raise SystemExit(import_if_ready())
