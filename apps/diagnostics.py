"""Opt-in support archive. Only enums and coarse counts cross the export boundary."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import zipfile

from apps.maintenance import PROBLEMS, STAGES

LIVE = Path("/run/debian-move-diagnostics")
INSTALLED = Path("/var/lib/debian-move/diagnostics")
APP_STATE = INSTALLED.parent / "appbridge.json"
FOLDER_STATE = Path("/run/debian-move-state/folders.json")
STARTUP = Path("/run/debian-move-startup/status.json")
OPERATIONS = {
    "assessment", "inventory", "preflight", "resize_check", "resize", "partition_table", "region",
    "signatures", "allocate", "format", "prepare", "image", "configure", "bootloader", "verify",
    "appbridge", "restart", "startup", "power", "reconnect", "imports", "recovery", "handoff",
    "packages", "windows_check", "complete", "journal", "media", "unknown",
}
OUTCOMES = {
    "ok", "started", "failed", "blocked", "cancelled", "in_progress", "pending", "needs_windows",
    "offline", "mounted", "unmounted", "boot", "orderly_stop", "missing_stop", "unavailable",
    "power_denied", "power_requested", "power_timeout", "blocked_shutdown", "delay_shutdown",
    "package_active", "package_script", "package_pending", "package_busy", "unmount_failed",
    "driver_timeout", "runtime_error", "previous_boot", "no_previous_log", "live", "installed",
    "boot_next", "manual_boot", "signature_review", "incomplete", "recovered", "unsupported",
    *PROBLEMS, *(f"F{i:02}" for i in range(1, 21)),
}
STATES = {"waiting", "checking", "pending", "configuring", "downloading", "installing", "installed",
          "failed", "verifying", "imported", "copied", "source_unavailable", "waiting_for_windows",
          "copy_failed", "local_required", "no_data", "preserved", "copying", "incompatible", "in_use", "connected",
          "disconnected", "blocked"}


def record(operation, outcome, exit_code=0, *, directory=LIVE, device="system"):
    """Root-owned, bounded event spool. Failure to log never changes an install decision."""
    if operation not in OPERATIONS or outcome not in OUTCOMES or device not in ("system", "windows", "efi", "target"):
        raise ValueError("Invalid diagnostic category")
    try:
        directory.mkdir(mode=0o755, parents=True, exist_ok=True)
        meta = directory.lstat()
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & 0o022:
            return
        with tempfile.NamedTemporaryFile(dir=directory, mode="w", prefix=".event-", delete=False) as file:
            item = {"at": int(time.time()), "operation": operation, "result": outcome, "device": device,
                    "exit": exit_code if type(exit_code) is int and -255 <= exit_code <= 255 else -1}
            json.dump(item, file)
            os.fchmod(file.fileno(), 0o644)
        os.replace(file.name, directory / f"{time.time_ns()}.json")
        for path in sorted(directory.glob("*.json"))[:-128]:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def read(path, limit=4 * 1024**2):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            return {}
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def number(n, high=2**34):
    return n if type(n) is int and -255 <= n <= high else -1


def counts(values):
    return dict(Counter(v for v in values if isinstance(v, str) and v in STATES))


def build(live=False):
    directory = LIVE if live else INSTALLED
    out = {"version": 1, "environment": "live" if live else "installed", "events": []}
    for path in sorted(directory.glob("*.json"))[-128:]:
        item = read(path, 1024)
        if (str(item.get("operation")) not in OPERATIONS or str(item.get("result")) not in OUTCOMES
                or item.get("device") not in ("system", "windows", "efi", "target")):
            continue
        out["events"].append({"at": number(item.get("at")), "operation": item["operation"],
                              "result": item["result"], "device": item["device"],
                              "exit": number(item.get("exit"), 255)})
    if live:
        return out
    report, folders, startup = read(APP_STATE), read(FOLDER_STATE), read(STARTUP)
    transfers = read(APP_STATE.with_name("imports.json")) or report.get("transfers", {})
    packages, shares = report.get("packages", {}), folders.get("folders", {})
    out["apps"] = counts(packages.values()) if isinstance(packages, dict) else {}
    out["imports"] = counts(transfers.values()) if isinstance(transfers, dict) else {}
    out["folders"] = counts(v.get("state") for v in shares.values() if isinstance(v, dict)) if isinstance(shares, dict) else {}
    code = re.match(r"\[(F\d\d)\]", str(folders.get("message", "")))
    out["folder_check"] = code[1] if code and code[1] in OUTCOMES else "unknown"
    out["menu"] = startup["status"] if startup.get("status") in ("ready", "windows_first") else "unknown"
    out["basic_graphics"] = startup.get("basic") is True
    # The offline updater can detect unfinished configuration before any
    # downloads have started. Keep the current check separate from old errors.
    issue = report.get("repair_error")
    if (isinstance(issue, dict) and isinstance(issue.get("code"), str) and issue["code"] in PROBLEMS
            and isinstance(issue.get("stage"), str) and issue["stage"] in STAGES):
        out["package_check"] = {"reason": issue["code"], "stage": issue["stage"],
                                "exit": number(issue.get("exit"), 255)}
    out["package_errors"] = []
    history = report.get("history", [])
    for event in (history[-32:] if isinstance(history, list) else []):
        if (isinstance(event, dict) and str(event.get("code")) in PROBLEMS
                and str(event.get("stage")) in STAGES):
            out["package_errors"].append({"at": number(event.get("at")), "exit": number(event.get("exit"), 255),
                                          "stage": event["stage"], "reason": event["code"],
                                          "affected": number(event.get("count"), 2048)})
    return out


def preview(live=False, session=None):
    report = build(live)
    if not live and isinstance(session, dict):
        grants = ("yes", "no", "challenge", "na")
        power = {operation: session.get(operation) if session.get(operation) in grants else "unknown"
                 for operation in ("PowerOff", "Reboot")}
        seat = session.get("seat")
        power["seat"] = seat if seat in ("active", "inactive", "remote", "no_seat") else "unknown"
        inhibitors = session.get("inhibitors")
        if isinstance(inhibitors, list):
            power["inhibitors"] = [flag for flag in ("delay_shutdown", "blocked_shutdown") if flag in inhibitors]
        report["power_session"] = power
    return json.dumps(report, indent=2, sort_keys=True)


def save(text, directory=None):
    """Write exactly the preview, as the user, without replacing an earlier export."""
    directory = directory or Path.home() / "Downloads"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or not directory.is_dir():
        directory = Path.home()
    with tempfile.NamedTemporaryFile(dir=directory, prefix="Debian-Move-diagnostics-", suffix=".zip",
                                     delete=False) as temporary:
        path = Path(temporary.name)
        try:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("diagnostics.json", text)
        except Exception:
            temporary.close()
            path.unlink(missing_ok=True)
            raise
    return path
