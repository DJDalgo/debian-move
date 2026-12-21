"""Reviewed Debian package recovery. Only the system worker runs transactions."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import threading
import time

from installer.assessment.windows import EvidenceError

STOP = Path("/run/debian-move-appbridge/stopping")
REQUEST = Path("/var/lib/debian-move/package-request.json")
ENV = {"PATH": "/usr/sbin:/usr/bin", "HOME": "/root", "LC_ALL": "C.UTF-8",
       "DEBIAN_FRONTEND": "noninteractive"}
APT = ["/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=90", "-o", "Dir::Cache::pkgcache=",
       "-o", "Dir::Cache::srcpkgcache=", "-o", "Dpkg::Use-Pty=0"]
PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]{0,100}(?::[a-z0-9-]+)?")
PROBLEMS = {
    "configure": "Debian has unpacked packages that still need setup. Choose Finish Debian package setup.",
    "script": "A package’s setup script failed. Review the package below before trying to finish setup.",
    "database": "Debian’s package records need manual attention. Export diagnostics before trying again.",
    "dependencies": "Debian needs additional packages. Review the proposed repair first.",
    "changed": "The proposed repair changed. Review it again before applying it.",
    "removal": "Repair would remove or replace existing packages. No repair was applied. Export diagnostics.",
    "busy": "Another updater is using Debian packages. Let it finish. AppBridge will check again.",
    "trust": "The software source could not be verified. Check the system clock and trusted sources.",
    "space": "Storage is full. Free space on Debian, then retry.",
    "repository": "The software source is unavailable. Check your connection or try again later.",
    "unavailable": "This app is not available from the selected source. Check Software for an alternative.",
    "architecture": "This package needs 32-bit support on an AMD64 installation.",
    "network": "Connect to the internet or finish signing in to Wi-Fi. Downloads will resume automatically.",
    "shutdown": "Paused for shutdown. AppBridge will check installed apps before continuing.",
    "verify": "The package manager did not confirm a complete installation. Retry this app.",
    "tool": "The package manager did not finish. Retry or export diagnostics for support.",
}
STAGES = {"architecture": "32-bit support", "audit": "Package check", "remote": "Source check",
          "refresh": "Index download", "download": "App download",
          "install": "Installation", "dependencies": "Dependency check",
          "repair": "Package repair", "configure": "Configuration", "verify": "Verification"}
RETRYABLE = {"busy", "network", "repository", "shutdown"}
REPAIRS = {"configure", "dependencies", "script", "changed", "removal", "database"}


def problem(code, stage, exit_code=-1, package=None):
    if (code not in PROBLEMS or stage not in STAGES or type(exit_code) is not int
            or package is not None and (not isinstance(package, str) or not PACKAGE.fullmatch(package))):
        raise EvidenceError("The package manager reported an invalid error.")
    return {"code": code, "stage": stage, "exit": exit_code, "package": package}


def checked_problem(value):
    return problem(value["code"], value["stage"], value["exit"], value.get("package"))


def describe(value):
    item = checked_problem(value)
    name = " · " + item["package"] if item["package"] else ""
    return f"{STAGES[item['stage']]}{name} — {PROBLEMS[item['code']]}"


def tool(args, *, write=False, root=None):
    prefix = ["/usr/sbin/chroot", root] if root is not None else []
    # Never kill a maintainer script on a short subprocess deadline.
    return subprocess.run([*prefix, *args], env=ENV, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace", timeout=None if write else 90, check=False)


def classify(result, stage):
    text = result.stdout.lower()
    name = re.search(r"^dpkg: error processing package ([a-z0-9.+:-]+) ", text, re.M)
    code = "tool"
    for reason, words in (
        ("busy", ("could not get lock", "unable to acquire", "lock was locked", "is locked by")),
        ("space", ("no space left", "not enough free space")),
        ("configure", ("dpkg was interrupted", "dpkg --configure -a")),
        ("dependencies", ("dependency problems", "unmet dependencies", "fix-broken")),
        ("script", ("error processing package", "installation script")),
        ("trust", ("not signed", "certificate verification", "unauthenticated")),
        ("network", ("could not resolve", "temporary failure resolving", "failed to fetch")),
    ):
        if any(word in text for word in words):
            code = reason
            break
    return problem(code, stage, result.returncode, name[1] if name and PACKAGE.fullmatch(name[1]) else None)


def audit(root=None, *, check=True):
    result = tool(["/usr/bin/dpkg", "--audit"], root=root)
    if result.returncode:
        return classify(result, "audit")
    query = tool(["/usr/bin/dpkg-query", "-W", "-f=${Package}\\t${db:Status-Status}\\t${db:Status-Eflag}\\n"], root=root)
    if query.returncode or not query.stdout.strip():
        return problem("database", "audit", query.returncode)
    pending = None
    for line in query.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) != 3 or fields[2] != "ok" or not PACKAGE.fullmatch(fields[0]):
            return problem("database", "audit")
        if fields[1] in ("unpacked", "half-configured", "triggers-awaited", "triggers-pending"):
            pending = pending or problem("configure", "audit", 0, fields[0])
        elif fields[1] not in ("installed", "config-files", "not-installed"):
            return problem("database", "audit")
    if pending:
        return pending
    if result.stdout.strip():
        return problem("database", "audit", result.returncode)
    if check:
        result = tool([*APT, "check"], root=root)
        if result.returncode:
            return classify(result, "dependencies")
    return None


def space_problem(paths=("/", "/var", "/boot")):
    for path in paths:
        info = os.statvfs(path)
        if info.f_bavail * info.f_frsize < 64 * 1024**2 or info.f_files and info.f_favail < 128:
            return problem("space", "audit")
    return None


def simulate():
    result = tool([*APT, "--simulate", "--fix-broken", "install"])
    if result.returncode:
        return None, classify(result, "repair")
    changes = []
    for line in result.stdout.splitlines():
        if line.startswith(("Remv ", "Purg ")):
            return None, problem("removal", "repair")
        if not line.startswith(("Inst ", "Conf ")):
            continue
        parts = line.split()
        if (len(parts) < 3 or not PACKAGE.fullmatch(parts[1]) or parts[2].startswith("[")
                or not re.fullmatch(r"\([a-zA-Z0-9.+:~_-]{1,128}\)?", parts[2])):
            return None, problem("removal", "repair")
        changes.append({"action": "Install" if parts[0] == "Inst" else "Configure",
                        "name": parts[1], "version": parts[2].strip("()")})
    if not 1 <= len(changes) <= 128:
        return None, problem("database", "repair")
    digest = hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()
    return {"changes": changes, "digest": digest}, None


def preparing_for_shutdown():
    """Request a checkpoint without interrupting dpkg or a maintainer script."""
    try:
        STOP.touch(mode=0o600)
    except OSError:
        pass


def desktop_pause(uid):
    """The owner can pause new work, never authorize changes or trigger power."""
    if type(uid) is not int or uid < 1000:
        return False
    try:
        # lstat only. Never open a user-controlled file or read its contents as root.
        item = Path(f"/run/user/{uid}/debian-move-power-wait").lstat()
        return (item.st_uid == uid and stat.S_ISREG(item.st_mode) and item.st_nlink == 1
                and item.st_size == 0 and item.st_mode & 0o077 == 0
                and 0 <= time.time_ns() - item.st_mtime_ns <= 8_000_000_000)
    except OSError:
        return False


def watch_shutdown(done, uid):
    """Catch logind's notice during the delay window, before the unit gets SIGTERM."""
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        return  # the systemd SIGTERM handler is still installed
    context = GLib.MainContext.new()
    context.push_thread_default()
    connection = subscription = None
    try:
        connection = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

        def prepare(_bus, _name, _path, _interface, _member, parameters, *_):
            if parameters.unpack() == (True,):
                preparing_for_shutdown()

        subscription = connection.signal_subscribe(
            "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForShutdown",
            "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, prepare)
        while not done.wait(0.15):
            if desktop_pause(uid):
                preparing_for_shutdown()
                break
            while context.pending():
                context.iteration(False)
    except GLib.Error:
        pass
    finally:
        if subscription:
            connection.signal_unsubscribe(subscription)
        context.pop_thread_default()


@contextmanager
def finish_before_poweroff(uid=None):
    """A logind delay lock is bounded by the system's InhibitDelayMaxSec.
    It cannot deny or cancel a power request. Closing stdin releases it.
    """
    child = None
    done = threading.Event()
    monitor = threading.Thread(target=watch_shutdown, args=(done, uid), daemon=True)
    monitor.start()
    try:
        try:
            child = subprocess.Popen(
                ["/usr/bin/systemd-inhibit", "--what=shutdown", "--mode=delay", "--who=AppBridge",
                 "--why=Finishing an app installation", "/usr/bin/cat"],
                env=ENV, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass  # logind may be unavailable in the repair environment
        yield
    finally:
        done.set()
        monitor.join(timeout=1)
        if child is not None:
            child.stdin.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait(timeout=5)


def recover(action, report, digest=None):
    """No mutation without a fresh, explicit, authenticated request."""
    if STOP.exists():
        return problem("shutdown", "repair")
    issue = space_problem() or audit()
    if not issue:
        report.pop("proposal", None)
        return None
    if issue["code"] not in ("configure", "dependencies"):
        return issue
    if action == "configure":
        if issue["code"] != "configure":
            return issue
        command = ["/usr/bin/dpkg", "--configure", "-a"]
    elif action in ("preview", "repair"):
        proposal, error = simulate()
        if error:
            report.pop("proposal", None)
            return error
        previous = report.get("proposal", {})
        report["proposal"] = proposal
        if action == "preview":
            return problem("dependencies", "repair", 0)
        if previous != proposal or proposal["digest"] != digest:
            return problem("changed", "repair")
        # Pin the reviewed versions. Never authorize a removal, upgrade or downgrade.
        packages = [item["name"] + "=" + item["version"] for item in proposal["changes"]
                    if item["action"] == "Install"]
        command = [*APT, "--no-remove", "--no-upgrade", "--assume-yes", "--fix-broken", "install", *packages]
    else:
        raise EvidenceError("Unknown package operation.")
    report.pop("proposal", None)
    for attempt in range(31):
        if STOP.exists():
            return problem("shutdown", "repair")
        result = tool(command, write=True)
        if not result.returncode:
            return audit()
        failed = classify(result, "configure" if action == "configure" else "repair")
        if failed["code"] != "busy" or action != "configure" or attempt == 30:
            return failed
        time.sleep(3)
        issue = audit()
        if not issue or issue["code"] != "configure":
            return issue
    return problem("busy", "repair")
