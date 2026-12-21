"""Offline update for the Test 9 installed system. Does not run dpkg repairs."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

LIB = Path("/usr/lib/debian-move")
STATE = Path("/var/lib/debian-move")
REPORT = STATE / "appbridge.json"
UNITS = Path("/usr/lib/systemd/system")
TIMER = "debian-move-appbridge.timer"
PATH_UNIT = "debian-move-reconnect.path"
ENV = {"PATH": "/usr/sbin:/usr/bin", "LANG": "C.UTF-8", "HOME": "/root"}
ALLOWED = (LIB, Path("/usr/bin"), Path("/etc/NetworkManager/dispatcher.d"),
           Path("/etc/xdg/autostart"), Path("/etc/udev/rules.d"), Path("/usr/share/applications"), UNITS)


def ensure(ok, message):
    if not ok:
        raise RuntimeError(message)


def trusted(path, directory=False, *, replacing=False):
    for parent in path.parents:
        item = parent.lstat()
        ensure(stat.S_ISDIR(item.st_mode) and not item.st_uid and not item.st_mode & 0o022,
               "An installation folder is missing or unprotected.")
    info = path.lstat()
    correct_kind = stat.S_ISDIR if directory else stat.S_ISREG
    # Test 9 copied some modules and unit files as root:root 0664. They
    # are only read as opaque backup bytes. Never import code from them
    # or accept this exception for configuration, the plan, or folders.
    legacy = (replacing and not directory and path != REPORT and not info.st_gid
              and stat.S_IMODE(info.st_mode) == 0o664)
    ensure(correct_kind(info.st_mode) and not info.st_uid and (directory or info.st_nlink == 1)
           and (legacy or not info.st_mode & 0o022),
           "A protected installation file could not be verified.")
    return info


def collect(bundle):
    result = {}
    manifest = json.loads(bundle.read("manifest.json"))
    for name, (mode, digest) in manifest.items():
        path = Path("/") / name
        ensure(not name.startswith("/") and ".." not in path.parts and mode in (0o644, 0o755)
               and any(path.is_relative_to(base) for base in ALLOWED), "Unexpected file in update.")
        data = bundle.read("payload/" + name)
        ensure(hashlib.sha256(data).hexdigest() == digest, "The update failed its integrity check.")
        result[path] = (data, mode, 0)
    ensure({LIB / "Dashboard.qml", Path("/usr/bin/debian-move"), UNITS / TIMER} <= result.keys(),
           "The update is incomplete.")
    return result


def sync_dir(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, data, mode, gid):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            os.fchown(handle.fileno(), 0, gid)
            os.fchmod(handle.fileno(), mode)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            temp.replace(path)
            sync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def control(*args):
    return subprocess.run(["/usr/bin/systemctl", *args], env=ENV, capture_output=True, check=True,
                          text=True, timeout=30).stdout.strip()


def check_idle():
    for unit in ("debian-move-appbridge.service", "debian-move-import.service"):
        ensure(control("show", "-p", "ActiveState", "--value", unit) in ("inactive", "failed"),
               "AppBridge is still working. Wait for it to finish, then try again.")
    ensure(not (STATE / "package-request.json").exists(), "A package request is still pending.")


def prepare(files, workspace):
    # Import the verified replacement code from a private temporary directory.
    for path, (data, mode, _) in files.items():
        target = workspace / path.relative_to("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(mode)
    sys.path.insert(0, str(workspace / LIB.relative_to("/")))
    from apps import appbridge, deferred, maintenance
    from installer.assessment import runtime, reconnect
    info = trusted(REPORT)
    ensure(info.st_size <= 4194304 and info.st_gid > 0 and not info.st_mode & 0o037,
           "The installed plan is not private.")
    report = json.loads(REPORT.read_bytes())
    ensure(report.get("version") == 1 and isinstance(report["packages"], dict)
           and report["packages"].keys() <= appbridge.ALLOWED_PACKAGES, "Unsupported app selections.")
    users = [p for p in pwd.getpwall() if p.pw_uid >= 1000 and p.pw_gid == info.st_gid
             and Path(p.pw_dir).parent == Path("/home")]
    ensure(len(users) == 1, "Could not identify one Debian account for this plan.")
    uid = users[0].pw_uid
    ensure(report.get("uid", uid) == uid, "The approved Debian account changed.")
    approved = []
    if runtime.CONFIG.exists():
        config = runtime.load_configuration(runtime.CONFIG)
        ensure(config["uid"] == uid, "The folder owner changed.")
        approved.extend([config] if config["schema_version"] == 1 else [config["system"], *config["volumes"]])
    if deferred.CONFIG.exists():
        pending = deferred.pending_request(deferred.CONFIG)
        ensure(pending["uid"] == uid, "The import owner changed.")
        approved.append(pending["identity"])
    enable = ["debian-move-power.service", TIMER]
    if approved:
        files[Path("/etc/udev/rules.d/99-debian-move-ntfs.rules")] = (reconnect.rules(approved).encode(), 0o644, 0)
        files[UNITS / PATH_UNIT] = (reconnect.path_unit(uid).encode(), 0o644, 0)
        enable.append(PATH_UNIT)
        enable.append(reconnect.SHARE if runtime.CONFIG.exists() else reconnect.COPY)
    # Restore only the originally approved package IDs and keep data checkpoints.
    appbridge.APPBRIDGE_CLI = str(workspace / "usr/bin/debian-move")
    confirmed = appbridge.installed(report["packages"])
    issue = maintenance.audit(check=False)
    report.update(uid=uid, running=False, errors={}, repair_error=issue, operation="",
                  packages={key: "installed" if key in confirmed else "pending" for key in report["packages"]},
                  await_network=len(confirmed) != len(report["packages"]), retry_at={}, retry_count={})
    report.pop("proposal", None)
    files[REPORT] = (json.dumps(report).encode(), 0o640, info.st_gid)
    print(f"{len(confirmed)} of {len(report['packages'])} approved apps confirmed.")
    if issue:
        print(maintenance.describe(issue))
    return enable


def validate_targets(files):
    existing = {}
    for path in files:
        trusted(path.parent, directory=True)
        if path.exists() or path.is_symlink():
            info = trusted(path, replacing=True)
            ensure(info.st_size < 32 * 1024**2, "Unexpected file size. No changes were made.")
            existing[path] = info
    return existing


def save_previous(files):
    existing = validate_targets(files)
    backup = Path(tempfile.mkdtemp(prefix="previous-appbridge-", dir=STATE))
    items = {}
    for path in files:
        dest = backup / path.relative_to("/")
        if path in existing:
            info = existing[path]
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes()
            atomic(dest, data, 0o600, 0)
            items[str(path)] = [stat.S_IMODE(info.st_mode) & ~0o022, info.st_gid]
        else:
            items[str(path)] = None
    atomic(backup / "previous.json", json.dumps(items).encode(), 0o600, 0)
    return backup, items


def revert(backup, items):
    for name, metadata in reversed(list(items.items())):
        path = Path(name)
        if metadata:
            atomic(path, (backup / path.relative_to("/")).read_bytes(), *metadata)
        else:
            path.unlink(missing_ok=True)
    control("daemon-reload")


def apply(files, enable):
    backup, previous = save_previous(files)
    print("Private backup saved in", backup)
    before = {name for name in enable if control("show", "-p", "UnitFileState", "--value", name) == "enabled"}
    timer_active = control("show", "-p", "ActiveState", "--value", TIMER) == "active"
    if timer_active:
        control("stop", TIMER)
    try:
        check_idle()
        try:
            for path, item in files.items():
                atomic(path, *item)
            control("daemon-reload")
            control("enable", *enable)
            (STATE / "apps-complete").unlink(missing_ok=True)
        except Exception:
            for name in set(enable) - before:
                try:
                    control("disable", name)
                except subprocess.SubprocessError:
                    pass
            revert(backup, previous)
            raise
    except Exception:
        if timer_active:
            control("start", TIMER)
        raise
    # Do not stop a running Windows share. The new mount service takes
    # effect at the next boot. Never run package repairs in the upgrader.
    print("AppBridge updated. Restart Debian, then open AppBridge from Activities.")
    print("Check the network prompt. If package setup needs finishing, review the explanation in AppBridge.")


def main():
    ensure(sys.argv[1:] in (["--check"], ["--apply"]), "Choose --check or --apply.")
    ensure(sys.flags.isolated and os.geteuid() == 0, "Use sudo python3 -I with this update.")
    os.environ.clear()
    os.environ.update(ENV)
    os.umask(0o077)
    os.chdir("/")
    ensure(os.uname().machine == "x86_64" and Path("/etc/debian_version").read_text().startswith("13.")
           and not Path("/run/live/medium").exists() and Path("/run/systemd/system").is_dir(),
           "Use this update only on installed Debian Move 13 amd64.")
    for path in (LIB, STATE, Path("/etc/debian-move")):
        trusted(path, directory=True)
    trusted(LIB / "Dashboard.qml", replacing=True)
    for path in (Path("/usr/bin/debian-move-appbridge"), REPORT):
        trusted(path)
    ensure(shutil.disk_usage(STATE).free > 128 * 1024**2 and shutil.disk_usage(LIB).free > 128 * 1024**2,
           "Free 128 MiB of space in Debian first.")
    with zipfile.ZipFile(ARCHIVE) as bundle:
        files = collect(bundle)
    with open("/run/debian-move-appbridge.lock", "a", encoding="ascii") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_idle()
        with tempfile.TemporaryDirectory(dir=STATE) as folder:
            enable = prepare(files, Path(folder))
        if sys.argv[1:] == ["--check"]:
            validate_targets(files)
            print("The approved plan is supported. No app, package or folder configuration was changed.")
            return
        apply(files, enable)


if __name__ == "__main__":
    ARCHIVE = Path(sys.argv[0]).resolve(strict=True)
    try:
        main()
    except BlockingIOError:
        sys.exit("AppBridge is running. Wait for it to finish and try again.")
    except RuntimeError as error:
        sys.exit(str(error))
    except (OSError, KeyError, TypeError, ValueError, ImportError, zipfile.BadZipFile, subprocess.SubprocessError):
        sys.exit("Update stopped. Check the build checksum, your Debian Move version and free space.")
