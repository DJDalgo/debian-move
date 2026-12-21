"""Reduce logind, shutdown and package history to non-identifying categories."""

import json
import os
from pathlib import Path
import subprocess
import sys

from apps import diagnostics as diag
from apps.maintenance import ENV

MARKER = Path("/var/lib/debian-move/session-active")
BUS = ["/usr/bin/busctl", "--system", "--timeout=4", "call", "org.freedesktop.login1",
       "/org/freedesktop/login1", "org.freedesktop.login1.Manager"]
RULES = {
    "power_denied": ("not authorized", "access denied", "not permitted", "interactive authentication required"),
    "power_requested": ("powering off", "the system will reboot", "the system will power off",
                        "system is rebooting", "reboot requested", "power key pressed"),
    "power_timeout": ("stop job is running", "stop-sigterm timed out", "failed with result 'timeout'"),
    "unmount_failed": ("failed unmounting", "failed to unmount", "failed to unmount file systems"),
    "driver_timeout": ("gpu hang", "gpu timeout", "watchdog: bug: soft lockup", "nvrm: xid", "acpi bios error"),
    "package_script": ("dpkg: error processing package", "post-installation script subprocess returned"),
    "package_pending": ("dpkg was interrupted", "dpkg --configure -a"),
    "package_busy": ("could not get lock", "unable to acquire the dpkg frontend lock"),
}


def categories(text):
    text = text.lower()
    return {category for category, probes in RULES.items() if any(token in text for token in probes)}


def run(args, *, user=False):
    try:
        job = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=6,
                             text=True, errors="replace", env=None if user else ENV, check=False)
        return job.stdout if not job.returncode else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def session():
    # The unprivileged user owns this query. A root query would hide seat/polkit issues.
    result = {}
    for action in ("PowerOff", "Reboot"):
        response = run([*BUS, "Can" + action], user=True).strip()
        result[action] = next((v for v in ("yes", "no", "challenge", "na")
                               if response == f's "{v}"'), "unknown")
    # Never export a seat or a session identifier, even in a support ZIP.
    props = run(["/usr/bin/loginctl", "show-session", "self", "-p", "Active", "-p", "Seat", "-p", "Remote"],
                user=True)
    lines = dict(line.split("=", 1) for line in props.splitlines() if "=" in line)
    if "Active" in lines:
        result["seat"] = ("remote" if lines.get("Remote") == "yes" else
                          "inactive" if lines["Active"] != "yes" else
                          "active" if lines.get("Seat") else "no_seat")
    result["inhibitors"] = sorted(shutdown_inhibitors(user=True))
    return result


def shutdown_inhibitors(*, user=False):
    events = set()
    inhibitors = run(["/usr/bin/systemd-inhibit", "--list", "--no-pager", "--no-legend"], user=user)
    for line in inhibitors.splitlines():
        if "shutdown" in line and line.split()[-1] in ("block", "block-weak", "delay"):
            events.add("delay_shutdown" if line.split()[-1] == "delay" else "blocked_shutdown")
    return events


def recent(previous):
    args = ["/usr/bin/journalctl", "--no-pager", "-q", "--output=cat", "--lines=500",
            "-b", "-1" if previous else "0", "-g",
            "(?i)power|reboot|shutdown|unmount|inhibit|polkit|timeout|dpkg|watchdog|gpu hang|nvrm:"]
    output = run(args)
    events = categories(output)
    if previous:
        events.add("previous_boot" if output else "no_previous_log")
    for path in (Path("/var/log/apt/term.log"), Path("/var/log/dpkg.log")):
        try:
            with path.open("rb") as stream:
                stream.seek(max(0, os.fstat(stream.fileno()).st_size - 32768))
                events.update(categories(stream.read(32768).decode(errors="replace")))
        except OSError:
            pass
    if Path("/run/debian-move-appbridge").is_dir():
        events.add("package_active")
    events.update(shutdown_inhibitors())
    return events


def capture(boot):
    def log(event):
        diag.record("power", event, directory=diag.INSTALLED)

    if boot:
        if MARKER.exists():
            log("missing_stop")
        MARKER.touch(mode=0o600)
        log("boot")
    for event in sorted(recent(boot)):
        log(event)
    if not boot:
        log("orderly_stop")
        MARKER.unlink(missing_ok=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["session"]:
        print(json.dumps(session()))
    elif os.geteuid() == 0 and sys.argv[1:] in (["boot"], ["stop"]):
        capture(sys.argv[1] == "boot")
    else:
        raise SystemExit(2)
